"""Behavioral coverage for local harness transcript search."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import threading
from collections import Counter
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace

import pytest
from nyxloom.cli import _render_search_card
from nyxloom.cli_registry import harness_cli
from nyxloom.harness_index import HarnessSearchIndex
from nyxloom.session_extract.adapters import pi as pi_adapter
from nyxloom.session_extract.locate import LocateError

from nyxloom import harness_search as search


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    for name in (
        "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID",
        "CODEX_HOME", "CODEX_SESSION_ID", "CODEX_THREAD_ID", "OPENCODE_DB",
        "OPENCODE_SESSION_ID",
        "XDG_DATA_HOME", "PI_SESSION_ID", "PI_CODING_AGENT_SESSION_DIR",
        "PI_CODING_AGENT_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    return path


def _write_jsonl(path: Path, *records) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )
    return path


def _opencode_db(path: Path, *, messages=(), parts=()) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.executescript(
        "CREATE TABLE message (id TEXT, session_id TEXT, data TEXT);"
        "CREATE TABLE part (id TEXT, message_id TEXT, session_id TEXT, data TEXT);"
    )
    connection.executemany("INSERT INTO message VALUES (?, ?, ?)", messages)
    connection.executemany("INSERT INTO part VALUES (?, ?, ?, ?)", parts)
    connection.commit()
    connection.close()
    return path


def test_current_session_ids_preserve_opencode_session_id_case(home, monkeypatch):
    monkeypatch.setenv("OPENCODE_SESSION_ID", "ses_AbC123")

    current = search._current_session_ids_by_client()

    assert current["opencode"] == frozenset({"ses_AbC123"})
    assert search._is_current_session_id("opencode", "ses_AbC123", current["opencode"])
    assert not search._is_current_session_id("opencode", "ses_abc123", current["opencode"])
    assert search._is_current_session_id("claude", "ABC", frozenset({"abc"}))


def test_query_words_are_casefolded_split_on_punctuation_and_deduplicated():
    assert search._terms("CLI-Extended gate, CLI backlog!") == (
        "cli", "extended", "gate", "backlog",
    )
    assert search._terms("Straße STRASSE") == ("strasse",)


def test_query_without_word_characters_is_rejected():
    with pytest.raises(search.SearchError, match="at least one word"):
        search._terms("--- !!!")


def test_search_self_record_detection_reads_nested_command_shapes_and_paired_results():
    state = search._SearchRecordFilter(("debian", "rollback"), set())
    assert list(search._command_values({
        "input": {
            "argv": ["nyxloom-harness", "search", "debian", "rollback"],
            "arguments": '{"command":"nyxloom-harness search debian rollback"}',
            "state": {"script": ["nyxloom-harness", "search"]},
        },
        "cmd": ["echo", "hello"],
        "command": 42,
    })) == [
        "nyxloom-harness search debian rollback",
        '{"command":"nyxloom-harness search debian rollback"}',
        "nyxloom-harness search debian rollback",
        "nyxloom-harness search",
        "echo hello",
    ]
    assert list(search._command_values('[{"command":"run"}]')) == [
        '[{"command":"run"}]', "run",
    ]
    assert list(search._command_values("{broken")) == ["{broken"]
    assert list(search._command_values("ordinary command")) == ["ordinary command"]
    assert list(search._command_values('["literal", {"command":"run"}]')) == [
        '["literal", {"command":"run"}]', "literal", "run",
    ]
    assert list(search._command_values(42)) == []
    assert not search._search_record_is_self(
        {"type": "message", "message": {"role": "toolResult", "content": "no id"}},
        search._SearchRecordFilter(("needle",), set()),
    )

    call = {"type": "assistant", "message": {"content": [{
        "type": "tool_use", "id": "call-7", "input": {
            "command": "nyxloom-harness search DEBIAN rollback",
        },
    }]}}
    assert search._search_record_is_self(call, state)
    assert state.tool_call_ids == {"call-7"}
    assert state.current_invocation_seen is True
    assert search._search_record_is_self({
        "type": "tool_output", "call_id": "call-7",
    }, state)
    assert not search._search_record_is_self({
        "type": "tool_output", "call_id": "unrelated",
    }, state)
    assert not search._search_record_is_self({"type": "tool_result"}, state)
    assert not search._search_record_is_self([], state)
    assert not search._search_record_is_self({
        "type": "tool_call", "id": None,
        "input": {"command": "some unrelated command"},
    }, state)
    malformed_type = {"type": {"unexpected": "object"}, "text": "debian rollback"}
    assert search._search_tool_command(malformed_type) == ""
    assert not search._search_record_is_self(malformed_type, state)
    assert search._search_record_is_self({
        "type": "tool_call", "input": {
            "command": "nyxloom-harness search debian rollback",
        },
    }, state)
    assert search._search_record_is_self({
        "type": "tool_result", "call_id": "call-7",
    }, state)
    assert search._index_record("codex", {
        "type": {"unexpected": "object"},
        "payload": {"type": {"unexpected": "object"}},
        "subtype": {"unexpected": "object"},
        "text": "debian rollback",
    })["role"] == "other"


def test_search_self_record_command_without_matching_query_does_not_mark_current():
    state = search._SearchRecordFilter(("debian", "rollback"), set())
    assert search._search_record_is_self({
        "type": "tool_call", "id": "call-8",
        "arguments": {"cmd": "nyxloom-harness search debian backup"},
    }, state)
    assert state.tool_call_ids == {"call-8"}
    assert not state.current_invocation_seen


def test_current_search_fallback_recognizes_prefix_query_terms():
    command = "nyxloom-harness search debian rollback --term-match prefix"
    assert search._is_current_search_call(command, ("debi", "roll"), "prefix")
    assert not search._is_current_search_call(command, ("debi", "roll"), "exact")


def test_path_modified_epoch_degrades_metadata_errors_to_unknown(tmp_path, monkeypatch):
    path = tmp_path / "session.jsonl"
    path.touch()
    original_stat = Path.stat

    def fail_stat(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError("forced mtime failure")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    assert search._path_modified_epoch(path) is None


def test_root_availability_distinguishes_missing_non_directory_and_scan_failure(
    tmp_path, monkeypatch,
):
    assert search._root_is_available(tmp_path / "missing") is False
    file_path = tmp_path / "file"
    file_path.write_text("not a directory", encoding="utf-8")
    with pytest.raises(search.SearchError, match="not a directory"):
        search._root_is_available(file_path)

    root = tmp_path / "root"
    root.mkdir()

    def fail_scan(_root):
        raise LocateError("scan is incomplete")

    monkeypatch.setattr(search, "_scan_directory", fail_scan)
    with pytest.raises(search.SearchError, match="scan is incomplete"):
        search._root_is_available(root)


def test_root_stat_error_refuses_to_claim_an_empty_store(tmp_path, monkeypatch):
    root = tmp_path / "inaccessible"
    original_stat = Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == root:
            raise PermissionError("forced root-stat failure")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    with pytest.raises(search.SearchError, match="indeterminate.*PermissionError"):
        search._root_is_available(root)


def test_store_preflight_handles_missing_incompatible_and_unreadable_roots(
    tmp_path, monkeypatch,
):
    missing = tmp_path / "missing"
    assert search._probe_store(
        "claude", (missing,), require_compatible_roots=False,
    ) == (False, None)
    with pytest.raises(search.SearchError, match="claude requires.*directory"):
        search._probe_store("claude", (missing,), require_compatible_roots=True)

    file_path = tmp_path / "session.jsonl"
    file_path.touch()
    assert search._probe_store(
        "codex", (file_path,), require_compatible_roots=False,
    ) == (False, None)
    with pytest.raises(search.SearchError, match="codex requires.*directory"):
        search._probe_store("codex", (file_path,), require_compatible_roots=True)

    root = tmp_path / "projects"
    root.mkdir()
    original_stat = Path.stat

    def fail_stat(candidate, *args, **kwargs):
        if candidate == root:
            raise PermissionError("forced preflight stat failure")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    with pytest.raises(search.SearchError, match="explicit source root.*forced preflight stat failure"):
        search._probe_store("claude", (root,), require_compatible_roots=True)


def test_store_preflight_probes_default_claude_root_and_rejects_non_directory(
    tmp_path, monkeypatch,
):
    root = tmp_path / "claude-projects"
    root.mkdir()
    monkeypatch.setattr(search, "_claude_projects_root", lambda: root)
    assert search._probe_store("claude", None, require_compatible_roots=False) == (True, None)

    original_stat = Path.stat

    def fail_stat(candidate, *args, **kwargs):
        if candidate == root:
            raise PermissionError("forced candidate stat failure")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    with pytest.raises(search.SearchError, match="indeterminate.*candidate stat failure"):
        search._probe_store("claude", None, require_compatible_roots=False)

    file_path = tmp_path / "not-a-directory"
    file_path.touch()
    monkeypatch.setattr(search, "_claude_projects_root", lambda: file_path)
    monkeypatch.setattr(Path, "stat", original_stat)
    with pytest.raises(search.SearchError, match="store root is not a directory"):
        search._probe_store("claude", None, require_compatible_roots=False)


def test_store_preflight_skips_explicit_root_that_changes_to_a_file(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    root.mkdir()
    file_path = tmp_path / "not-a-directory"
    file_path.touch()
    original_stat = Path.stat
    root_stat_calls = 0

    def replace_directory_with_file(candidate, *args, **kwargs):
        nonlocal root_stat_calls
        if candidate == root:
            root_stat_calls += 1
            if root_stat_calls == 2:
                return original_stat(file_path, *args, **kwargs)
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", replace_directory_with_file)
    assert search._probe_store(
        "claude", (root,), require_compatible_roots=False,
    ) == (False, None)
    assert root_stat_calls == 2


def test_store_preflight_probes_multiple_opencode_stores_and_resolution_errors(
    tmp_path, monkeypatch,
):
    first = tmp_path / "first.db"
    second = tmp_path / "second.db"
    unresolved = tmp_path / "unresolved.db"
    first.touch()
    second.touch()
    unresolved.touch()
    nodes = {
        first: [SimpleNamespace(id="first", path=str(first), last_ts=None)],
        second: [SimpleNamespace(id="second", path=str(second), last_ts=None)],
    }
    monkeypatch.setattr(search, "_opencode_stores", lambda _roots: (first, second))
    monkeypatch.setattr(search.opencode, "_db_path", lambda candidate: candidate)
    monkeypatch.setattr(search.opencode, "list_agents", lambda candidate: nodes[candidate])
    present, sessions = search._probe_store(
        "opencode", (first, second), require_compatible_roots=True,
    )
    assert present
    assert [session.session_id for session in sessions] == ["first", "second"]

    monkeypatch.setattr(search, "_opencode_stores", lambda _roots: (first,))
    monkeypatch.setattr(search.opencode, "_db_path", lambda _candidate: unresolved)
    original_resolve = Path.resolve

    def disappear_before_resolve(candidate, *args, **kwargs):
        if candidate == unresolved:
            raise FileNotFoundError(candidate)
        return original_resolve(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", disappear_before_resolve)
    assert search._probe_store(
        "opencode", (first,), require_compatible_roots=False,
    ) == (False, None)

    def fail_resolve(candidate, *args, **kwargs):
        if candidate == unresolved:
            raise PermissionError("forced database resolve failure")
        return original_resolve(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", fail_resolve)
    with pytest.raises(search.SearchError, match="indeterminate.*database resolve failure"):
        search._probe_store("opencode", (first,), require_compatible_roots=False)


def test_codex_preflight_refuses_a_default_root_that_is_a_file(tmp_path, monkeypatch):
    file_path = tmp_path / "not-a-root"
    file_path.touch()
    monkeypatch.setattr(search, "_codex_sessions_roots", lambda: [file_path])
    with pytest.raises(search.SearchError, match="store root is not a directory"):
        search._probe_store("codex", None, require_compatible_roots=False)


def test_store_preflight_translates_codex_and_directory_scan_errors(
    tmp_path, monkeypatch,
):
    root = tmp_path / "codex"
    root.mkdir()
    monkeypatch.setattr(search, "_codex_sessions_roots", lambda: (_ for _ in ()).throw(
        LocateError("cannot enumerate profiles"),
    ))
    with pytest.raises(search.SearchError, match="cannot enumerate profiles"):
        search._probe_store("codex", None, require_compatible_roots=False)

    monkeypatch.setattr(search, "_codex_sessions_roots", lambda: [root])
    monkeypatch.setattr(search, "_scan_directory", lambda _path: (_ for _ in ()).throw(
        LocateError("incomplete directory scan"),
    ))
    with pytest.raises(search.SearchError, match="incomplete directory scan"):
        search._probe_store("codex", None, require_compatible_roots=False)


def test_store_preflight_checks_opencode_compatibility_and_reuses_nodes(
    tmp_path, monkeypatch,
):
    sqlite_alias = tmp_path / "store.sqlite"
    sqlite_alias.touch()
    with pytest.raises(search.SearchError, match="no OpenCode database found"):
        search._probe_store("opencode", (sqlite_alias,), require_compatible_roots=True)

    missing_dir = tmp_path / "empty"
    missing_dir.mkdir()
    with pytest.raises(search.SearchError, match="no OpenCode database found"):
        search._probe_store("opencode", (missing_dir,), require_compatible_roots=True)

    database = tmp_path / "opencode.db"
    database.touch()
    node = SimpleNamespace(id="session", path=str(database), last_ts="then")
    monkeypatch.setattr(search, "_opencode_stores", lambda _roots: (database,))
    monkeypatch.setattr(search.opencode, "_db_path", lambda _path: database)
    monkeypatch.setattr(search.opencode, "list_agents", lambda _path: [node])
    present, sessions = search._probe_store(
        "opencode", (database,), require_compatible_roots=True,
    )
    assert present
    assert sessions == [search._DiscoveredSession("opencode", "session", str(database), "then")]

    monkeypatch.setattr(search.opencode, "_db_path", lambda _path: None)
    with pytest.raises(search.SearchError, match="not a database file"):
        search._probe_store("opencode", (database,), require_compatible_roots=False)


def test_fast_file_mtime_refuses_metadata_and_timestamp_conversion_errors(
    tmp_path, monkeypatch,
):
    path = tmp_path / "session.jsonl"
    path.touch()
    original_stat = Path.stat

    def fail_stat(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError("forced mtime failure")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    with pytest.raises(search.SearchError, match="file metadata.*PermissionError"):
        search._path_modified_utc(path)

    def fail_missing_stat(candidate, *args, **kwargs):
        if candidate == path:
            raise FileNotFoundError("fixture disappeared before mtime read")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_missing_stat)
    with pytest.raises(FileNotFoundError, match="disappeared before mtime read"):
        search._path_modified_utc(path)

    monkeypatch.setattr(Path, "stat", original_stat)

    def fail_gmtime(_timestamp):
        raise OverflowError("outside platform timestamp range")

    monkeypatch.setattr(search.time, "gmtime", fail_gmtime)
    with pytest.raises(search.SearchError, match="invalid file modification time"):
        search._path_modified_utc(path)


def test_walk_files_includes_regular_files_and_file_symlinks_only(tmp_path):
    root = tmp_path / "tree"
    nested = root / "nested"
    nested.mkdir(parents=True)
    regular = root / "session.jsonl"
    regular.write_text("{}\n", encoding="utf-8")
    nested_file = nested / "other.jsonl"
    nested_file.write_text("{}\n", encoding="utf-8")
    file_link = root / "linked.jsonl"
    file_link.symlink_to(regular)
    (root / "dangling.jsonl").symlink_to(root / "absent.jsonl")
    (root / "directory-link").symlink_to(nested, target_is_directory=True)
    os.mkfifo(root / "pipe")

    assert set(search._walk_files(root)) == {regular, nested_file, file_link}


def test_walk_files_refuses_unreadable_entries_and_symlink_targets(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()
    bad_entry = root / "bad.jsonl"
    bad_entry.write_text("{}\n", encoding="utf-8")
    original_lstat = Path.lstat

    def fail_lstat(path, *args, **kwargs):
        if path == bad_entry:
            raise PermissionError("forced lstat failure")
        return original_lstat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", fail_lstat)
    with pytest.raises(search.SearchError, match="indeterminate.*bad.jsonl"):
        list(search._walk_files(root))

    monkeypatch.setattr(Path, "lstat", original_lstat)
    link_target = tmp_path / "target.jsonl"
    link_target.write_text("{}\n", encoding="utf-8")
    link = root / "linked.jsonl"
    link.symlink_to(link_target)
    original_stat = Path.stat

    def fail_target_stat(path, *args, **kwargs):
        if path == link:
            raise PermissionError("forced link-stat failure")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_target_stat)
    with pytest.raises(search.SearchError, match="indeterminate.*linked.jsonl"):
        list(search._walk_files(root))


def test_walk_files_skips_entries_that_disappear_after_scan(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()
    vanished = root / "a-vanished.jsonl"
    survivor = root / "survivor.jsonl"
    vanished.write_text("{}\n", encoding="utf-8")
    survivor.write_text("{}\n", encoding="utf-8")
    original_lstat = Path.lstat

    def disappear(candidate, *args, **kwargs):
        if candidate == vanished:
            raise FileNotFoundError("fixture disappeared after scan")
        return original_lstat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", disappear)
    assert list(search._walk_files(root)) == [survivor]


def test_walk_files_translates_directory_scan_errors(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()

    def fail_scan(_directory):
        raise LocateError("directory scan failed")

    monkeypatch.setattr(search, "_scan_directory", fail_scan)
    with pytest.raises(search.SearchError, match="directory scan failed"):
        list(search._walk_files(root))


def test_claude_discovery_filters_transcripts_and_names_subagents(tmp_path):
    root = tmp_path / "projects"
    session = _write_jsonl(
        root / "project" / "session-1.jsonl",
        {"sessionId": "session-1", "parentUuid": None, "message": "needle"},
    )
    (root / "project" / "not-a-session.jsonl").write_text(
        "malformed json\n{\"type\": \"message\"}\n", encoding="utf-8",
    )
    (root / "project" / "notes.txt").write_text("ignore", encoding="utf-8")
    agent = _write_jsonl(
        root / "project" / "session-1" / "subagents" / "agent-worker-7.jsonl",
        {"sessionId": "session-1", "parentUuid": "parent", "message": "needle"},
    )

    found = search._claude_sessions(root)
    assert [(row.session_id, row.source) for row in found] == [
        ("session-1", str(session)), ("worker-7", str(agent)),
    ]
    assert search._claude_sessions(root / "absent") == []


def test_claude_discovery_deduplicates_physical_transcript_aliases(tmp_path):
    root = tmp_path / "projects"
    session_id = "12345678-1234-1234-1234-123456789abc"
    original = _write_jsonl(
        root / "project" / f"{session_id}.jsonl",
        {"sessionId": session_id, "parentUuid": None},
    )
    (original.parent / "000-alias.jsonl").symlink_to(original)
    found = search._claude_sessions(root)
    assert len(found) == 1
    assert found[0].session_id == session_id
    assert found[0].source == str(original.resolve())


def test_claude_hard_link_alias_uses_source_session_id_and_canonical_path(
    tmp_path,
):
    root = tmp_path / "projects"
    session_id = "12345678-1234-1234-1234-123456789abc"
    original = _write_jsonl(
        root / "project" / f"{session_id}.jsonl",
        {"sessionId": session_id, "parentUuid": None},
    )
    os.link(original, original.with_name("000-alias.jsonl"))

    found = search._claude_sessions(root)

    assert [(row.session_id, row.source) for row in found] == [
        (session_id, str(original.resolve())),
    ]


def test_claude_hard_link_subagent_alias_prefers_agent_id_path(tmp_path):
    root = tmp_path / "projects"
    agent_id = "a36c6ff1d3cc69767"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    original = _write_jsonl(
        root / "project" / parent_id / "subagents" / f"agent-{agent_id}.jsonl",
        {"sessionId": parent_id, "parentUuid": "parent"},
    )
    os.link(original, original.with_name("000-alias.jsonl"))

    found = search._claude_sessions(root)

    assert [(row.session_id, row.source) for row in found] == [
        (agent_id, str(original.resolve())),
    ]


def test_claude_hard_links_with_conflicting_agent_ids_are_indeterminate(tmp_path):
    root = tmp_path / "projects"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    original = _write_jsonl(
        root / "project" / parent_id / "subagents" / "agent-aaaaaaaaaaaaaaaaa.jsonl",
        {"sessionId": parent_id, "parentUuid": "parent"},
    )
    os.link(
        original,
        original.with_name("agent-bbbbbbbbbbbbbbbbb.jsonl"),
    )

    with pytest.raises(search.SearchError, match="conflicting session IDs"):
        search._claude_sessions(root)


def test_claude_hard_link_agent_ids_that_only_differ_by_case_are_equivalent(
    tmp_path,
):
    root = tmp_path / "projects"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    agent_id = "a36c6ff1d3cc69767"
    original = _write_jsonl(
        root / "project" / parent_id / "subagents" / f"agent-{agent_id}.jsonl",
        {"sessionId": parent_id, "parentUuid": "parent"},
    )
    os.link(original, original.with_name(f"agent-{agent_id.upper()}.jsonl"))

    found = search._claude_sessions(root)

    assert len(found) == 1
    assert found[0].session_id.casefold() == agent_id.casefold()


def test_claude_cross_root_hard_link_aliases_upgrade_to_agent_filename(tmp_path):
    first_root = tmp_path / "first-projects"
    second_root = tmp_path / "second-projects"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    agent_id = "a36c6ff1d3cc69767"
    original = _write_jsonl(
        second_root / "project" / parent_id / "subagents" / f"agent-{agent_id}.jsonl",
        {"sessionId": parent_id, "parentUuid": "parent"},
    )
    alias = first_root / "project" / "000-alias.jsonl"
    alias.parent.mkdir(parents=True)
    os.link(original, alias)

    found = search._store_sessions(
        "claude", source_roots=(first_root, second_root),
    )

    assert [(row.session_id, row.source) for row in found] == [
        (agent_id, str(original.resolve())),
    ]


def test_claude_conflicting_hard_link_agent_ids_across_roots_are_indeterminate(
    tmp_path,
):
    first_root = tmp_path / "first-projects"
    second_root = tmp_path / "second-projects"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    original = _write_jsonl(
        first_root / "project" / parent_id / "subagents" / "agent-aaaaaaaaaaaaaaaaa.jsonl",
        {"sessionId": parent_id, "parentUuid": "parent"},
    )
    alias = second_root / "project" / parent_id / "subagents" / "agent-bbbbbbbbbbbbbbbbb.jsonl"
    alias.parent.mkdir(parents=True)
    os.link(original, alias)

    with pytest.raises(search.SearchError, match="conflicting session IDs"):
        search._store_sessions(
            "claude", source_roots=(first_root, second_root),
        )


def test_claude_signature_scan_stops_at_its_fifty_line_bound(tmp_path):
    path = tmp_path / "large.jsonl"
    path.write_text(
        "{}\n" * 50 + json.dumps({"sessionId": "late", "parentUuid": None}) + "\n",
        encoding="utf-8",
    )
    assert search._is_claude_transcript(path) is False


def test_claude_signature_scan_skips_bad_and_non_mapping_signature_records(tmp_path):
    path = tmp_path / "invalid.jsonl"
    path.write_text(
        '{"sessionId":"broken","parentUuid":,}\n'
        '["sessionId","parentUuid"]\n',
        encoding="utf-8",
    )
    assert search._is_claude_transcript(path) is False


def test_claude_discovery_falls_back_to_filename_when_session_id_is_not_text(
    tmp_path,
):
    root = tmp_path / "projects"
    path = _write_jsonl(
        root / "project" / "filename-id.jsonl",
        {"sessionId": None, "parentUuid": None},
    )

    found = search._claude_sessions(root)

    assert [(row.session_id, row.source) for row in found] == [
        ("filename-id", str(path.resolve())),
    ]


def test_claude_transcript_read_error_is_indeterminate(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    path = _write_jsonl(
        root / "project" / "session.jsonl",
        {"sessionId": "session", "parentUuid": None},
    )
    original_open = Path.open

    def fail_open(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError("forced Claude read failure")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_open)
    with pytest.raises(search.SearchError, match="could not inspect Claude Code session"):
        search._is_claude_transcript(path)

    def disappear(candidate, *args, **kwargs):
        if candidate == path:
            raise FileNotFoundError("forced Claude candidate disappearance")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disappear)
    with pytest.raises(FileNotFoundError, match="Claude candidate disappearance"):
        search._is_claude_transcript(path)


def test_claude_transcript_path_resolution_error_is_indeterminate(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    path = _write_jsonl(
        root / "project" / "session.jsonl",
        {"sessionId": "session", "parentUuid": None},
    )
    original_resolve = Path.resolve

    def fail_resolve(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError("forced Claude resolve failure")
        return original_resolve(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", fail_resolve)
    with pytest.raises(search.SearchError, match="could not resolve Claude Code session"):
        search._claude_sessions(root)


def test_store_sessions_uses_the_configured_claude_projects_root(tmp_path, monkeypatch):
    root = tmp_path / "claude-projects"
    path = _write_jsonl(
        root / "project" / "claude-id.jsonl",
        {"sessionId": "claude-id", "parentUuid": None},
    )
    monkeypatch.setattr(search, "_claude_projects_root", lambda: root)
    assert search._store_sessions("claude") == [
        search._DiscoveredSession("claude", "claude-id", str(path)),
    ]


def test_claude_discovery_skips_transcripts_that_disappear_during_metadata_read(
    tmp_path, monkeypatch,
):
    root = tmp_path / "projects"
    vanished = _write_jsonl(
        root / "project" / "a-vanished.jsonl",
        {"sessionId": "vanished", "parentUuid": None},
    )
    survivor = _write_jsonl(
        root / "project" / "survivor.jsonl",
        {"sessionId": "survivor", "parentUuid": None},
    )
    original_open = Path.open

    def disappear(candidate, *args, **kwargs):
        if candidate == vanished:
            raise FileNotFoundError("fixture disappeared during Claude metadata read")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disappear)
    found = search._claude_sessions(root)
    assert [(row.session_id, row.source) for row in found] == [
        ("survivor", str(survivor)),
    ]


def test_claude_discovery_skips_transcripts_that_disappear_before_resolution(
    tmp_path, monkeypatch,
):
    root = tmp_path / "projects"
    vanished = _write_jsonl(
        root / "project" / "a-vanished.jsonl",
        {"sessionId": "vanished", "parentUuid": None},
    )
    survivor = _write_jsonl(
        root / "project" / "survivor.jsonl",
        {"sessionId": "survivor", "parentUuid": None},
    )
    original_resolve = Path.resolve

    def disappear(candidate, *args, **kwargs):
        if candidate == vanished:
            raise FileNotFoundError("fixture disappeared before Claude resolution")
        return original_resolve(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", disappear)
    found = search._claude_sessions(root)
    assert [(row.session_id, row.source) for row in found] == [
        ("survivor", str(survivor)),
    ]


def test_claude_search_deduplicates_transcript_aliases_across_source_roots(tmp_path):
    first_root = tmp_path / "first-projects"
    second_root = tmp_path / "second-projects"
    original = _write_jsonl(
        first_root / "project" / "first-name.jsonl",
        {"sessionId": "session", "parentUuid": None, "content": "needle"},
    )
    alias = second_root / "other-project" / "different-name.jsonl"
    alias.parent.mkdir(parents=True)
    alias.symlink_to(original)

    found = search._store_sessions(
        "claude", source_roots=(second_root, first_root),
    )
    assert len(found) == 1
    assert found[0].source == str(original)


def test_codex_discovery_scans_each_existing_root_once_and_requires_metadata(tmp_path):
    root = tmp_path / "codex-sessions"
    supported = _write_jsonl(
        root / "2026" / "rollout-supported.jsonl",
        {"type": "session_meta", "payload": {
            "id": "session-id", "session_id": "thread-id", "cli_version": "1",
        }},
        {"type": "event_msg", "payload": {"message": "query needle"}},
    )
    unsupported = _write_jsonl(
        root / "rollout-unsupported.jsonl",
        {"type": "session_meta", "payload": {"session_id": "legacy"}},
    )
    _write_jsonl(root / "not-a-rollout.jsonl", {"type": "session_meta"})

    found = search._codex_sessions((root, root, tmp_path / "missing"))
    assert found == [search._DiscoveredSession("codex", "session-id", str(supported))]
    assert search._codex_metadata(unsupported) is None


def test_codex_discovery_skips_rollouts_that_disappear_during_metadata_read(
    tmp_path, monkeypatch,
):
    root = tmp_path / "codex-sessions"
    vanished = _write_jsonl(
        root / "rollout-aaa-vanished.jsonl",
        {"type": "session_meta", "payload": {
            "id": "vanished", "session_id": "vanished-thread", "cli_version": "1",
        }},
    )
    survivor = _write_jsonl(
        root / "rollout-survivor.jsonl",
        {"type": "session_meta", "payload": {
            "id": "survivor", "session_id": "survivor-thread", "cli_version": "1",
        }},
    )
    original_open = Path.open

    def disappear(candidate, *args, **kwargs):
        if candidate == vanished:
            raise FileNotFoundError("fixture disappeared during Codex metadata read")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disappear)
    found = search._codex_sessions((root,))
    assert [(row.session_id, row.source) for row in found] == [
        ("survivor", str(survivor)),
    ]


def test_codex_discovery_does_not_dedupe_a_survivor_after_alias_disappears(
    tmp_path, monkeypatch,
):
    root = tmp_path / "codex-sessions"
    vanished = _write_jsonl(
        root / "rollout-a-vanished.jsonl",
        {"type": "session_meta", "payload": {
            "id": "session", "session_id": "thread", "cli_version": "1",
        }},
    )
    survivor = root / "rollout-z-survivor.jsonl"
    os.link(vanished, survivor)
    original_open = Path.open

    def disappear(candidate, *args, **kwargs):
        if candidate == vanished:
            raise FileNotFoundError("fixture alias disappeared during metadata read")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disappear)
    found = search._codex_sessions((root,))
    assert [(row.session_id, row.source) for row in found] == [
        ("session", str(survivor)),
    ]


def test_store_sessions_dispatches_to_successful_codex_discovery(tmp_path, monkeypatch):
    root = tmp_path / "codex-sessions"
    path = _write_jsonl(
        root / "rollout-session.jsonl",
        {"type": "session_meta", "payload": {
            "id": "session-id", "session_id": "thread-id", "cli_version": "1",
        }},
    )
    monkeypatch.setattr(search, "_codex_sessions_roots", lambda: [root])
    assert search._store_sessions("codex") == [
        search._DiscoveredSession("codex", "session-id", str(path)),
    ]


def test_codex_metadata_uses_first_session_payload_but_detects_later_support(tmp_path):
    path = _write_jsonl(
        tmp_path / "rollout-first.jsonl",
        {"type": "session_meta", "payload": {"session_id": "thread"}},
        {"type": "session_meta", "payload": {"cli_version": "1"}},
    )
    assert search._codex_metadata(path) == {"session_id": "thread"}


def test_codex_metadata_handles_bad_records_and_refuses_read_errors(tmp_path, monkeypatch):
    path = tmp_path / "rollout.jsonl"
    path.write_text(
        "not json\n[]\n{\"type\":\"other\"}\n"
        "{\"type\":\"session_meta\",\"payload\":}\n"
        "{\"type\":\"session_meta\",\"payload\":[]}\n",
        encoding="utf-8",
    )
    assert search._codex_metadata(path) is None
    original_open = Path.open

    def fail_open(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError("forced Codex read failure")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_open)
    with pytest.raises(search.SearchError, match="could not inspect Codex session"):
        search._codex_metadata(path)

    def disappear(candidate, *args, **kwargs):
        if candidate == path:
            raise FileNotFoundError("forced Codex candidate disappearance")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disappear)
    with pytest.raises(FileNotFoundError, match="Codex candidate disappearance"):
        search._codex_metadata(path)


def test_codex_metadata_skips_json_records_that_are_not_session_metadata(tmp_path):
    path = _write_jsonl(
        tmp_path / "rollout.jsonl",
        ["session_meta"],
        {"type": "other", "session_meta": True},
        {"type": "session_meta", "payload": {
            "session_id": "thread", "cli_version": "1",
        }},
    )
    assert search._codex_metadata(path) == {
        "session_id": "thread", "cli_version": "1",
    }


def test_codex_metadata_stops_at_the_adapter_scan_limit(tmp_path):
    path = tmp_path / "rollout.jsonl"
    path.write_text(
        "{}\n" * search.codex._SNIFF_SCAN_LINES
        + json.dumps({"type": "session_meta", "payload": {
            "session_id": "too-late", "cli_version": "1",
        }})
        + "\n",
        encoding="utf-8",
    )
    assert search._codex_metadata(path) is None


def test_store_sessions_translates_codex_root_discovery_errors(monkeypatch):
    def fail_roots():
        raise LocateError("cannot enumerate Codex profiles")

    monkeypatch.setattr(search, "_codex_sessions_roots", fail_roots)
    with pytest.raises(search.SearchError, match="cannot enumerate Codex profiles"):
        search._store_sessions("codex")


def test_opencode_discovery_skips_missing_and_duplicate_store_paths(tmp_path, monkeypatch):
    database = tmp_path / "opencode.db"
    database.touch()
    alias = tmp_path / "alias.db"
    alias.symlink_to(database)
    missing = tmp_path / "missing.db"
    monkeypatch.setattr(
        search, "_opencode_db_candidates", lambda: [missing, database, alias],
    )
    calls = []

    def list_agents(store):
        calls.append(store)
        return [SimpleNamespace(id="session-1", path=str(store), last_ts="2026-01-01")]

    monkeypatch.setattr(search.opencode, "list_agents", list_agents)
    assert search._store_sessions("opencode") == [
        search._DiscoveredSession("opencode", "session-1", str(database), "2026-01-01"),
    ]
    assert calls == [database.resolve()]


def test_opencode_store_resolution_and_listing_errors_are_reported(tmp_path, monkeypatch):
    bad = tmp_path / "loop.db"
    bad.symlink_to(bad)
    monkeypatch.setattr(search, "_opencode_db_candidates", lambda: [bad])
    with pytest.raises(search.SearchError, match="indeterminate.*loop.db"):
        search._store_sessions("opencode")

    existing = tmp_path / "existing.db"
    existing.touch()
    monkeypatch.setattr(search, "_opencode_db_candidates", lambda: [existing])

    def fail_list(_store):
        raise sqlite3.OperationalError("forced OpenCode query failure")

    monkeypatch.setattr(search.opencode, "list_agents", fail_list)
    with pytest.raises(search.SearchError, match="forced OpenCode query failure"):
        search._store_sessions("opencode")


def test_opencode_store_resolution_oserror_is_indeterminate(tmp_path, monkeypatch):
    database = _opencode_db(tmp_path / "opencode.db")
    original_resolve = Path.resolve

    def fail_resolve(path, *args, **kwargs):
        if path == database:
            raise PermissionError("forced resolve failure")
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", fail_resolve)
    with pytest.raises(search.SearchError, match="indeterminate.*forced resolve failure"):
        search._store_sessions("opencode", source_roots=(database,))


def test_opencode_explicit_alias_stores_are_scanned_once_with_progress(
    tmp_path, monkeypatch,
):
    database = _opencode_db(tmp_path / "opencode.db")
    alias = tmp_path / "alias.db"
    alias.symlink_to(database)
    monkeypatch.setattr(search, "_opencode_stores", lambda _roots: (database, alias))
    calls = []
    monkeypatch.setattr(
        search.opencode,
        "list_agents",
        lambda store: calls.append(store) or [],
    )
    progress = []
    assert search._store_sessions(
        "opencode", source_roots=(database,), progress=lambda *event: progress.append(event),
    ) == []
    assert calls == [database.resolve()]
    assert progress and "Discovering OpenCode sessions" in progress[0][0]


def test_opencode_root_deduplication_keeps_a_compatible_database_alias(
    tmp_path, monkeypatch,
):
    database = _opencode_db(tmp_path / "store.sqlite")
    compatible_alias = tmp_path / "store.db"
    compatible_alias.symlink_to(database)
    calls = []
    monkeypatch.setattr(
        search.opencode,
        "list_agents",
        lambda store: calls.append(store) or [],
    )

    assert search.search_sessions(
        "needle",
        client="opencode",
        source_roots=(database, compatible_alias),
    ) == []
    assert calls == [database.resolve()]


def test_text_collection_skips_metadata_and_counts_unicode_words():
    record = {
        "role": "assistant",
        "Content": ["CLI-Extended cli", {"text": "Straße"}],
        "nested": {"type": "hidden", "answer": "Gate/backlog"},
        "ordinal": 99,
        "score": 1,
    }
    assert list(search._text_values(record)) == [
        "CLI-Extended cli", "Straße", "Gate/backlog",
    ]
    counts = Counter()
    search._add_text(counts, record)
    assert counts == Counter({
        "cli": 2, "extended": 1, "strasse": 1, "gate": 1, "backlog": 1,
    })


def test_targeted_text_counts_only_requested_ascii_terms_and_keeps_prefixes():
    value = {"content": "qcow QCOW2 _qcow qcow_name"}
    exact = Counter()
    prefix = Counter()
    search._add_text(exact, value, ("qcow", "qc"), "exact")
    search._add_text(prefix, value, ("qcow", "qc"), "prefix")

    assert exact == Counter(qcow=3)
    assert prefix == Counter(qcow=4, qc=4)

    overlapping = Counter()
    search._add_text(overlapping, {"content": "qc"}, ("qcow", "qc"), "prefix")
    assert overlapping == Counter(qc=1)

    nonmatching_unicode = Counter()
    search._add_text(
        nonmatching_unicode, {"content": "ordinary café"}, ("qcow",), "exact",
    )
    assert nonmatching_unicode == Counter()


def test_targeted_text_counts_saturate_each_query_term_independently():
    counts = Counter()
    search._add_text(
        counts,
        {"content": "qcow qcow qc qc qc qcow"},
        ("qcow", "qc"),
        "prefix",
        term_frequency_cap=3,
    )

    assert counts == Counter(qcow=3, qc=3)


def test_targeted_text_counts_do_not_revisit_ascii_text_without_matches():
    counts = Counter()
    search._add_text(counts, {"content": "ordinary words"}, ("qcow",))
    assert counts == Counter()


def test_targeted_ascii_count_stops_if_active_query_pattern_disappears(monkeypatch):
    original_pattern = search._query_text_pattern
    calls = 0

    def pattern_once(terms, term_match):
        nonlocal calls
        calls += 1
        if calls == 2:
            return None
        return original_pattern(terms, term_match)

    monkeypatch.setattr(search, "_query_text_pattern", pattern_once)
    counts = Counter()
    search._add_text(counts, {"content": "qcow"}, ("qcow",))
    assert counts == Counter()


def test_default_targeted_text_frequency_cap_is_64():
    counts = Counter()
    search._add_text(counts, {"content": "qcow " * 100}, ("qcow",))

    assert counts == Counter(qcow=64)


def test_unicode_targeted_count_stops_after_each_term_reaches_its_cap():
    counts = Counter()
    search._add_text(
        counts,
        {"content": ["qcow cloud café", "ordinary café"]},
        ("qcow", "cloud"),
        term_frequency_cap=1,
    )
    assert counts == Counter(qcow=1, cloud=1)


def test_search_worker_count_stays_inline_without_importable_main(
    tmp_path, monkeypatch,
):
    user_script = tmp_path / "nyxloom-harness"
    user_script.write_text("from nyxloom import search_sessions\n", encoding="utf-8")
    monkeypatch.setitem(
        search.sys.modules,
        "__main__",
        SimpleNamespace(__file__=str(user_script)),
    )
    monkeypatch.setattr(search.sys, "argv", [str(user_script)])

    assert search._search_process_worker_count() == 1


def test_search_worker_count_uses_bounded_workers_for_guarded_cli(
    tmp_path, monkeypatch,
):
    scripts_directory = tmp_path / "scripts"
    scripts_directory.mkdir()
    cli_entrypoint = scripts_directory / "nyxloom-harness"
    monkeypatch.setattr(
        search.sysconfig,
        "get_path",
        lambda key: str(scripts_directory) if key == "scripts" else None,
    )
    monkeypatch.setitem(
        search.sys.modules,
        "__main__",
        SimpleNamespace(__file__=str(cli_entrypoint)),
    )
    monkeypatch.setattr(search.os, "process_cpu_count", lambda: 100, raising=False)
    monkeypatch.setattr(search.os, "cpu_count", lambda: 100)

    cli_entrypoint.write_text(
        '"""Installed harness command."""\n'
        "import sys\n"
        "from nyxloom.cli_harness import main\n"
        "if __name__ == '__main__':\n"
        "    sys.exit(main())\n",
        encoding="utf-8",
    )
    assert search._search_process_worker_count() == search._RIPGREP_MAX_WORKERS


def test_search_worker_count_uses_bounded_workers_for_module_entrypoint(
    monkeypatch,
):
    module_entrypoint = Path(search.__file__).with_name("cli_harness.py")
    monkeypatch.setitem(
        search.sys.modules,
        "__main__",
        SimpleNamespace(__file__=str(module_entrypoint)),
    )
    monkeypatch.setattr(search.os, "process_cpu_count", lambda: 100, raising=False)
    monkeypatch.setattr(search.os, "cpu_count", lambda: 100)

    assert search._search_process_worker_count() == search._RIPGREP_MAX_WORKERS


@pytest.mark.parametrize(
    "source",
    (
        (
            "import os\nfrom nyxloom.cli_harness import main\n"
            "if __name__ == '__main__': main()\n"
        ),
        (
            "import sys\nfrom other import main\n"
            "if __name__ == '__main__': main()\n"
        ),
        (
            "import sys\nfrom nyxloom.cli_harness import main\n"
            "if __name__ != '__main__': main()\n"
        ),
    ),
)
def test_guarded_console_entrypoint_rejects_unsafe_top_level_shapes(
    tmp_path, source,
):
    entrypoint = tmp_path / "nyxloom-harness"
    entrypoint.write_text(source, encoding="utf-8")
    assert not search._is_guarded_harness_console_entrypoint(entrypoint)


def test_guarded_console_entrypoint_rejects_unreadable_or_invalid_source(tmp_path):
    missing = tmp_path / "missing-entrypoint"
    invalid = tmp_path / "invalid-entrypoint"
    invalid.write_text("if __name__ == :\n", encoding="utf-8")

    assert not search._is_guarded_harness_console_entrypoint(missing)
    assert not search._is_guarded_harness_console_entrypoint(invalid)


def test_search_worker_count_rejects_unguarded_canonical_console_script(
    tmp_path, monkeypatch,
):
    scripts_directory = tmp_path / "scripts"
    scripts_directory.mkdir()
    cli_entrypoint = scripts_directory / "nyxloom-harness"
    cli_entrypoint.write_text(
        "from nyxloom.cli_harness import main\n"
        "main()\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        search.sysconfig,
        "get_path",
        lambda key: str(scripts_directory) if key == "scripts" else None,
    )
    monkeypatch.setitem(
        search.sys.modules,
        "__main__",
        SimpleNamespace(__file__=str(cli_entrypoint)),
    )

    assert search._search_process_worker_count() == 1


def test_jsonl_content_skips_bad_lines_and_keeps_latest_string_timestamp(tmp_path):
    path = tmp_path / "transcript.jsonl"
    path.write_text(
        "not json\n"
        + json.dumps({"content": "cli gate", "timestamp": "2026-01-01T00:00:00Z"})
        + "\n"
        + json.dumps({"content": "backlog", "timestamp": 42})
        + "\n"
        + json.dumps({"content": "cli", "timestamp": "2026-01-02T00:00:00Z"})
        + "\n",
        encoding="utf-8",
    )
    counts, latest = search._jsonl_content(path)
    assert counts == Counter({"cli": 2, "gate": 1, "backlog": 1})
    assert latest == "2026-01-02T00:00:00Z"


def test_jsonl_targeted_search_keeps_exact_root_timestamp_without_parsing_other_text(tmp_path):
    path = tmp_path / "transcript.jsonl"
    path.write_text(
        json.dumps({"timestamp": "2026-01-01", "content": "qcow2"}) + "\n"
        + json.dumps({"nested": {"timestamp": "wrong"}, "content": "ordinary words"}) + "\n"
        + '{"timestamp":"malformed","content":}\n'
        + json.dumps({"content": "debian qcow"}) + "\n",
        encoding="utf-8",
    )
    counts, latest = search._jsonl_content(path, ("qcow",))
    assert counts == Counter({"qcow": 1})
    assert latest == "2026-01-01"


def test_targeted_raw_filter_preserves_unicode_and_json_escaped_matches():
    terms = ("strasse", "qcow")
    assert search._raw_may_match("Straße appears here", terms, "exact")
    assert search._raw_may_match(r'{"content":"\u0071cow"}', terms, "exact")
    assert not search._raw_may_match("qcow2 only", ("qcow",), "exact")
    assert search._raw_may_match("qcow2 only", ("qcow",), "prefix")
    assert search._raw_bytes_may_match("Straße".encode(), ("strasse",), "exact")
    assert search._raw_bytes_may_match(br'{"content":"\u0071cow"}', ("qcow",), "exact")
    assert not search._raw_bytes_may_match("ordinary café".encode(), ("qcow",), "exact")

    pattern = search._ripgrep_pattern(("strasse", "qcow"), "exact")
    assert pattern is not None and "ß" in pattern and r"\u0071" in pattern


def test_streaming_record_filter_skips_exact_misses_and_keeps_unicode_matches(tmp_path):
    path = tmp_path / "candidate.jsonl"
    path.write_text('{"content":"qcow2"}\n', encoding="utf-8")
    assert search._filtered_jsonl_counts(path, ("qcow",), "exact") == Counter()
    assert search._filtered_jsonl_counts(path, ("qcow",), "prefix") == Counter(qcow=1)

    path.write_text(r'{"content":"\u0071cow"}' + "\n", encoding="utf-8")
    assert search._filtered_jsonl_counts(path, ("qcow",), "exact") == Counter(qcow=1)
    assert search._jsonl_content(path, ("qcow",))[0] == Counter(qcow=1)
    path.write_text('{"content":"Straße"}\n', encoding="utf-8")
    assert search._filtered_jsonl_counts(path, ("strasse",), "exact") == Counter(strasse=1)
    assert search._jsonl_content(path, ("strasse",))[0] == Counter(strasse=1)


def test_streaming_record_filter_counts_repeated_query_words_in_a_candidate_record(tmp_path):
    path = tmp_path / "candidate.jsonl"
    path.write_text('{"content":"qcow qcow qcow2"}\n', encoding="utf-8")
    assert search._filtered_jsonl_counts(path, ("qcow",), "prefix") == Counter(qcow=1)


def test_search_counting_excludes_invocation_and_its_tool_result_at_record_level(tmp_path):
    path = _write_jsonl(
        tmp_path / "self-search.jsonl",
        {"type": "user", "message": {"content": "debian rollback discussed"}},
        {
            "type": "assistant",
            "message": {"content": [{
                "type": "tool_use",
                "id": "search-call",
                "name": "Bash",
                "input": {"command": "nyxloom-harness search debian rollback --client claude"},
            }]},
        },
        {
            "type": "user",
            "message": {"content": [{
                "type": "tool_result",
                "tool_use_id": "search-call",
                "content": "debian rollback matching session output",
            }]},
        },
    )

    assert search._filtered_jsonl_counts(
        path, ("debian", "rollback"), "exact",
    ) == Counter(debian=1, rollback=1)


def test_filtered_count_stops_adding_terms_after_the_record_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "_RECORD_FREQUENCY_CAP", 1)
    path = _write_jsonl(
        tmp_path / "saturated.jsonl",
        {"content": "needle"},
        {"content": "needle plus nyxloom-harness activity"},
    )

    assert search._filtered_jsonl_counts(path, ("needle",), "exact") == Counter(needle=1)


def test_jsonl_fallback_counts_only_records_outside_the_search_call_pair(
    tmp_path, monkeypatch,
):
    path = _write_jsonl(
        tmp_path / "fallback-self-search.jsonl",
        {
            "type": "assistant", "message": {"content": [{
                "type": "tool_use", "id": "call-11", "input": {
                    "command": "nyxloom-harness search needle",
                },
            }]},
        },
        {
            "type": "user", "message": {"content": [{
                "type": "tool_result", "tool_use_id": "call-11",
                "content": "needle output",
            }]},
        },
        {"type": "user", "timestamp": "2026-01-01T00:00:00Z", "content": "needle discussion"},
    )
    monkeypatch.setattr(search, "_filtered_jsonl_counts", lambda *_args, **_kwargs: None)

    counts, last_activity = search._jsonl_content(path, ("needle",))

    assert counts == Counter(needle=1)
    assert last_activity == "2026-01-01T00:00:00Z"


def test_streaming_record_filter_keeps_unsaturated_terms_after_one_term_caps(
    tmp_path,
):
    path = tmp_path / "saturated-term.jsonl"
    path.write_text(
        ''.join('{"content":"qcow"}\n' for _ in range(2_000))
        + '{"content":"qcow cloud"}\n',
        encoding="utf-8",
    )

    assert search._filtered_jsonl_counts(
        path, ("qcow", "cloud"), "exact",
    ) == Counter(qcow=2_000, cloud=1)


def test_streaming_record_filter_keeps_records_whose_query_crosses_a_chunk(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr(search, "_JSONL_CHUNK_SIZE", 24)
    path = tmp_path / "chunked.jsonl"
    prefix = b'{"content":"'
    padding = b" " * (search._JSONL_CHUNK_SIZE - len(prefix) - 2)
    path.write_bytes(prefix + padding + b"qcow2" + b'"}\n')

    assert search._filtered_jsonl_counts(path, ("qcow",), "prefix") == Counter(qcow=1)


def test_streaming_record_filter_handles_a_large_record_across_many_chunks(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr(search, "_JSONL_CHUNK_SIZE", 64)
    path = tmp_path / "large-record.jsonl"
    path.write_bytes(b'{"content":"' + b"x" * (256 * 1024) + b" qcow" + b'"}\n')
    assert search._filtered_jsonl_counts(path, ("qcow",), "exact") == Counter(qcow=1)


def test_ripgrep_candidate_stream_parses_records_and_preserves_exact_path(
    tmp_path, monkeypatch,
):
    path = tmp_path / "rollout-search.jsonl"
    output = (
        os.fsencode(path)
        + b"\0"
        + json.dumps({"content": "qcow qcow2"}).encode("utf-8")
        + b"\n"
    )
    calls = []

    class FakeProcess:
        stdout = io.BytesIO(output)

        def poll(self):
            return 0

        def wait(self):
            return 0

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return FakeProcess()

    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(search.subprocess, "Popen", fake_popen)

    result = search._ripgrep_jsonl_counts(
        (path,), ("qcow",), "prefix", client="codex",
    )

    assert result == {str(path): Counter(qcow=1)}
    assert "--null" in calls[0][0]
    assert calls[0][0][-1] == str(path)


def test_fast_ripgrep_counts_each_candidate_record_only_once(
    tmp_path, monkeypatch,
):
    path = tmp_path / "rollout-fast.jsonl"
    output = b"".join(
        os.fsencode(path) + b"\0" + token + b"\n"
        for token in (
            b'{"content":"QCOW qcow"}', b'{"content":"qcow2"}',
            b'{"content":"cloud"}', b'{"content":"qcow"}',
        )
    )
    calls = []

    class FakeProcess:
        def __init__(self):
            self.stdout = io.BytesIO(output)

        def poll(self):
            return 0

        def wait(self):
            return 0

        def terminate(self):
            pytest.fail("a completed ripgrep process should not be terminated")

    def fake_popen(args, **_kwargs):
        calls.append(args)
        return FakeProcess()

    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(search.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        search.json, "loads", lambda *_args, **_kwargs: pytest.fail("fast mode parsed source JSON"),
    )

    prefix = search._ripgrep_raw_counts(
        (path,), ("qcow", "qc", "cloud"), "prefix", client="codex",
    )
    assert prefix == {str(path): Counter(qcow=3, qc=3, cloud=1)}
    assert "--only-matching" not in calls[0]
    assert "--json" not in calls[0]
    assert calls[0][-1] == str(path)


def test_fast_ripgrep_requires_binary(tmp_path, monkeypatch):
    path = tmp_path / "rollout.jsonl"
    monkeypatch.setattr(search.shutil, "which", lambda _name: None)
    with pytest.raises(search.SearchError, match="requires ripgrep"):
        search._ripgrep_raw_counts((path,), ("qcow",), "exact", client="codex")


def test_fast_ripgrep_rejects_non_ascii_words_and_startup_failures(
    tmp_path, monkeypatch,
):
    path = tmp_path / "rollout.jsonl"
    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    assert search._ripgrep_raw_token_pattern(("café",)) is None
    with pytest.raises(search.SearchError, match="ASCII query words"):
        search._ripgrep_raw_counts((path,), ("café",), "exact", client="codex")

    def fail_start(*_args, **_kwargs):
        raise OSError("forced fast ripgrep startup error")

    monkeypatch.setattr(search.subprocess, "Popen", fail_start)
    with pytest.raises(search.SearchError, match="could not start ripgrep.*forced"):
        search._ripgrep_raw_counts((path,), ("qcow",), "exact", client="codex")


def test_fast_ripgrep_reports_many_matches_and_refuses_bad_exit_status(
    tmp_path, monkeypatch,
):
    path = tmp_path / "rollout.jsonl"
    output = (os.fsencode(path) + b"\0qcow\n") * 4096
    progress = []

    class Process:
        def __init__(self, raw_output, return_code=0):
            self.stdout = io.BytesIO(raw_output)
            self.return_code = return_code

        def poll(self):
            return self.return_code

        def wait(self):
            return self.return_code

        def terminate(self):
            pytest.fail("a completed process should not be terminated")

    def run_many(args, **_kwargs):
        return Process(output)

    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(search.subprocess, "Popen", run_many)
    result = search._ripgrep_raw_counts(
        (path,), ("qcow",), "exact", client="codex",
        progress=lambda message, current, total: progress.append((message, current, total)),
    )
    assert result == {str(path): Counter(qcow=2_000)}
    assert any("4,096 records" in message for message, _, _ in progress)

    def fail_exit(_args, **kwargs):
        kwargs["stderr"].write(b"forced rg failure")
        return Process(b"", 2)

    monkeypatch.setattr(search.subprocess, "Popen", fail_exit)
    with pytest.raises(search.SearchError, match="exit 2.*forced rg failure"):
        search._ripgrep_raw_counts((path,), ("qcow",), "exact", client="codex")


def test_fast_ripgrep_terminates_a_process_after_malformed_output(tmp_path, monkeypatch):
    path = tmp_path / "rollout.jsonl"

    class Process:
        def __init__(self):
            self.stdout = io.BytesIO(os.fsencode(path) + b"\0")
            self.terminated = False

        def poll(self):
            return None if not self.terminated else -15

        def wait(self):
            return -15

        def terminate(self):
            self.terminated = True

    process = Process()
    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(search.subprocess, "Popen", lambda *_args, **_kwargs: process)
    with pytest.raises(search.SearchError, match="malformed candidate record"):
        search._ripgrep_raw_counts((path,), ("qcow",), "exact", client="codex")
    assert process.terminated


def test_documents_fast_mode_uses_rg_counts_and_file_mtime_without_tail_reads(
    tmp_path, monkeypatch,
):
    path = tmp_path / "rollout-fast.jsonl"
    path.write_text('{"type":"session_meta"}\n', encoding="utf-8")
    session = search._DiscoveredSession("codex", "fast-id", str(path))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    monkeypatch.setattr(
        search,
        "_ripgrep_raw_counts",
        lambda paths, *_args, **_kwargs: {str(paths[0]): Counter(qcow=2)},
    )
    monkeypatch.setattr(
        search, "_jsonl_last_activity",
        lambda *_args, **_kwargs: pytest.fail("fast mode read transcript tails"),
    )

    [doc] = search._documents("codex", ("qcow",), fast=True)
    assert doc.term_counts == Counter(qcow=2)
    assert doc.last_activity is not None and doc.last_activity.endswith("Z")

    monkeypatch.setattr(search, "_ripgrep_raw_counts", lambda *_args, **_kwargs: {})
    [unmatched] = search._documents("codex", ("qcow",), fast=True)
    assert unmatched.term_counts == Counter()
    assert unmatched.last_activity is None


def test_documents_fast_mode_skips_transcripts_that_disappear_before_mtime(
    tmp_path, monkeypatch,
):
    vanished = tmp_path / "a-vanished.jsonl"
    survivor = tmp_path / "z-survivor.jsonl"
    vanished.write_text("{}\n", encoding="utf-8")
    survivor.write_text("{}\n", encoding="utf-8")
    sessions = [
        search._DiscoveredSession("codex", "vanished", str(vanished)),
        search._DiscoveredSession("codex", "survivor", str(survivor)),
    ]
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: sessions)
    monkeypatch.setattr(
        search, "_ripgrep_record_counts",
        lambda paths, **_kwargs: {str(path): 1 for path in paths},
    )
    monkeypatch.setattr(
        search, "_ripgrep_raw_counts",
        lambda paths, *_args, **_kwargs: {
            str(path): Counter(qcow=1) for path in paths
        },
    )
    monkeypatch.setattr(search, "_path_modified_epoch", lambda _path: None)
    original_mtime = search._path_modified_utc

    def disappear(path):
        if path == vanished:
            raise FileNotFoundError("fixture disappeared before fast mtime")
        return original_mtime(path)

    monkeypatch.setattr(search, "_path_modified_utc", disappear)
    documents = search._documents("codex", ("qcow",), fast=True)
    assert [(document.session_id, document.source) for document in documents] == [
        ("survivor", str(survivor)),
    ]


def test_ripgrep_candidate_stream_uses_bounded_process_workers(
    tmp_path, monkeypatch,
):
    path = tmp_path / "parallel-search.jsonl"
    records = ["qcow"] * 8 + ["cloud"] * 3 + ["qcow"]
    output = b"".join(
        os.fsencode(path) + b"\0"
        + json.dumps({"content": word}).encode("utf-8") + b"\n"
        for word in records
    )

    class FakeProcess:
        def __init__(self):
            self.stdout = io.BytesIO(output)

        def poll(self):
            return 0

        def wait(self):
            return 0

        def terminate(self):
            pytest.fail("a completed ripgrep process should not be terminated")

    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(
        search.subprocess, "Popen", lambda *_args, **_kwargs: FakeProcess(),
    )
    monkeypatch.setattr(search, "_RIPGREP_PARALLEL_AFTER_CANDIDATES", 1)
    monkeypatch.setattr(search, "_RIPGREP_MAX_WORKERS", 2)
    monkeypatch.setattr(search, "_RIPGREP_BATCH_RECORD_LIMIT", 2)
    monkeypatch.setattr(search, "_RIPGREP_MAX_PENDING_PER_WORKER", 1)
    monkeypatch.setattr(search, "_search_process_worker_count", lambda: 2)

    result = search._ripgrep_jsonl_counts(
        (path,), ("qcow", "cloud"), "exact", client="codex",
    )

    assert result == {str(path): Counter(qcow=9, cloud=3)}


def test_count_ripgrep_batch_skips_capped_terms_and_raw_record_misses():
    source = "/sessions/one.jsonl"
    raw_record = b'{"content":"qcow only"}'

    assert search._count_ripgrep_batch(
        ((source, raw_record),),
        {source: Counter(qcow=2, cloud=2)},
        ("qcow", "cloud"),
        "exact",
        2,
    ) == {}
    assert search._count_ripgrep_batch(
        ((source, raw_record),),
        {source: Counter(qcow=2)},
        ("qcow", "cloud"),
        "exact",
        2,
    ) == {}


def test_submit_ripgrep_batch_ignores_empty_batch():
    class NoSubmitExecutor:
        def submit(self, *_args):
            pytest.fail("empty batches must not be submitted")

    pending = set()
    search._submit_ripgrep_batch(
        NoSubmitExecutor(), pending, [], {}, ("qcow",), "exact", 64, 2,
    )
    assert pending == set()


def test_ripgrep_reuses_one_process_pool_across_path_batches(
    tmp_path, monkeypatch,
):
    first = tmp_path / "first.jsonl"
    second = tmp_path / "second.jsonl"
    records_by_path = {
        str(first): ("qcow",),
        str(second): ("cloud",),
    }

    class FakeProcess:
        def __init__(self, path):
            self.stdout = io.BytesIO(b"".join(
                os.fsencode(path) + b"\0"
                + json.dumps({"content": word}).encode("utf-8") + b"\n"
                for word in records_by_path[str(path)]
            ))

        def poll(self):
            return 0

        def wait(self):
            return 0

        def terminate(self):
            pytest.fail("a completed ripgrep process should not be terminated")

    def fake_popen(args, **_kwargs):
        return FakeProcess(Path(args[-1]))

    batches = ((first,), (second,))
    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(search.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(search, "_ripgrep_path_batches", lambda _paths: iter(batches))
    monkeypatch.setattr(search, "_RIPGREP_PARALLEL_AFTER_CANDIDATES", 1)
    monkeypatch.setattr(search, "_RIPGREP_BATCH_RECORD_LIMIT", 1)
    monkeypatch.setattr(search, "_RIPGREP_MAX_PENDING_PER_WORKER", 1)
    monkeypatch.setattr(search, "_search_process_worker_count", lambda: 2)
    original_executor = search.ProcessPoolExecutor
    executor_creations = []

    def record_executor_creation(**kwargs):
        executor_creations.append((
            kwargs["max_workers"], kwargs["mp_context"].get_start_method(),
        ))
        return original_executor(**kwargs)

    monkeypatch.setattr(search, "ProcessPoolExecutor", record_executor_creation)

    result = search._ripgrep_jsonl_counts(
        (first, second), ("qcow", "cloud"), "exact", client="codex",
    )

    assert result == {
        str(first): Counter(qcow=1),
        str(second): Counter(cloud=1),
    }
    assert executor_creations == [(2, "spawn")]


def test_ripgrep_flushes_byte_limited_batches_and_counts_oversized_records_inline(
    tmp_path, monkeypatch,
):
    path = tmp_path / "bounded-batches.jsonl"
    oversized = {"content": "qcow", "padding": "x" * 512}
    payloads = (
        oversized,
        {"content": "qcow"},
        {"content": "cloud"},
        oversized,
    )
    encoded = tuple(json.dumps(payload).encode("utf-8") for payload in payloads)
    path_bytes = os.fsencode(path)
    output = b"".join(
        path_bytes + b"\0" + record + b"\n"
        for record in encoded
    )

    class FakeProcess:
        def __init__(self):
            self.stdout = io.BytesIO(output)

        def poll(self):
            return 0

        def wait(self):
            return 0

        def terminate(self):
            pytest.fail("a completed ripgrep process should not be terminated")

    submitted_batches = []

    class RecordingExecutor:
        def __init__(self, *, max_workers, mp_context):
            assert max_workers == 2
            assert mp_context.get_start_method() == "spawn"

        def submit(self, function, records, *args):
            submitted_batches.append(records)
            future = Future()
            future.set_result(function(records, *args))
            return future

        def shutdown(self, *, wait, cancel_futures):
            assert wait is True
            assert cancel_futures is False

    small_sizes = tuple(len(path_bytes) + len(record) for record in encoded[1:3])
    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(
        search.subprocess, "Popen", lambda *_args, **_kwargs: FakeProcess(),
    )
    monkeypatch.setattr(search, "_RIPGREP_PARALLEL_AFTER_CANDIDATES", 1)
    monkeypatch.setattr(search, "_RIPGREP_MAX_WORKERS", 2)
    monkeypatch.setattr(search, "_RIPGREP_MAX_PENDING_PER_WORKER", 1)
    monkeypatch.setattr(search, "_RIPGREP_BATCH_RECORD_LIMIT", 128)
    monkeypatch.setattr(search, "_RIPGREP_BATCH_BYTE_LIMIT", max(small_sizes) + 1)
    monkeypatch.setattr(search, "_search_process_worker_count", lambda: 2)
    monkeypatch.setattr(search, "ProcessPoolExecutor", RecordingExecutor)

    result = search._ripgrep_jsonl_counts(
        (path,), ("qcow", "cloud"), "exact", client="codex",
    )

    assert small_sizes[0] < search._RIPGREP_BATCH_BYTE_LIMIT
    assert small_sizes[1] < search._RIPGREP_BATCH_BYTE_LIMIT
    assert sum(small_sizes) > search._RIPGREP_BATCH_BYTE_LIMIT
    assert len(path_bytes) + len(encoded[0]) > search._RIPGREP_BATCH_BYTE_LIMIT
    assert len(submitted_batches) == 2
    assert all(len(batch) == 1 for batch in submitted_batches)
    assert all(
        len(os.fsencode(source)) + len(record) <= search._RIPGREP_BATCH_BYTE_LIMIT
        for batch in submitted_batches
        for source, record in batch
    )
    assert all(
        record != encoded[0]
        for batch in submitted_batches
        for _source, record in batch
    )
    assert result == {str(path): Counter(qcow=3, cloud=1)}


def test_documents_uses_ripgrep_counts_for_supported_transcripts(tmp_path, monkeypatch):
    path = _write_jsonl(
        tmp_path / "rollout-search.jsonl",
        {"content": "cli cli", "timestamp": "2026-01-01"},
    )
    session = search._DiscoveredSession("codex", "session", str(path))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    calls = []

    def counts(paths, terms, term_match, **kwargs):
        calls.append((paths, terms, term_match, kwargs))
        return {str(path): Counter(cli=1)}

    monkeypatch.setattr(search, "_ripgrep_jsonl_counts", counts)
    monkeypatch.setattr(
        search, "_jsonl_last_activity", lambda *_args, **_kwargs: "2026-01-01",
    )

    documents = search._documents("codex", ("cli",))

    assert len(calls) == 1
    assert calls[0][0] == (path,)
    assert len(documents) == 1
    document = documents[0]
    assert (
        document.client, document.session_id, document.source,
        document.last_activity, document.term_counts, document.record_count,
    ) == (
        "codex", "session", str(path), "2026-01-01", Counter(cli=1), 1,
    )
    assert document.modified_epoch == path.stat().st_mtime


def test_documents_skips_only_transcript_that_disappears_during_fallback_read(
    tmp_path, monkeypatch,
):
    missing = _write_jsonl(tmp_path / "vanished.jsonl", {"content": "needle"})
    survivor = _write_jsonl(tmp_path / "survivor.jsonl", {"content": "needle"})
    sessions = [
        search._DiscoveredSession("codex", path.stem, str(path))
        for path in (missing, survivor)
    ]
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: sessions)
    monkeypatch.setattr(search, "_ripgrep_record_counts", lambda paths, **_kwargs: {
        str(path): 1 for path in paths
    })
    monkeypatch.setattr(search, "_ripgrep_jsonl_counts", lambda *_args, **_kwargs: None)
    original_open = Path.open

    def disappear_on_read(path, *args, **kwargs):
        if path == missing and args and args[0] == "rb":
            raise FileNotFoundError("fixture transcript disappeared")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disappear_on_read)

    documents = search._documents("codex", ("needle",))

    assert [document.session_id for document in documents] == ["survivor"]
    assert documents[0].term_counts == Counter(needle=1)


def test_jsonl_content_preserves_missing_file_error_from_full_read(
    tmp_path, monkeypatch,
):
    path = tmp_path / "vanished-content.jsonl"
    original_open = Path.open

    def disappear_on_read(candidate, *args, **kwargs):
        if candidate == path:
            raise FileNotFoundError("fixture content transcript disappeared")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disappear_on_read)

    with pytest.raises(FileNotFoundError, match="fixture content transcript disappeared"):
        search._jsonl_content(path)


def test_documents_skips_transcript_that_disappears_during_activity_read(
    tmp_path, monkeypatch,
):
    missing = _write_jsonl(tmp_path / "vanished-activity.jsonl", {"content": "needle"})
    survivor = _write_jsonl(tmp_path / "survivor-activity.jsonl", {"content": "needle"})
    sessions = [
        search._DiscoveredSession("codex", path.stem, str(path))
        for path in (missing, survivor)
    ]
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: sessions)
    monkeypatch.setattr(search, "_ripgrep_record_counts", lambda paths, **_kwargs: {
        str(path): 1 for path in paths
    })
    monkeypatch.setattr(search, "_ripgrep_jsonl_counts", lambda paths, *_args, **_kwargs: {
        str(path): Counter(needle=1) for path in paths
    })
    original_open = Path.open

    def disappear_on_read(path, *args, **kwargs):
        if path == missing and args and args[0] == "rb":
            raise FileNotFoundError("fixture activity transcript disappeared")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disappear_on_read)

    documents = search._documents("codex", ("needle",))

    assert [document.session_id for document in documents] == ["survivor-activity"]
    assert documents[0].term_counts == Counter(needle=1)


def test_documents_runs_process_pool_capable_count_scan_on_calling_thread(
    tmp_path, monkeypatch,
):
    path = _write_jsonl(tmp_path / "rollout.jsonl", {"content": "needle"})
    session = search._DiscoveredSession("codex", "session", str(path))
    caller_thread = threading.current_thread()
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    monkeypatch.setattr(
        search, "_ripgrep_record_counts", lambda *_args, **_kwargs: {str(path): 1},
    )

    def counts(paths, terms, term_match, **_kwargs):
        assert threading.current_thread() is caller_thread
        return {str(path): Counter(needle=1)}

    monkeypatch.setattr(search, "_ripgrep_jsonl_counts", counts)
    monkeypatch.setattr(search, "_jsonl_last_activity", lambda *_args, **_kwargs: "2026-01-01")

    documents = search._documents("codex", ("needle",))

    assert [document.term_counts for document in documents] == [Counter(needle=1)]


def test_targeted_jsonl_search_does_not_decode_noncandidate_records(tmp_path, monkeypatch):
    path = _write_jsonl(
        tmp_path / "transcript.jsonl",
        *({"content": f"ordinary transcript row {index}"} for index in range(20)),
    )
    calls = []
    original_loads = search.json.loads

    def count_decodes(value, *args, **kwargs):
        calls.append(value)
        return original_loads(value, *args, **kwargs)

    monkeypatch.setattr(search.json, "loads", count_decodes)
    counts, activity = search._jsonl_content(path, ("needle",))
    assert counts == Counter()
    assert activity is None
    assert calls == []


def test_jsonl_content_read_error_is_not_treated_as_no_matches(tmp_path):
    path = tmp_path / "directory.jsonl"
    path.mkdir()
    with pytest.raises(search.SearchError, match="could not read session transcript"):
        search._jsonl_content(path)


def test_opencode_term_counts_reads_messages_and_parts_and_skips_malformed_json(tmp_path):
    database = _opencode_db(
        tmp_path / "opencode.db",
        messages=(
            ("m1", "s1", json.dumps({"role": "assistant", "content": "cli cli"})),
            ("m2", "s1", "{"),
            ("m3", "s2", None),
        ),
        parts=(("p1", "m1", "s1", json.dumps({"text": "gate backlog"})),),
    )
    assert search._opencode_term_counts(database) == {
        "s1": Counter({"cli": 2, "gate": 1, "backlog": 1}),
    }


def test_opencode_targeted_counts_distinct_records_and_omits_empty_sessions(tmp_path):
    database = _opencode_db(
        tmp_path / "opencode-capped.db",
        messages=(
            ("m1", "matched", json.dumps({"content": "qcow qcow cloud"})),
            ("m2", "matched", json.dumps({"content": "qcow cloud"})),
            ("m3", "metadata-only", json.dumps({"timestamp": "qcow"})),
        ),
    )
    assert search._opencode_term_counts(
        database, ("qcow", "cloud"),
    ) == {"matched": Counter(qcow=2, cloud=2)}


def test_opencode_counts_messages_once_and_handles_empty_and_saturated_stores(
    tmp_path, monkeypatch,
):
    empty = _opencode_db(tmp_path / "empty-opencode.db")
    assert search._opencode_term_counts(empty, ("needle",)) == {}

    database = _opencode_db(
        tmp_path / "saturated-opencode.db",
        messages=(
            ("m1", "s", json.dumps({"content": "needle"})),
            ("m2", "s", json.dumps({"content": "needle"})),
        ),
        parts=(("p1", "m1", "s", json.dumps({"content": "needle"})),),
    )
    monkeypatch.setattr(search, "_RECORD_FREQUENCY_CAP", 1)
    record_counts = {}

    counts = search._opencode_term_counts(
        database, ("needle",), record_counts=record_counts,
    )

    assert counts == {"s": Counter(needle=1)}
    assert record_counts == {"s": 2}


def test_opencode_term_counts_rejects_non_store_and_database_errors(tmp_path):
    with pytest.raises(search.SearchError, match="not an OpenCode session store"):
        search._opencode_term_counts(tmp_path / "not-a-store")

    malformed = tmp_path / "malformed.db"
    malformed.touch()
    with pytest.raises(search.SearchError, match="could not search OpenCode store"):
        search._opencode_term_counts(malformed)


def test_opencode_connect_error_is_wrapped_before_a_connection_exists(tmp_path, monkeypatch):
    database = _opencode_db(tmp_path / "connect-error.db")

    def fail_connect(*_args, **_kwargs):
        raise sqlite3.OperationalError("forced connect failure")

    monkeypatch.setattr(search.sqlite3, "connect", fail_connect)
    with pytest.raises(search.SearchError, match="forced connect failure"):
        search._opencode_term_counts(database)


def test_documents_deduplicates_file_sources_and_uses_transcript_timestamp(tmp_path, monkeypatch):
    path = _write_jsonl(
        tmp_path / "claude.jsonl",
        {"sessionId": "s", "parentUuid": None, "content": "cli"},
        {"content": "gate", "timestamp": "2026-01-03"},
    )
    monkeypatch.setattr(search, "_store_sessions", lambda _client, **_kwargs: [
        search._DiscoveredSession("claude", "s", str(path), "stale"),
        search._DiscoveredSession("claude", "s", str(path), "duplicate"),
    ])
    docs = search._documents("claude")
    assert len(docs) == 1
    assert docs[0].term_counts == Counter({"cli": 1, "gate": 1})
    assert docs[0].last_activity == "2026-01-03"


def test_documents_reads_opencode_store_counts_once_per_store(tmp_path, monkeypatch):
    store = tmp_path / "opencode.db"
    sessions = [
        search._DiscoveredSession("opencode", "s1", str(store), "new"),
        search._DiscoveredSession("opencode", "s2", str(store), "old"),
        search._DiscoveredSession("opencode", "s1", str(store), "duplicate"),
    ]
    monkeypatch.setattr(search, "_store_sessions", lambda _client, **_kwargs: sessions)
    calls = []

    def counts(path, *_args, **_kwargs):
        calls.append(path)
        return {"s1": Counter({"cli": 1}), "s2": Counter({"gate": 1})}

    monkeypatch.setattr(search, "_opencode_term_counts", counts)
    docs = search._documents("opencode")
    assert [doc.session_id for doc in docs] == ["s1", "s2"]
    assert [doc.last_activity for doc in docs] == ["new", "old"]
    assert [doc.term_counts for doc in docs] == [Counter(cli=1), Counter(gate=1)]
    assert calls == [store]


def test_documents_with_no_sessions_does_not_open_any_opencode_database(monkeypatch):
    monkeypatch.setattr(search, "_store_sessions", lambda _client, **_kwargs: [])
    monkeypatch.setattr(
        search, "_opencode_term_counts",
        lambda _store, *_args, **_kwargs: pytest.fail("empty discovery must not read a store"),
    )
    assert search._documents("opencode") == []


def test_search_best_and_date_orders_use_match_count_relevance_and_activity(monkeypatch):
    documents = {
        "codex": [
            search._Document("codex", "many-repeats", "c1", "2026-01-01", Counter(cli=3)),
        ],
        "claude": [
            search._Document("claude", "two-terms", "a1", "2025-01-01", Counter(cli=1, gate=1)),
        ],
        "opencode": [
            search._Document("opencode", "rare-term", "o1", "2027-01-01", Counter(backlog=1)),
            search._Document("opencode", "no-match", "o2", None, Counter(other=1)),
        ],
        "pi": [],
    }
    seen = []

    def get_documents(client, *_args, **_kwargs):
        seen.append(client)
        return documents[client]

    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))
    monkeypatch.setattr(search, "_documents", get_documents)
    best = search.search_sessions("CLI gate backlog cli", sort_by="best")
    assert [row.session_id for row in best] == ["two-terms", "rare-term", "many-repeats"]
    assert best[0].matched_terms == ("cli", "gate")
    assert len({row.session_id for row in best}) == 3
    assert seen == ["codex", "claude", "opencode", "pi"]

    seen.clear()
    by_date = search.search_sessions("cli gate backlog", sort_by="date")
    assert [row.session_id for row in by_date] == ["rare-term", "many-repeats", "two-terms"]
    assert seen == ["codex", "claude", "opencode", "pi"]


def test_search_validates_client_sort_order_and_empty_query_before_discovery(monkeypatch):
    documents = search._documents
    monkeypatch.setattr(
        search, "_documents", lambda _client, *_args, **_kwargs: pytest.fail("invalid input must not scan stores"),
    )
    with pytest.raises(search.SearchError, match="at least one word"):
        search.search_sessions("...", client="codex")
    with pytest.raises(search.SearchError, match="unknown client"):
        search.search_sessions("word", client="reasonix")
    with pytest.raises(search.SearchError, match="unknown sort order"):
        search.search_sessions("word", sort_by="random")
    with pytest.raises(search.SearchError, match="unknown word match mode"):
        search.search_sessions("word", word_match="xor")
    with pytest.raises(search.SearchError, match="unknown term match mode"):
        search.search_sessions("word", term_match="fuzzy")
    with pytest.raises(search.SearchError, match="Codex and Claude JSONL"):
        search.search_sessions("word", fast=True)
    with pytest.raises(search.SearchError, match="Codex and Claude JSONL"):
        search.search_sessions("word", client="opencode", fast=True)
    with pytest.raises(search.SearchError, match="Codex and Claude JSONL"):
        documents("opencode", fast=True)
    with pytest.raises(search.SearchError, match="ASCII query words"):
        search.search_sessions("café", client="codex", fast=True)


def test_search_client_filter_and_no_matches(monkeypatch):
    calls = []

    def documents(client, *_args, **_kwargs):
        calls.append(client)
        if client == "codex":
            return [search._Document("codex", "session", "source", None, Counter(unrelated=1))]
        return []

    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))
    monkeypatch.setattr(search, "_documents", documents)
    assert search.search_sessions("needle", client="codex") == []
    assert calls == ["codex"]


def test_search_default_clients_returns_partial_hits_when_one_store_fails(monkeypatch):
    def probe(client, _source_roots=None, **_kwargs):
        if client == "claude":
            raise search.SearchError("Claude store is unreadable")
        return (client == "codex", ())

    monkeypatch.setattr(search, "_probe_store", probe)
    monkeypatch.setattr(
        search,
        "_documents",
        lambda client, *_args, **_kwargs: (
            [search._Document("codex", "hit", "codex.jsonl", None, Counter(needle=1))]
            if client == "codex"
            else []
        ),
    )

    results = search.search_sessions("needle")

    assert [row.session_id for row in results] == ["hit"]
    assert results.searched_clients == ("codex",)
    assert [(item.client, item.reason) for item in results.skipped] == [
        ("claude", "Claude store is unreadable"),
    ]


def test_search_default_clients_reports_discovery_and_scan_failures(monkeypatch):
    monkeypatch.setattr(
        search, "_probe_store",
        lambda name, *_args, **_kwargs: (name == "codex", None),
    )

    def fail_codex_discovery(name, **_kwargs):
        if name == "codex":
            raise search.SearchError("Codex discovery is incomplete")
        return []

    monkeypatch.setattr(search, "_store_sessions", fail_codex_discovery)
    monkeypatch.setattr(
        search, "_documents",
        lambda name, *_args, **_kwargs: pytest.fail(
            f"failed discovery for {name} must not be scanned"
        ) if name == "codex" else [],
    )
    discovered = search.search_sessions("needle")
    assert discovered == []
    assert [(item.client, item.reason) for item in discovered.skipped] == [
        ("codex", "Codex discovery is incomplete"),
    ]

    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        search, "_documents",
        lambda name, *_args, **_kwargs: (
            (_ for _ in ()).throw(search.SearchError("Codex scan is incomplete"))
            if name == "codex" else []
        ),
    )
    scanned = search.search_sessions("needle")
    assert scanned == []
    assert [(item.client, item.reason) for item in scanned.skipped] == [
        ("codex", "Codex scan is incomplete"),
    ]


def test_search_probes_broken_opencode_before_scanning_valid_clients(tmp_path, monkeypatch):
    claude_root = tmp_path / "claude-projects"
    codex_root = tmp_path / "codex-sessions"
    _write_jsonl(
        claude_root / "claude.jsonl",
        {
            "type": "user", "sessionId": "claude-hit", "parentUuid": None,
            "message": {"content": "needle"},
        },
    )
    _write_jsonl(
        codex_root / "rollout-2026-01-01T00-00-00-codex.jsonl",
        {"type": "session_meta", "payload": {
            "id": "codex-hit", "session_id": "codex-hit", "cli_version": "1.0",
        }},
        {"type": "event_msg", "payload": {
            "type": "user_message", "message": "needle",
        }},
    )
    broken_opencode = tmp_path / "broken.db"
    broken_opencode.touch()
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)

    opencode_probe_finished = False
    original_list_agents = search.opencode.list_agents

    def observe_broken_probe(path):
        nonlocal opencode_probe_finished
        try:
            return original_list_agents(path)
        finally:
            opencode_probe_finished = True

    monkeypatch.setattr(search.opencode, "list_agents", observe_broken_probe)
    progress_messages = []

    def progress(message, _current, _total):
        progress_messages.append(message)
        if message.startswith("Discovering"):
            assert opencode_probe_finished

    results = search.search_sessions(
        "needle",
        source_roots=(claude_root, codex_root, broken_opencode),
        progress=progress,
    )

    assert {row.session_id for row in results} == {"claude-hit", "codex-hit"}
    assert results.searched_clients == ("codex", "claude", "pi")
    assert [item.client for item in results.skipped] == ["opencode"]
    assert "no such table" in results.skipped[0].reason
    assert any("Discovering Claude Code sessions" in item for item in progress_messages)


@pytest.mark.parametrize("include_codex_jsonl", [False, True])
def test_default_search_treats_roots_without_pi_sessions_as_empty_stores(
    tmp_path, monkeypatch, capsys, include_codex_jsonl,
):
    root = tmp_path / "source-root"
    root.mkdir()
    if include_codex_jsonl:
        _write_jsonl(
            root / "codex.jsonl",
            {"type": "session_meta", "payload": {"id": "codex-only"}},
            {"type": "event_msg", "payload": {"type": "user_message", "message": "other text"}},
        )
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)

    status = harness_cli().run(
        argv=["search", "needle", "--source-root", str(root), "--json"],
    )

    assert status == 0
    output = json.loads(capsys.readouterr().out)
    assert "pi" in output["searched_clients"]
    assert output["skipped_stores"] == []
    assert output["results"] == []


def test_explicit_pi_search_on_empty_source_root_returns_no_hits(tmp_path, monkeypatch, capsys):
    root = tmp_path / "empty-pi-store"
    root.mkdir()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)

    status = harness_cli().run(
        argv=["search", "needle", "--client", "pi", "--source-root", str(root)],
    )

    assert status == 0
    assert "0 sessions matched" in capsys.readouterr().out


def test_search_explicit_broken_store_remains_strict(monkeypatch):
    monkeypatch.setattr(
        search, "_probe_store",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(search.SearchError("broken")),
    )

    with pytest.raises(search.SearchError, match="broken"):
        search.search_sessions("needle", client="claude")


def test_search_explicit_store_discovery_and_scan_errors_remain_strict(monkeypatch):
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, None))
    monkeypatch.setattr(
        search, "_store_sessions",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(search.SearchError("discovery failed")),
    )
    with pytest.raises(search.SearchError, match="discovery failed"):
        search.search_sessions("needle", client="claude")

    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        search, "_documents",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(search.SearchError("scan failed")),
    )
    with pytest.raises(search.SearchError, match="scan failed"):
        search.search_sessions("needle", client="claude")


def test_default_search_marks_a_store_that_disappears_after_preflight_as_skipped(
    monkeypatch,
):
    claude_probes = 0

    def probe(client, *_args, **_kwargs):
        nonlocal claude_probes
        if client != "claude":
            return False, None
        claude_probes += 1
        return claude_probes == 1, None

    monkeypatch.setattr(search, "_probe_store", probe)
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [])
    result = search.search_sessions("needle")

    assert result.searched_clients == ()
    assert [(item.client, item.reason) for item in result.skipped] == [
        ("claude", "session store disappeared during discovery"),
    ]


@pytest.mark.parametrize(
    ("client", "second_probe", "expected"),
    [
        (None, "error", "skipped"),
        ("claude", "error", "strict-error"),
        ("claude", "absent", "strict-error"),
    ],
)
def test_empty_discovery_rechecks_store_and_preserves_strictness(
    monkeypatch, client, second_probe, expected,
):
    claude_probes = 0

    def probe(name, *_args, **_kwargs):
        nonlocal claude_probes
        if name != "claude":
            return False, None
        claude_probes += 1
        if claude_probes == 1:
            return True, None
        if second_probe == "error":
            raise search.SearchError("post-discovery probe failed")
        return False, None

    monkeypatch.setattr(search, "_probe_store", probe)
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [])

    if expected == "strict-error":
        message = (
            "post-discovery probe failed"
            if second_probe == "error"
            else "claude session store disappeared during discovery"
        )
        with pytest.raises(search.SearchError, match=message):
            search.search_sessions("needle", client=client)
    else:
        result = search.search_sessions("needle")
        assert [(item.client, item.reason) for item in result.skipped] == [
            ("claude", "post-discovery probe failed"),
        ]


def test_search_excludes_explicit_current_session_unless_requested(monkeypatch):
    documents = [
        search._Document("codex", "current", "current.jsonl", None, Counter(needle=1)),
        search._Document("codex", "other", "other.jsonl", None, Counter(needle=1)),
    ]
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CODEX_THREAD_ID", "current")
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))
    monkeypatch.setattr(search, "_documents", lambda *_args, **_kwargs: documents)

    default = search.search_sessions("needle", client="codex")
    included = search.search_sessions("needle", client="codex", include_current=True)

    assert [row.session_id for row in default] == ["other"]
    assert {row.session_id for row in included} == {"current", "other"}


def test_search_uses_opencode_session_id_and_skips_mtime_lookup(monkeypatch):
    documents = [
        search._Document("opencode", "opencode-current", "current", None, Counter(needle=1)),
        search._Document("opencode", "opencode-other", "other", None, Counter(needle=1)),
    ]
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENCODE_SESSION_ID", "opencode-current")
    captured = {}
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))

    def documents_for_search(_client, *_args, **kwargs):
        captured.update(kwargs)
        return documents

    monkeypatch.setattr(search, "_documents", documents_for_search)
    results = search.search_sessions("needle", client="opencode")

    assert [row.session_id for row in results] == ["opencode-other"]
    assert captured["track_modified_epoch"] is False


def test_search_uses_pi_session_id_and_skips_mtime_lookup(monkeypatch):
    documents = [
        search._Document("pi", "pi-current", "current", None, Counter(needle=1)),
        search._Document("pi", "pi-other", "other", None, Counter(needle=1)),
    ]
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PI_SESSION_ID", "pi-current")
    captured = {}
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))

    def documents_for_search(_client, *_args, **kwargs):
        captured.update(kwargs)
        return documents

    monkeypatch.setattr(search, "_documents", documents_for_search)
    results = search.search_sessions("needle", client="pi")

    assert [row.session_id for row in results] == ["pi-other"]
    assert captured["track_modified_epoch"] is False


def test_search_uses_recent_opencode_activity_when_the_id_is_unavailable(monkeypatch):
    now = search._activity_epoch("2026-12-09T20:01:00Z")
    assert now is not None
    documents = [
        search._Document(
            "opencode", "recent-self", "store.db", "2026-12-09T20:00:00Z",
            Counter(debian=1, rollback=1), current_search_invocation=True,
            modified_epoch=search._activity_epoch("2026-12-09T20:00:00Z"),
        ),
        search._Document(
            "opencode", "historical-self", "store.db", "2026-12-09T19:00:00Z",
            Counter(debian=1, rollback=1), current_search_invocation=True,
            modified_epoch=search._activity_epoch("2026-12-09T19:00:00Z"),
        ),
        search._Document(
            "opencode", "unrelated", "store.db", "2026-12-09T19:30:00Z",
            Counter(debian=1, rollback=1),
        ),
    ]
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(search.time, "time", lambda: now)
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))
    monkeypatch.setattr(search, "_documents", lambda *_args, **_kwargs: documents)

    results = search.search_sessions("debian rollback", client="opencode")

    assert {row.session_id for row in results} == {"historical-self", "unrelated"}


def test_opencode_search_filter_uses_durable_tool_part_shape(tmp_path):
    command = {
        "type": "tool", "callID": "call-current", "tool": "bash",
        "state": {
            "status": "completed",
            "input": {"command": "nyxloom-harness search debian rollback"},
            "output": "debian rollback results",
        },
    }
    database = _opencode_db(
        tmp_path / "opencode.db",
        messages=(
            ("call-message", "s", json.dumps({"role": "assistant"})),
            ("discussion", "s", json.dumps({"role": "user"})),
        ),
        parts=(
            ("call-part", "call-message", "s", json.dumps(command)),
            (
                "text-part", "discussion", "s",
                json.dumps({"type": "text", "text": "debian rollback discussion"}),
            ),
        ),
    )
    state = search._SearchRecordFilter(("debian", "rollback"), set())
    record_counts = {}

    counts = search._opencode_term_counts(
        database, ("debian", "rollback"), search_filters={"s": state},
        record_counts=record_counts,
    )

    assert counts == {"s": Counter(debian=1, rollback=1)}
    assert record_counts == {"s": 2}
    assert state.current_invocation_seen


def test_only_confirmed_claude_session_variable_is_used(monkeypatch):
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_ID", "unverified-alias")
    assert search._current_session_ids() == frozenset()

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "verified-session")
    assert search._current_session_ids() == frozenset({"verified-session"})


def test_codex_session_exclusion_uses_the_shell_tool_thread_id(monkeypatch):
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CODEX_SESSION_ID", "unverified-root-alias")
    assert search._current_session_ids_by_client()["codex"] == frozenset()

    monkeypatch.setenv("CODEX_THREAD_ID", "verified-thread")
    assert search._current_session_ids_by_client()["codex"] == frozenset({"verified-thread"})


def test_pi_sessions_are_searchable_by_explicit_store_root(tmp_path, monkeypatch):
    root = tmp_path / "pi-sessions"
    session = root / "--project--" / "2026-12-09T10-00-00-000Z_session-needle.jsonl"
    _write_jsonl(
        session,
        {"type": "session", "version": 3, "id": "session-needle", "cwd": "/project"},
        {
            "type": "message", "id": "entry001", "parentId": None,
            "timestamp": "2026-12-09T10:01:00.000Z",
            "message": {"role": "user", "content": "Needle from a Pi session"},
        },
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)

    results = search.search_sessions(
        "needle", client="pi", source_roots=(root,), word_match="all",
        index_path=tmp_path / "index" / "harness.db",
    )

    assert [result.session_id for result in results] == ["session-needle"]
    assert results[0].client == "pi"


@pytest.mark.parametrize(
    "header",
    [
        {"type": "session", "version": 3, "id": "", "cwd": "/project"},
        {"type": "session", "version": 3, "id": "missing-cwd"},
        {"type": "session", "version": 3, "id": "non-string-cwd", "cwd": None},
    ],
)
def test_pi_search_discovery_rejects_headers_without_session_identity(
    tmp_path, header,
):
    root = tmp_path / "pi-sessions"
    _write_jsonl(root / "encoded-project" / "candidate.jsonl", header)

    with pytest.raises(search.SearchError, match="invalid Pi session header"):
        search.search_sessions(
            "needle", client="pi", source_roots=(root,),
            index_path=tmp_path / "index" / "harness.db",
        )


def test_pi_session_header_fields_are_not_searchable_conversation_evidence(tmp_path, monkeypatch):
    root = tmp_path / "pi-sessions"
    session = root / "--project--" / "header-only.jsonl"
    _write_jsonl(
        session,
        {"type": "session", "version": 3, "id": "header-only", "cwd": "/projects/needle"},
        {
            "type": "message", "id": "entry001", "parentId": None,
            "timestamp": "2026-12-09T10:01:00.000Z",
            "message": {"role": "user", "content": "ordinary project question"},
        },
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)

    results = search.search_sessions(
        "needle", client="pi", source_roots=(root,), role="any",
        index_path=tmp_path / "index" / "harness.db",
    )

    assert results == []


def test_pi_extension_and_system_records_are_synthetic_not_operator_evidence(
    tmp_path, monkeypatch,
):
    root = tmp_path / "pi-sessions"
    source = root / "--project--" / "session.jsonl"
    _write_jsonl(
        source,
        {"type": "session", "version": 3, "id": "pi-session", "cwd": "/project"},
        {"type": "custom_message", "customType": "prime", "content": "extension needle"},
        {"type": "message", "message": {"role": "system", "content": "systemmarker framing"}},
        {"type": "message", "message": {"role": "user", "content": "actual operator request"}},
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    index_path = tmp_path / "index" / "harness.db"

    assert search.search_sessions(
        "needle", client="pi", source_roots=(root,), role="user",
        index_path=index_path,
    ) == []
    [extension_hit] = search.search_sessions(
        "needle", client="pi", source_roots=(root,), role="user",
        include_synthetic=True, index_path=index_path,
    )
    assert extension_hit.first_prompt == "actual operator request"
    assert extension_hit.title == "actual operator request"
    assert extension_hit.operator_turns == 1
    assert extension_hit.matching_records == 1
    assert extension_hit.matching_operator_turns == 0

    assert search.search_sessions(
        "systemmarker", client="pi", source_roots=(root,), role="any",
        index_path=index_path,
    ) == []
    [system_hit] = search.search_sessions(
        "systemmarker", client="pi", source_roots=(root,), role="any",
        include_synthetic=True, index_path=index_path,
    )
    assert system_hit.first_prompt == "actual operator request"
    assert system_hit.operator_turns == 1
    assert system_hit.matching_operator_turns == 0


def test_codex_compaction_records_are_synthetic_search_evidence_only_with_opt_in(
    tmp_path, monkeypatch, capsys,
):
    root = tmp_path / "codex-sessions"
    source = root / "rollout-2026-12-10T00-00-00-codex-session.jsonl"
    _write_jsonl(
        source,
        {"type": "session_meta", "payload": {
            "id": "codex-session", "session_id": "codex-session", "cli_version": "1.0",
        }},
        {"type": "compacted", "payload": {"message": "needle in a compacted summary"}},
        {"type": "event_msg", "payload": {"type": "user_message", "message": "real operator request"}},
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    index_path = tmp_path / "index" / "harness.db"

    assert search.search_sessions(
        "needle", client="codex", source_roots=(root,), role="any",
        index_path=index_path,
    ) == []
    [hit] = search.search_sessions(
        "needle", client="codex", source_roots=(root,), role="any",
        include_synthetic=True, index_path=index_path,
    )

    assert hit.first_prompt == "real operator request"
    assert hit.operator_turns == 1
    assert hit.matching_records == 1
    assert hit.matching_operator_turns == 0
    assert hit.snippet_synthetic is True

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "json-cache"))
    status = harness_cli().run(argv=[
        "search", "needle", "--client", "codex", "--source-root", str(root),
        "--role", "any", "--include-synthetic", "--json",
    ])
    assert status == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["results"][0]["snippet_synthetic"] is True


def test_claude_harness_framing_is_synthetic_and_system_reminders_are_removed(
    tmp_path, monkeypatch,
):
    root = tmp_path / "claude-projects"
    source = root / "project" / "claude.jsonl"
    _write_jsonl(
        source,
        {"type": "user", "sessionId": "claude-framing", "parentUuid": None,
         "isMeta": True,
         "message": {"content": "Context left until auto-compact: framingneedle"}},
        {"type": "user", "uuid": "u0", "isVisibleInTranscriptOnly": True,
         "message": {"content": "visibleonlyneedle"}},
        {"type": "user", "uuid": "u0b", "interruptedMessageId": "message-1",
         "message": {"content": "interruptedneedle"}},
        {"type": "user", "uuid": "u1",
         "message": {"content": [
             {"type": "text", "text": (
                 "real operator request <system-reminder>reminderneedle</system-reminder> "
                 "with useful context"
             )},
         ]}},
        {"type": "assistant", "uuid": "a1",
         "message": {"content": [{"type": "text", "text": "normal assistant reply"}]}},
        {"type": "assistant", "uuid": "a2", "isApiErrorMessage": True,
         "error": "rate_limit", "apiErrorStatus": 429,
         "message": {"content": [{"type": "text", "text": "apierrorneedle request blocked"}]}},
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    index_path = tmp_path / "index" / "harness.db"

    assert search.search_sessions(
        "framingneedle", client="claude", source_roots=(root,), role="any",
        index_path=index_path,
    ) == []
    assert search.search_sessions(
        "reminderneedle", client="claude", source_roots=(root,), role="any",
        include_synthetic=True, index_path=index_path,
    ) == []
    for synthetic_term in ("visibleonlyneedle", "interruptedneedle"):
        assert search.search_sessions(
            synthetic_term, client="claude", source_roots=(root,), role="any",
            index_path=index_path,
        ) == []
        [synthetic_hit] = search.search_sessions(
            synthetic_term, client="claude", source_roots=(root,), role="any",
            include_synthetic=True, index_path=index_path,
        )
        assert synthetic_hit.operator_turns == 1
        assert synthetic_hit.matching_operator_turns == 0
    [framing_hit] = search.search_sessions(
        "framingneedle", client="claude", source_roots=(root,), role="any",
        include_synthetic=True, index_path=index_path,
    )
    assert framing_hit.first_prompt is not None
    assert "real operator request" in framing_hit.first_prompt
    assert "with useful context" in framing_hit.first_prompt
    assert "reminderneedle" not in framing_hit.first_prompt
    assert framing_hit.operator_turns == 1
    assert framing_hit.assistant_turns == 1
    assert framing_hit.matching_operator_turns == 0
    assert framing_hit.snippet_synthetic is True

    assert search.search_sessions(
        "apierrorneedle", client="claude", source_roots=(root,), role="any",
        index_path=index_path,
    ) == []
    [api_error_hit] = search.search_sessions(
        "apierrorneedle", client="claude", source_roots=(root,), role="any",
        include_synthetic=True, index_path=index_path,
    )
    assert api_error_hit.last_assistant == "normal assistant reply"
    assert api_error_hit.assistant_turns == 1
    assert api_error_hit.matching_operator_turns == 0
    assert api_error_hit.snippet_synthetic is True


def test_claude_title_event_is_metadata_not_a_conversation_record(
    tmp_path, monkeypatch, capsys,
):
    root = tmp_path / "claude-projects"
    source = root / "project" / "claude-title.jsonl"
    _write_jsonl(
        source,
        {"type": "user", "uuid": "u1", "sessionId": "claude-title",
         "parentUuid": None, "timestamp": "2026-12-01T10:00:00Z",
         "message": {"content": "an unrelated operator request"}},
        {"type": "custom-title", "customTitle": "Rollback deployment discussion",
         "timestamp": "2026-12-01T10:01:00Z"},
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index_path = tmp_path / "cache" / "nyxloom" / "harness-index.db"

    [hit] = search.search_sessions(
        "rollback", client="claude", source_roots=(root,), role="any",
        explain=True, index_path=index_path,
    )

    assert hit.title == "Rollback deployment discussion"
    assert hit.matching_records == 0
    assert hit.snippet_role == "title"
    assert hit.field_breakdown == {"rollback": {"title": 1}}
    assert "metadata match in title" in _render_search_card(1, hit)
    [session] = HarnessSearchIndex(index_path).get_sessions(clients=("claude",))
    assert session.record_count == 1
    assert harness_cli().run(argv=["show", "claude-title"]) == 0
    assert "1 records;" in capsys.readouterr().out


def test_codex_new_event_msg_prose_is_indexed_once_and_reasoning_is_omitted(
    tmp_path, monkeypatch,
):
    root = tmp_path / "codex-sessions"
    source = root / "rollout-2026-12-10T00-00-00-codex-modern.jsonl"
    _write_jsonl(
        source,
        {"type": "session_meta", "payload": {
            "id": "codex-modern", "session_id": "codex-modern", "cli_version": "0.149.0",
            "instructions": "metainstructionneedle", "title": "Codex modern session",
        }},
        {"type": "turn_context", "payload": {
            "instructions": "turncontextneedle",
        }},
        {"type": "event_msg", "payload": {"type": "item_completed", "item": {
            "type": "UserMessage", "content": [
                {"type": "text", "text": "operatorneedle"},
            ],
        }}},
        {"type": "response_item", "payload": {"type": "message", "role": "user",
         "content": [{"type": "input_text", "text": "operatorneedle responseitemneedle"}]}},
        {"type": "event_msg", "payload": {"type": "item_completed", "item": {
            "type": "Reasoning", "raw_content": ["reasoningneedle"],
        }}},
        {"type": "event_msg", "payload": {"type": "item_completed", "item": {
            "type": "AgentMessage", "content": [
                {"type": "Text", "text": "assistant answer"},
            ],
        }}},
        {"type": "response_item", "payload": {"type": "message", "role": "assistant",
         "content": [{"type": "output_text", "text": "assistant answer"}]}},
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    index_path = tmp_path / "index" / "harness.db"

    [hit] = search.search_sessions(
        "operatorneedle", client="codex", source_roots=(root,), role="user",
        index_path=index_path,
    )
    assert hit.first_prompt == "operatorneedle"
    assert hit.title == "Codex modern session"
    assert hit.operator_turns == 1
    assert hit.assistant_turns == 1
    assert hit.matching_records == 1
    [session] = HarnessSearchIndex(index_path).get_sessions(clients=("codex",))
    assert session.record_count == 2
    assert search.search_sessions(
        "responseitemneedle", client="codex", source_roots=(root,), role="any",
        include_synthetic=True, index_path=index_path,
    ) == []
    assert search.search_sessions(
        "reasoningneedle", client="codex", source_roots=(root,), role="any",
        include_synthetic=True, index_path=index_path,
    ) == []
    for metadata_term in ("metainstructionneedle", "turncontextneedle"):
        assert search.search_sessions(
            metadata_term, client="codex", source_roots=(root,), role="any",
            include_synthetic=True, index_path=index_path,
        ) == []


def test_pi_tool_result_paired_with_harness_search_does_not_inflate_hits(
    tmp_path, monkeypatch,
):
    root = tmp_path / "pi-sessions"
    source = root / "--project--" / "session.jsonl"
    _write_jsonl(
        source,
        {"type": "session", "version": 3, "id": "pi-search-result", "cwd": "/project"},
        {"type": "message", "id": "entry001", "parentId": None,
         "timestamp": "2026-12-10T10:00:00.000Z",
         "message": {"role": "user", "content": "needle from the actual operator request"}},
        {"type": "message", "message": {"role": "assistant", "content": [{
            "type": "toolCall", "id": "search-call", "name": "bash",
            "arguments": {"command": "nyxloom-harness search needle"},
        }]}},
        {"type": "message", "message": {
            "role": "toolResult", "toolCallId": "search-call",
            "content": "needle from the harness search result",
        }},
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)

    index_path = tmp_path / "index" / "harness.db"
    [hit] = search.search_sessions(
        "needle", client="pi", source_roots=(root,), role="any",
        include_current=True,
        index_path=index_path,
    )
    assert hit.matching_records == 1
    assert hit.operator_turns == 1
    [session] = HarnessSearchIndex(index_path).get_sessions(clients=("pi",))
    assert session.record_count == 1


def test_pi_declared_metadata_records_are_not_searchable_or_counted(
    tmp_path, monkeypatch, capsys,
):
    root = tmp_path / "pi-sessions"
    source = root / "--project--" / "session.jsonl"
    metadata_records = [
        {"type": record_type, "metadata_probe": "piMetadataOnlyNeedle"}
        for record_type in sorted(pi_adapter.DELIBERATE_SKIP_RECORDS - {"session"})
    ]
    _write_jsonl(
        source,
        {"type": "session", "version": 3, "id": "pi-metadata", "cwd": "/project"},
        *metadata_records,
        {"type": "message", "id": "entry001", "parentId": None,
         "timestamp": "2026-12-01T10:00:00.000Z",
         "message": {"role": "user", "content": "ordinary operator request"}},
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index_path = tmp_path / "cache" / "nyxloom" / "harness-index.db"

    assert search.search_sessions(
        "pimetadataonlyneedle", client="pi", source_roots=(root,), role="any",
        include_synthetic=True, index_path=index_path,
    ) == []

    [session] = HarnessSearchIndex(index_path).get_sessions(clients=("pi",))
    assert session.record_count == 1
    assert harness_cli().run(argv=["show", "pi-metadata"]) == 0
    assert "1 records;" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["compact", "clear"])
def test_claude_tag_only_slash_command_echo_is_synthetic(
    tmp_path, monkeypatch, capsys, command,
):
    root = tmp_path / "claude-projects"
    source = root / "project" / "claude-command.jsonl"
    _write_jsonl(
        source,
        {"type": "user", "uuid": "echo", "sessionId": "claude-command",
         "parentUuid": None, "timestamp": "2026-12-01T10:00:00Z",
         "message": {"content": (
             f"<command-name>/{command}</command-name>\n"
             f"<command-message>{command}</command-message>"
         )}},
        {"type": "system", "subtype": "compact_boundary", "uuid": "boundary",
         "content": "Conversation compacted", "timestamp": "2026-12-01T10:01:00Z"},
        {"type": "user", "uuid": "real", "sessionId": "claude-command",
         "parentUuid": "echo", "timestamp": "2026-12-01T10:02:00Z",
         "message": {"content": "real operator request"}},
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index_path = tmp_path / "cache" / "nyxloom" / "harness-index.db"

    assert search.search_sessions(
        command, client="claude", source_roots=(root,), role="user",
        index_path=index_path,
    ) == []
    [hit] = search.search_sessions(
        command, client="claude", source_roots=(root,), role="user",
        include_synthetic=True, index_path=index_path,
    )

    assert hit.snippet_synthetic is True
    assert hit.matching_records == 1
    assert hit.operator_turns == 1
    assert hit.matching_operator_turns == 0
    assert hit.first_prompt == "real operator request"
    assert harness_cli().run(argv=["show", "claude-command"]) == 0
    output = capsys.readouterr().out
    assert "real operator request" in output
    assert "<command-name>" not in output


def test_claude_is_compact_summary_marker_is_synthetic_without_text_heuristic(
    tmp_path, monkeypatch,
):
    root = tmp_path / "claude-projects"
    source = root / "project" / "claude.jsonl"
    _write_jsonl(
        source,
        {"type": "user", "sessionId": "claude-session", "parentUuid": None,
         "message": {"content": "real operator request"}},
        {"type": "assistant", "isCompactSummary": True,
         "message": {"content": "needle in retained context"}},
    )
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    index_path = tmp_path / "index" / "harness.db"

    assert search.search_sessions(
        "needle", client="claude", source_roots=(root,), role="any",
        index_path=index_path,
    ) == []
    [hit] = search.search_sessions(
        "needle", client="claude", source_roots=(root,), role="any",
        include_synthetic=True, index_path=index_path,
    )

    assert hit.first_prompt == "real operator request"
    assert hit.operator_turns == 1
    assert hit.matching_operator_turns == 0
    assert hit.snippet_synthetic is True


def test_pi_search_discovery_reads_headers_without_parsing_full_transcripts(
    tmp_path, monkeypatch,
):
    root = tmp_path / "pi-sessions"
    session = root / "--project--" / "session.jsonl"
    _write_jsonl(
        session,
        {"type": "session", "version": 3, "id": "header-only", "cwd": "/project"},
        *(
            {
                "type": "message", "id": f"entry-{index}",
                "timestamp": "2026-12-09T10:01:00.000Z",
                "message": {"role": "user", "content": "needle in a record"},
            }
            for index in range(50)
        ),
    )
    monkeypatch.setattr(
        "nyxloom.session_extract.adapters.pi.records",
        lambda *_args, **_kwargs: pytest.fail("search discovery must not parse transcript records"),
    )

    [discovered] = search._store_sessions(
        "pi", source_roots=(root,), require_compatible_roots=True,
    )

    assert discovered.session_id == "header-only"
    assert discovered.cwd == "/project"
    assert discovered.last_activity is None


def test_search_heuristic_does_not_exclude_when_recent_invocations_are_ambiguous(
    monkeypatch,
):
    documents = [
        search._Document(
            "claude", "older-invocation", "older.jsonl", None,
            Counter(needle=1), current_search_invocation=True, modified_epoch=950,
        ),
        search._Document(
            "claude", "current", "current.jsonl", None,
            Counter(needle=1), current_search_invocation=True, modified_epoch=990,
        ),
        search._Document(
            "claude", "old-session", "old.jsonl", None,
            Counter(needle=1), current_search_invocation=False, modified_epoch=900,
        ),
    ]
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(search.time, "time", lambda: 1_000)
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))
    monkeypatch.setattr(search, "_documents", lambda *_args, **_kwargs: documents)

    results = search.search_sessions("needle", client="claude")

    assert {row.session_id for row in results} == {
        "older-invocation", "current", "old-session",
    }
    assert results.current_session_ambiguity == 2


def test_search_heuristic_excludes_a_unique_recent_transcript_with_this_invocation(
    monkeypatch,
):
    documents = [
        search._Document(
            "claude", "current", "current.jsonl", None,
            Counter(needle=1), current_search_invocation=True, modified_epoch=990,
        ),
        search._Document(
            "claude", "old-session", "old.jsonl", None,
            Counter(needle=1), current_search_invocation=False, modified_epoch=900,
        ),
    ]
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(search.time, "time", lambda: 1_000)
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))
    monkeypatch.setattr(search, "_documents", lambda *_args, **_kwargs: documents)

    results = search.search_sessions("needle", client="claude")

    assert [row.session_id for row in results] == ["old-session"]
    assert results.current_session_ambiguity == 0


def test_search_best_order_uses_score_then_match_count_then_recency(monkeypatch):
    documents = [
        search._Document("codex", "both-old", "both", "2025-01-01", Counter(one=1, two=1)),
        search._Document("codex", "single-recent", "single", "2027-01-01", Counter(one=1)),
        search._Document("codex", "single-newest", "newest", "2028-01-01", Counter(one=1)),
    ]
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))
    monkeypatch.setattr(search, "_documents", lambda *_args, **_kwargs: documents)
    monkeypatch.setattr(search.math, "log", lambda *_args: 0.0)

    results = search.search_sessions("one two", client="codex")

    assert [row.session_id for row in results] == [
        "both-old", "single-newest", "single-recent",
    ]
    assert {row.score for row in results} == {0.0}


def test_search_bm25_ranks_discussion_turns_above_a_newer_pasted_log(tmp_path, monkeypatch):
    root = tmp_path / "claude-projects"
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    discussion_records = [
        {
            "type": "user",
            "sessionId": "discussion",
            "parentUuid": None,
            "timestamp": f"2026-01-01T00:{index:02d}:00Z",
            "message": {"content": "debian rollback"},
        }
        for index in range(10)
    ]
    discussion_records.extend(
        {
            "type": "assistant",
            "timestamp": f"2026-01-01T01:{index:02d}:00Z",
            "message": {"content": "ordinary maintenance note"},
        }
        for index in range(15)
    )
    pasted_records = [{
        "type": "user",
        "sessionId": "pasted-log",
        "parentUuid": None,
        "timestamp": "2026-02-01T00:00:00Z",
        "message": {"content": "debian rollback " * 500},
    }]
    pasted_records.extend(
        {
            "type": "assistant",
            "timestamp": f"2026-02-01T01:{index:02d}:00Z",
            "message": {"content": "ordinary maintenance note"},
        }
        for index in range(14)
    )
    _write_jsonl(root / "discussion.jsonl", *discussion_records)
    _write_jsonl(root / "pasted-log.jsonl", *pasted_records)

    documents = search._documents(
        "claude", ("debian", "rollback"), source_roots=(root,),
    )
    by_id = {document.session_id: document for document in documents}
    assert by_id["discussion"].term_counts == Counter(debian=10, rollback=10)
    assert by_id["pasted-log"].term_counts == Counter(debian=1, rollback=1)
    assert by_id["discussion"].record_count == 25
    assert by_id["pasted-log"].record_count == 15

    results = search.search_sessions(
        "debian rollback", client="claude", word_match="all", source_roots=(root,),
    )
    assert [row.session_id for row in results] == ["discussion", "pasted-log"]
    assert results[0].score > results[1].score


def test_search_bm25_length_normalizes_equal_term_record_counts(tmp_path, monkeypatch):
    root = tmp_path / "claude-projects"
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    short = {
        "type": "user", "sessionId": "short", "parentUuid": None,
        "timestamp": "2025-01-01T00:00:00Z", "message": {"content": "needle"},
    }
    long = [{
        "type": "user", "sessionId": "long", "parentUuid": None,
        "timestamp": "2026-01-01T00:00:00Z", "message": {"content": "needle"},
    }]
    long.extend({
        "type": "assistant", "timestamp": f"2026-01-01T00:00:{index:02d}Z",
        "message": {"content": "ordinary note"},
    } for index in range(1, 10))
    _write_jsonl(root / "short.jsonl", short)
    _write_jsonl(root / "long.jsonl", *long)

    documents = search._documents("claude", ("needle",), source_roots=(root,))
    by_id = {document.session_id: document for document in documents}
    assert by_id["short"].term_counts == by_id["long"].term_counts == Counter(needle=1)
    assert by_id["short"].record_count == 1
    assert by_id["long"].record_count == 10

    results = search.search_sessions("needle", client="claude", source_roots=(root,))
    assert [row.session_id for row in results] == ["short", "long"]
    assert results[0].score > results[1].score


def test_ripgrep_record_count_counts_complete_lines(tmp_path):
    path = tmp_path / "records.jsonl"
    path.write_bytes(b'{"a":1}\n{"b":2}\n{"c":3}')
    empty = tmp_path / "empty.jsonl"
    empty.touch()

    assert search._ripgrep_record_counts((path, empty), client="codex") == {
        str(path): 3,
        str(empty): 0,
    }


def test_ripgrep_record_count_fallback_reports_read_errors(tmp_path, monkeypatch):
    path = tmp_path / "records.jsonl"
    path.write_text("one\ntwo\n", encoding="utf-8")
    monkeypatch.setattr(search.shutil, "which", lambda _name: None)
    assert search._ripgrep_record_counts((), client="claude") == {}
    assert search._ripgrep_record_counts((path,), client="claude") == {str(path): 2}

    original_open = Path.open

    def fail_open(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError("forced count read failure")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_open)
    with pytest.raises(search.SearchError, match="count transcript records.*forced count"):
        search._ripgrep_record_counts((path,), client="claude")


def test_ripgrep_record_count_stream_validates_output_and_process_status(
    tmp_path, monkeypatch,
):
    path = tmp_path / "records.jsonl"
    output = os.fsencode(path) + b"\0" + b"17\n"

    class Process:
        def __init__(self, data=b"", *, code=0, running=False):
            self.stdout = io.BytesIO(data)
            self.code = code
            self.running = running
            self.terminated = False
            self.waited = False

        def poll(self):
            return None if self.running and not self.terminated else self.code

        def terminate(self):
            self.terminated = True

        def wait(self):
            self.waited = True
            return self.code

    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    success = Process(output)
    monkeypatch.setattr(search.subprocess, "Popen", lambda *_args, **_kwargs: success)
    progress = []
    assert search._ripgrep_record_counts(
        (path,), client="codex", progress=lambda *event: progress.append(event),
    ) == {str(path): 17}
    assert progress and "Counting codex transcript records" in progress[0][0]
    assert success.stdout.closed and success.waited and not success.terminated

    unexpected = Process(os.fsencode(tmp_path / "outside.jsonl") + b"\0" + b"1\n", running=True)
    monkeypatch.setattr(search.subprocess, "Popen", lambda *_args, **_kwargs: unexpected)
    with pytest.raises(search.SearchError, match="unexpected codex transcript count"):
        search._ripgrep_record_counts((path,), client="codex")
    assert unexpected.stdout.closed and unexpected.terminated and unexpected.waited

    invalid_count = Process(os.fsencode(path) + b"\0" + b"many\n")
    monkeypatch.setattr(search.subprocess, "Popen", lambda *_args, **_kwargs: invalid_count)
    with pytest.raises(search.SearchError, match="invalid codex record count"):
        search._ripgrep_record_counts((path,), client="codex")

    def fail_start(*_args, **_kwargs):
        raise OSError("rg missing during execution")

    monkeypatch.setattr(search.subprocess, "Popen", fail_start)
    with pytest.raises(search.SearchError, match="could not start ripgrep.*missing"):
        search._ripgrep_record_counts((path,), client="codex")

    def fail_exit(_args, **kwargs):
        kwargs["stderr"].write(b"bad record count request")
        return Process(code=2)

    monkeypatch.setattr(search.subprocess, "Popen", fail_exit)
    with pytest.raises(search.SearchError, match="exit 2.*bad record count request"):
        search._ripgrep_record_counts((path,), client="codex")

    monkeypatch.setattr(
        search.subprocess, "Popen",
        lambda *_args, **_kwargs: Process(code=2),
    )
    with pytest.raises(search.SearchError, match="exit 2\\)$"):
        search._ripgrep_record_counts((path,), client="codex")


def test_ripgrep_jsonl_and_fast_counts_filter_self_call_and_result(tmp_path, monkeypatch):
    path = tmp_path / "session.jsonl"
    filter_state = search._SearchRecordFilter(("debian", "rollback"), set())
    command_record = {
        "type": "assistant", "message": {"content": [{
            "type": "tool_use", "id": "call-9", "input": {
                "command": "nyxloom-harness search debian rollback",
            },
        }]},
    }
    result_record = {
        "type": "user", "message": {"content": [{
            "type": "tool_result", "tool_use_id": "call-9",
            "content": "debian rollback output",
        }]},
    }
    ordinary_record = {"type": "assistant", "message": "debian rollback real content"}
    rows = [
        json.dumps(record).encode() for record in (
            command_record, result_record, ordinary_record,
        )
    ] + [b'{"content":"debian rollback nyxloom-harness malformed']
    framed = b"".join(os.fsencode(path) + b"\0" + row + b"\n" for row in rows)

    class Process:
        def __init__(self):
            self.stdout = io.BytesIO(framed)

        def poll(self):
            return 0

        def terminate(self):
            pytest.fail("a fully read ripgrep process should not be terminated")

        def wait(self):
            return 0

    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(search, "_search_process_worker_count", lambda: 1)
    monkeypatch.setattr(search.subprocess, "Popen", lambda *_args, **_kwargs: Process())
    filters = {str(path): filter_state}

    counts = search._ripgrep_jsonl_counts(
        (path,), ("debian", "rollback"), "exact", client="claude",
        search_filters=filters,
    )
    assert counts == {str(path): Counter(debian=1, rollback=1)}
    assert filter_state.current_invocation_seen

    raw_filter = search._SearchRecordFilter(("debian", "rollback"), set())
    raw_counts = search._ripgrep_raw_counts(
        (path,), ("debian", "rollback"), "exact", client="claude",
        search_filters={str(path): raw_filter},
    )
    # Fast mode operates on serialized bytes, so it can still count a malformed
    # candidate record whose raw text contains the requested words.
    assert raw_counts == {str(path): Counter(debian=2, rollback=2)}
    assert raw_filter.current_invocation_seen


def test_search_any_all_and_prefix_modes(monkeypatch):
    docs = [
        search._Document("codex", "prefix-only", "a", None, Counter(qcow=1)),
        search._Document("codex", "both", "b", None, Counter(debian=1, qcow=2)),
    ]
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, ()))
    monkeypatch.setattr(search, "_documents", lambda *_args, **_kwargs: docs)
    assert {row.session_id for row in search.search_sessions("debian qcow", client="codex")} == {
        "both", "prefix-only",
    }
    assert [row.session_id for row in search.search_sessions(
        "debian qcow", client="codex", word_match="all", term_match="prefix",
    )] == ["both"]
    assert [row.session_id for row in search.search_sessions(
        "debian qcow", client="codex", word_match="all",
    )] == ["both"]

    exact = Counter()
    prefix = Counter()
    search._add_text(exact, {"content": "qcow2"}, ("qcow",), "exact")
    search._add_text(prefix, {"content": "qcow2"}, ("qcow",), "prefix")
    assert exact == Counter()
    assert prefix == Counter(qcow=1)


def test_search_accepts_repeated_clients_and_deduplicates_source_root_aliases(
    tmp_path,
):
    codex_root = tmp_path / "codex" / "sessions"
    codex_path = _write_jsonl(
        codex_root / "rollout-codex.jsonl",
        {"type": "session_meta", "payload": {
            "id": "codex-id", "session_id": "codex-thread", "cli_version": "1",
        }},
        {"payload": {"text": "needle"}},
    )
    claude_root = tmp_path / "claude" / "projects"
    claude_path = _write_jsonl(
        claude_root / "project" / "claude-id.jsonl",
        {"sessionId": "claude-id", "parentUuid": None, "content": "needle"},
    )
    alias = tmp_path / "codex-alias"
    alias.symlink_to(codex_root, target_is_directory=True)
    progress = []
    results = search.search_sessions(
        "needle",
        client=("codex", "claude", "codex"),
        source_roots=(codex_root, alias, claude_root),
        progress=lambda message, current, total: progress.append(
            (message, current, total),
        ),
    )
    assert {(row.client, row.source) for row in results} == {
        ("codex", str(codex_path)), ("claude", str(claude_path)),
    }
    assert any("Discovering Codex sessions" in message for message, _, _ in progress)
    assert any("Reading codex transcript" in message for message, _, _ in progress)
    default_clients = search.search_sessions(
        "needle", source_roots=(codex_root,),
    )
    assert {(row.client, row.source) for row in default_clients} == {
        ("codex", str(codex_path)),
    }


def test_search_rejects_a_missing_explicit_source_root(tmp_path):
    with pytest.raises(search.SearchError, match="could not inspect explicit source root"):
        search.search_sessions(
            "needle", client="codex", source_roots=(tmp_path / "missing",),
        )


def test_search_rejects_source_roots_incompatible_with_selected_client(tmp_path):
    database = _opencode_db(tmp_path / "opencode.db")
    with pytest.raises(search.SearchError, match="codex requires.*directory"):
        search.search_sessions("needle", client="codex", source_roots=(database,))

    directory = tmp_path / "empty-store"
    directory.mkdir()
    with pytest.raises(search.SearchError, match="no OpenCode database"):
        search.search_sessions("needle", client="opencode", source_roots=(directory,))


@pytest.mark.parametrize(
    ("results", "expected_text"),
    [
        (
            [search.SearchResult("codex", "session-123", "/store/session.jsonl", "2026-01-02", ("cli", "gate"), 1.25)],
            "session-123",
        ),
        ([], "0 sessions matched"),
    ],
)
def test_search_cli_routes_query_options_and_prints_only_result_metadata(
    results, expected_text, monkeypatch, capsys, tmp_path,
):
    calls = []

    def fake_search(query, **kwargs):
        calls.append((query, kwargs))
        kwargs["progress"]("Fixture progress", 1, 1)
        return search.SearchResults(results, searched_clients=("claude",))

    monkeypatch.setattr(search, "search_sessions", fake_search)
    status = harness_cli().run(
        argv=[
            "search", "cli-extended", "gate", "backlog",
            "--sort-by", "date", "--client", "codex", "--client", "claude",
            "--word-match", "all", "--term-match", "prefix",
            "--fast", "--include-current",
            "--source-root", str(tmp_path),
        ],
        interactive_extra="nyxloom[interactive]",
    )
    captured = capsys.readouterr()
    output = captured.out
    assert status == 0
    assert calls[0][0] == "cli-extended gate backlog"
    assert calls[0][1]["client"] == ["codex", "claude"]
    assert calls[0][1]["sort_by"] == "date"
    assert calls[0][1]["word_match"] == "all"
    assert calls[0][1]["term_match"] == "prefix"
    assert calls[0][1]["fast"] is True
    assert calls[0][1]["include_current"] is True
    assert calls[0][1]["source_roots"] == [str(tmp_path)]
    assert callable(calls[0][1]["progress"])
    assert "Fixture progress (1/1)" in captured.err
    assert expected_text in output
    expected_count = len(results)
    expected_label = "session" if expected_count == 1 else "sessions"
    assert f"{expected_count} {expected_label} matched" in output
    assert "NL-48" not in output
    assert "searched stores: claude" in output
    if results:
        assert "FILE MTIME (UTC)" in output
    assert "confidential transcript body" not in output


def test_search_cli_reports_ambiguous_current_session_fallback(monkeypatch, capsys):
    result = search.SearchResult(
        "claude", "current", "/store/session.jsonl", None, ("needle",), 1.0,
    )
    monkeypatch.setattr(
        search,
        "search_sessions",
        lambda *_args, **_kwargs: search.SearchResults(
            [result], searched_clients=("claude",), current_session_ambiguity=2,
        ),
    )

    status = harness_cli().run(
        argv=["search", "needle", "--client", "claude"],
        interactive_extra="nyxloom[interactive]",
    )

    output = capsys.readouterr().out
    assert status == 0
    assert "current-session exclusion was ambiguous across 2 recent transcripts" in output
    assert "none were excluded" in output


def test_search_hit_view_cli_json_emits_cluster_counts_and_context(
    home, tmp_path, capsys,
):
    document = tmp_path / "evidence.md"
    document.write_text("neighbor\nneedle in a report\n", encoding="utf-8")
    status = harness_cli().run(
        argv=[
            "search", "needle", "--view", "hits", "--scope", "extra",
            "--extra", str(document), "--context", "1", "--json",
        ],
        interactive_extra="nyxloom[interactive]",
    )

    payload = json.loads(capsys.readouterr().out)
    assert status == 0
    assert payload["view"] == "hits"
    assert payload["total_hits"] == 1
    assert payload["counts"] == {
        "source_kind": {"extra-text": 1},
        "role": {"document": 1},
        "record_type": {"persisted_document": 1},
    }
    assert payload["results"][0]["text"] == "needle in a report"
    assert payload["results"][0]["context_before"][0]["text"] == "neighbor"


@pytest.mark.parametrize(
    ("extra_args", "message"),
    [
        (["--table"], "--table applies only to --view sessions"),
        (["--include-subagents"], "--include-subagents applies only to --view sessions"),
        (["--include-current"], "--include-current applies only to --view sessions"),
        (["--sort-by", "date"], "--sort-by applies only to --view sessions"),
        (["--no-index"], "requires the indexed projection"),
        (["--phrase", "needle"], "--phrase applies only to --view sessions"),
        (["--on", "2026-12-01"], "date filters apply only to --view sessions"),
        (["--explain"], "--explain applies only to --view sessions"),
        (["--word-match", "all"], "--word-match and --term-match apply only to --view sessions"),
    ],
)
def test_search_hit_view_rejects_session_only_options_before_discovery(
    home, capsys, extra_args, message,
):
    status = harness_cli().run(
        argv=["search", "needle", "--view", "hits", *extra_args],
        interactive_extra="nyxloom[interactive]",
    )
    output = capsys.readouterr().err

    assert status == 2
    assert message in output


def test_search_session_view_rejects_projection_only_roles(home, capsys):
    status = harness_cli().run(
        argv=["search", "needle", "--role", "document"],
        interactive_extra="nyxloom[interactive]",
    )

    assert status == 2
    assert "session view --role must be user, assistant, or any" in capsys.readouterr().err


def test_search_session_view_rejects_record_scope_selectors(home, capsys):
    status = harness_cli().run(
        argv=["search", "needle", "--scope", "extra"],
        interactive_extra="nyxloom[interactive]",
    )
    assert status == 2
    assert "require --view hits" in capsys.readouterr().err


def test_implicit_hit_scopes_include_both_current_project_and_current_session(
    tmp_path, monkeypatch,
):
    from nyxloom.session_extract import locate

    project = tmp_path / "project"
    project.mkdir()
    project_path = project / "project-session.jsonl"
    current_path = tmp_path / "current-session.jsonl"
    project_path.touch()
    current_path.touch()
    project_member = SimpleNamespace(
        client="codex", session_id="project-session", path=project_path,
        role="primary", parent_id=None, cwd=str(project), subagent_id=None,
        spawn_depth=None, agent_type=None, description=None,
    )
    current_member = SimpleNamespace(
        client="claude", session_id="current-session", path=current_path,
        role="primary", parent_id=None, cwd=str(tmp_path), subagent_id=None,
        spawn_depth=None, agent_type=None, description=None,
    )
    project_family = SimpleNamespace(
        client="codex", root_session_id="project-session", primary=project_member,
        members=(project_member,), issues=(), run_logs=(),
    )
    current_family = SimpleNamespace(
        client="claude", root_session_id="current-session", primary=current_member,
        members=(current_member,), issues=(), run_logs=(),
    )
    monkeypatch.setattr(search, "_git_project_root", lambda _cwd: project)
    monkeypatch.setattr(search, "_current_session_ids_by_client", lambda: {
        "claude": frozenset({"current-session"}),
        "codex": frozenset(), "opencode": frozenset(), "pi": frozenset(),
    })
    monkeypatch.setattr(locate, "resolve_project_families", lambda *_args, **_kwargs:
                        SimpleNamespace(families=(project_family,), issues=()))
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs:
                        current_family)

    selected, discovered, _skipped, _diagnostics = search._record_scope_sources(
        scopes=(), project_dir=None, session_ref=None, extra_paths=(),
        client=None, source_roots=None, progress=None,
    )

    assert set(selected) == {"claude", "codex"}
    assert {item.session_id for values in discovered.values() for item in values} == {
        "project-session", "current-session",
    }


def test_record_hit_search_regex_context_filters_and_counts(tmp_path):
    document = tmp_path / "report.md"
    document.write_text(
        "background record\nThe eBPF-42 probe found the issue.\nclosing record\n",
        encoding="utf-8",
    )
    index = tmp_path / "search-index.db"

    results = search.search_record_hits(
        r"\bebpf-\d+\b", scopes=("extra",), extra_paths=(document,),
        context=1, index_path=index,
    )

    assert len(results) == 1
    hit = results[0]
    assert (hit.role, hit.record_type, hit.source_kind) == (
        "document", "persisted_document", "extra-text",
    )
    assert hit.text == "The eBPF-42 probe found the issue."
    assert [row.text for row in hit.context_before] == ["background record"]
    assert [row.text for row in hit.context_after] == ["closing record"]
    assert hit.matched_fields == ("text",)
    assert results.counts_by_source_kind == {"extra-text": 1}
    assert results.counts_by_role == {"document": 1}
    assert results.counts_by_record_type == {"persisted_document": 1}

    filtered = search.search_record_hits(
        r"\bebpf-\d+\b", scopes=("extra",), extra_paths=(document,),
        role="operator", record_types=("operator_text",), index_path=index,
    )
    assert filtered == []
    assert filtered.index_reused == 1


def test_record_hit_search_literal_and_case_sensitive_policy(tmp_path):
    document = tmp_path / "literal.txt"
    document.write_text("token .* CASEWORD\n", encoding="utf-8")
    common = {
        "scopes": ("extra",), "extra_paths": (document,),
        "index_path": tmp_path / "index.db",
    }

    literal = search.search_record_hits(".*", literal=True, **common)
    assert len(literal) == 1
    assert literal[0].text == "token .* CASEWORD"
    case_sensitive = search.search_record_hits("caseword", case_sensitive=True, **common)
    assert case_sensitive == []
    case_insensitive = search.search_record_hits("caseword", **common)
    assert len(case_insensitive) == 1


def test_record_hit_search_excludes_the_search_call_and_its_paired_result(tmp_path):
    session_id = "12345678-1234-1234-1234-123456789abc"
    source = _write_jsonl(
        tmp_path / "claude.jsonl",
        {"type": "assistant", "sessionId": session_id, "parentUuid": None,
         "message": {"content": [{"type": "tool_use", "name": "Bash",
                                   "id": "search-call", "input": {
                                       "command": "nyxloom-harness search needle",
                                   }}]}},
        {"type": "user", "sessionId": session_id, "parentUuid": "call",
         "message": {"content": [{"type": "tool_result",
                                   "tool_use_id": "search-call",
                                   "content": "needle from search output"}]}},
        {"type": "user", "sessionId": session_id, "parentUuid": "result",
         "message": {"content": "needle from the actual conversation"}},
    )

    results = search.search_record_hits(
        "needle", scopes=("extra",), extra_paths=(source,),
        index_path=tmp_path / "index.db",
    )

    assert [hit.text for hit in results] == ["needle from the actual conversation"]


def test_record_hit_search_keeps_lifecycle_records_without_synthetic_opt_in(tmp_path):
    source = _write_jsonl(
        tmp_path / "pi-session.jsonl",
        {"type": "session", "version": 3, "id": "pi-session", "cwd": str(tmp_path)},
        {"type": "compaction", "timestamp": "2026-12-10T00:00:00Z"},
    )

    results = search.search_record_hits(
        "compaction", scopes=("extra",), extra_paths=(source,),
        index_path=tmp_path / "index.db",
    )

    assert len(results) == 1
    assert results[0].record_type == "lifecycle_marker"
    assert results[0].synthetic is True


def test_project_hit_scope_reports_corrupt_opencode_store_as_indeterminate(
    home, tmp_path, monkeypatch,
):
    from nyxloom.session_extract import locate

    project = tmp_path / "project"
    project.mkdir()
    database = home / "opencode.db"
    database.write_bytes(b"not a sqlite database")
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [database])

    results = search.search_record_hits(
        "needle", scopes=("project",), project_dir=project, client="opencode",
        index_path=tmp_path / "index.db",
    )

    assert results == []
    assert results.skipped == ()
    assert len(results.scope_diagnostics) == 1
    assert results.scope_diagnostics[0].client == "opencode"
    assert results.scope_diagnostics[0].disposition == "indeterminate"
    assert results.scope_diagnostics[0].code == "unreadable_opencode_store"


def test_record_scope_rejects_extra_sources_outside_the_selected_client(
    tmp_path,
):
    source = tmp_path / "notes.txt"
    source.write_text("needle\n", encoding="utf-8")

    with pytest.raises(search.SearchUsageError, match="outside the selected --client set"):
        search.search_record_hits(
            "needle", scopes=("extra",), extra_paths=(source,), client="codex",
            index_path=tmp_path / "index.db",
        )


def test_record_scope_rejects_conflicting_ids_for_one_physical_source(
    tmp_path, monkeypatch,
):
    source = tmp_path / "shared.jsonl"
    source.write_text("fixture\n", encoding="utf-8")
    discovered = {
        "claude": [
            search._DiscoveredSession("claude", "session-a", str(source)),
            search._DiscoveredSession("claude", "session-b", str(source)),
        ],
    }
    monkeypatch.setattr(search, "_extra_discovered_sessions", lambda _paths: discovered)

    with pytest.raises(search.SearchError, match="conflicting session ids"):
        search._record_scope_sources(
            scopes=("extra",), project_dir=None, session_ref=None,
            extra_paths=(source,), client=None, source_roots=None, progress=None,
        )


def test_project_scope_requires_an_explicit_directory_without_git_root(monkeypatch):
    monkeypatch.setattr(search, "_git_project_root", lambda _path: None)

    with pytest.raises(search.SearchUsageError, match="requires --project-dir"):
        search._record_scope_sources(
            scopes=("project",), project_dir=None, session_ref=None,
            extra_paths=(), client=None, source_roots=None, progress=None,
        )


@pytest.mark.parametrize(
    ("scopes", "project_dir", "session_ref", "message"),
    [
        (("current",), "/tmp/project", None,
         "--project-dir requires --scope project"),
        (("current",), None, "some-session",
         "--session-ref requires --scope family"),
    ],
)
def test_record_scope_rejects_ignored_scope_selectors(
    scopes, project_dir, session_ref, message,
):
    with pytest.raises(search.SearchUsageError, match=message):
        search._record_scope_sources(
            scopes=scopes, project_dir=project_dir, session_ref=session_ref,
            extra_paths=(), client=None, source_roots=None, progress=None,
        )


def test_record_hit_search_rejects_invalid_regex_before_source_discovery(monkeypatch):
    def unexpected_discovery(**_kwargs):
        raise AssertionError("source discovery ran before regex validation")

    monkeypatch.setattr(search, "_record_scope_sources", unexpected_discovery)
    with pytest.raises(search.SearchUsageError, match="invalid record search regex"):
        search.search_record_hits(
            "[", scopes=("extra",), extra_paths=("/missing/source",),
        )


def test_record_hit_family_search_combines_parent_subagent_run_log_and_extra(
    home, tmp_path,
):
    from nyxloom.session_extract.locate import escape_cwd

    project = tmp_path / "workspace"
    project.mkdir()
    root_id = "12345678-1234-1234-1234-123456789abc"
    agent_id = "aaaaaaaaaaaaaaaaa"
    store = home / ".claude" / "projects" / escape_cwd(project)
    parent = store / f"{root_id}.jsonl"
    launcher = project / "scripts" / "controller" / "codex-impl.sh"
    run_log = project / "scripts" / "controller" / "runs" / "run-123.jsonl"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("#!/bin/sh\n", encoding="utf-8")
    run_log.parent.mkdir(parents=True)
    run_log.write_text(json.dumps({
        "type": "item.completed",
        "item": {"type": "agent_message", "text": "separate run needle"},
    }) + "\n", encoding="utf-8")
    _write_jsonl(
        parent,
        {"type": "user", "sessionId": root_id, "parentUuid": None, "cwd": str(project),
         "message": {"content": "parent transcript needle"}},
        {"type": "assistant", "sessionId": root_id, "parentUuid": None, "cwd": str(project),
         "message": {"content": [{"type": "tool_use", "name": "Bash", "id": "call-1",
                                    "input": {"command": "scripts/controller/codex-impl.sh brief.md run-123"}}]}},
    )
    subagents = store / root_id / "subagents"
    child = subagents / f"agent-{agent_id}.jsonl"
    _write_jsonl(
        child,
        {"type": "user", "sessionId": agent_id, "parentUuid": "previous-message",
         "cwd": str(project),
         "message": {"content": "subagent transcript needle"}},
    )
    (subagents / f"agent-{agent_id}.meta.json").write_text(json.dumps({
        "parentAgentId": root_id, "spawnDepth": 1,
        "agentType": "explore", "description": "child investigation",
    }), encoding="utf-8")
    extra_dir = tmp_path / "evidence"
    extra_dir.mkdir()
    (extra_dir / "report.md").write_text("persisted report needle\n", encoding="utf-8")

    results = search.search_record_hits(
        "needle", scopes=("family", "extra"), session_ref=str(parent),
        extra_paths=(extra_dir,), index_path=tmp_path / "index.db",
    )

    assert {(hit.client, hit.session_id, hit.source_kind) for hit in results} == {
        ("claude", root_id, "claude-transcript"),
        ("claude", agent_id, "claude-transcript"),
        ("controller", "run-123", "controller-run-log"),
        ("extra", str(extra_dir / "report.md"), "extra-text"),
    }
    child_hit = next(hit for hit in results if hit.subagent_id == agent_id)
    assert child_hit.parent_session_id == root_id
    assert child_hit.parent_session_id != "previous-message"
    assert child_hit.source == str(child.resolve())
    assert results.counts_by_source_kind == {
        "claude-transcript": 2, "controller-run-log": 1, "extra-text": 1,
    }
    assert sum(results.counts_by_role.values()) == 4
    assert sum(results.counts_by_record_type.values()) == 4

    parent_metadata = search.search_record_hits(
        root_id, scopes=("family",), session_ref=str(parent),
        index_path=tmp_path / "index.db",
    )
    assert any(
        hit.session_id == root_id and "session_id" in hit.matched_fields
        for hit in parent_metadata
    )

    child_metadata = search.search_record_hits(
        "investigation", scopes=("family",), session_ref=str(parent),
        index_path=tmp_path / "index.db",
    )
    assert any(
        hit.session_id == agent_id and hit.subagent_id == agent_id
        and "description" in hit.matched_fields
        and "child investigation" in hit.text
        for hit in child_metadata
    )


def test_record_hit_search_matches_tool_call_id_on_conversation_records(home, tmp_path):
    project = tmp_path / "workspace"
    project.mkdir()
    root_id = "12345678-1234-1234-1234-123456789abc"
    source = home / ".claude" / "projects" / "-workspace" / f"{root_id}.jsonl"
    _write_jsonl(
        source,
        {"type": "user", "sessionId": root_id, "parentUuid": None,
         "cwd": str(project), "message": {"content": "run the command"}},
        {"type": "assistant", "sessionId": root_id, "parentUuid": None,
         "cwd": str(project), "message": {"content": [{
             "type": "tool_use", "name": "Bash", "id": "call-42",
             "input": {"command": "echo hello"},
         }]}},
    )

    results = search.search_record_hits(
        "call-42", scopes=("family",), session_ref=str(source), literal=True,
        index_path=tmp_path / "index.db",
    )

    hit = next(hit for hit in results if hit.record_type == "tool_input")
    assert hit.matched_fields == ("tool_call_id",)
    assert "tool_call_id: call-42" in hit.text
    assert "echo hello" not in hit.text


def test_record_hit_project_scope_does_not_leak_other_opencode_sessions(
    tmp_path, monkeypatch,
):
    from nyxloom.session_extract import locate

    selected_project = tmp_path / "selected-project"
    other_project = tmp_path / "other-project"
    selected_project.mkdir()
    other_project.mkdir()
    database = tmp_path / "opencode.db"
    connection = sqlite3.connect(database)
    connection.executescript(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, agent TEXT, "
        "time_created INTEGER, time_updated INTEGER, directory TEXT);"
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, "
        "time_updated INTEGER, data TEXT);"
        "CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, "
        "time_created INTEGER, time_updated INTEGER, data TEXT);"
    )
    sessions = (
        ("ses_selected", selected_project), ("ses_other", other_project),
    )
    for session_id, directory in sessions:
        connection.execute(
            "INSERT INTO session VALUES (?,NULL,?,NULL,1,2,?)",
            (session_id, session_id, str(directory)),
        )
        message_id = f"message-{session_id}"
        connection.execute(
            "INSERT INTO message VALUES (?,?,1,2,?)",
            (message_id, session_id, json.dumps({"role": "user"})),
        )
        connection.execute(
            "INSERT INTO part VALUES (?,?,?,1,2,?)",
            (f"part-{session_id}", message_id, session_id,
             json.dumps({"type": "text", "text": "shared target phrase"})),
        )
    connection.commit()
    connection.close()
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [database])

    results = search.search_record_hits(
        "target", scopes=("project",), project_dir=selected_project,
        client="opencode", index_path=tmp_path / "index.db",
    )

    assert [(hit.session_id, hit.project) for hit in results] == [
        ("ses_selected", str(selected_project)),
    ]


def test_cmd_search_without_a_progress_renderer_keeps_search_options(
    monkeypatch, capsys, tmp_path,
):
    from nyxloom.cli import cmd_search

    calls = []
    result = search.SearchResult("codex", "id", "/tmp/rollout.jsonl", None, ("qcow",), 1.0)
    monkeypatch.setattr(
        search,
        "search_sessions",
        lambda query, **kwargs: calls.append((query, kwargs)) or search.SearchResults(
            [result], searched_clients=("codex",),
        ),
    )
    args = SimpleNamespace(
        words=["debian", "qcow"], client=["codex"], sort_by="best",
        source_root=[str(tmp_path)], word_match="all", term_match="prefix",
        runtime=None,
    )

    assert cmd_search(args) == 0
    from nyxloom.harness_index import default_index_path

    assert calls == [(
        "debian qcow",
        {
            "client": ["codex"], "sort_by": "best", "source_roots": [str(tmp_path)],
            "word_match": "all", "term_match": "prefix", "fast": False,
            "include_current": False, "index_path": default_index_path(),
            "reindex": False, "role": "user", "phrase": None,
                "include_synthetic": False, "include_subagents": False,
                "on_date": None, "from_date": None, "to_date": None,
                "date_order": None, "active_on": None, "explain": False,
                "progress": None,
        },
    )]
    assert "id" in capsys.readouterr().out


def test_cmd_search_partial_exit_keeps_hits_and_reports_skipped_store(
    monkeypatch, capsys,
):
    from nyxloom.cli import cmd_search

    result = search.SearchResults(
        [search.SearchResult("codex", "hit-id", "/store/session.jsonl", None, ("needle",), 1.0)],
        skipped=(search.SkippedStore("claude", "permission\n\u202e denied"),),
        searched_clients=("codex",),
    )
    monkeypatch.setattr(search, "search_sessions", lambda *_args, **_kwargs: result)
    args = SimpleNamespace(
        words=["needle"], client=None, sort_by="best", source_root=None,
        word_match="any", term_match="exact", fast=False, include_current=False,
        runtime=None,
    )

    assert cmd_search(args) == search.SEARCH_PARTIAL_EXIT
    output = capsys.readouterr()
    assert "hit-id" in output.out
    assert "1 session matched" in output.out
    assert "searched stores: codex" in output.out
    assert "skipped stores: claude" in output.out
    assert "skipped claude: permission � denied" in output.err
    assert "\u202e" not in output.err


def test_cmd_search_scope_diagnostics_do_not_mark_a_searched_store_skipped(
    monkeypatch, capsys,
):
    from nyxloom.cli import cmd_search

    diagnostic = search.ScopeDiagnostic(
        client="pi", code="missing_member_cwd", path="/sessions/pi.jsonl",
        disposition="partial", detail="member cwd is absent",
    )
    hit = search.RecordSearchHit(
        client="pi", session_id="pi-session", source="/sessions/pi.jsonl",
        source_kind="pi-transcript", timestamp=None, project="/repo",
        parent_session_id=None, subagent_id=None, role="operator",
        record_type="operator_text", text="needle", matched_fields=("text",),
    )
    result = search.RecordSearchResults(
        [hit], scope_diagnostics=(diagnostic,), searched_clients=("pi",),
        counts_by_source_kind={"pi-transcript": 1},
        counts_by_role={"operator": 1}, counts_by_record_type={"operator_text": 1},
    )
    monkeypatch.setattr("nyxloom.cli._save_empty_search_handle_state", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(search, "search_record_hits", lambda *_args, **_kwargs: result)
    args = SimpleNamespace(
        words=["needle"], view="hits", scope=("project",), project_dir="/repo",
        session_ref=None, extra=(), client=None, source_root=None, sort_by="best",
        word_match="any", term_match="exact", fast=False, include_current=False,
        role="any",
        record_type=(), context=0, literal=False, case_sensitive=False,
        include_synthetic=False, runtime=None, json=True, all=False,
    )

    assert cmd_search(args) == search.SEARCH_PARTIAL_EXIT
    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert payload["complete"] is False
    assert payload["skipped_stores"] == []
    assert payload["scope_diagnostics"] == [
        {
            "client": "pi", "code": "missing_member_cwd",
            "path": "/sessions/pi.jsonl", "disposition": "partial",
            "detail": "member cwd is absent",
        },
    ]
    assert "scope partial pi missing_member_cwd" in output.err


def test_cmd_search_fails_when_no_store_was_searchable(monkeypatch, capsys):
    from nyxloom.cli import cmd_search

    results = search.SearchResults(
        skipped=(
            search.SkippedStore("claude", "permission denied"),
            search.SkippedStore("codex", "store missing"),
        ),
    )
    monkeypatch.setattr(search, "search_sessions", lambda *_args, **_kwargs: results)
    args = SimpleNamespace(
        words=["needle"], client=None, sort_by="best", source_root=None,
        word_match="any", term_match="exact", fast=False, include_current=False,
        runtime=None,
    )

    assert cmd_search(args) == 1
    output = capsys.readouterr()
    assert "0 sessions matched" in output.out
    assert "searched stores: none" in output.out
    assert "skipped stores: claude, codex" in output.out
    assert "no session stores could be searched" in output.err


def test_cmd_search_finishes_progress_inside_its_context(monkeypatch):
    from nyxloom.cli import cmd_search

    events = []

    class Progress:
        active = False

        def __enter__(self):
            self.active = True
            return self

        def __exit__(self, *_args):
            self.active = False

        def update(self, message, **kwargs):
            events.append(("update", message, self.active))

        def finish(self, message):
            events.append(("finish", message, self.active))

    progress = Progress()
    monkeypatch.setattr(
        search, "search_sessions",
        lambda *_args, **_kwargs: search.SearchResults(searched_clients=("codex",)),
    )
    args = SimpleNamespace(
        words=["qcow"], client=None, sort_by="best", source_root=None,
        word_match="any", term_match="exact",
        runtime=SimpleNamespace(progress=lambda: progress),
    )
    assert cmd_search(args) == 0
    assert events[-1] == ("finish", "Session search complete", True)


def test_explicit_root_validation_covers_empty_special_and_unreadable_paths(
    tmp_path, monkeypatch,
):
    fifo = tmp_path / "pipe"
    os.mkfifo(fifo)
    with pytest.raises(search.SearchError, match="not a regular file or directory"):
        search._source_roots((fifo,))
    with pytest.raises(search.SearchError, match="at least one --source-root"):
        search._source_roots(())

    regular = tmp_path / "ordinary.txt"
    regular.write_text("not a store", encoding="utf-8")
    assert search._directory_roots((regular,), "codex", required=False) == ()
    with pytest.raises(search.SearchError, match="codex requires at least one directory"):
        search._directory_roots((regular,), "codex", required=True)

    original_stat = Path.stat

    def fail_root_stat(path, *args, **kwargs):
        if path == regular:
            raise PermissionError("forced explicit-root failure")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_root_stat)
    with pytest.raises(search.SearchError, match="could not inspect explicit source root"):
        search._directory_roots((regular,), "codex", required=False)
    with pytest.raises(search.SearchError, match="could not inspect explicit source root"):
        search._opencode_stores((regular,))


def test_explicit_opencode_roots_accept_db_files_and_directories_only(tmp_path):
    database = tmp_path / "opencode.db"
    database.touch()
    unrelated_file = tmp_path / "notes.txt"
    unrelated_file.write_text("ignore", encoding="utf-8")
    directory = tmp_path / "store-dir"
    directory.mkdir()

    assert search._opencode_stores((database, unrelated_file, directory)) == (
        database, directory / "opencode.db",
    )
    assert search._store_sessions(
        "claude", source_roots=(unrelated_file,), require_compatible_roots=False,
    ) == []
    assert search._store_sessions(
        "codex", source_roots=(unrelated_file,), require_compatible_roots=False,
    ) == []

    fifo = tmp_path / "not-a-store-type"
    os.mkfifo(fifo)
    assert search._opencode_stores((fifo,)) == ()


def test_claude_default_root_type_missing_and_stat_errors(tmp_path, monkeypatch):
    regular = tmp_path / "not-a-directory"
    regular.write_text("x", encoding="utf-8")
    monkeypatch.setattr(search, "_claude_projects_root", lambda: regular)
    assert search._store_sessions("claude") == []

    missing = tmp_path / "missing"
    monkeypatch.setattr(search, "_claude_projects_root", lambda: missing)
    assert search._store_sessions("claude") == []

    original_stat = Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == missing:
            raise PermissionError("forced Claude root failure")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    with pytest.raises(search.SearchError, match="could not inspect Claude Code session root"):
        search._store_sessions("claude")


def test_claude_progress_reports_discovery_and_file_walk(tmp_path):
    root = tmp_path / "projects"
    _write_jsonl(
        root / "project" / "session.jsonl",
        {"sessionId": "session", "parentUuid": None, "content": "needle"},
    )
    progress = []
    assert search._store_sessions(
        "claude", source_roots=(root,), progress=lambda *event: progress.append(event),
    )
    assert any("Discovering Claude Code sessions" in event[0] for event in progress)
    assert any("Walking" in event[0] for event in progress)


def test_walk_progress_and_physical_directory_cycle_are_deduplicated(tmp_path, monkeypatch):
    root = tmp_path / "root"
    nested = root / "nested"
    nested.mkdir(parents=True)
    for index in range(501):
        (root / f"{index}.txt").touch()
    progress = []
    assert len(list(search._walk_files(root, progress=lambda *event: progress.append(event)))) == 501
    assert sum("Walking" in event[0] for event in progress) == 2

    normal_identity = search._path_identity

    def alias_root_and_nested(path):
        if path in (root, nested):
            return (101, 202)
        return normal_identity(path)

    monkeypatch.setattr(search, "_path_identity", alias_root_and_nested)
    assert len(list(search._walk_files(root))) == 501


def test_claude_transcript_aliases_deduplicate_by_canonical_path_without_inode(
    tmp_path, monkeypatch,
):
    root = tmp_path / "projects"
    original = _write_jsonl(
        root / "project" / "session.jsonl",
        {"sessionId": "session", "parentUuid": None},
    )
    alias = original.with_name("000-alias.jsonl")
    alias.symlink_to(original)
    monkeypatch.setattr(search, "_path_identity", lambda _path: None)
    found = search._claude_sessions(root)
    assert [(row.session_id, row.source) for row in found] == [
        ("session", str(original.resolve())),
    ]


def test_codex_search_skips_non_directory_roots_and_deduplicates_aliases(
    tmp_path, monkeypatch,
):
    regular = tmp_path / "regular"
    regular.touch()
    assert search._codex_sessions((regular,)) == []

    root = tmp_path / "sessions"
    transcript = _write_jsonl(
        root / "rollout-session.jsonl",
        {"type": "session_meta", "payload": {
            "id": "stable-id", "session_id": "thread", "cli_version": "1",
        }},
    )
    file_alias = root / "rollout-alias.jsonl"
    file_alias.symlink_to(transcript)
    root_alias = tmp_path / "sessions-alias"
    root_alias.symlink_to(root, target_is_directory=True)
    dedupe = search._dedupe_paths
    monkeypatch.setattr(search, "_dedupe_paths", lambda paths: tuple(paths))
    monkeypatch.setattr(search, "_codex_sessions_roots", lambda: (root, root_alias))
    found = search._codex_sessions((root, root_alias))
    assert len(found) == 1
    assert found[0].session_id == "stable-id"
    monkeypatch.setattr(search, "_dedupe_paths", dedupe)


def test_codex_discovery_root_stat_errors_and_missing_identity_fallback(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    path = _write_jsonl(
        root / "rollout-session.jsonl",
        {"type": "session_meta", "payload": {
            "session_id": "thread", "cli_version": "1",
        }},
    )
    original_identity = search._path_identity

    def no_identity(candidate):
        if candidate == path or candidate == root:
            return None
        return original_identity(candidate)

    monkeypatch.setattr(search, "_path_identity", no_identity)
    found = search._codex_sessions((root,))
    assert found == [search._DiscoveredSession("codex", str(path), str(path))]

    def roots_without_identity(paths):
        return tuple(paths)

    monkeypatch.setattr(search, "_dedupe_paths", roots_without_identity)
    original_stat = Path.stat

    def fail_stat(candidate, *args, **kwargs):
        if candidate == root:
            raise PermissionError("forced Codex root failure")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    with pytest.raises(search.SearchError, match="could not inspect Codex session root"):
        search._codex_sessions((root,))


def test_codex_metadata_uses_source_path_when_session_id_is_missing(tmp_path):
    root = tmp_path / "sessions"
    path = _write_jsonl(
        root / "rollout-without-id.jsonl",
        {"type": "session_meta", "payload": {
            "session_id": "thread", "cli_version": "1",
        }},
    )
    assert search._codex_sessions((root,)) == [
        search._DiscoveredSession("codex", str(path), str(path)),
    ]


def test_unique_physical_paths_keeps_missing_lexical_paths_and_refuses_stat_errors(
    tmp_path, monkeypatch,
):
    missing = tmp_path / "missing.jsonl"
    from nyxloom.session_extract import locate

    assert locate._unique_physical_paths([missing, missing]) == [missing]

    original_stat = Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == missing:
            raise PermissionError("forced physical-path failure")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    with pytest.raises(LocateError, match="could not inspect.*missing.jsonl"):
        locate._unique_physical_paths([missing])


def test_non_ascii_query_uses_the_python_streaming_fallback(tmp_path, monkeypatch):
    path = tmp_path / "unicode.jsonl"
    path.write_text(json.dumps({"content": "café"}, ensure_ascii=False) + "\n", encoding="utf-8")
    terms = ("café",)
    assert search._query_text_pattern(terms, "exact") is None
    assert search._query_bytes_pattern(terms, "exact") is None
    assert search._candidate_bytes_pattern(terms, "exact") is None
    assert search._raw_bytes_may_match(b"no literal query here", terms, "exact")
    assert search._filtered_jsonl_counts(path, terms, "exact") is None
    assert search._jsonl_content(path, terms)[0] == Counter({"café": 1})


def test_filtered_jsonl_handles_empty_invalid_incomplete_and_large_progress_files(
    tmp_path, monkeypatch,
):
    path = tmp_path / "records.jsonl"
    path.touch()
    assert search._filtered_jsonl_counts(path, ("qcow",), "exact") == Counter()

    path.write_bytes(b"qcow\n" + b'{"content":"qcow"}')
    progress = []
    assert search._filtered_jsonl_counts(
        path, ("qcow",), "exact", progress=lambda *event: progress.append(event),
    ) == Counter(qcow=1)

    monkeypatch.setattr(search, "_JSONL_CHUNK_SIZE", 16)
    path.write_bytes(b'{"content":"qcow' + b' and more"}\n')
    assert search._filtered_jsonl_counts(path, ("qcow",), "exact") == Counter(qcow=1)
    path.write_bytes(b'{"content":"qcow"}')
    assert search._filtered_jsonl_counts(path, ("qcow",), "exact") == Counter(qcow=1)

    path.write_bytes(
        b'{"content":"qcow"}\n' * 4096
    )
    progress.clear()
    assert search._filtered_jsonl_counts(
        path, ("qcow",), "exact", progress=lambda *event: progress.append(event),
    ) == Counter(qcow=2_000)
    assert any("candidate records" in event[0] for event in progress)

    monkeypatch.setattr(search, "_PROGRESS_FILE_THRESHOLD", 8)
    monkeypatch.setattr(search, "_PROGRESS_BYTE_STEP", 8)
    path.write_bytes(b"ordinary text without the query\n" * 8)
    progress.clear()
    assert search._filtered_jsonl_counts(
        path, ("qcow",), "exact", progress=lambda *event: progress.append(event),
    ) == Counter()
    assert len(progress) >= 2

    path.unlink()
    path.mkdir()
    with pytest.raises(search.SearchError, match="could not scan session transcript"):
        search._filtered_jsonl_counts(path, ("qcow",), "exact")


def test_filtered_jsonl_retries_candidate_matches_in_incomplete_chunks(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "_JSONL_CHUNK_SIZE", 16)
    path = tmp_path / "incomplete.jsonl"
    path.write_bytes(b'{"content":"qcow and more"}\n')
    assert search._filtered_jsonl_counts(path, ("qcow",), "exact") == Counter(qcow=1)


def test_ripgrep_candidate_process_handles_unavailable_startup_bad_output_and_exit_status(
    tmp_path, monkeypatch,
):
    path = tmp_path / "session.jsonl"
    monkeypatch.setattr(search.shutil, "which", lambda _name: None)
    assert search._ripgrep_jsonl_counts((path,), ("qcow",), "exact", client="codex") is None
    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    assert search._ripgrep_jsonl_counts((path,), ("café",), "exact", client="codex") is None

    def fail_start(*_args, **_kwargs):
        raise OSError("forced rg startup failure")

    monkeypatch.setattr(search.subprocess, "Popen", fail_start)
    with pytest.raises(search.SearchError, match="could not start ripgrep"):
        search._ripgrep_jsonl_counts((path,), ("qcow",), "exact", client="codex")

    class Process:
        def __init__(self, output=b"", code=0, running=False):
            self.stdout = io.BytesIO(output)
            self.code = code
            self.running = running
            self.terminated = False
            self.waited = False

        def poll(self):
            return None if self.running and not self.terminated else self.code

        def terminate(self):
            self.terminated = True

        def wait(self):
            self.waited = True
            return self.code

    process = Process(b"malformed output", running=True)
    monkeypatch.setattr(search.subprocess, "Popen", lambda *_args, **_kwargs: process)
    with pytest.raises(search.SearchError, match="malformed candidate"):
        search._ripgrep_jsonl_counts((path,), ("qcow",), "exact", client="codex")
    assert process.terminated and process.waited and process.stdout.closed

    process = Process(code=1)
    monkeypatch.setattr(search.subprocess, "Popen", lambda *_args, **_kwargs: process)
    assert search._ripgrep_jsonl_counts((path,), ("qcow",), "exact", client="codex") == {}

    def fail_exit(args, **kwargs):
        kwargs["stderr"].write(b"rg rejected input")
        return Process(code=2)

    monkeypatch.setattr(search.subprocess, "Popen", fail_exit)
    with pytest.raises(search.SearchError, match="rg rejected input"):
        search._ripgrep_jsonl_counts((path,), ("qcow",), "exact", client="codex")


def test_ripgrep_candidate_stream_skips_nonmatching_and_bad_records_and_reports_progress(
    tmp_path, monkeypatch,
):
    path = tmp_path / "session.jsonl"
    rows = [
        os.fsencode(path) + b"\0" + b"ordinary caf\xc3\xa9\n",
        os.fsencode(path) + b"\0" + b"qcow not-json\n",
    ]
    rows.extend(
        os.fsencode(path) + b"\0" + b'{"content":"qcow"}\n'
        for _ in range(4096)
    )

    class Process:
        def __init__(self, output):
            self.stdout = io.BytesIO(output)

        def poll(self):
            return 0

        def wait(self):
            return 0

        def terminate(self):
            pytest.fail("a completed ripgrep process should not be terminated")

    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(
        search.subprocess, "Popen", lambda *_args, **_kwargs: Process(b"".join(rows)),
    )
    progress = []
    result = search._ripgrep_jsonl_counts(
        (path,), ("qcow",), "exact", client="codex",
        progress=lambda *event: progress.append(event),
    )
    assert result == {
        str(path): Counter(qcow=2_000),
    }
    assert any("candidate records" in event[0] for event in progress)


def test_ripgrep_batches_paths_by_argument_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "_RG_ARGV_PATH_BUDGET", 10)
    paths = tuple(tmp_path / f"{index}.jsonl" for index in range(3))
    batches = tuple(search._ripgrep_path_batches(paths))
    assert batches == tuple((path,) for path in paths)


def test_jsonl_fallback_counts_unicode_and_reports_full_scan_progress(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr(search, "_candidate_bytes_pattern", lambda *_args: None)
    path = tmp_path / "unicode.jsonl"
    path.write_text(
        json.dumps({"content": "café"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    counts, activity = search._jsonl_content(path, ("café",))
    assert counts == Counter({"café": 1})
    assert activity is None

    path.write_text("{}\n" * 4096, encoding="utf-8")
    progress = []
    search._jsonl_content(
        path, progress=lambda *event: progress.append(event),
    )
    assert any("4,096 records" in event[0] for event in progress)


def test_jsonl_last_activity_reads_unterminated_records_and_reports_long_scans(
    tmp_path, monkeypatch,
):
    path = tmp_path / "activity.jsonl"
    path.write_text('{"timestamp":"2026-01-01"}', encoding="utf-8")
    assert search._jsonl_last_activity(path) == "2026-01-01"
    path.write_text('{}\n{"timestamp":"2026-01-02"}\n', encoding="utf-8")
    assert search._jsonl_last_activity(path) == "2026-01-02"
    path.write_text('{"timestamp": invalid}', encoding="utf-8")
    assert search._jsonl_last_activity(path) is None
    path.write_text("", encoding="utf-8")
    assert search._jsonl_last_activity(path) is None

    monkeypatch.setattr(search, "_PROGRESS_BYTE_STEP", 1024 * 1024)
    with path.open("wb") as output:
        output.truncate(2 * 1024 * 1024)
    progress = []
    assert search._jsonl_last_activity(
        path, progress=lambda *event: progress.append(event),
    ) is None
    assert progress

    path.unlink()
    path.mkdir()
    with pytest.raises(search.SearchError, match="could not read session activity"):
        search._jsonl_last_activity(path)


def test_jsonl_last_activity_handles_a_large_unterminated_record_across_chunks(
    tmp_path, monkeypatch,
):
    path = tmp_path / "large-final-record.jsonl"
    monkeypatch.setattr(search, "_ACTIVITY_CHUNK_SIZE", 128)
    path.write_text(
        '{"timestamp":"2026-01-01"}\n'
        + json.dumps({"timestamp": "2026-01-02", "content": "x" * 32_000}),
        encoding="utf-8",
    )

    assert search._jsonl_last_activity(path) == "2026-01-02"


def test_opencode_targeted_counts_skip_raw_misses_and_report_large_result_sets(tmp_path):
    messages = tuple(
        (f"m{index}", "s", json.dumps({"content": "ordinary text"}))
        for index in range(4999)
    ) + (("hit", "s", json.dumps({"content": "qcow qcow2"})),)
    database = _opencode_db(tmp_path / "opencode.db", messages=messages)
    progress = []
    counts = search._opencode_term_counts(
        database, ("qcow",), progress=lambda *event: progress.append(event),
    )
    assert counts == {"s": Counter(qcow=1)}
    assert any("5,000 records" in event[0] for event in progress)


def test_opencode_counts_and_filters_search_pair_independent_of_row_order(tmp_path):
    command = {
        "type": "tool", "callID": "call-10", "tool": "bash", "state": {
            "status": "completed",
            "input": {"command": "nyxloom-harness search debian rollback"},
            "output": "debian rollback result",
        },
    }
    result = {"type": "tool_result", "callID": "call-10",
              "content": "debian rollback result"}
    older_command = {
        "type": "tool", "callID": "call-older", "tool": "bash", "state": {
            "status": "completed",
            "input": {"command": "nyxloom-harness search debian rollback"},
            "output": "debian rollback result",
        },
    }
    older_result = {"type": "tool_result", "callID": "call-older",
                    "content": "debian rollback result"}
    records = (
        ("result", "s", json.dumps({"content": [result]})),
        ("call", "s", json.dumps({"content": [command]})),
        ("real", "s", json.dumps({"content": "debian discussion"})),
        ("older-result", "older", json.dumps({"content": [older_result]})),
        ("old-call", "older", json.dumps({"content": [older_command]})),
        ("older-real", "older", json.dumps({"content": "debian rollback discussion"})),
        ("unfiltered", "unfiltered", json.dumps({"content": "ordinary text"})),
        ("malformed", "s", "{ malformed nyxloom-harness search"),
    )
    database = _opencode_db(
        tmp_path / "opencode.db",
        messages=records,
        parts=(
            ("p1", "call", "s", json.dumps(command)),
            ("p2", "old-call", "older", json.dumps(older_command)),
            ("p3", "unfiltered", "unfiltered", json.dumps({"command": "nyxloom-harness other"})),
            ("p4", "real", "s", json.dumps({"content": "rollback"})),
            ("p5", "real", "s", json.dumps({"content": "debian"})),
        ),
    )
    state = search._SearchRecordFilter(("debian", "rollback"), set())
    older_state = search._SearchRecordFilter(("debian", "rollback"), set())
    record_counts = {}
    counts = search._opencode_term_counts(
        database, ("debian", "rollback"),
        search_filters={"s": state, "older": older_state},
        record_counts=record_counts,
    )
    assert counts == {
        "s": Counter(debian=1, rollback=1),
        "older": Counter(debian=1, rollback=1),
    }
    assert record_counts == {"s": 4, "older": 3, "unfiltered": 1}
    assert state.current_invocation_seen
    assert older_state.current_invocation_seen

    whole_counts = search._opencode_term_counts(database)
    assert whole_counts["s"]


def test_documents_fallback_and_ripgrep_identity_failures(tmp_path, monkeypatch):
    path = _write_jsonl(tmp_path / "rollout.jsonl", {"content": "needle"})
    session = search._DiscoveredSession("codex", "id", str(path))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    monkeypatch.setattr(search, "_ripgrep_jsonl_counts", lambda *_args, **_kwargs: None)
    assert search._documents("codex", ("needle",))[0].term_counts == Counter(needle=1)

    original_identity = search._path_identity

    def no_identity(candidate):
        if candidate == path:
            return None
        return original_identity(candidate)

    monkeypatch.setattr(search, "_path_identity", no_identity)
    monkeypatch.setattr(search, "_jsonl_content", lambda *_args, **_kwargs: (Counter(), None))
    assert search._documents("codex", ("needle",)) == []

    monkeypatch.setattr(search, "_path_identity", original_identity)
    monkeypatch.setattr(
        search, "_ripgrep_jsonl_counts",
        lambda *_args, **_kwargs: {str(path.resolve()): Counter(needle=1)},
    )
    monkeypatch.setattr(search, "_jsonl_last_activity", lambda *_args, **_kwargs: None)
    assert search._documents("codex", ("needle",))[0].term_counts == Counter(needle=1)

    monkeypatch.setattr(
        search, "_ripgrep_jsonl_counts",
        lambda *_args, **_kwargs: {str(tmp_path / "missing.jsonl"): Counter(needle=1)},
    )
    stale_scan_result = search._documents("codex", ("needle",))
    assert len(stale_scan_result) == 1
    assert stale_scan_result[0].term_counts == Counter()

    monkeypatch.setattr(
        search, "_ripgrep_jsonl_counts",
        lambda *_args, **_kwargs: {str(tmp_path / "unexpected.jsonl"): Counter(needle=1)},
    )
    unexpected = tmp_path / "unexpected.jsonl"
    unexpected.touch()
    with pytest.raises(search.SearchError, match="unexpected codex transcript"):
        search._documents("codex", ("needle",))


def test_documents_resolves_scanner_aliases_and_serializes_progress_callbacks(
    tmp_path, monkeypatch,
):
    path = _write_jsonl(tmp_path / "rollout.jsonl", {"content": "needle"})
    alias = tmp_path / "alias.jsonl"
    alias.symlink_to(path)
    session = search._DiscoveredSession("codex", "id", str(path))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    calls = []

    def record_counts(paths, *, client, progress):
        assert paths == (path,)
        assert client == "codex"
        progress("record scan", 1, 1)
        return {str(alias): 4}

    def term_counts(paths, terms, term_match, *, client, progress, search_filters):
        assert terms == ("needle",)
        assert term_match == "exact"
        assert client == "codex"
        assert search_filters
        progress("candidate scan", 1, 1)
        return {str(alias): Counter(needle=1)}

    monkeypatch.setattr(search, "_ripgrep_record_counts", record_counts)
    monkeypatch.setattr(search, "_ripgrep_jsonl_counts", term_counts)
    docs = search._documents(
        "codex", ("needle",), discovered_sessions=[session],
        progress=lambda *event: calls.append(event),
    )

    assert docs[0].record_count == 4
    assert docs[0].term_counts == Counter(needle=1)
    assert {event[0] for event in calls} >= {"record scan", "candidate scan"}


def test_documents_ignores_a_stale_scanner_alias(tmp_path, monkeypatch):
    path = _write_jsonl(tmp_path / "rollout.jsonl", {"content": "needle"})
    alias = tmp_path / "alias.jsonl"
    alias.symlink_to(path)
    session = search._DiscoveredSession("codex", "id", str(path))
    original_identity = search._path_identity

    def identity(candidate):
        if candidate == alias:
            return None
        return original_identity(candidate)

    monkeypatch.setattr(search, "_path_identity", identity)
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    monkeypatch.setattr(
        search, "_ripgrep_record_counts",
        lambda *_args, **_kwargs: {str(alias): 1},
    )
    documents = search._documents("codex", ("needle",), discovered_sessions=[session])
    assert len(documents) == 1
    assert documents[0].record_count == 0


def test_documents_drops_a_wanted_transcript_that_disappears_after_scanning(
    tmp_path, monkeypatch,
):
    path = _write_jsonl(tmp_path / "rollout.jsonl", {"content": "needle"})
    session = search._DiscoveredSession("codex", "id", str(path))
    original_identity = search._path_identity
    calls = 0

    def disappears_after_discovery(candidate):
        nonlocal calls
        if candidate == path:
            calls += 1
            if calls > 1:
                return None
        return original_identity(candidate)

    monkeypatch.setattr(search, "_path_identity", disappears_after_discovery)
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    monkeypatch.setattr(
        search, "_ripgrep_record_counts", lambda *_args, **_kwargs: {str(path): 1},
    )
    monkeypatch.setattr(
        search, "_ripgrep_jsonl_counts",
        lambda *_args, **_kwargs: {str(path): Counter(needle=1)},
    )
    assert search._documents("codex", ("needle",), discovered_sessions=[session]) == []


def test_documents_retries_ripgrep_after_a_transcript_disappears(
    tmp_path, monkeypatch,
):
    kept = _write_jsonl(tmp_path / "kept.jsonl", {"content": "needle"})
    removed = _write_jsonl(tmp_path / "removed.jsonl", {"content": "needle"})
    sessions = [
        search._DiscoveredSession("codex", "kept", str(kept)),
        search._DiscoveredSession("codex", "removed", str(removed)),
    ]
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: sessions)
    record_scans = []

    def scan_records(paths, *, client, progress):
        record_scans.append(paths)
        if len(record_scans) == 1:
            removed.unlink()
            raise search.SearchError("transcript disappeared during record scan")
        return {str(path): 1 for path in paths}

    monkeypatch.setattr(search, "_ripgrep_record_counts", scan_records)
    monkeypatch.setattr(
        search,
        "_ripgrep_jsonl_counts",
        lambda paths, *_args, **_kwargs: {
            str(path): Counter(needle=1) for path in paths if path.exists()
        },
    )
    monkeypatch.setattr(search, "_jsonl_last_activity", lambda *_args, **_kwargs: None)

    documents = search._documents("codex", ("needle",), discovered_sessions=sessions)

    assert record_scans == [(kept, removed), (kept,)]
    assert [(document.session_id, document.term_counts) for document in documents] == [
        ("kept", Counter(needle=1)),
    ]


def test_documents_retries_term_counts_after_a_transcript_disappears(
    tmp_path, monkeypatch,
):
    kept = _write_jsonl(tmp_path / "kept.jsonl", {"content": "needle"})
    removed = _write_jsonl(tmp_path / "removed.jsonl", {"content": "needle"})
    sessions = [
        search._DiscoveredSession("codex", "kept", str(kept)),
        search._DiscoveredSession("codex", "removed", str(removed)),
    ]
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: sessions)
    monkeypatch.setattr(
        search,
        "_ripgrep_record_counts",
        lambda paths, **_kwargs: {str(path): 1 for path in paths if path.exists()},
    )
    term_scans = []

    def scan_terms(paths, *_args, **_kwargs):
        term_scans.append(paths)
        if len(term_scans) == 1:
            removed.unlink()
            raise search.SearchError("transcript disappeared during term scan")
        return {str(path): Counter(needle=1) for path in paths}

    monkeypatch.setattr(search, "_ripgrep_jsonl_counts", scan_terms)
    monkeypatch.setattr(search, "_jsonl_last_activity", lambda *_args, **_kwargs: None)

    documents = search._documents("codex", ("needle",), discovered_sessions=sessions)

    assert term_scans == [(kept, removed), (kept,)]
    assert [(document.session_id, document.term_counts) for document in documents] == [
        ("kept", Counter(needle=1)),
    ]


@pytest.mark.parametrize("failed_scan", ["record-count", "term-count"])
def test_documents_reraises_ripgrep_errors_when_inputs_still_exist(
    tmp_path, monkeypatch, failed_scan,
):
    path = _write_jsonl(tmp_path / "rollout.jsonl", {"content": "needle"})
    session = search._DiscoveredSession("codex", "id", str(path))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])

    def record_counts(*_args, **_kwargs):
        if failed_scan == "record-count":
            raise search.SearchError("record count scan failed")
        return {str(path): 1}

    def term_counts(*_args, **_kwargs):
        if failed_scan == "term-count":
            raise search.SearchError("term count scan failed")
        return {str(path): Counter(needle=1)}

    monkeypatch.setattr(search, "_ripgrep_record_counts", record_counts)
    monkeypatch.setattr(search, "_ripgrep_jsonl_counts", term_counts)

    expected = (
        "record count scan failed"
        if failed_scan == "record-count"
        else "term count scan failed"
    )
    with pytest.raises(search.SearchError, match=expected):
        search._documents("codex", ("needle",), discovered_sessions=[session])


def test_documents_can_skip_modified_epoch_tracking(tmp_path, monkeypatch):
    path = _write_jsonl(tmp_path / "rollout.jsonl", {"content": "needle"})
    session = search._DiscoveredSession("codex", "id", str(path))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    monkeypatch.setattr(
        search, "_ripgrep_record_counts", lambda *_args, **_kwargs: {str(path): 1},
    )
    monkeypatch.setattr(
        search, "_ripgrep_jsonl_counts",
        lambda *_args, **_kwargs: {str(path): Counter(needle=1)},
    )
    monkeypatch.setattr(search, "_jsonl_last_activity", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        search,
        "_path_modified_epoch",
        lambda *_args, **_kwargs: pytest.fail("modified epoch tracking was requested"),
    )

    documents = search._documents(
        "codex", ("needle",), track_modified_epoch=False,
        discovered_sessions=[session],
    )

    assert len(documents) == 1
    assert documents[0].modified_epoch is None


def test_documents_memoizes_activity_for_duplicate_physical_sources(tmp_path, monkeypatch):
    path = _write_jsonl(tmp_path / "rollout.jsonl", {"content": "needle"})
    sessions = [
        search._DiscoveredSession("codex", f"id-{index}", str(path))
        for index in range(25)
    ]
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: sessions)
    monkeypatch.setattr(
        search, "_ripgrep_jsonl_counts",
        lambda *_args, **_kwargs: {str(path): Counter(needle=1)},
    )
    activity_calls = []

    def activity(*_args, **_kwargs):
        activity_calls.append(True)
        return "2026-01-01"

    monkeypatch.setattr(search, "_jsonl_last_activity", activity)
    progress = []
    documents = search._documents(
        "codex", ("needle",), progress=lambda *event: progress.append(event),
    )
    assert len(documents) == 25
    assert len(activity_calls) == 1
    assert any("25/25" in event[0] for event in progress)


def test_source_root_file_errors_are_reported_without_silent_empty_results(
    tmp_path, monkeypatch,
):
    root = tmp_path / "unreadable"
    root.mkdir()
    original_stat = Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == root:
            raise PermissionError("forced root inspection failure")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    with pytest.raises(search.SearchError, match="could not inspect explicit source root"):
        search._source_roots((root,))


def test_ripgrep_candidate_stream_accepts_final_records_without_a_newline(
    tmp_path, monkeypatch,
):
    path = tmp_path / "session.jsonl"
    output = os.fsencode(path) + b'\0{"content":"qcow"}'

    class Process:
        def __init__(self):
            self.stdout = io.BytesIO(output)

        def poll(self):
            return 0

        def wait(self):
            return 0

        def terminate(self):
            pytest.fail("completed stream must not be terminated")

    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(search.subprocess, "Popen", lambda *_args, **_kwargs: Process())
    assert search._ripgrep_jsonl_counts(
        (path,), ("qcow",), "exact", client="codex",
    ) == {str(path): Counter(qcow=1)}


def test_ripgrep_stream_handles_newlines_in_paths_and_heartbeats(tmp_path, monkeypatch):
    path = tmp_path / "root with\nnewline" / "rollout.jsonl"
    output = (
        os.fsencode(path)
        + b"\0"
        + json.dumps({"content": "qcow"}).encode("utf-8")
        + b"\n"
    )

    class Process:
        def __init__(self):
            self.stdout = io.BytesIO(output)

        def poll(self):
            return 0

        def wait(self):
            return 0

        def terminate(self):
            pytest.fail("completed stream must not be terminated")

    readiness = iter((False, True, True))
    monkeypatch.setattr(search.shutil, "which", lambda _name: "/usr/bin/rg")
    monkeypatch.setattr(search.subprocess, "Popen", lambda *_args, **_kwargs: Process())
    monkeypatch.setattr(search, "_ripgrep_stdout_ready", lambda *_args: next(readiness, True))
    progress = []
    result = search._ripgrep_jsonl_counts(
        (path,), ("qcow",), "exact", client="codex",
        progress=lambda *event: progress.append(event),
    )
    assert result == {str(path): Counter(qcow=1)}
    assert any("still searching" in event[0] for event in progress)


def test_ripgrep_stdout_readiness_handles_selectable_and_memory_streams(monkeypatch):
    class Selectable:
        def fileno(self):
            return 29

    monkeypatch.setattr(search.select, "select", lambda *args: ([29], [], []))
    assert search._ripgrep_stdout_ready(Selectable(), 0.1) is True
    monkeypatch.setattr(search.select, "select", lambda *args: ([], [], []))
    assert search._ripgrep_stdout_ready(Selectable(), 0.1) is False
    assert search._ripgrep_stdout_ready(io.BytesIO(), 0.1) is True


def test_targeted_fallback_skips_raw_nonmatches_and_invalid_timestamp_records(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr(search, "_candidate_bytes_pattern", lambda *_args: None)
    path = tmp_path / "fallback.jsonl"
    path.write_text(
        '{"content":"ordinary text"}\n{"type":"needle"}\n',
        encoding="utf-8",
    )
    decodes = []
    original_loads = search.json.loads

    def track_loads(raw, *args, **kwargs):
        decodes.append(raw)
        return original_loads(raw, *args, **kwargs)

    monkeypatch.setattr(search.json, "loads", track_loads)
    counts, activity = search._jsonl_content(path, ("needle",))
    assert counts == Counter()
    assert activity is None
    assert decodes == ['{"type":"needle"}\n']

    path.write_text(
        '{}\n{"timestamp": }\n{"timestamp":12}\n',
        encoding="utf-8",
    )
    assert search._jsonl_last_activity(path) is None


def test_unicode_raw_filters_can_have_no_special_case_patterns(monkeypatch):
    monkeypatch.setattr(search, "_ripgrep_casefold_chars", lambda _terms: ())
    search._query_casefold_bytes_pattern.cache_clear()
    assert search._query_casefold_bytes_pattern(("needle",)) is None
    monkeypatch.setattr(search, "_ripgrep_escape_literals", lambda _terms: ())
    search._query_escape_bytes_pattern.cache_clear()
    assert search._query_escape_bytes_pattern(("needle",)) is None


def test_search_tool_command_uses_parsed_nested_commands_and_ignores_invalid_shapes():
    assert search._search_tool_command(None) == ""
    assert search._search_tool_command({
        "type": "tool_use", "input": "{bad json",
    }) == ""
    assert search._search_tool_command({
        "type": "tool_use", "input": '{"arguments":{"value":"ordinary"}}',
    }) == ""
    assert search._search_tool_command({
        "type": "tool_use",
        "input": '{"arguments":{"argv":["nyxloom-harness","search","needle"]}}',
    }) == "nyxloom-harness search needle"


def test_index_time_normalizers_preserve_utc_and_reject_unusable_values():
    assert search._activity_epoch(None) is None
    assert search._activity_epoch("  ") is None
    assert search._activity_epoch("not a timestamp") is None
    assert search._activity_epoch("2026-12-01T10:00:00") == search._activity_epoch(
        "2026-12-01T10:00:00Z"
    )

    assert search._index_timestamp(True) is None
    assert search._index_timestamp(1_700_000_000) == "2023-11-14T22:13:20.000Z"
    assert search._index_timestamp(1_700_000_000_000) == "2023-11-14T22:13:20.000Z"
    assert search._index_timestamp("2026-12-01T10:00:00") == "2026-12-01T10:00:00.000Z"
    assert search._index_timestamp("2026-12-01T12:00:00+02:00") == "2026-12-01T10:00:00.000Z"
    assert search._index_timestamp("not a timestamp") is None
    assert search._index_timestamp(10**100) is None
    assert search._index_timestamp([]) is None


@pytest.mark.parametrize(
    ("client", "record", "expected"),
    [
        ("claude", {"type": "user"}, "user"),
        ("claude", {"type": "assistant"}, "assistant"),
        ("claude", {"type": "user", "message": {"content": [{"type": "tool_result"}]}}, "tool"),
        ("claude", {"type": "tool_output"}, "tool"),
        ("claude", {"type": "custom-title"}, "other"),
        ("codex", {"type": "event_msg", "payload": {"type": "user_message"}}, "user"),
        ("codex", {"type": "event_msg", "payload": {"type": "agent_message"}}, "assistant"),
        ("codex", {"type": "event_msg", "payload": {"type": "tool_call"}}, "other"),
        ("codex", {"type": "event_msg", "payload": {"type": "other"}}, "other"),
        ("codex", {"type": "response_item", "payload": {"type": "message", "role": "assistant"}}, "other"),
        ("codex", {"type": "response_item", "payload": {"type": "function_call"}}, "tool"),
        ("codex", {"type": "response_item", "payload": {"type": "function_call_output"}}, "tool"),
        ("codex", {"type": "response_item", "payload": {"type": "custom_tool_call"}}, "other"),
        ("codex", {"type": "response_item", "payload": {"type": "reasoning"}}, "other"),
        ("codex", {"type": "event_msg", "payload": None}, "other"),
        ("pi", {"type": "message", "message": {"role": "user"}}, "user"),
        ("pi", {"type": "message", "message": {"role": "assistant"}}, "assistant"),
        ("pi", {"type": "message", "message": {"role": "toolResult"}}, "tool"),
        ("pi", {"type": "message", "message": {"role": "bashExecution"}}, "tool"),
        ("pi", {"type": "message", "message": {"role": "branchSummary"}}, "user"),
        ("pi", {"type": "message", "message": {"role": "compactionSummary"}}, "user"),
        ("pi", {"type": "message", "message": {"role": "custom"}}, "user"),
        ("pi", {"type": "message", "message": {"role": "unknown"}}, "other"),
        ("pi", {"type": "compaction"}, "user"),
        ("pi", {"type": "session"}, "other"),
        ("opencode", {"role": "user"}, "user"),
        ("opencode", {"role": "toolResult"}, "tool"),
        ("opencode", {"role": "system"}, "other"),
    ],
)
def test_index_role_maps_supported_client_record_shapes(client, record, expected):
    assert search._index_role(client, record) == expected


def test_index_record_extracts_client_metadata_timestamps_and_synthetic_messages():
    claude_title = search._index_record("claude", {
        "type": "custom-title", "customTitle": "Pinned title", "cwd": "/repo",
        "parent_id": "parent", "timestamp": {"created": "2026-12-01T10:00:00Z"},
    })
    assert claude_title["title"] == "Pinned title"
    assert claude_title["title_priority"] == 2
    assert claude_title["cwd"] == "/repo"
    assert claude_title["parent_id"] == "parent"
    assert claude_title["timestamp"] == "2026-12-01T10:00:00.000Z"

    ai_title = search._index_record("claude", {"type": "ai-title", "aiTitle": "Suggested"})
    assert (ai_title["title"], ai_title["title_priority"]) == ("Suggested", 1)
    opencode = search._index_record("opencode", {
        "title": "OpenCode title", "time": {"updated": 1_700_000_000_000},
    })
    assert (opencode["title"], opencode["timestamp"]) == (
        "OpenCode title", "2023-11-14T22:13:20.000Z",
    )
    codex = search._index_record("codex", {
        "type": "event_msg", "payload": {
            "title": "Codex title", "cwd": "/codex", "parent_thread_id": "root",
            "timestamp": "2026-12-01T11:00:00Z",
        },
    })
    assert (codex["title"], codex["cwd"], codex["parent_id"], codex["timestamp"]) == (
        "Codex title", "/codex", "root", "2026-12-01T11:00:00.000Z",
    )
    raw_codex_message = search._index_record("codex", {
        "type": "response_item", "payload": {
            "type": "message", "role": "assistant",
            "content": [{"type": "output_text", "text": "duplicate prose"}],
        },
    })
    assert raw_codex_message["role"] == "other"
    assert raw_codex_message["text"] == ""
    pi_summary = search._index_record("pi", {
        "type": "message", "message": {"role": "compactionSummary", "content": "shortened"},
    })
    assert pi_summary["synthetic"] is True

    for synthetic in (
        {"text": "This session is being continued from a previous conversation"},
        {"text": "Base directory for this skill: /tmp/skill"},
        {"text": "/compact now"},
        {"subtype": "compact_summary"},
        {"subtype": "compact_boundary"},
        {"type": "branch_summary"},
        {"type": "compaction_end"},
    ):
        assert search._index_record("claude", synthetic)["synthetic"] is True


@pytest.mark.parametrize(
    ("text", "order", "expected"),
    [
        ("22.02.2026", None, "2026-02-22"),
        ("02.22.2026", None, "2026-02-22"),
        ("01.02.2026", "dmy", "2026-02-01"),
        ("01.02.2026", "mdy", "2026-01-02"),
        ("01.01.2026", None, "2026-01-01"),
    ],
)
def test_date_value_parses_dotted_dates_with_explicit_or_unambiguous_order(text, order, expected):
    assert search._date_value(text, order).date().isoformat() == expected


@pytest.mark.parametrize(
    ("text", "order", "message"),
    [
        ("not-a-date", None, "invalid date"),
        ("01.02.2026", None, "ambiguous date"),
        ("13.13.2026", "dmy", "invalid date"),
        ("13.13.2026", None, "invalid date"),
        ("01.02.2026", "unknown", "--date-order unknown"),
    ],
)
def test_date_value_rejects_invalid_and_ambiguous_dates(text, order, message):
    with pytest.raises(search.SearchUsageError, match=message):
        search._date_value(text, order)


def test_date_window_rejects_conflicting_and_reversed_ranges():
    with pytest.raises(search.SearchUsageError, match="cannot be combined"):
        search._date_window(on_date="2026-12-01", from_date="2026-12-01")
    with pytest.raises(search.SearchUsageError, match="--date-order must be dmy or mdy"):
        search._date_window(on_date="2026-12-01", date_order="ymd")
    with pytest.raises(search.SearchUsageError, match="on or before"):
        search._date_window(from_date="2026-12-02", to_date="2026-12-01")


def test_search_option_validation_rejects_each_incompatible_mode_before_discovery():
    baseline = {
        "clients": ("codex",), "sort_by": "best", "word_match": "any",
        "term_match": "exact", "fast": False, "index_path": "index.db",
        "reindex": False, "role": "user", "phrase": None,
        "include_synthetic": False, "include_subagents": False,
        "on_date": None, "from_date": None, "to_date": None,
        "date_order": None, "active_on": None, "explain": False,
    }
    invalid = (
        ({"clients": ("missing",)}, "unknown client"),
        ({"sort_by": "random"}, "unknown sort order"),
        ({"word_match": "sometimes"}, "unknown word match mode"),
        ({"term_match": "contains"}, "unknown term match mode"),
        ({"role": "tool"}, "--role must be user"),
        ({"phrase": "---"}, "--phrase must contain"),
        ({"active_on": "2026-12-01", "role": "assistant"}, "cannot be combined with --role assistant"),
        ({"active_on": "2026-12-01", "on_date": "2026-12-01"}, "cannot be combined with --on"),
        ({"fast": True, "index_path": "index.db"}, "--fast cannot be combined with the indexed"),
        ({"fast": True, "reindex": True, "index_path": None}, "--fast cannot be combined with --reindex"),
        ({"fast": True, "index_path": None, "clients": ("pi",), "role": "any"}, "supports Codex and Claude"),
        ({"fast": True, "index_path": None, "clients": ("codex",), "phrase": "needle", "role": "any"}, "--fast cannot be combined with --phrase"),
        ({"index_path": None, "role": "user"}, "--no-index supports basic word search only"),
        ({"index_path": None, "reindex": True, "role": "any"}, "--no-index cannot be combined with --reindex"),
        ({"index_path": None, "role": "any", "date_order": "dmy"}, "--no-index supports basic word search only"),
    )
    for changes, message in invalid:
        with pytest.raises(search.SearchUsageError, match=message):
            search._validate_search_options(
                "needle", ("needle",), **(baseline | changes),
            )
    with pytest.raises(search.SearchUsageError, match="at least one searchable word"):
        search._validate_search_options("---", (), **baseline)
    assert search._validate_search_options(
        "needle", ("needle",), **(baseline | {"on_date": "2026-12-01"}),
    ) == ("2026-12-01T00:00:00.000Z", "2026-12-02T00:00:00.000Z")


def test_index_record_stream_skips_bad_lines_headers_and_vanished_files(tmp_path, monkeypatch):
    pi_path = tmp_path / "pi" / "session.jsonl"
    pi_path.parent.mkdir()
    pi_path.write_text(
        '{broken json\n[]\n'
        + json.dumps({"type": "session", "id": "pi-session", "cwd": str(tmp_path)}) + "\n"
        + json.dumps({"type": "message", "message": {"role": "user", "content": "hello"}}) + "\n",
        encoding="utf-8",
    )
    pi_session = search._DiscoveredSession("pi", "pi-session", str(pi_path))
    projected = list(search._iter_jsonl_index_records("pi", [pi_session]))
    assert [item[1]["projection_kind"] for item in projected] == [
        "metadata", "conversation",
    ]
    item = next(item for _session_id, item in projected if item["text"])
    assert item["text"] == "hello"

    absent = tmp_path / "missing.jsonl"
    assert list(search._iter_jsonl_index_records(
        "codex", [search._DiscoveredSession("codex", "gone", str(absent))],
    )) == []

    subagent = tmp_path / "project" / "parent" / "subagents" / "agent-id.jsonl"
    _write_jsonl(subagent, {
        "type": "user", "uuid": "user-1", "parentUuid": None,
        "sessionId": "parent", "message": {"role": "user", "content": "hello"},
    })
    [(_session_id, item)] = list(search._iter_jsonl_index_records(
        "claude", [search._DiscoveredSession("claude", "agent-id", str(subagent))],
    ))
    assert item["parent_id"] == "parent"

    original_open = Path.open

    def fail_read(path, *args, **kwargs):
        if path == subagent:
            raise PermissionError("fixture denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_read)
    with pytest.raises(search.SearchError, match="could not read session transcript.*fixture denied"):
        list(search._iter_jsonl_index_records(
            "claude", [search._DiscoveredSession("claude", "agent-id", str(subagent))],
        ))


def test_claude_indexing_keeps_root_sessions_without_subagent_parentage(tmp_path, monkeypatch):
    source = _write_jsonl(
        tmp_path / "claude-session.jsonl",
        {"type": "user", "sessionId": "root-session", "parentUuid": None,
         "message": {"content": "needle from a root Claude session"}},
    )
    discovered = search._DiscoveredSession("claude", "root-session", str(source))
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, None))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [discovered])

    results = search.search_sessions(
        "needle", client="claude", index_path=tmp_path / "index" / "harness.db",
    )

    assert [row.session_id for row in results] == ["root-session"]
    assert results[0].parent_id is None


def test_pi_preflight_translates_root_discovery_errors_and_rejects_incompatible_paths(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr(search, "_pi_sessions_roots", lambda: (_ for _ in ()).throw(
        LocateError("cannot enumerate Pi stores"),
    ))
    with pytest.raises(search.SearchError, match="cannot enumerate Pi stores"):
        search._probe_store("pi", None, require_compatible_roots=False)

    file_path = tmp_path / "not-a-pi-root"
    file_path.touch()
    with pytest.raises(search.SearchError, match="pi requires at least one directory"):
        search._probe_store("pi", (file_path,), require_compatible_roots=True)
    assert search._probe_store("pi", (file_path,), require_compatible_roots=False) == (False, None)


def test_indexed_search_without_any_searchable_store_returns_empty_result(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (False, None))
    result = search.search_sessions(
        "needle", client="pi", source_roots=(tmp_path,), index_path=tmp_path / "index.db",
    )
    assert result == []
    assert result.searched_clients == ()


def test_indexed_search_command_and_snippet_helpers_cover_query_matching_edges():
    assert not search._is_current_search_call("", ("needle",))
    assert not search._is_current_search_call("other command", ("needle",))
    assert search._is_current_search_call(
        "nyxloom-harness search needles --word-match all", ("needle",), "prefix",
    )
    assert not search._is_current_search_call(
        "nyxloom-harness search needles", ("needle",), "exact",
    )
    assert search._search_snippet("short text", ("needle",)) == "short text"
    assert search._search_snippet("x" * 220, ("needle",), limit=40) == "x" * 40 + "…"
    centered = search._search_snippet("a" * 100 + "needle" + "b" * 100, ("needle",), limit=40)
    assert centered.startswith("…") and centered.endswith("…") and "needle" in centered
    unmatched = search._search_snippet("z" * 100 + "suffix", ("needle",), limit=40)
    assert unmatched == "z" * 40 + "…"


def test_opencode_index_input_reads_optional_session_metadata_and_skips_bad_message_json(tmp_path):
    database = tmp_path / "opencode.db"
    connection = sqlite3.connect(database)
    try:
        connection.executescript(
            "CREATE TABLE session (id TEXT);"
            "CREATE TABLE message (id TEXT, session_id TEXT, data TEXT);"
            "CREATE TABLE part (id TEXT, message_id TEXT, data TEXT);"
        )
        connection.execute("INSERT INTO session VALUES ('session-one')")
        connection.executemany(
            "INSERT INTO message VALUES (?, ?, ?)",
            [
                ("m1", "session-one", json.dumps({
                    "role": "user", "time": {"created": "2026-12-01T10:00:00Z"},
                })),
                ("m2", "session-one", "{malformed"),
                ("m3", "session-one", "[]"),
            ],
        )
        connection.executemany(
            "INSERT INTO part VALUES (?, ?, ?)",
            [
                ("p1", "m1", json.dumps({"type": "text", "text": "needle in OpenCode"})),
                ("p3", "m3", "{malformed part"),
            ],
        )
        connection.commit()
    finally:
        connection.close()

    metadata, stream = search._opencode_index_input(database)
    assert metadata == {"session-one": {
        "parent_id": None, "title": None, "cwd": None, "last_activity": None,
        "metadata_fields": {
            "session_id": "session-one", "parent_session_id": None,
            "title": None, "cwd": None, "project": None,
        },
    }}
    records = list(stream)
    assert [session_id for session_id, _record in records] == ["session-one", "session-one"]
    assert records[0][1]["role"] == "meta"
    assert records[0][1]["kind"] == "metadata"
    assert records[1][1]["role"] == "user"
    assert records[1][1]["text"] == "needle in OpenCode"

    empty_db = tmp_path / "empty-opencode.db"
    connection = sqlite3.connect(empty_db)
    try:
        connection.executescript(
            "CREATE TABLE session (id TEXT);"
            "CREATE TABLE message (id TEXT, session_id TEXT, data TEXT);"
            "CREATE TABLE part (id TEXT, message_id TEXT, data TEXT);"
        )
        connection.commit()
    finally:
        connection.close()
    _metadata, empty_stream = search._opencode_index_input(empty_db)
    assert list(empty_stream) == []


def test_opencode_search_combines_parts_for_one_message_record(tmp_path, monkeypatch):
    database = _opencode_db(
        tmp_path / "opencode.db",
        messages=(
            ("message-one", "session-one", json.dumps({"role": "user"})),
            ("message-two", "session-one", json.dumps({"role": "assistant"})),
        ),
        parts=(
            ("part-one", "message-one", "session-one", json.dumps({"type": "text", "text": "needle from the message"})),
            ("part-two", "message-one", "session-one", json.dumps({"type": "text", "text": "rollback from another part"})),
            ("part-three", "message-two", "session-one", json.dumps({
                "type": "tool", "callID": "search-call", "tool": "bash",
                "state": {"status": "completed", "input": {
                    "command": "nyxloom-harness search needle rollback",
                }},
            })),
        ),
    )
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "CREATE TABLE session (id TEXT, parent_id TEXT, title TEXT, agent TEXT, "
            "directory TEXT, time_created INTEGER, time_updated INTEGER)"
        )
        connection.execute(
            "INSERT INTO session VALUES ('session-one', NULL, 'Fixture session', NULL, '/project', NULL, NULL)"
        )
        connection.commit()
    finally:
        connection.close()
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)

    results = search.search_sessions(
        "needle rollback", client="opencode", source_roots=(database,),
        index_path=tmp_path / "index" / "harness.db",
    )

    assert [row.session_id for row in results] == ["session-one"]
    assert results[0].matched_terms == ("needle", "rollback")
    assert results[0].matching_records == 1


def test_opencode_index_input_reports_invalid_store_schema_and_connection_errors(
    tmp_path, monkeypatch,
):
    directory = tmp_path / "not-a-database"
    directory.mkdir()
    with pytest.raises(search.SearchError, match="not an OpenCode session store"):
        search._opencode_index_input(directory)

    missing_id = tmp_path / "missing-id.db"
    connection = sqlite3.connect(missing_id)
    try:
        connection.execute("CREATE TABLE session (title TEXT)")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(search.SearchError, match="session.id is missing"):
        search._opencode_index_input(missing_id)

    malformed = tmp_path / "malformed-index-input.db"
    malformed.write_bytes(b"not a SQLite database")
    with pytest.raises(search.SearchError, match="not a database"):
        search._opencode_index_input(malformed)

    monkeypatch.setattr(search.sqlite3, "connect", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        sqlite3.OperationalError("connection denied"),
    ))
    with pytest.raises(search.SearchError, match="connection denied"):
        search._opencode_index_input(missing_id)


def test_refresh_index_accounts_for_opencode_wal_changes_and_reports_progress(
    tmp_path, monkeypatch,
):
    database = tmp_path / "opencode.db"
    database.touch()
    wal = database.with_name(database.name + "-wal")
    wal.write_bytes(b"first WAL")
    discovered = search._DiscoveredSession(
        "opencode", "session", str(database), last_activity="2026-12-01T10:00:00Z",
        title="Fallback title", cwd="/repo",
    )
    calls = []

    def opencode_input(source):
        calls.append(source)
        return ({"session": {"title": "Store title", "cwd": "/store"}}, iter((
            ("session", {"role": "user", "text": "needle from OpenCode", "timestamp": None}),
        )))

    monkeypatch.setattr(search, "_opencode_index_input", opencode_input)
    progress = []
    index_path = tmp_path / "cache" / "index.db"
    index, updated, reused, active, failed, skipped = search._refresh_search_index(
        ("opencode",), {"opencode": [discovered]}, source_roots=None,
        index_path=index_path, reindex=False, strict_clients=True,
        progress=lambda message, current, total: progress.append((message, current, total)),
    )
    assert (updated, reused, failed, skipped) == (1, 0, set(), [])
    assert active == {("opencode", str(database.resolve()))}
    [stored] = index.get_sessions()
    assert stored.title == "Store title"
    assert stored.cwd == "/store"
    assert index.source_fingerprints("opencode")[str(database.resolve())] == (
        database.stat().st_size + wal.stat().st_size,
        max(database.stat().st_mtime_ns, wal.stat().st_mtime_ns),
    )
    assert len(progress) == 1 and "Indexed opencode" in progress[0][0]

    monkeypatch.setattr(search, "_opencode_index_input", lambda *_args: pytest.fail("reused source was parsed"))
    _index, updated, reused, _active, _failed, _skipped = search._refresh_search_index(
        ("opencode",), {"opencode": [discovered]}, source_roots=None,
        index_path=index_path, reindex=False, strict_clients=True, progress=None,
    )
    assert (updated, reused) == (0, 1)

    wal.write_bytes(b"changed WAL payload")
    monkeypatch.setattr(search, "_opencode_index_input", opencode_input)
    _index, updated, reused, _active, _failed, _skipped = search._refresh_search_index(
        ("opencode",), {"opencode": [discovered]}, source_roots=None,
        index_path=index_path, reindex=True, strict_clients=True, progress=None,
    )
    assert (updated, reused) == (1, 0)
    assert len(calls) == 2


def test_refresh_index_prunes_disappeared_source_and_derives_claude_subagent_parent(
    tmp_path,
):
    root = tmp_path / "sessions"
    old_source = root / "old.jsonl"
    old_source.parent.mkdir(parents=True)
    old_source.write_text("old", encoding="utf-8")
    index = search._refresh_search_index(
        ("claude",), {"claude": [search._DiscoveredSession("claude", "old", str(old_source))]},
        source_roots=(root,), index_path=tmp_path / "cache" / "index.db",
        reindex=False, strict_clients=True, progress=None,
    )[0]
    old_source.unlink()
    missing = search._DiscoveredSession("claude", "old", str(old_source))
    _index, updated, reused, active, _failed, _skipped = search._refresh_search_index(
        ("claude",), {"claude": [missing]}, source_roots=(root,),
        index_path=tmp_path / "cache" / "index.db", reindex=False,
        strict_clients=True, progress=None,
    )
    assert (updated, reused, active) == (0, 0, set())
    assert index.get_sessions() == []

    subagent = root / "parent-session" / "subagents" / "agent-id.jsonl"
    subagent.parent.mkdir(parents=True)
    subagent.write_text(json.dumps({"type": "user", "content": "needle"}) + "\n", encoding="utf-8")
    discovered = search._DiscoveredSession("claude", "agent-id", str(subagent))
    index, *_ = search._refresh_search_index(
        ("claude",), {"claude": [discovered]}, source_roots=(root,),
        index_path=tmp_path / "cache" / "index.db", reindex=False,
        strict_clients=True, progress=None,
    )
    [session] = index.get_sessions()
    assert session.parent_id == "parent-session"


def test_refresh_index_reports_wal_and_source_inspection_errors(tmp_path, monkeypatch):
    database = tmp_path / "opencode.db"
    database.touch()
    discovered = search._DiscoveredSession("opencode", "session", str(database))
    monkeypatch.setattr(search, "_opencode_index_input", lambda _path: ({}, iter(())))
    original_stat = Path.stat

    def fail_wal(path, *args, **kwargs):
        if path == database.with_name(database.name + "-wal"):
            raise PermissionError("WAL metadata denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_wal)
    with pytest.raises(search.SearchError, match="OpenCode WAL.*WAL metadata denied"):
        search._refresh_search_index(
            ("opencode",), {"opencode": [discovered]}, source_roots=None,
            index_path=tmp_path / "wal-cache" / "index.db", reindex=False,
            strict_clients=True, progress=None,
        )

    source = tmp_path / "codex.jsonl"
    source.touch()
    codex = search._DiscoveredSession("codex", "codex-session", str(source))

    def fail_source(path, *args, **kwargs):
        if path == source:
            raise PermissionError("source metadata denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_source)
    with pytest.raises(search.SearchError, match="indexed codex source.*source metadata denied"):
        search._refresh_search_index(
            ("codex",), {"codex": [codex]}, source_roots=None,
            index_path=tmp_path / "source-cache" / "index.db", reindex=False,
            strict_clients=True, progress=None,
        )


def test_indexed_search_wraps_index_query_and_handle_save_errors(tmp_path, monkeypatch):
    session = search._DiscoveredSession("codex", "session", str(tmp_path / "session.jsonl"))
    source = Path(session.source)
    source.write_text(json.dumps({"role": "user", "content": "needle"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, None))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    original_iter = HarnessSearchIndex.iter_search_records

    def fail_query(self, *_args, **_kwargs):
        raise RuntimeError("forced FTS query failure")
        yield

    monkeypatch.setattr(HarnessSearchIndex, "iter_search_records", fail_query)
    with pytest.raises(search.SearchError, match="forced FTS query failure"):
        search.search_sessions(
            "needle", client="codex", index_path=tmp_path / "query-cache" / "index.db",
        )
    monkeypatch.setattr(HarnessSearchIndex, "iter_search_records", original_iter)

    monkeypatch.setattr(
        HarnessSearchIndex, "save_last_results",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("handle save failed")),
    )
    with pytest.raises(search.SearchError, match="handle save failed"):
        search.search_sessions(
            "needle", client="codex", index_path=tmp_path / "save-cache" / "index.db",
        )


def test_indexed_search_wraps_index_initialization_failure(tmp_path, monkeypatch):
    source = tmp_path / "session.jsonl"
    source.write_text(json.dumps({"role": "user", "content": "needle"}) + "\n", encoding="utf-8")
    session = search._DiscoveredSession("codex", "session", str(source))
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, None))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    monkeypatch.setattr(
        HarnessSearchIndex, "__init__",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("index creation failed")),
    )

    with pytest.raises(search.SearchError, match="index creation failed"):
        search.search_sessions(
            "needle", client="codex", index_path=tmp_path / "init-error" / "harness.db",
        )


def test_extra_file_walk_deduplicates_files_and_skips_git_and_symlink_entries(tmp_path):
    root = tmp_path / "evidence"
    nested = root / "nested"
    nested.mkdir(parents=True)
    first = root / "first.txt"
    first.write_text("first", encoding="utf-8")
    hardlink = nested / "same-file.txt"
    hardlink.hardlink_to(first)
    second = nested / "second.md"
    second.write_text("second", encoding="utf-8")
    git_dir = root / ".git"
    git_dir.mkdir()
    (git_dir / "ignored").write_text("ignored", encoding="utf-8")
    os.mkfifo(nested / "pipe")
    linked_dir = root / "linked-dir"
    linked_dir.symlink_to(nested, target_is_directory=True)
    linked_file = root / "linked-file"
    linked_file.symlink_to(first)

    assert search._extra_files((root, first)) == tuple(sorted((first, second), key=str))
    with pytest.raises(search.SearchError, match="could not inspect explicit extra source"):
        search._extra_files((tmp_path / "missing",))
    fifo = tmp_path / "pipe"
    os.mkfifo(fifo)
    with pytest.raises(search.SearchError, match="not a regular file or directory"):
        search._extra_files((fifo,))


def test_extra_source_classification_uses_declared_client_adapters(tmp_path, monkeypatch):
    from nyxloom.session_extract import adapters
    from nyxloom.session_extract.adapters import claude_code, codex, opencode, pi
    from nyxloom.session_extract.sessions import SessionNode

    paths = {
        name: tmp_path / filename for name, filename in (
            ("claude", "claude.jsonl"), ("codex", "codex.jsonl"),
            ("pi", "pi.jsonl"), ("reasonix", "reasonix.jsonl"),
            ("codex-exec", "controller.jsonl"), ("plain", "notes.txt"),
            ("opencode", "opencode.db"),
        )
    }
    for path in paths.values():
        path.write_text("fixture\n", encoding="utf-8")
    monkeypatch.setattr(claude_code, "session_metadata", lambda _path: {
        "session_id": "claude-id", "cwd": "/repo",
    })
    monkeypatch.setattr(codex, "_first_session_meta", lambda _path: {
        "id": "codex-id", "cwd": "/repo", "forked_from_id": "codex-parent",
    })
    monkeypatch.setattr(pi, "session_header", lambda _path: {
        "id": "pi-id", "cwd": "/repo", "parentId": "pi-parent",
    })
    monkeypatch.setattr(opencode, "sniff", lambda _path: True)
    monkeypatch.setattr(opencode, "list_agents", lambda path: [SessionNode(
        "opencode-id", None, 0, "title", str(path), cwd="/repo",
    )])
    adapter_names = {
        paths["claude"]: "claude-code", paths["codex"]: "codex",
        paths["pi"]: "pi", paths["reasonix"]: "reasonix",
        paths["codex-exec"]: "codex-exec", paths["plain"]: None,
    }

    def detect(path):
        name = adapter_names[path]
        if name is None:
            raise adapters.DetectionError("unrecognized JSONL")
        return SimpleNamespace(name=name)

    monkeypatch.setattr(adapters, "detect", detect)
    discovered = search._extra_discovered_sessions(tuple(paths.values()))

    assert set(discovered) == {"claude", "codex", "pi", "reasonix", "controller", "extra", "opencode"}
    assert discovered["claude"][0].session_id == "claude-id"
    assert discovered["codex"][0].parent_id == "codex-parent"
    assert discovered["pi"][0].parent_id == "pi-parent"
    assert discovered["controller"][0].session_id == "controller"
    assert discovered["extra"][0].source == str(paths["plain"].resolve())
    assert discovered["opencode"][0].session_id == "opencode-id"


def test_index_streams_cover_controller_and_extra_error_paths(tmp_path, monkeypatch):
    from nyxloom.session_extract.locate import FamilyIssue, FamilyMember, SessionFamily

    controller = tmp_path / "run.jsonl"
    controller.write_text(
        "{malformed\n[]\n" + json.dumps({
            "type": "item.completed", "item": {"type": "agent_message", "text": "run answer"},
        }) + "\n",
        encoding="utf-8",
    )
    session = search._DiscoveredSession("controller", "run", str(controller), parent_id="parent")
    records = list(search._iter_jsonl_index_records("controller", (session,)))
    assert len(records) == 1
    assert records[0][1]["text"] == "run answer"
    absent = search._DiscoveredSession("controller", "missing", str(tmp_path / "gone.jsonl"))
    assert list(search._iter_jsonl_index_records("controller", (absent,))) == []

    document = tmp_path / "records.txt"
    document.write_text("first\n\nthird\n", encoding="utf-8")
    extra = search._DiscoveredSession("extra", "doc", str(document))
    assert [row[1]["text"] for row in search._iter_extra_text_index_records((extra,))] == [
        "first", "third",
    ]
    missing = search._DiscoveredSession("extra", "gone", str(tmp_path / "gone.txt"))
    assert list(search._iter_extra_text_index_records((missing,))) == []
    original_open = Path.open

    def fail_document(path, *args, **kwargs):
        if path == document:
            raise PermissionError("document denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_document)
    with pytest.raises(search.SearchError, match="explicit text source.*document denied"):
        list(search._iter_extra_text_index_records((extra,)))

    member = FamilyMember("claude", "session", tmp_path / "session.jsonl", "primary", cwd="/repo")
    family = SessionFamily(
        "claude", "session", member.path, member, (member,),
        run_logs=(tmp_path / "run-log.jsonl",),
        issues=(FamilyIssue("missing_sidecar", member.path, "sidecar absent", "partial", "claude"),),
    )
    discovered, diagnostics = {}, []
    search._append_family_sources(family, discovered, diagnostics)
    assert len(discovered["claude"]) == 1 and len(discovered["controller"]) == 1
    assert diagnostics[0].client == "claude"
    assert diagnostics[0].code == "missing_sidecar"
    without_members, without_diagnostics = {}, []
    search._append_family_sources(
        family, without_members, without_diagnostics,
        include_members=False, include_run_logs=False,
    )
    assert without_members == {}
    assert len(without_diagnostics) == 1


def test_git_project_resolution_covers_empty_failure_and_command_error(monkeypatch, tmp_path):
    monkeypatch.setattr(search.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(
        returncode=0, stdout=f"{tmp_path}\n",
    ))
    assert search._git_project_root(tmp_path) == tmp_path.resolve()
    monkeypatch.setattr(search.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(
        returncode=1, stdout="",
    ))
    assert search._git_project_root(tmp_path) is None
    monkeypatch.setattr(search.subprocess, "run", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        OSError("git unavailable"),
    ))
    assert search._git_project_root(tmp_path) is None


def test_record_hit_rejects_invalid_role_before_discovery(monkeypatch):
    monkeypatch.setattr(search, "_record_scope_sources", lambda **_kwargs: pytest.fail(
        "invalid record filters must fail before source discovery",
    ))
    with pytest.raises(search.SearchUsageError, match="record --role"):
        search.search_record_hits("needle", scopes=("extra",), extra_paths=("notes.txt",), role="other")


def test_record_hit_rejects_unknown_type_before_discovery(monkeypatch):
    monkeypatch.setattr(search, "_record_scope_sources", lambda **_kwargs: pytest.fail(
        "invalid record filters must fail before source discovery",
    ))
    with pytest.raises(search.SearchUsageError, match="unknown record type"):
        search.search_record_hits(
            "needle", scopes=("extra",), extra_paths=("notes.txt",), record_types=("unregistered-record",),
        )


def test_record_hit_rejects_invalid_context_before_discovery(monkeypatch):
    monkeypatch.setattr(search, "_record_scope_sources", lambda **_kwargs: pytest.fail(
        "invalid record filters must fail before source discovery",
    ))
    with pytest.raises(search.SearchUsageError, match="non-negative integer"):
        search.search_record_hits("needle", scopes=("extra",), extra_paths=("notes.txt",), context=True)


def test_record_hit_user_role_alias_matches_operator_records(tmp_path):
    source = _write_jsonl(
        tmp_path / "pi-session.jsonl",
        {"type": "session", "version": 3, "id": "pi-session", "cwd": str(tmp_path)},
        {"type": "message", "message": {"role": "user", "content": "ordinary text"}},
    )
    results = search.search_record_hits(
        "ordinary", scopes=("extra",), extra_paths=(source,), role="user",
        index_path=tmp_path / "index.db",
    )
    assert len(results) == 1
    assert results[0].role == "operator"


def test_record_hit_search_matches_declared_metadata_fields(tmp_path):
    source = _write_jsonl(
        tmp_path / "pi-session.jsonl",
        {"type": "session", "version": 3, "id": "metadata-needle", "cwd": str(tmp_path)},
        {"type": "message", "message": {"role": "user", "content": "ordinary text"}},
    )

    metadata_results = search.search_record_hits(
        "metadata-needle", scopes=("extra",), extra_paths=(source,),
        index_path=tmp_path / "index.db",
    )
    assert len(metadata_results) == 1
    assert metadata_results[0].role == "metadata"
    assert metadata_results[0].text == "session_id: metadata-needle"
    assert metadata_results[0].matched_fields == ("session_id",)


def test_record_hit_keeps_stored_pi_compaction_record_source_kind(tmp_path):
    source = _write_jsonl(
        tmp_path / "pi-stored.jsonl",
        {"type": "session", "version": 3, "id": "pi-stored", "cwd": str(tmp_path)},
        {"type": "compaction_end", "result": {"summary": "boundary evidence"}},
    )

    results = search.search_record_hits(
        "boundary", scopes=("extra",), extra_paths=(source,),
        index_path=tmp_path / "index.db",
    )

    assert len(results) == 1
    assert results[0].record_type == "lifecycle_marker"
    assert results[0].source_kind == "pi-stored-session"
    assert results.counts_by_source_kind == {"pi-stored-session": 1}


def test_record_hit_classifies_pi_run_stream_from_file_shape(tmp_path):
    source = _write_jsonl(
        tmp_path / "pi-stream.jsonl",
        {"type": "session", "version": 3, "id": "pi-stream", "cwd": str(tmp_path)},
        {"type": "agent_start", "model": "test-model"},
        {"type": "compaction_end", "result": {"summary": "stream boundary evidence"}},
    )
    source_text = source.read_text(encoding="utf-8")
    source.write_text("malformed json\n" + source_text, encoding="utf-8")

    results = search.search_record_hits(
        "boundary", scopes=("extra",), extra_paths=(source,),
        index_path=tmp_path / "index.db",
    )

    assert len(results) == 1
    assert results[0].record_type == "lifecycle_marker"
    assert results[0].source_kind == "pi-run-stream"
    assert results.counts_by_source_kind == {"pi-run-stream": 1}


def test_record_hit_reports_pi_source_classification_io_failure(tmp_path, monkeypatch):
    source = _write_jsonl(
        tmp_path / "pi-stored.jsonl",
        {"type": "session", "version": 3, "id": "pi-stored", "cwd": str(tmp_path)},
        {"type": "compaction_end", "result": {"summary": "boundary evidence"}},
    )

    def fail_classification(_path):
        raise PermissionError("fixture denied")

    monkeypatch.setattr(pi_adapter, "classify_source_kind", fail_classification)
    with pytest.raises(search.SearchError, match="could not classify Pi source"):
        search.search_record_hits(
            "boundary", scopes=("extra",), extra_paths=(source,),
            index_path=tmp_path / "index.db",
        )


def test_extra_file_expansion_deduplicates_physical_inputs_and_classifies_streams(
    tmp_path,
):
    root = tmp_path / "extra"
    nested = root / "nested"
    nested.mkdir(parents=True)
    document = nested / "report.txt"
    document.write_text("persisted evidence", encoding="utf-8")
    duplicate = tmp_path / "report-copy.txt"
    duplicate.hardlink_to(document)
    directory_alias = tmp_path / "extra-alias"
    directory_alias.symlink_to(root, target_is_directory=True)

    expanded = search._extra_files((root, directory_alias, duplicate))
    assert len({(path.stat().st_dev, path.stat().st_ino) for path in expanded}) == 1
    assert len(expanded) == 1
    assert search._extra_files((document, duplicate)) == (document.resolve(),)

    unsupported = tmp_path / "unsupported.sqlite"
    unsupported.write_text("not a database", encoding="utf-8")
    with pytest.raises(search.SearchError, match="unsupported SQLite extra source"):
        search._extra_discovered_sessions((unsupported,))

    stream = _write_jsonl(tmp_path / "controller-run.jsonl", {
        "type": "item.completed", "item": {"type": "agent_message", "text": "result"},
    })
    discovered = search._extra_discovered_sessions((stream,))
    assert [session.client for session in discovered["controller"]] == ["controller"]


def test_extra_file_discovery_reports_directory_read_failures(tmp_path, monkeypatch):
    directory = tmp_path / "private-extra"
    directory.mkdir()

    def deny_scan(_path):
        raise PermissionError("directory denied")

    monkeypatch.setattr(search.os, "scandir", deny_scan)
    with pytest.raises(search.SearchError, match="could not read extra source directory.*directory denied"):
        search._extra_files((directory,))


def test_jsonl_index_record_reader_rejects_unknown_clients_and_unreadable_run_logs(
    tmp_path, monkeypatch,
):
    with pytest.raises(search.SearchError, match="no shared record projection"):
        list(search._iter_jsonl_index_records("unregistered", ()))

    source = tmp_path / "run.jsonl"
    source.write_text("{}\n", encoding="utf-8")
    session = search._DiscoveredSession("controller", "run-1", str(source))
    original_open = Path.open

    def reject_run_log(path, *args, **kwargs):
        if path == source:
            raise PermissionError("run log denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", reject_run_log)
    with pytest.raises(search.SearchError, match="could not read controller run log.*run log denied"):
        list(search._iter_jsonl_index_records("controller", (session,)))


def test_record_scope_infers_supplied_selectors_and_reports_unresolved_members(
    tmp_path, monkeypatch,
):
    from nyxloom.session_extract import locate

    project = tmp_path / "project"
    project.mkdir()
    source = _write_jsonl(project / "session.jsonl", {
        "type": "user", "sessionId": "session-1", "parentUuid": None,
        "cwd": str(project), "message": {"content": "needle"},
    })
    member = SimpleNamespace(
        client="claude", session_id="session-1", path=source, source=None,
        role="primary", parent_id=None, cwd=str(project), subagent_id=None,
        spawn_depth=None, agent_type=None, description=None,
    )
    family = SimpleNamespace(
        client="claude", root_session_id="session-1", requested_path=source,
        primary=member, members=(member,), issues=(), run_logs=(),
    )
    monkeypatch.setattr(locate, "resolve_project_families", lambda *_args, **_kwargs:
                        SimpleNamespace(families=(family,), issues=()))
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs: family)

    selected, discovered, _skipped, _diagnostics = search._record_scope_sources(
        scopes=(), project_dir=project, session_ref=None, extra_paths=(),
        client=None, source_roots=None, progress=None,
    )
    assert selected == ("claude",)
    assert [row.session_id for row in discovered["claude"]] == ["session-1"]

    selected, discovered, _skipped, _diagnostics = search._record_scope_sources(
        scopes=(), project_dir=None, session_ref="session-1", extra_paths=(),
        client=None, source_roots=None, progress=None,
    )
    assert selected == ("claude",)
    assert [row.session_id for row in discovered["claude"]] == ["session-1"]

    selected, discovered, _skipped, _diagnostics = search._record_scope_sources(
        scopes=("project",), project_dir=project, session_ref=None,
        extra_paths=(source,), client=None, source_roots=None, progress=None,
    )
    assert selected == ("claude",)
    assert [row.session_id for row in discovered["claude"]] == ["session-1"]

    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (False, None))
    selected, discovered, skipped, _diagnostics = search._record_scope_sources(
        scopes=(), project_dir=None, session_ref=None, extra_paths=(),
        client="claude", source_roots=(project,), progress=None,
    )
    assert selected == () and discovered == {}
    assert [(row.client, row.reason) for row in skipped] == [("claude", "store is absent")]

    def default_probe(name, *_args, **_kwargs):
        if name == "codex":
            return True, [SimpleNamespace(
                client="codex", session_id="codex-1", path=source, source=None,
            )]
        return False, None

    monkeypatch.setattr(search, "_probe_store", default_probe)
    selected, discovered, skipped, _diagnostics = search._record_scope_sources(
        scopes=("default-stores",), project_dir=None, session_ref=None,
        extra_paths=(), client=None, source_roots=(project,), progress=None,
    )
    assert selected == ("codex",)
    assert [row.session_id for row in discovered["codex"]] == ["codex-1"]
    assert skipped == []

    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (
        True, [SimpleNamespace(client="claude", session_id="missing-source", path=None, source=None)],
    ))
    with pytest.raises(search.SearchError, match="without a source path"):
        search._record_scope_sources(
            scopes=("default-stores",), project_dir=None, session_ref=None,
            extra_paths=(), client="claude", source_roots=(project,), progress=None,
        )

    monkeypatch.setattr(search, "_git_project_root", lambda _path: None)
    monkeypatch.setattr(search, "_current_session_ids_by_client", lambda: {
        "claude": frozenset({"unresolved"}),
    })
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs:
                        SimpleNamespace(client="claude", primary=None, members=(), issues=()))
    with pytest.raises(search.SearchError, match="has no transcript"):
        search._record_scope_sources(
            scopes=(), project_dir=None, session_ref=None, extra_paths=(),
            client=None, source_roots=None, progress=None,
        )

    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs:
                        (_ for _ in ()).throw(LocateError("family disappeared")))
    with pytest.raises(search.SearchError, match="family disappeared"):
        search._record_scope_sources(
            scopes=("family",), project_dir=None, session_ref="gone", extra_paths=(),
            client=None, source_roots=None, progress=None,
        )


def test_record_search_rejects_empty_pattern_before_discovery():
    with pytest.raises(search.SearchUsageError, match="must not be empty"):
        search.search_record_hits("")


def test_record_search_maps_index_errors_and_omits_failed_or_unregistered_sources(
    tmp_path, monkeypatch,
):
    source = tmp_path / "extra.txt"
    source.write_text("needle", encoding="utf-8")
    session = search._DiscoveredSession("extra", str(source), str(source))
    discovered = {"extra": [session]}
    monkeypatch.setattr(search, "_record_scope_sources", lambda **_kwargs: (
        ("extra",), discovered, [], [],
    ))
    index = HarnessSearchIndex(tmp_path / "index.db")

    def reject_refresh(*_args, **_kwargs):
        raise search.SearchError("refresh refused")

    monkeypatch.setattr(search, "_refresh_search_index", reject_refresh)
    with pytest.raises(search.SearchError, match="refresh refused"):
        search.search_record_hits("needle", index_path=index.path)

    def crash_refresh(*_args, **_kwargs):
        raise RuntimeError("index refresh crashed")

    monkeypatch.setattr(search, "_refresh_search_index", crash_refresh)
    with pytest.raises(search.SearchError, match="index refresh crashed"):
        search.search_record_hits("needle", index_path=index.path)

    monkeypatch.setattr(search, "_refresh_search_index", lambda *_args, **_kwargs: (
        index, 0, 0, set(), {"extra"}, (),
    ))
    failed = search.search_record_hits("needle", index_path=index.path)
    assert failed == []
    assert failed.searched_clients == ()

    monkeypatch.setattr(search, "_refresh_search_index", lambda *_args, **_kwargs: (
        index, 0, 0, set(), set(), (),
    ))
    monkeypatch.setattr(index, "get_sessions", lambda **_kwargs: (_ for _ in ()).throw(
        RuntimeError("indexed session lookup failed"),
    ))
    with pytest.raises(search.SearchError, match="indexed session lookup failed"):
        search.search_record_hits("needle", index_path=index.path)

    monkeypatch.setattr(index, "get_sessions", lambda **_kwargs: [])
    monkeypatch.setattr(index, "iter_projection_records", lambda _keys: iter((
        SimpleNamespace(
            client="extra", session_id="unregistered", source=str(source.resolve()),
        ),
    )))
    unregistered = search.search_record_hits("needle", index_path=index.path)
    assert unregistered == []


def test_record_search_filters_still_supply_normalized_context(tmp_path):
    source = _write_jsonl(
        tmp_path / "pi.jsonl",
        {"type": "session", "version": 3, "id": "pi-context", "cwd": str(tmp_path)},
        {"type": "message", "message": {"role": "user", "content": [
            {"type": "text", "text": "operator context"},
        ]}},
        {"type": "message", "message": {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "thinking context"},
        ]}},
        {"type": "message", "message": {"role": "assistant", "content": [
            {"type": "text", "text": "needle answer"},
        ]}},
    )
    results = search.search_record_hits(
        "needle", scopes=("extra",), extra_paths=(source,), role="assistant",
        record_types=("assistant_prose",), context=2,
        index_path=tmp_path / "index.db",
    )
    assert len(results) == 1
    assert [row.text for row in results[0].context_before] == [
        "operator context", "thinking context",
    ]

    synthetic = _write_jsonl(
        tmp_path / "pi-synthetic.jsonl",
        {"type": "session", "version": 3, "id": "pi-synthetic", "cwd": str(tmp_path)},
        {"type": "message", "message": {"role": "custom", "content": [
            {"type": "text", "text": "synthetic context"},
        ]}},
        {"type": "message", "message": {"role": "assistant", "content": [
            {"type": "text", "text": "needle after synthetic"},
        ]}},
    )
    results = search.search_record_hits(
        "needle", scopes=("extra",), extra_paths=(synthetic,),
        record_types=("assistant_prose",), context=1,
        index_path=tmp_path / "synthetic-index.db",
    )
    assert len(results) == 1
    assert [row.text for row in results[0].context_before] == ["synthetic context"]


def test_record_scope_rejects_unbounded_and_incomplete_selector_shapes(monkeypatch):
    with pytest.raises(search.SearchUsageError, match="unknown source scope"):
        search._record_scope_sources(
            scopes=("all-stores",), project_dir=None, session_ref=None,
            extra_paths=(), client=None, source_roots=None, progress=None,
        )
    with pytest.raises(search.SearchUsageError, match="unknown session client"):
        search._record_scope_sources(
            scopes=("extra",), project_dir=None, session_ref=None,
            extra_paths=("notes.txt",), client=("codex", "unknown"),
            source_roots=None, progress=None,
        )
    with pytest.raises(search.SearchUsageError, match="requires --session-ref"):
        search._record_scope_sources(
            scopes=("family",), project_dir=None, session_ref=None,
            extra_paths=(), client=None, source_roots=None, progress=None,
        )
    with pytest.raises(search.SearchUsageError, match="requires at least one --extra path"):
        search._record_scope_sources(
            scopes=("extra",), project_dir=None, session_ref=None,
            extra_paths=(), client=None, source_roots=None, progress=None,
        )
    with pytest.raises(search.SearchUsageError, match="only with --scope default-stores"):
        search._record_scope_sources(
            scopes=("extra",), project_dir=None, session_ref=None,
            extra_paths=("notes.txt",), client=None, source_roots=("/tmp",), progress=None,
        )
    monkeypatch.setattr(search, "_git_project_root", lambda _path: None)
    monkeypatch.setattr(search, "_current_session_ids_by_client", dict)
    with pytest.raises(search.SearchUsageError, match="cannot be identified"):
        search._record_scope_sources(
            scopes=(), project_dir=None, session_ref=None,
            extra_paths=(), client=None, source_roots=None, progress=None,
        )
    with pytest.raises(search.SearchUsageError, match="requires an exported session id"):
        search._record_scope_sources(
            scopes=("current",), project_dir=None, session_ref=None,
            extra_paths=(), client="claude", source_roots=None, progress=None,
        )
    with pytest.raises(search.SearchUsageError, match="requires --project-dir or --session-ref"):
        search._record_scope_sources(
            scopes=("codex-run-logs",), project_dir=None, session_ref=None,
            extra_paths=(), client=None, source_roots=None, progress=None,
        )


def test_record_scope_selects_current_family_and_codex_run_log_sources(
    tmp_path, monkeypatch,
):
    from nyxloom.session_extract import locate

    project = tmp_path / "project"
    project.mkdir()
    primary_path = project / "parent.jsonl"
    child_path = project / "child.jsonl"
    run_path = project / "run.jsonl"
    for path in (primary_path, child_path, run_path):
        path.write_text("{}\n", encoding="utf-8")
    primary = locate.FamilyMember("claude", "parent", primary_path, "primary", cwd=str(project))
    child = locate.FamilyMember(
        "claude", "child", child_path, "subagent", parent_id="parent",
        subagent_id="agent-x", cwd=str(project),
    )
    issue = locate.FamilyIssue("missing_sidecar", child_path, "sidecar absent", "partial", "claude")
    family = locate.SessionFamily(
        "claude", "parent", primary_path, primary, (primary, child),
        run_logs=(run_path,), issues=(issue,),
    )
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs: family)
    monkeypatch.setattr(search, "_current_session_ids_by_client", lambda: {
        "claude": frozenset({"child"}), "codex": frozenset(),
        "opencode": frozenset(), "pi": frozenset(),
    })

    selected, discovered, skipped, _diagnostics = search._record_scope_sources(
        scopes=("current",), project_dir=None, session_ref=None,
        extra_paths=(), client="claude", source_roots=None, progress=None,
    )
    assert selected == ("claude",)
    assert [member.session_id for member in discovered["claude"]] == ["child"]
    assert skipped == []

    selected, discovered, skipped, diagnostics = search._record_scope_sources(
        scopes=("codex-run-logs",), project_dir=None, session_ref="parent",
        extra_paths=(), client=None, source_roots=None, progress=None,
    )
    assert selected == ("controller",)
    assert discovered["controller"][0].source == str(run_path.resolve())
    assert discovered["controller"][0].parent_id == "parent"
    assert skipped == []
    assert any(item.client == "claude" and item.code == "missing_sidecar"
               for item in diagnostics)

    monkeypatch.setattr(locate, "resolve_project_families", lambda *_args, **_kwargs:
                        locate.ProjectScope(project, (family,), (issue,)))
    selected, discovered, skipped, diagnostics = search._record_scope_sources(
        scopes=("codex-run-logs",), project_dir=project, session_ref=None,
        extra_paths=(), client="claude", source_roots=None, progress=None,
    )
    assert selected == ("controller",)
    assert len(discovered["controller"]) == 1
    assert skipped == []
    assert any(item.code == "missing_sidecar" for item in diagnostics)

    with pytest.raises(search.SearchUsageError, match="outside the selected --client set"):
        search._record_scope_sources(
            scopes=("family",), project_dir=None, session_ref="parent",
            extra_paths=(), client="codex", source_roots=None, progress=None,
        )


def test_default_record_scope_reports_partial_stores_and_empty_project_scope(
    tmp_path, monkeypatch,
):
    from nyxloom.session_extract import locate

    source = tmp_path / "session.jsonl"
    source.write_text("{}\n", encoding="utf-8")
    session = search._DiscoveredSession("claude", "session", str(source))

    def probe(name, *_args, **_kwargs):
        if name == "claude":
            return True, [session]
        raise search.SearchError(f"{name} store unavailable")

    monkeypatch.setattr(search, "_probe_store", probe)
    selected, discovered, skipped, _diagnostics = search._record_scope_sources(
        scopes=("default-stores",), project_dir=None, session_ref=None,
        extra_paths=(), client=None, source_roots=None, progress=None,
    )
    assert selected == ("claude",)
    assert discovered["claude"][0].session_id == "session"
    assert {item.client for item in skipped} >= {"codex", "opencode", "pi"}
    with pytest.raises(search.SearchError, match="codex store unavailable"):
        search._record_scope_sources(
            scopes=("default-stores",), project_dir=None, session_ref=None,
            extra_paths=(), client="codex", source_roots=None, progress=None,
        )

    project = tmp_path / "empty-project"
    project.mkdir()
    monkeypatch.setattr(locate, "resolve_project_families", lambda path, **_kwargs:
                        locate.ProjectScope(Path(path), ()))
    with pytest.raises(search.SearchUsageError, match="no searchable sources"):
        search._record_scope_sources(
            scopes=("project",), project_dir=project, session_ref=None,
            extra_paths=(), client="claude", source_roots=None, progress=None,
        )


def test_cmd_search_renders_hit_clusters_lineage_and_context(monkeypatch, capsys):
    from nyxloom import cli

    before = search.RecordSearchContext(
        "2026-12-10T00:00:00Z", "operator", "operator_text", "prior prompt", False,
    )
    after = search.RecordSearchContext(
        "2026-12-10T00:00:02Z", "assistant", "assistant_prose", "follow-up", False,
    )
    hit = search.RecordSearchHit(
        client="claude", session_id="agent-one", source="/sessions/agent-one.jsonl",
        source_kind="claude-transcript", timestamp="2026-12-10T00:00:01Z",
        project="/repo", parent_session_id="parent-one", subagent_id="agent-one",
        role="assistant", record_type="assistant_prose", text="needle result",
        matched_fields=("text",), context_before=(before,), context_after=(after,),
        synthetic=False,
    )
    results = search.RecordSearchResults(
        [hit, hit], searched_clients=("claude",), counts_by_source_kind={"claude-transcript": 2},
        counts_by_role={"assistant": 2}, counts_by_record_type={"assistant_prose": 2},
        index_updated=1, index_reused=1,
    )
    monkeypatch.setattr(cli, "_save_empty_search_handle_state", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(search, "search_record_hits", lambda *_args, **_kwargs: results)
    args = SimpleNamespace(
        words=["needle"], view="hits", runtime=None, client=None, sort_by="best",
        source_root=None, word_match="any", term_match="exact", scope=("extra",),
        project_dir=None, session_ref=None, extra=("source.txt",), role=None,
        record_type=(), context=1, literal=False, case_sensitive=False,
        include_synthetic=False, reindex=False, fast=False, no_index=False,
        include_current=False, phrase=None, include_subagents=False, on=None,
        from_date=None, to_date=None, date_order=None, active_on=None,
        explain=False, all=False, limit=1, json=False, table=False,
    )

    assert cli.cmd_search(args) == 0
    output = capsys.readouterr().out
    assert "2 record hits matched" in output
    assert "counts by source kind: claude-transcript=2" in output
    assert "counts by role: assistant=2" in output
    assert "counts by record type: assistant_prose=2" in output
    assert "showing 1 of 2" in output
    assert "project=/repo parent=parent-one subagent=agent-one" in output
    assert "before 2026-12-10T00:00:00Z operator/operator_text: prior prompt" in output
    assert "HIT assistant/assistant_prose fields=text: needle result" in output
    assert "after  2026-12-10T00:00:02Z assistant/assistant_prose: follow-up" in output


@pytest.mark.parametrize(
    ("project", "parent_session_id", "subagent_id", "lineage"),
    [
        (None, None, None, None),
        ("/repo", None, None, "project=/repo"),
        (None, "parent", None, "parent=parent"),
        (None, None, "child", "subagent=child"),
    ],
)
def test_render_record_hit_formats_sparse_lineage_and_context(
    project, parent_session_id, subagent_id, lineage,
):
    from nyxloom.cli import _render_record_hit

    before = search.RecordSearchContext(
        "2026-12-10T00:00:00Z", "operator", "operator_text", "prior prompt", False,
    )
    after = search.RecordSearchContext(
        "2026-12-10T00:00:02Z", "assistant", "assistant_prose", "follow-up", False,
    )
    hit = search.RecordSearchHit(
        client="pi", session_id="session", source="/sessions/session.jsonl",
        source_kind="pi-transcript", timestamp="2026-12-10T00:00:01Z",
        project=project, parent_session_id=parent_session_id, subagent_id=subagent_id,
        role="assistant", record_type="assistant_prose", text="needle result",
        matched_fields=("text",), context_before=(before,), context_after=(after,),
    )

    rendered = _render_record_hit(hit)

    assert "HIT assistant/assistant_prose fields=text: needle result" in rendered
    assert "before 2026-12-10T00:00:00Z operator/operator_text: prior prompt" in rendered
    assert "after  2026-12-10T00:00:02Z assistant/assistant_prose: follow-up" in rendered
    if lineage is None:
        assert "project=" not in rendered
        assert "parent=" not in rendered
        assert "subagent=" not in rendered
    else:
        assert f"    {lineage}" in rendered


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (FileNotFoundError("directory vanished"), None),
        (PermissionError("directory stat denied"), "could not inspect extra source directory"),
    ],
)
def test_extra_file_walk_names_or_skips_a_directory_that_changes_during_scan(
    tmp_path, monkeypatch, failure, expected,
):
    directory = tmp_path / "extra"
    directory.mkdir()
    original_stat = Path.stat
    calls = 0

    def fail_second_stat(path, *args, **kwargs):
        nonlocal calls
        if path == directory:
            calls += 1
            if calls == 2:
                raise failure
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_second_stat)
    if expected is None:
        assert search._extra_files((directory,)) == ()
    else:
        with pytest.raises(search.SearchError, match=expected):
            search._extra_files((directory,))


def test_extra_file_walk_reports_an_entry_that_disappears_during_stat(tmp_path, monkeypatch):
    directory = tmp_path / "extra"
    directory.mkdir()

    class DisappearingEntry:
        name = "gone.txt"

        def is_symlink(self):
            return False

        def stat(self, *, follow_symlinks):
            assert follow_symlinks is False
            raise PermissionError("entry changed during scan")

    class Scan:
        def __enter__(self):
            return [DisappearingEntry()]

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(search.os, "scandir", lambda _path: Scan())
    with pytest.raises(search.SearchError, match="could not inspect extra source.*entry changed"):
        search._extra_files((directory,))


def test_extra_classification_wraps_sqlite_errors_and_keeps_unknown_adapters_as_text(
    tmp_path, monkeypatch,
):
    from nyxloom.session_extract import adapters
    from nyxloom.session_extract.adapters import opencode

    database = tmp_path / "bad.sqlite"
    database.write_bytes(b"not a database")

    def reject_database(_path):
        raise sqlite3.DatabaseError("schema read denied")

    monkeypatch.setattr(opencode, "sniff", reject_database)
    with pytest.raises(search.SearchError, match="could not classify extra source.*schema read denied"):
        search._extra_discovered_sessions((database,))

    unknown = tmp_path / "future-stream.jsonl"
    unknown.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(adapters, "detect", lambda _path: SimpleNamespace(name="future-adapter"))
    discovered = search._extra_discovered_sessions((unknown,))
    assert discovered["extra"][0].source == str(unknown.resolve())


def test_record_scope_inference_and_resolution_errors_are_reported(tmp_path, monkeypatch):
    from nyxloom.session_extract import locate

    project = tmp_path / "project"
    project.mkdir()
    source = project / "parent.jsonl"
    source.write_text(json.dumps({
        "type": "user", "sessionId": "parent", "parentUuid": None,
        "cwd": str(project), "message": {"content": "fixture"},
    }) + "\n", encoding="utf-8")
    member = locate.FamilyMember("claude", "parent", source, "primary", cwd=str(project))
    family = locate.SessionFamily("claude", "parent", source, member, (member,))
    project_scope = locate.ProjectScope(project, (family,))

    monkeypatch.setattr(search, "_git_project_root", lambda _cwd: project)
    monkeypatch.setattr(search, "_current_session_ids_by_client", lambda: {})
    monkeypatch.setattr(locate, "resolve_project_families", lambda *_args, **_kwargs: project_scope)
    selected, discovered, _skipped, _diagnostics = search._record_scope_sources(
        scopes=(), project_dir=None, session_ref=None, extra_paths=(), client=None,
        source_roots=None, progress=None,
    )
    assert selected == ("claude",)
    assert [row.session_id for row in discovered["claude"]] == ["parent"]

    selected, discovered, _skipped, _diagnostics = search._record_scope_sources(
        scopes=("project",), project_dir=None, session_ref=None, extra_paths=(),
        client=None, source_roots=None, progress=None,
    )
    assert selected == ("claude",)
    assert [row.session_id for row in discovered["claude"]] == ["parent"]

    monkeypatch.setattr(locate, "resolve_project_families", lambda *_args, **_kwargs:
                        locate.ProjectScope(project, ()))
    with pytest.raises(search.SearchUsageError, match="no source scope was supplied"):
        search._record_scope_sources(
            scopes=(), project_dir=None, session_ref=None, extra_paths=(), client=None,
            source_roots=None, progress=None,
        )

    monkeypatch.setattr(search, "_current_session_ids_by_client", lambda: {
        "claude": frozenset({"parent"}),
    })
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs: family)
    selected, discovered, _skipped, _diagnostics = search._record_scope_sources(
        scopes=("current", "extra"), project_dir=None, session_ref=None,
        extra_paths=(source,), client="claude", source_roots=None, progress=None,
    )
    assert selected == ("claude",)
    assert [row.session_id for row in discovered["claude"]] == ["parent"]

    monkeypatch.setattr(search, "_current_session_ids_by_client", lambda: {})
    monkeypatch.setattr(locate, "resolve_project_families", lambda *_args, **_kwargs:
                        (_ for _ in ()).throw(LocateError("project scan denied")))
    with pytest.raises(search.SearchError, match="project scan denied"):
        search._record_scope_sources(
            scopes=(), project_dir=None, session_ref=None, extra_paths=(), client=None,
            source_roots=None, progress=None,
        )

    monkeypatch.setattr(search, "_git_project_root", lambda _cwd: None)
    monkeypatch.setattr(search, "_current_session_ids_by_client", lambda: {
        "claude": frozenset({"active"}),
    })
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs:
                        (_ for _ in ()).throw(LocateError("active session vanished")))
    with pytest.raises(search.SearchError, match="active session vanished"):
        search._record_scope_sources(
            scopes=("current",), project_dir=None, session_ref=None, extra_paths=(),
            client="claude", source_roots=None, progress=None,
        )

    monkeypatch.setattr(search, "_current_session_ids_by_client", lambda: {})
    with pytest.raises(search.SearchUsageError, match="requires --project-dir"):
        search._record_scope_sources(
            scopes=("project",), project_dir=None, session_ref=None, extra_paths=(),
            client=None, source_roots=None, progress=None,
        )

    monkeypatch.setattr(locate, "resolve_project_families", lambda *_args, **_kwargs:
                        (_ for _ in ()).throw(LocateError("explicit project unavailable")))
    with pytest.raises(search.SearchError, match="explicit project unavailable"):
        search._record_scope_sources(
            scopes=("project",), project_dir=project, session_ref=None, extra_paths=(),
            client=None, source_roots=None, progress=None,
        )

    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs:
                        (_ for _ in ()).throw(LocateError("family source disappeared")))
    with pytest.raises(search.SearchError, match="family source disappeared"):
        search._record_scope_sources(
            scopes=("codex-run-logs",), project_dir=None, session_ref="parent",
            extra_paths=(), client=None, source_roots=None, progress=None,
        )

    monkeypatch.setattr(locate, "resolve_project_families", lambda *_args, **_kwargs:
                        (_ for _ in ()).throw(LocateError("project log scope unavailable")))
    with pytest.raises(search.SearchError, match="project log scope unavailable"):
        search._record_scope_sources(
            scopes=("codex-run-logs",), project_dir=project, session_ref=None,
            extra_paths=(), client=None, source_roots=None, progress=None,
        )

    empty_extra = tmp_path / "empty-extra"
    empty_extra.mkdir()
    with pytest.raises(search.SearchUsageError, match="no searchable sources"):
        search._record_scope_sources(
            scopes=("extra",), project_dir=None, session_ref=None,
            extra_paths=(empty_extra,), client=None, source_roots=None, progress=None,
        )


def test_implicit_extra_scope_and_synthetic_record_context(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "_git_project_root", lambda _cwd: None)
    monkeypatch.setattr(search, "_current_session_ids_by_client", lambda: {})
    note = tmp_path / "notes.txt"
    note.write_text("persisted note", encoding="utf-8")
    selected, discovered, _skipped, _diagnostics = search._record_scope_sources(
        scopes=(), project_dir=None, session_ref=None, extra_paths=(note,), client=None,
        source_roots=None, progress=None,
    )
    assert selected == ("extra",)
    assert discovered["extra"][0].source == str(note.resolve())
    selected, discovered, _skipped, _diagnostics = search._record_scope_sources(
        scopes=("extra",), project_dir=None, session_ref=None, extra_paths=(note,),
        client=None, source_roots=None, progress=None,
    )
    assert selected == ("extra",)
    assert discovered["extra"][0].source == str(note.resolve())

    source = _write_jsonl(
        tmp_path / "rollout-2026-12-10T00-00-00-synthetic-context.jsonl",
        {"type": "session_meta", "payload": {
            "id": "synthetic-context", "session_id": "synthetic-context",
            "cli_version": "0.149.0", "cwd": str(tmp_path),
        }},
        {"type": "event_msg", "subtype": "compact_summary", "payload": {
            "type": "agent_message", "message": "synthetic context needle"},
        },
        {"type": "event_msg", "payload": {
            "type": "agent_message", "message": "ordinary needle answer"},
        },
    )
    results = search.search_record_hits(
        "needle", scopes=("extra",), extra_paths=(source,), context=1,
        index_path=tmp_path / "synthetic-context-index.db",
    )
    assert len(results) == 1
    assert results[0].text == "ordinary needle answer"
    assert [row.text for row in results[0].context_before] == ["synthetic context needle"]

    synthetic_only = search.search_record_hits(
        "synthetic context needle", scopes=("extra",), extra_paths=(source,), context=0,
        index_path=tmp_path / "synthetic-only-index.db",
    )
    assert synthetic_only == []


def test_current_schema_without_projection_metadata_is_rebuilt(tmp_path):
    from nyxloom.harness_index import _SCHEMA_VERSION

    path = tmp_path / "missing-index-meta.db"
    connection = sqlite3.connect(path)
    connection.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")
    connection.execute("CREATE TABLE old_index (value TEXT)")
    connection.commit()
    connection.close()

    HarnessSearchIndex(path)

    connection = sqlite3.connect(path)
    assert connection.execute(
        "SELECT value FROM index_meta WHERE key='projection_version'",
    ).fetchone() is not None
    connection.close()
