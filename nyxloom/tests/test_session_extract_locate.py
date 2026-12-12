"""locate.resolve_session_ref(): a bare session id -> the file/store holding
it. Every adapter root is faked under a tmp HOME (Path.home() reads $HOME on
POSIX), so these exercise the real globbing/priority/ambiguity rules without
touching this machine's own session history.
"""

from __future__ import annotations

import json
import sqlite3
import stat
from pathlib import Path

import pytest
from nyxloom.session_extract import locate
from nyxloom.session_extract.locate import LocateError, escape_cwd, resolve_session_ref

_UUID = "03b58ae4-5a21-4667-bf22-7eb364115ba3"
_OTHER_UUID = "04fcd848-15cb-48c2-b8fe-2ff2f6601000"
# Real shape, verified against all 1117 subagent files on the machine this
# was written on: 17 hex chars, NOT a uuid.
_AGENT_ID = "a36c6ff1d3cc69767"
# Real shape, verified against all 72 sessions in the real local opencode
# store: `ses_` + 26 MIXED-CASE alphanumerics, never pure hex -- deliberately
# mixed-case here so a hex-only trigger pattern (this feature's first design,
# read off the adapter docstring's truncated example) cannot pass these tests.
_OPENCODE_SID = "ses_04bd4e9b4ffeBJm48T6v130DS6"
# Real Reasonix filename stems observed under ~/.reasonix/projects/*/sessions.
_REASONIX_SID = "20260724-001821.579557040-deepseek-v4-flash"
_REASONIX_AGENT_ID = "sa_20260724_001900_000000000_abcdef1234567890"


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    return h


def _claude_session(home: Path, project: str, uuid: str) -> Path:
    d = home / ".claude" / "projects" / project
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{uuid}.jsonl"
    f.write_text("{}\n", encoding="utf-8")
    return f


def _claude_subagent(home: Path, project: str, uuid: str, agent_id: str) -> Path:
    d = home / ".claude" / "projects" / project / uuid / "subagents"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"agent-{agent_id}.jsonl"
    f.write_text("{}\n", encoding="utf-8")
    return f


def _claude_family_file(path: Path, session_id: str, *, cwd: str = "/workspaces/demo") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "type": "user", "sessionId": session_id, "parentUuid": None,
        "cwd": cwd, "message": {"content": "fixture"},
    }) + "\n", encoding="utf-8")
    return path


def _codex_rollout(home: Path, uuid: str, codex_home: str | Path = ".codex") -> Path:
    d = home / codex_home / "sessions" / "2026" / "09" / "12"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"rollout-2026-09-12T10-11-40-{uuid}.jsonl"
    f.write_text("{}\n", encoding="utf-8")
    return f


def _opencode_db(path: Path, session_ids: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE session (id TEXT PRIMARY KEY, time_updated INTEGER);"
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, "
        "time_updated INTEGER, data TEXT);"
        "CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, "
        "time_created INTEGER, time_updated INTEGER, data TEXT);"
    )
    for sid in session_ids:
        conn.execute("INSERT INTO session VALUES (?, 1)", (sid,))
    conn.commit()
    conn.close()
    return path


def _opencode_family_db(path: Path, parent_id: str, child_id: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, agent TEXT, "
        "time_created INTEGER, time_updated INTEGER);"
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, "
        "time_updated INTEGER, data TEXT);"
        "CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, "
        "time_created INTEGER, time_updated INTEGER, data TEXT);"
    )
    conn.execute(
        "INSERT INTO session VALUES (?, NULL, 'parent', 'build', 1, 2)", (parent_id,),
    )
    conn.execute(
        "INSERT INTO session VALUES (?, ?, 'child', 'explore', 2, 3)",
        (child_id, parent_id),
    )
    conn.commit()
    conn.close()
    return path


def _reasonix_session(home: Path, project: str, session_id: str, *, subagent: bool = False) -> Path:
    directory = home / ".reasonix" / "projects" / project / "sessions"
    if subagent:
        directory /= "subagents"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{session_id}.jsonl"
    path.write_text('{"role":"user","content":"fixture"}\n', encoding="utf-8")
    return path


def test_an_existing_path_is_returned_unchanged(tmp_path):
    f = tmp_path / "session.jsonl"
    f.write_text(json.dumps({"sessionId": "s"}) + "\n", encoding="utf-8")
    ref = resolve_session_ref(str(f), tmp_path)
    assert ref.path == f
    assert ref.session_id is None


def test_escape_cwd_mirrors_claude_codes_own_project_dir_naming():
    # Both real shapes seen on this machine's 26 project dirs: a plain cwd,
    # and one with a dot-directory in it (/workspaces/vbpub/.worktrees/x ->
    # -workspaces-vbpub--worktrees-x).
    assert escape_cwd(Path("/workspaces/vbpub")) == "-workspaces-vbpub"
    assert escape_cwd(Path("/workspaces/vbpub/.worktrees/x")) == "-workspaces-vbpub--worktrees-x"


def test_bare_uuid_resolves_to_the_one_claude_code_session_file(home):
    f = _claude_session(home, "-workspaces-vbpub", _UUID)
    assert resolve_session_ref(_UUID, Path("/workspaces/vbpub")).path == f


def test_uuid_is_matched_case_insensitively(home):
    f = _claude_session(home, "-workspaces-vbpub", _UUID)
    assert resolve_session_ref(_UUID.upper(), Path("/workspaces/vbpub")).path == f


def test_a_uuid_found_only_outside_the_cwds_project_dir_still_resolves(home):
    # The cwd-matching directory is a priority, not a restriction: the full
    # scan is what makes resolution correct.
    f = _claude_session(home, "-workspaces-dstdns", _UUID)
    (home / ".claude" / "projects" / "-workspaces-vbpub").mkdir(parents=True)
    assert resolve_session_ref(_UUID, Path("/workspaces/vbpub")).path == f


def test_unique_match_survives_genuinely_empty_project_and_codex_scans(home):
    f = _claude_session(home, "-workspaces-vbpub", _UUID)
    empty_project = home / ".claude" / "projects" / "-workspaces-empty"
    (empty_project / "unrelated-session").mkdir(parents=True)
    (home / ".codex" / "sessions" / "2026" / "09" / "12").mkdir(parents=True)

    assert resolve_session_ref(_UUID, Path("/workspaces/vbpub")).path == f


def test_unique_claude_match_is_not_returned_after_a_project_scan_fails(
    home, monkeypatch
):
    expected = _claude_session(home, "-workspaces-vbpub", _UUID)
    failing_project = home / ".claude" / "projects" / "-workspaces-zbroken"
    failing_project.mkdir(parents=True)
    original_iterdir = Path.iterdir

    def fail_project_scan(path):
        if path == failing_project:
            raise PermissionError("forced project scan failure")
        return original_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", fail_project_scan)

    with pytest.raises(LocateError) as e:
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))

    message = str(e.value)
    assert "indeterminate" in message
    assert "could not scan" in message
    assert str(failing_project) in message
    assert str(expected) not in message


def test_unique_claude_match_is_not_returned_after_a_codex_scan_fails(
    home, monkeypatch
):
    expected = _claude_session(home, "-workspaces-vbpub", _UUID)
    failing_root = home / ".codex" / "sessions"
    failing_root.mkdir(parents=True)
    original_iterdir = Path.iterdir

    def fail_codex_scan(path):
        if path == failing_root:
            raise PermissionError("forced Codex scan failure")
        return original_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", fail_codex_scan)

    with pytest.raises(LocateError) as e:
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))

    message = str(e.value)
    assert "indeterminate" in message
    assert "could not scan" in message
    assert str(failing_root) in message
    assert str(expected) not in message


def test_a_preferred_claude_match_and_another_claude_match_are_ambiguous(home):
    # The cwd-matching directory is searched first for speed, but preference
    # cannot hide a second global match.
    preferred = _claude_session(home, "-workspaces-vbpub", _UUID)
    other = _claude_session(home, "-workspaces-dstdns", _UUID)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))
    message = str(e.value)
    assert "matches 2 sessions" in message
    assert str(preferred) in message and str(other) in message
    assert message.index(str(preferred)) < message.index(str(other))


def test_claude_project_symlink_alias_is_not_a_false_ambiguity(home):
    expected = _claude_session(home, "-workspaces-actual", _UUID)
    projects = home / ".claude" / "projects"
    (projects / "-workspaces-alias").symlink_to(
        projects / "-workspaces-actual", target_is_directory=True,
    )

    resolved = resolve_session_ref(_UUID, Path("/workspaces/vbpub"))
    assert resolved.path.resolve() == expected.resolve()


def test_a_preferred_claude_match_and_a_codex_match_are_ambiguous(home):
    preferred = _claude_session(home, "-workspaces-vbpub", _UUID)
    other = _codex_rollout(home, _UUID)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))
    message = str(e.value)
    assert "matches 2 sessions" in message
    assert str(preferred) in message and str(other) in message
    assert message.index(str(preferred)) < message.index(str(other))


def test_two_matches_outside_the_cwd_error_listing_every_candidate(home):
    a = _claude_session(home, "-workspaces-dstdns", _UUID)
    b = _claude_session(home, "-workspaces-other", _UUID)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))
    assert str(a) in str(e.value) and str(b) in str(e.value)
    assert "matches 2 sessions" in str(e.value)


def test_a_uuid_in_both_a_claude_project_and_a_codex_rollout_is_ambiguous(home):
    a = _claude_session(home, "-workspaces-dstdns", _UUID)
    b = _codex_rollout(home, _UUID)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))
    assert str(a) in str(e.value) and str(b) in str(e.value)


def test_bare_subagent_agent_id_resolves_to_its_own_transcript(home):
    f = _claude_subagent(home, "-workspaces-vbpub", _UUID, _AGENT_ID)
    assert resolve_session_ref(_AGENT_ID, Path("/workspaces/vbpub")).path == f


def test_a_subagent_id_is_never_searched_among_codex_rollouts(home):
    # A 17-hex agentId cannot be a Codex rollout's uuid suffix; the codex
    # glob is skipped entirely for that shape rather than wasted.
    _codex_rollout(home, _UUID)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_AGENT_ID, Path("/workspaces/vbpub"))
    assert "not found under" in str(e.value)


def test_bare_uuid_resolves_to_a_codex_rollout_by_filename_suffix(home):
    f = _codex_rollout(home, _UUID)
    assert resolve_session_ref(_UUID, Path("/workspaces/vbpub")).path == f


def test_codex_home_override_resolves_a_rollout_in_that_home(home, monkeypatch):
    # Keep the configured home outside $HOME so this proves the environment
    # variable is used, rather than accidentally passing through sibling
    # ~/.codex* discovery.
    codex_home = home.parent / "codex2"
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    f = _codex_rollout(home, _UUID, codex_home=codex_home)

    assert locate._codex_sessions_root() == codex_home / "sessions"
    assert resolve_session_ref(_UUID, Path("/workspaces/vbpub")).path == f


def test_same_uuid_in_two_codex_homes_is_ambiguous(home):
    default = _codex_rollout(home, _UUID)
    alternate = _codex_rollout(home, _UUID, codex_home=".codex2")

    with pytest.raises(LocateError) as e:
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))

    message = str(e.value)
    assert "matches 2 sessions" in message
    assert str(default) in message and str(alternate) in message


def test_codex_symlinked_home_is_searched_once(home):
    expected = _codex_rollout(home, _UUID)
    (home / ".codex2").symlink_to(home / ".codex", target_is_directory=True)

    roots = locate._codex_sessions_roots()
    assert roots == [home / ".codex" / "sessions"]
    assert locate._codex_matches(_UUID) == [expected]


def test_codex_directory_symlink_cycle_does_not_repeat_a_rollout(home):
    expected = _codex_rollout(home, _UUID)
    sessions = home / ".codex" / "sessions"
    (sessions / "loop").symlink_to(sessions, target_is_directory=True)

    assert locate._codex_matches(_UUID) == [expected]


def test_no_match_errors_and_names_where_it_looked(home):
    _claude_session(home, "-workspaces-vbpub", _OTHER_UUID)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))
    assert ".claude/projects" in str(e.value) and ".codex/sessions" in str(e.value)


def test_claude_family_resolves_parent_and_exact_metadata_sidecars(home):
    project = home / ".claude" / "projects" / "-workspaces-demo"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    subagents = project / parent_id / "subagents"
    ids = ("aaaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbbb", "ccccccccccccccccc")
    for index, agent_id in enumerate(ids, 1):
        _claude_family_file(
            subagents / f"agent-{agent_id}.jsonl", agent_id, cwd="/workspaces/demo",
        )
        (subagents / f"agent-{agent_id}.meta.json").write_text(json.dumps({
            "parentAgentId": parent_id, "spawnDepth": index,
            "agentType": f"type-{index}", "description": f"description-{index}",
        }), encoding="utf-8")

    by_parent = locate.resolve_session_family(str(parent))
    by_child = locate.resolve_session_family(ids[0], Path("/workspaces/demo"))

    assert by_parent.status == "complete"
    assert by_parent.root_session_id == parent_id
    assert len(by_parent.members) == 4
    child = next(member for member in by_parent.members if member.subagent_id == ids[0])
    assert (child.parent_id, child.spawn_depth, child.agent_type, child.description) == (
        parent_id, 1, "type-1", "description-1",
    )
    assert by_child.members == by_parent.members
    assert by_child.sidecars == by_parent.sidecars


def test_claude_family_collects_exact_controller_run_logs(home):
    project_cwd = home / "project"
    launcher = project_cwd / "scripts" / "controller" / "codex-impl.sh"
    run_log = project_cwd / "scripts" / "controller" / "runs" / "run-123.jsonl"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("#!/bin/sh\n", encoding="utf-8")
    run_log.parent.mkdir(parents=True)
    run_log.write_text("{}\n", encoding="utf-8")
    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = home / ".claude" / "projects" / "-workspaces-demo" / f"{parent_id}.jsonl"
    parent.parent.mkdir(parents=True)
    parent.write_text(json.dumps({
        "type": "assistant", "sessionId": parent_id, "parentUuid": None,
        "cwd": str(project_cwd),
        "message": {"content": [{
            "type": "tool_use", "name": "Bash", "id": "call-1",
            "input": {"command": "scripts/controller/codex-impl.sh brief.md run-123"},
        }]},
    }) + "\n", encoding="utf-8")

    family = locate.resolve_session_family(str(parent))

    assert family.status == "complete"
    assert family.run_logs == (run_log,)


def test_claude_family_names_missing_malformed_and_orphan_sidecars(home):
    project = home / ".claude" / "projects" / "-workspaces-demo"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    subagents = project / parent_id / "subagents"
    missing_id = "aaaaaaaaaaaaaaaaa"
    malformed_id = "bbbbbbbbbbbbbbbbb"
    orphan_id = "ccccccccccccccccc"
    _claude_family_file(subagents / f"agent-{missing_id}.jsonl", missing_id)
    _claude_family_file(subagents / f"agent-{malformed_id}.jsonl", malformed_id)
    (subagents / f"agent-{malformed_id}.meta.json").write_text("{broken", encoding="utf-8")
    (subagents / f"agent-{orphan_id}.meta.json").write_text("{}", encoding="utf-8")

    family = locate.resolve_session_family(str(parent))

    assert family.status == "partial"
    assert {issue.code for issue in family.issues} >= {
        "missing_sidecar", "malformed_sidecar", "orphan_sidecar",
    }


def test_claude_family_marks_unreadable_sidecar_indeterminate(home, monkeypatch):
    project = home / ".claude" / "projects" / "-workspaces-demo"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    subagents = project / parent_id / "subagents"
    agent_id = "aaaaaaaaaaaaaaaaa"
    _claude_family_file(subagents / f"agent-{agent_id}.jsonl", agent_id)
    sidecar = subagents / f"agent-{agent_id}.meta.json"
    sidecar.write_text("{}", encoding="utf-8")
    original_read_text = Path.read_text

    def unreadable(path: Path, *args, **kwargs):
        if path == sidecar:
            raise PermissionError("forced sidecar read failure")
        return original_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unreadable)
    family = locate.resolve_session_family(str(parent))

    assert family.status == "indeterminate"
    assert any(issue.code == "unreadable_sidecar" for issue in family.issues)


def test_claude_family_deduplicates_hard_linked_transcript_aliases(home):
    project = home / ".claude" / "projects" / "-workspaces-demo"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    subagents = project / parent_id / "subagents"
    agent_id = "aaaaaaaaaaaaaaaaa"
    child = _claude_family_file(subagents / f"agent-{agent_id}.jsonl", agent_id)
    (subagents / f"agent-{agent_id}.meta.json").write_text("{}", encoding="utf-8")
    alias = subagents / "agent-bbbbbbbbbbbbbbbbb.jsonl"
    alias.hardlink_to(child)

    family = locate.resolve_session_family(str(parent))

    assert len(family.members) == 2
    assert any(issue.code == "duplicate_file_alias" for issue in family.issues)


def test_opencode_family_keeps_distinct_sessions_in_one_store(home, monkeypatch):
    parent_id = "ses_parentAbc123"
    child_id = "ses_childXyz456"
    db = _opencode_family_db(home / "opencode.db", parent_id, child_id)
    monkeypatch.setenv("OPENCODE_DB", str(db))

    family = locate.resolve_session_family(child_id)

    assert family.status == "complete"
    assert family.root_session_id == parent_id
    assert family.primary is not None and family.primary.session_id == parent_id
    assert {member.session_id for member in family.members} == {parent_id, child_id}
    assert all(member.path == db for member in family.members)


def test_opencode_store_path_alone_does_not_select_an_arbitrary_family(home, monkeypatch):
    db = _opencode_family_db(
        home / "opencode.db", "ses_parentAbc123", "ses_childXyz456",
    )
    with pytest.raises(LocateError, match="names a store, not one session"):
        locate.resolve_session_family(str(db))


def test_project_scope_matches_source_cwd_and_returns_the_whole_claude_family(home, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    store = home / ".claude" / "projects" / "different-escaped-name"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = _claude_family_file(store / f"{parent_id}.jsonl", parent_id, cwd="/other")
    agent_id = "aaaaaaaaaaaaaaaaa"
    child = _claude_family_file(
        store / parent_id / "subagents" / f"agent-{agent_id}.jsonl",
        agent_id,
        cwd=str(project),
    )
    (child.parent / f"agent-{agent_id}.meta.json").write_text(json.dumps({
        "parentAgentId": parent_id, "spawnDepth": 1,
        "agentType": "explore", "description": "project-scoped child",
    }), encoding="utf-8")

    by_path = locate.resolve_session_family(str(parent))
    by_project = locate.resolve_project_families(project, clients=("claude",))

    assert by_project.status == "complete"
    assert len(by_project.families) == 1
    family = by_project.families[0]
    assert family.root_session_id == by_path.root_session_id
    assert family.members == by_path.members


def test_project_scope_does_not_trust_claude_escaped_store_name_alone(home, tmp_path):
    project = tmp_path / "work"
    project.mkdir()
    project_store = home / ".claude" / "projects" / escape_cwd(project)
    session_id = "12345678-1234-1234-1234-123456789abc"
    _claude_family_file(project_store / f"{session_id}.jsonl", session_id, cwd="/other")

    scope = locate.resolve_project_families(project, clients=("claude",))

    assert scope.families == ()
    assert scope.status == "complete"


def test_project_scope_reports_claude_conversation_without_identity_metadata(home, tmp_path):
    project = tmp_path / "work"
    project.mkdir()
    candidate = home / ".claude" / "projects" / escape_cwd(project) / "broken.jsonl"
    candidate.parent.mkdir(parents=True)
    candidate.write_text(
        '{"type":"user","message":{"content":"conversation without identity"}}\n',
        encoding="utf-8",
    )

    scope = locate.resolve_project_families(project, clients=("claude",))

    assert scope.families == ()
    assert scope.status == "partial"
    assert [(issue.code, issue.client) for issue in scope.issues] == [
        ("missing_project_metadata", "claude"),
    ]


def test_project_scope_uses_codex_recorded_cwd_and_parent_links(home, tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    sessions = home / ".codex" / "sessions" / "2026" / "12" / "10"
    sessions.mkdir(parents=True)
    parent_id = "thread-parent"
    child_id = "thread-child"
    parent = sessions / "rollout-2026-12-10T00-00-00-parent.jsonl"
    child = sessions / "rollout-2026-12-10T00-00-01-child.jsonl"
    parent.write_text(json.dumps({"type": "session_meta", "payload": {
        "id": parent_id, "session_id": parent_id, "cwd": "/other",
        "cli_version": "1",
    }}) + "\n", encoding="utf-8")
    child.write_text(json.dumps({"type": "session_meta", "payload": {
        "id": child_id, "session_id": parent_id, "cwd": str(project),
        "cli_version": "1", "thread_source": "subagent",
        "forked_from_id": parent_id,
        "source": {"subagent": {"thread_spawn": {
            "parent_thread_id": parent_id, "depth": 1,
        }}},
    }}) + "\n", encoding="utf-8")
    monkeypatch.delenv("CODEX_HOME", raising=False)

    scope = locate.resolve_project_families(project, clients=("codex",))

    assert len(scope.families) == 1
    assert {member.session_id for member in scope.families[0].members} == {
        parent_id, child_id,
    }
    assert scope.families[0].primary is not None
    assert scope.families[0].primary.session_id == parent_id


def test_project_scope_uses_pi_header_cwd(home, tmp_path, monkeypatch):
    project = tmp_path / "pi-project"
    project.mkdir()
    sessions = home / ".pi" / "agent" / "sessions" / "encoded"
    sessions.mkdir(parents=True)
    session_id = "01a1dcc0-b884-7689-9e1d-32f8a3e1e963"
    path = sessions / f"2026-12-10T00-00-00-000Z_{session_id}.jsonl"
    path.write_text(json.dumps({
        "type": "session", "version": 3, "id": session_id, "cwd": str(project),
    }) + "\n", encoding="utf-8")
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)

    scope = locate.resolve_project_families(project, clients=("pi",))

    assert len(scope.families) == 1
    assert scope.families[0].primary is not None
    assert scope.families[0].primary.path == path


def test_project_scope_collapses_hard_linked_pi_family_aliases(
    home, tmp_path, monkeypatch,
):
    from types import SimpleNamespace

    from nyxloom.session_extract import sessions

    project = tmp_path / "pi-project"
    project.mkdir()
    first = tmp_path / "first.jsonl"
    first.write_text(json.dumps({
        "type": "session", "version": 3, "id": "pi-session", "cwd": str(project),
    }) + "\n", encoding="utf-8")
    alias = tmp_path / "alias.jsonl"
    alias.hardlink_to(first)
    headers = [
        SimpleNamespace(id="pi-session", path=str(path), cwd=str(project))
        for path in (first, alias)
    ]
    monkeypatch.setattr(
        sessions, "list_pi_session_headers_from_roots", lambda _roots: headers,
    )

    scope = locate.resolve_project_families(project, clients=("pi",))

    assert len(scope.families) == 1
    assert len(scope.families[0].members) == 1
    assert scope.families[0].members[0].session_id == "pi-session"


@pytest.mark.parametrize(
    ("stat_error", "expected_issue"),
    [
        (FileNotFoundError, "missing_pi_session"),
        (PermissionError, "unreadable_pi_session"),
    ],
)
def test_project_pi_scope_handles_disappeared_or_unreadable_identity(
    home, tmp_path, monkeypatch, stat_error, expected_issue,
):
    from types import SimpleNamespace

    from nyxloom.session_extract import sessions

    project = tmp_path / "pi-project"
    project.mkdir()
    path = tmp_path / "session.jsonl"
    path.write_text("{}\n", encoding="utf-8")
    headers = [SimpleNamespace(id="pi-session", path=str(path), cwd=str(project))]
    monkeypatch.setattr(
        sessions, "list_pi_session_headers_from_roots", lambda _roots: headers,
    )
    original_stat = Path.stat

    def fail_identity(candidate, *args, **kwargs):
        if candidate == path:
            raise stat_error("fixture identity failure")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_identity)
    scope = locate.resolve_project_families(project, clients=("pi",))

    assert scope.families == ()
    assert len(scope.issues) == 1
    issue = scope.issues[0]
    assert issue.code == expected_issue
    assert issue.path == path
    assert issue.client == "pi"
    assert issue.disposition == (
        "partial" if expected_issue == "missing_pi_session" else "indeterminate"
    )
    assert scope.status == (
        "partial" if expected_issue == "missing_pi_session" else "indeterminate"
    )


def test_pi_and_reasonix_family_resolution_use_native_session_ids(home, tmp_path):
    pi_path = tmp_path / "2026-12-10T00-00-00-000Z_pi-native-id.jsonl"
    pi_path.write_text(json.dumps({
        "type": "session", "version": 3, "id": "pi-native-id", "cwd": str(tmp_path),
    }) + "\n", encoding="utf-8")
    pi_family = locate._adapter_session_family(locate.SessionRef(pi_path), "pi")

    reasonix_path = _reasonix_session(home, "-workspaces-vbpub", _REASONIX_SID)
    reasonix_family = locate._adapter_session_family(
        locate.SessionRef(reasonix_path), "reasonix",
    )

    assert pi_family.primary is not None
    assert pi_family.primary.session_id == "pi-native-id"
    assert reasonix_family.primary is not None
    assert reasonix_family.primary.session_id == _REASONIX_SID


def test_project_scope_uses_opencode_directory_and_returns_parent_family(home, tmp_path, monkeypatch):
    project = tmp_path / "opencode-project"
    project.mkdir()
    db = home / "opencode.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, agent TEXT, "
        "time_created INTEGER, time_updated INTEGER, directory TEXT);"
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, "
        "time_updated INTEGER, data TEXT);"
        "CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, "
        "time_created INTEGER, time_updated INTEGER, data TEXT);"
    )
    parent_id, child_id = "ses_parentAbc123", "ses_childXyz456"
    conn.execute(
        "INSERT INTO session VALUES (?, NULL, 'parent', 'build', 1, 2, '/other')",
        (parent_id,),
    )
    conn.execute(
        "INSERT INTO session VALUES (?, ?, 'child', 'explore', 2, 3, ?)",
        (child_id, parent_id, str(project)),
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("OPENCODE_DB", str(db))

    scope = locate.resolve_project_families(project, clients=("opencode",))

    assert len(scope.families) == 1
    assert {member.session_id for member in scope.families[0].members} == {
        parent_id, child_id,
    }
    assert scope.families[0].primary is not None
    assert scope.families[0].primary.session_id == parent_id


def test_an_unrecognized_ref_shape_errors_without_searching(home):
    with pytest.raises(LocateError) as e:
        resolve_session_ref("not-a-session-id", Path("/workspaces/vbpub"))
    assert "neither an existing path nor a recognized session id" in str(e.value)


def test_opencode_session_id_resolves_to_its_store_and_carries_the_id(home):
    sid = _OPENCODE_SID
    db = _opencode_db(home / ".local" / "share" / "opencode" / "opencode.db", [sid, "ses_dead"])
    ref = resolve_session_ref(sid, Path("/workspaces/vbpub"))
    assert ref.path == db
    assert ref.session_id == sid


def test_opencode_database_symlink_alias_is_not_a_false_ambiguity(
    home, tmp_path, monkeypatch,
):
    db = _opencode_db(tmp_path / "opencode.db", [_OPENCODE_SID])
    alias = tmp_path / "opencode-alias.db"
    alias.symlink_to(db)
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [db, alias])

    assert locate._opencode_matches(_OPENCODE_SID) == [db]


def test_opencode_lookup_honors_xdg_data_home(home, tmp_path, monkeypatch):
    sid = _OPENCODE_SID
    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))
    db = _opencode_db(xdg / "opencode" / "opencode.db", [sid])
    assert resolve_session_ref(sid, Path("/workspaces/vbpub")).path == db


def test_an_opencode_id_in_two_stores_is_ambiguous(home, tmp_path, monkeypatch):
    sid = _OPENCODE_SID
    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))
    a = _opencode_db(xdg / "opencode" / "opencode.db", [sid])
    b = _opencode_db(home / ".local" / "share" / "opencode" / "opencode.db", [sid])
    with pytest.raises(LocateError) as e:
        resolve_session_ref(sid, Path("/workspaces/vbpub"))
    assert str(a) in str(e.value) and str(b) in str(e.value)
    assert "--opencode-session" in str(e.value)


def test_an_unknown_opencode_id_errors_naming_the_stores_searched(home):
    _opencode_db(home / ".local" / "share" / "opencode" / "opencode.db", ["ses_other"])
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    message = str(e.value)
    assert "opencode.db" in message
    assert "not found" in message
    assert "indeterminate" not in message


def test_bare_reasonix_session_id_resolves_to_the_primary_file(home):
    path = _reasonix_session(home, "-workspaces-vbpub", _REASONIX_SID)
    ref = resolve_session_ref(_REASONIX_SID, Path("/workspaces/vbpub"))
    assert ref.path == path
    assert ref.session_id is None


def test_bare_reasonix_subagent_id_resolves_to_the_subagents_file(home):
    path = _reasonix_session(
        home, "-workspaces-vbpub", _REASONIX_AGENT_ID, subagent=True
    )
    assert resolve_session_ref(_REASONIX_AGENT_ID, Path("/workspaces/vbpub")).path == path


def test_reasonix_event_snapshot_companion_is_not_a_bare_session_match(home):
    directory = home / ".reasonix" / "projects" / "-workspaces-vbpub" / "sessions"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{_REASONIX_SID}.events.jsonl").write_text(
        '{"type":"replace","messages":[]}\n', encoding="utf-8"
    )
    with pytest.raises(LocateError) as exc:
        resolve_session_ref(_REASONIX_SID, Path("/workspaces/vbpub"))
    assert "Reasonix" in str(exc.value)
    assert "not found" in str(exc.value)


def test_two_reasonix_projects_with_the_same_session_id_are_ambiguous(home):
    first = _reasonix_session(home, "-workspaces-vbpub", _REASONIX_SID)
    second = _reasonix_session(home, "-workspaces-other", _REASONIX_SID)
    with pytest.raises(LocateError) as exc:
        resolve_session_ref(_REASONIX_SID, Path("/workspaces/vbpub"))
    message = str(exc.value)
    assert "matches 2 sessions" in message
    assert str(first) in message and str(second) in message


def test_reasonix_scan_ignores_a_non_directory_project_entry(home):
    root = home / ".reasonix" / "projects"
    root.mkdir(parents=True)
    (root / "not-a-project").write_text("not a directory", encoding="utf-8")
    assert locate._reasonix_matches(_REASONIX_SID) == []


def test_reasonix_scan_ignores_nonmatching_subagent_files(home):
    directory = (
        home / ".reasonix" / "projects" / "-workspaces-vbpub" / "sessions" / "subagents"
    )
    directory.mkdir(parents=True)
    (directory / "other-session.jsonl").write_text("{}\n", encoding="utf-8")
    wanted = directory / f"{_REASONIX_SID}.jsonl"
    wanted.write_text("{}\n", encoding="utf-8")
    assert locate._reasonix_matches(_REASONIX_SID) == [wanted]


def test_xdg_data_home_equal_to_the_default_is_not_searched_twice(home, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    assert locate._opencode_db_candidates() == [
        home / ".local" / "share" / "opencode" / "opencode.db"
    ]


def test_opencode_db_equal_to_xdg_store_is_not_searched_twice(home, tmp_path, monkeypatch):
    xdg = tmp_path / "xdg"
    configured = xdg / "opencode" / "opencode.db"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))
    monkeypatch.setenv("OPENCODE_DB", str(configured))

    assert locate._opencode_db_candidates() == [
        configured,
        home / ".local" / "share" / "opencode" / "opencode.db",
    ]


def test_a_non_opencode_sqlite_file_at_the_default_path_is_skipped(home):
    # sniff() is the gate, not the filename: a DB without session/message/part
    # is not an opencode store and must not swallow the lookup.
    db = home / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE unrelated (x INTEGER)")
    conn.commit()
    conn.close()
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    assert "not found" in str(e.value)
    assert "indeterminate" not in str(e.value)


def test_a_preferred_project_with_two_matching_layouts_is_ambiguous(home):
    _claude_session(home, "-workspaces-vbpub", _UUID)
    _claude_subagent(home, "-workspaces-vbpub", _UUID, _UUID)
    with pytest.raises(LocateError, match="matches 2 sessions"):
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))


def test_non_directory_children_of_the_projects_root_are_ignored(home):
    root = home / ".claude" / "projects"
    root.mkdir(parents=True)
    (root / "not-a-project-directory").write_text("file", encoding="utf-8")
    with pytest.raises(LocateError):
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))


def test_duplicate_candidate_paths_are_deduplicated(home, monkeypatch):
    root = home / ".claude" / "projects"
    project = root / "-workspaces-other"
    project.mkdir(parents=True)
    candidate = project / f"{_UUID}.jsonl"
    candidate.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(locate, "_claude_matches_in", lambda *_args: [candidate, candidate])
    assert resolve_session_ref(_UUID, Path("/workspaces/vbpub")).path == candidate


def test_claude_lookup_ignores_dangling_session_and_subagent_aliases(home):
    expected = _claude_session(home, "-workspaces-vbpub", _UUID)
    project = home / ".claude" / "projects" / "-workspaces-stale"
    project.mkdir(parents=True)
    (project / f"{_UUID}.jsonl").symlink_to(project / "removed-session.jsonl")
    stale_subagent = project / "parent" / "subagents" / f"agent-{_UUID}.jsonl"
    stale_subagent.parent.mkdir(parents=True)
    stale_subagent.symlink_to(stale_subagent.parent / "removed-agent.jsonl")

    assert resolve_session_ref(_UUID, Path("/workspaces/vbpub")).path == expected


def test_scan_directory_distinguishes_missing_non_directory_and_scan_errors(tmp_path, monkeypatch):
    with pytest.raises(LocateError, match="could not inspect"):
        locate._scan_directory(tmp_path / "missing")

    regular = tmp_path / "regular"
    regular.write_text("file", encoding="utf-8")
    assert locate._scan_directory(regular) == []

    original_stat = locate.Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == tmp_path / "denied":
            raise PermissionError("metadata denied")
        return original_stat(path, *args, **kwargs)

    denied = tmp_path / "denied"
    denied.mkdir()
    monkeypatch.setattr(locate.Path, "stat", fail_stat)
    with pytest.raises(LocateError, match="could not inspect"):
        locate._scan_directory(denied)


def test_scan_directory_treats_a_disappearing_directory_as_configured(tmp_path, monkeypatch):
    disappearing = tmp_path / "disappearing"
    disappearing.mkdir()
    original_iterdir = Path.iterdir

    def fail_iterdir(path):
        if path == disappearing:
            raise FileNotFoundError("directory disappeared")
        return original_iterdir(path)

    monkeypatch.setattr(locate.Path, "iterdir", fail_iterdir)
    assert locate._scan_directory(disappearing, missing_ok=True) == []
    with pytest.raises(LocateError, match="could not scan"):
        locate._scan_directory(disappearing)


def test_optional_entry_mode_skips_missing_targets_but_reports_permission_errors(
    tmp_path, monkeypatch,
):
    missing = tmp_path / "missing.jsonl"
    assert locate._entry_mode_if_present(missing) is None
    denied = tmp_path / "denied.jsonl"
    denied.touch()
    original_stat = Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("metadata denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", fail_stat)
    with pytest.raises(LocateError, match="could not inspect.*PermissionError"):
        locate._entry_mode_if_present(denied)


def test_claude_match_scan_ignores_a_non_directory_non_file_entry(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    odd = project / f"{_UUID}.jsonl"
    odd.write_text("not a session", encoding="utf-8")
    original_entry_mode = locate._entry_mode_if_present

    def fake_entry_mode(path):
        if path == odd:
            return stat.S_IFIFO
        return original_entry_mode(path)

    monkeypatch.setattr(locate, "_entry_mode_if_present", fake_entry_mode)
    assert locate._claude_matches_in(project, _UUID) == []


def test_claude_match_scan_ignores_a_non_directory_non_file_nested_entry(
    tmp_path, monkeypatch
):
    project = tmp_path / "project"
    nested = project / _UUID / "subagents"
    nested.mkdir(parents=True)
    odd = nested / "socket-like"
    odd.write_text("not a session", encoding="utf-8")
    original_entry_mode = locate._entry_mode_if_present

    def fake_entry_mode(path):
        if path == odd:
            return stat.S_IFIFO
        return original_entry_mode(path)

    monkeypatch.setattr(locate, "_entry_mode_if_present", fake_entry_mode)
    assert locate._claude_matches_in(project, _AGENT_ID) == []


def test_codex_match_scan_ignores_a_non_directory_non_file_entry(
    home, tmp_path, monkeypatch
):
    root = tmp_path / "sessions"
    root.mkdir()
    odd = root / f"{_UUID}.jsonl"
    odd.write_text("not a rollout", encoding="utf-8")
    original_entry_mode = locate._entry_mode_if_present

    def fake_entry_mode(path):
        if path == odd:
            return stat.S_IFIFO
        return original_entry_mode(path)

    monkeypatch.setattr(locate, "_codex_sessions_root", lambda: root)
    monkeypatch.setattr(locate, "_entry_mode_if_present", fake_entry_mode)
    assert locate._codex_matches(_UUID) == []


def test_codex_root_alias_discovery_refuses_stat_errors(home, monkeypatch):
    root = home / ".codex" / "sessions"
    monkeypatch.setattr(locate, "_codex_sessions_root", lambda: root)
    original_stat = Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == root:
            raise PermissionError("root metadata denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", fail_stat)
    with pytest.raises(LocateError, match="could not inspect.*root metadata denied"):
        locate._codex_sessions_roots()


def test_physical_path_dedupe_skips_missing_and_refuses_indeterminate_paths(
    tmp_path, monkeypatch,
):
    missing = tmp_path / "missing.jsonl"
    assert locate._unique_physical_paths(
        [missing, missing], missing_ok=True
    ) == []

    original_stat = Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == missing:
            raise PermissionError("file metadata denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", fail_stat)
    with pytest.raises(LocateError, match="could not inspect.*file metadata denied"):
        locate._unique_physical_paths([missing])


def test_codex_match_scan_handles_root_types_and_unreadable_roots(
    home, tmp_path, monkeypatch,
):
    regular = tmp_path / "not-a-directory"
    regular.touch()
    monkeypatch.setattr(locate, "_codex_sessions_roots", lambda: [regular])
    assert locate._codex_matches(_UUID) == []

    root = tmp_path / "denied-root"
    root.mkdir()
    monkeypatch.setattr(locate, "_codex_sessions_roots", lambda: [root])
    original_stat = Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == root:
            raise PermissionError("root stat denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", fail_stat)
    with pytest.raises(LocateError, match="could not inspect.*root stat denied"):
        locate._codex_matches(_UUID)


def test_codex_match_scan_skips_a_child_that_disappears_during_descent(
    home, tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    nested = root / "nested"
    nested.mkdir(parents=True)
    monkeypatch.setattr(locate, "_codex_sessions_roots", lambda: [root])
    original_stat = Path.stat
    nested_stat_calls = 0

    def disappear_on_descent(path, *args, **kwargs):
        nonlocal nested_stat_calls
        if path == nested:
            nested_stat_calls += 1
            if nested_stat_calls == 2:
                raise FileNotFoundError("child disappeared")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", disappear_on_descent)
    assert locate._codex_matches(_UUID) == []


def test_codex_match_scan_skips_entries_and_files_that_disappear(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    root.mkdir()
    vanished_entry = root / f"rollout-a-{_UUID}.jsonl"
    vanished_entry.write_text("{}\n", encoding="utf-8")
    vanished_file = root / f"rollout-b-{_UUID}.jsonl"
    vanished_file.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(locate, "_codex_sessions_roots", lambda: [root])

    original_stat = Path.stat
    stat_calls = {vanished_entry: 0, vanished_file: 0}

    def disappear_during_scan(path, *args, **kwargs):
        if path in stat_calls:
            stat_calls[path] += 1
            if path == vanished_entry and stat_calls[path] == 1:
                raise FileNotFoundError("entry vanished before inspection")
            if path == vanished_file and stat_calls[path] == 2:
                raise FileNotFoundError("file vanished before identity")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", disappear_during_scan)
    assert locate._codex_matches(_UUID) == []


def test_wanted_session_that_vanishes_before_resolution_is_not_found(
    home, monkeypatch,
):
    project = home / ".claude" / "projects" / "-workspaces-vbpub"
    project.mkdir(parents=True)
    candidate = project / f"{_UUID}.jsonl"
    candidate.touch()
    monkeypatch.setattr(locate, "_claude_matches_in", lambda *_args: [candidate])
    monkeypatch.setattr(locate, "_codex_matches", lambda *_args: [])
    monkeypatch.setattr(locate, "_pi_matches", lambda *_args: [])
    original_stat = Path.stat

    def vanished(path, *args, **kwargs):
        if path == candidate:
            raise FileNotFoundError("session removed during lookup")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", vanished)
    with pytest.raises(LocateError, match="session .* not found"):
        resolve_session_ref(_UUID, Path("/workspaces/vbpub"))


def test_codex_match_scan_deduplicates_physical_file_aliases_and_reports_stat_failure(
    home, tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    transcript = _codex_rollout(home, _UUID, codex_home=root.parent)
    alias = root / f"rollout-alias-{_UUID}.jsonl"
    alias.symlink_to(transcript)
    monkeypatch.setattr(locate, "_codex_sessions_roots", lambda: [root])
    matches = locate._codex_matches(_UUID)
    assert len(matches) == 1

    original_stat = Path.stat
    calls = 0

    def fail_matching_stat(path, *args, **kwargs):
        nonlocal calls
        if path == transcript:
            calls += 1
            if calls == 2:
                raise PermissionError("rollout stat denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", fail_matching_stat)
    with pytest.raises(LocateError, match="could not inspect.*rollout stat denied"):
        locate._codex_matches(_UUID)


def test_opencode_lookup_reports_a_database_open_failure_as_indeterminate(home, monkeypatch):
    db = home / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"not a database")
    from nyxloom.session_extract.adapters import opencode

    monkeypatch.setattr(opencode, "sniff", lambda _path: True)

    def fail_connect(*_args, **_kwargs):
        raise locate.sqlite3.OperationalError("locked")

    monkeypatch.setattr(locate.sqlite3, "connect", fail_connect)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    assert "indeterminate" in str(e.value)
    assert "query failed" in str(e.value)
    assert "not found" not in str(e.value)


def test_opencode_lookup_reports_a_query_error_as_indeterminate(home, monkeypatch):
    db = home / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE unrelated (x INTEGER)")
    conn.commit()
    conn.close()
    from nyxloom.session_extract.adapters import opencode

    monkeypatch.setattr(opencode, "sniff", lambda _path: True)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    assert "indeterminate" in str(e.value)
    assert "query failed" in str(e.value)
    assert "not found" not in str(e.value)


def test_opencode_sniff_failure_is_indeterminate_not_no_match(home, monkeypatch):
    db = home / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"not a database")
    from nyxloom.session_extract.adapters import opencode

    def fail_sniff(_path):
        raise OSError("permission denied")

    monkeypatch.setattr(opencode, "sniff", fail_sniff)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    assert "indeterminate" in str(e.value)
    assert "sniff failed" in str(e.value)
    assert "not found" not in str(e.value)


def test_opencode_match_is_not_resolved_when_another_store_is_indeterminate(
    home, tmp_path, monkeypatch
):
    sid = _OPENCODE_SID
    xdg = tmp_path / "xdg"
    good = _opencode_db(xdg / "opencode" / "opencode.db", [sid])
    bad = home / ".local" / "share" / "opencode" / "opencode.db"
    bad.parent.mkdir(parents=True)
    bad.write_bytes(b"locked database")
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))

    from nyxloom.session_extract.adapters import opencode

    monkeypatch.setattr(opencode, "sniff", lambda _path: True)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(sid, Path("/workspaces/vbpub"))
    message = str(e.value)
    assert "indeterminate" in message
    assert str(bad) in message
    assert str(good) not in message


def test_opencode_lookup_reports_a_store_stat_failure_as_indeterminate(home, monkeypatch):
    db = home / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"candidate")
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [db])

    original_stat = locate.Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == db:
            raise PermissionError("metadata denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", fail_stat)
    with pytest.raises(LocateError) as e:
        locate._opencode_matches(_OPENCODE_SID)
    message = str(e.value)
    assert "indeterminate" in message
    assert "path lookup failed" in message
    assert "metadata denied" in message


def test_a_non_regular_opencode_candidate_is_skipped_as_a_negative(home, monkeypatch):
    db = home / ".local" / "share" / "opencode" / "opencode.db"
    db.mkdir(parents=True)
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [db])

    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    assert "not found" in str(e.value)
    assert "indeterminate" not in str(e.value)


def test_opencode_false_sniff_on_expected_schema_is_indeterminate(home, monkeypatch):
    db = _opencode_db(home / ".local" / "share" / "opencode" / "opencode.db", [])
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [db])
    from nyxloom.session_extract.adapters import opencode

    monkeypatch.setattr(opencode, "sniff", lambda _path: False)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    message = str(e.value)
    assert "indeterminate" in message
    assert "sniff failed" in message
    assert "expected opencode tables" in message


def test_opencode_probe_failure_after_a_false_sniff_is_indeterminate(home, monkeypatch):
    db = home / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"candidate")
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [db])
    from nyxloom.session_extract.adapters import opencode

    monkeypatch.setattr(opencode, "sniff", lambda _path: False)

    def fail_connect(*_args, **_kwargs):
        raise locate.sqlite3.OperationalError("probe locked")

    monkeypatch.setattr(locate.sqlite3, "connect", fail_connect)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    message = str(e.value)
    assert "indeterminate" in message
    assert "sniff failed" in message
    assert "probe locked" in message


def test_opencode_query_cleanup_failure_is_indeterminate(home, monkeypatch):
    db = home / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"candidate")
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [db])
    from nyxloom.session_extract.adapters import opencode

    monkeypatch.setattr(opencode, "sniff", lambda _path: True)

    class Cursor:
        def fetchone(self):
            return None

    class Connection:
        def execute(self, *_args):
            return Cursor()

        def close(self):
            raise RuntimeError("query close failed")

    monkeypatch.setattr(locate.sqlite3, "connect", lambda *_args, **_kwargs: Connection())
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    message = str(e.value)
    assert "indeterminate" in message
    assert "query cleanup failed" in message
    assert "query close failed" in message


def test_opencode_probe_cleanup_failure_is_indeterminate(home, monkeypatch):
    db = home / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"candidate")
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [db])
    from nyxloom.session_extract.adapters import opencode

    monkeypatch.setattr(opencode, "sniff", lambda _path: False)

    class Cursor:
        def fetchall(self):
            return []

    class Connection:
        def execute(self, *_args):
            return Cursor()

        def close(self):
            raise RuntimeError("probe close failed")

    monkeypatch.setattr(locate.sqlite3, "connect", lambda *_args, **_kwargs: Connection())
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_OPENCODE_SID, Path("/workspaces/vbpub"))
    message = str(e.value)
    assert "indeterminate" in message
    assert "sniff failed" in message
    assert "probe close failed" in message


# --- pi session directories ---------------------------------------------------

_PI_UUID = "01a1dcc0-b884-7689-9e1d-32f8a3e1e963"


def _pi_session(home: Path, uuid: str, *, root: Path | None = None, project: str = "--workspaces-repo--") -> Path:
    sessions = (root or (home / ".pi" / "agent" / "sessions")) / project
    sessions.mkdir(parents=True, exist_ok=True)
    path = sessions / f"2026-01-01T00-00-00-000Z_{uuid}.jsonl"
    path.write_text("{}\n", encoding="utf-8")
    return path


def test_a_pi_uuid_resolves_to_its_session_file(home, monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    path = _pi_session(home, _PI_UUID)
    assert resolve_session_ref(_PI_UUID, Path("/workspaces/repo")).path == path


def test_a_pi_uuid_in_a_nested_project_directory_still_resolves(home, monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    path = _pi_session(home, _PI_UUID, project="--workspaces-repo--/nested")
    assert resolve_session_ref(_PI_UUID).path == path


def test_pi_session_directory_environment_overrides_are_honoured(home, tmp_path, monkeypatch):
    session_dir = tmp_path / "custom-sessions"
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(session_dir))
    path = _pi_session(home, _PI_UUID, root=session_dir)
    assert resolve_session_ref(_PI_UUID).path == path

    agent_dir = tmp_path / "custom-agent"
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    path = _pi_session(home, _PI_UUID, root=agent_dir / "sessions")
    assert resolve_session_ref(_PI_UUID).path == path


def test_the_same_uuid_in_a_claude_project_and_a_pi_session_is_ambiguous(home, monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    claude = _claude_session(home, "-workspaces-repo", _PI_UUID)
    pi_path = _pi_session(home, _PI_UUID)
    with pytest.raises(LocateError) as e:
        resolve_session_ref(_PI_UUID, Path("/workspaces/repo"))
    message = str(e.value)
    assert "matches 2 sessions" in message
    assert str(claude) in message and str(pi_path) in message


def test_an_unknown_pi_uuid_errors_naming_the_pi_root(home, monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    with pytest.raises(LocateError) as e:
        resolve_session_ref("04fcd848-15cb-48c2-b8fe-2ff2f6601000")
    assert "pi's" in str(e.value) and ".pi/agent/sessions" in str(e.value)


def test_a_pi_store_walk_is_recursive_and_deduplicates_aliased_paths(home, monkeypatch, tmp_path):
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    # A NON-directory entry under the store root, plus a same-file alias, must
    # neither end the walk nor report the session twice.
    sessions = home / ".pi" / "agent" / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / "a-file-not-a-directory").write_text("x", encoding="utf-8")
    real = _pi_session(home, _PI_UUID)
    alias = tmp_path / f"2026-01-01T00-00-00-000Z_{_PI_UUID}.jsonl"
    alias.symlink_to(real)
    matches = locate._pi_matches(_PI_UUID)
    # ONE file behind two names and a cycle: sorted by name, deduplicated by
    # inode, so exactly one match -- never two reports of the same session.
    assert len(matches) == 1
    assert matches[0].stat().st_ino == real.stat().st_ino


def test_a_pi_store_root_that_disappears_mid_walk_is_not_an_error(home, monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    assert locate._pi_matches(_PI_UUID) == []


def test_a_pi_store_that_is_not_a_directory_yields_no_match(home, monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    not_a_store = home / "not-a-store"
    not_a_store.write_text("x", encoding="utf-8")
    monkeypatch.setattr(locate, "_pi_sessions_roots", lambda: [not_a_store])
    assert locate._pi_matches(_PI_UUID) == []


def test_a_pi_store_directory_metadata_failure_is_indeterminate(home, monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    denied = home / "denied-store"
    original_stat = locate.Path.stat

    def fail_stat(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("metadata denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate, "_pi_sessions_roots", lambda: [denied])
    monkeypatch.setattr(locate.Path, "stat", fail_stat)
    with pytest.raises(LocateError, match="indeterminate"):
        locate._pi_matches(_PI_UUID)


def test_a_pi_store_walk_skips_children_and_transcripts_that_disappear(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    root.mkdir()
    vanished_entry = root / "a-vanished-entry"
    vanished_entry.mkdir()
    vanished_directory = root / "b-vanished-directory"
    vanished_directory.mkdir()
    transcript = root / f"2026-01-01T00-00-00-000Z_{_PI_UUID}.jsonl"
    transcript.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(locate, "_pi_sessions_roots", lambda: [root])

    original_stat = Path.stat
    stat_calls = {vanished_entry: 0, vanished_directory: 0, transcript: 0}

    def disappear_during_walk(path, *args, **kwargs):
        if path in stat_calls:
            stat_calls[path] += 1
            if path == vanished_entry and stat_calls[path] == 1:
                raise FileNotFoundError("entry vanished before inspection")
            if path == vanished_directory and stat_calls[path] == 2:
                raise FileNotFoundError("directory vanished before descent")
            if path == transcript and stat_calls[path] == 2:
                raise FileNotFoundError("transcript vanished before identity")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", disappear_during_walk)
    assert locate._pi_matches(_PI_UUID) == []


def test_a_pi_transcript_stat_error_is_indeterminate(tmp_path, monkeypatch):
    root = tmp_path / "sessions"
    root.mkdir()
    transcript = root / f"2026-01-01T00-00-00-000Z_{_PI_UUID}.jsonl"
    transcript.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(locate, "_pi_sessions_roots", lambda: [root])

    original_stat = Path.stat
    transcript_calls = 0

    def fail_identity_stat(path, *args, **kwargs):
        nonlocal transcript_calls
        if path == transcript:
            transcript_calls += 1
            if transcript_calls == 2:
                raise PermissionError("transcript metadata denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", fail_identity_stat)
    with pytest.raises(LocateError, match="transcript metadata denied"):
        locate._pi_matches(_PI_UUID)


def test_a_pi_store_symlink_cycle_neither_recurses_forever_nor_double_reports(home, monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    sessions = home / ".pi" / "agent" / "sessions"
    project = sessions / "--workspaces-repo--"
    project.mkdir(parents=True, exist_ok=True)
    real = project / f"2026-01-01T00-00-00-000Z_{_PI_UUID}.jsonl"
    real.write_text("{}\n", encoding="utf-8")
    # A directory cycle: the walk must visit each inode once.
    (project / "loop").symlink_to(sessions, target_is_directory=True)
    # A same-file alias in a SECOND project directory: one file, one match.
    other = sessions / "--other--"
    other.mkdir()
    (other / f"2026-01-01T00-00-00-001Z_{_PI_UUID}.jsonl").symlink_to(real)
    matches = locate._pi_matches(_PI_UUID)
    # ONE file behind two names and a directory cycle: deduplicated by inode,
    # so it is reported once and the walk terminates.
    assert len(matches) == 1
    assert matches[0].stat().st_ino == real.stat().st_ino


def test_reasonix_session_scan_skips_a_session_that_disappears(
    tmp_path, monkeypatch,
):
    root = tmp_path / "projects"
    session = root / "project" / "sessions" / "wanted.jsonl"
    session.parent.mkdir(parents=True)
    session.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(locate, "_reasonix_projects_root", lambda: root)

    original_stat = Path.stat
    session_calls = 0

    def disappear_before_inspection(path, *args, **kwargs):
        nonlocal session_calls
        if path == session:
            session_calls += 1
            if session_calls == 1:
                raise FileNotFoundError("session vanished before inspection")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate.Path, "stat", disappear_before_inspection)
    assert locate._reasonix_matches("wanted") == []


def test_project_family_contract_rejects_bad_roots_clients_and_scan_failures(
    tmp_path, monkeypatch,
):
    project = tmp_path / "project"
    project.mkdir()
    file_path = tmp_path / "not-a-project"
    file_path.write_text("x", encoding="utf-8")
    with pytest.raises(LocateError, match="does not exist"):
        locate.resolve_project_families(tmp_path / "missing", clients=())
    with pytest.raises(LocateError, match="must be a directory"):
        locate.resolve_project_families(file_path, clients=())
    with pytest.raises(LocateError, match="unknown project session client"):
        locate.resolve_project_families(project, clients=("reasonix",))

    original_resolve = Path.resolve

    def failed_project_resolve(path, *args, **kwargs):
        if path == project:
            raise PermissionError("project metadata denied")
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", failed_project_resolve)
    with pytest.raises(LocateError, match="indeterminate.*project metadata denied"):
        locate.resolve_project_families(project, clients=())


def test_project_family_node_builder_names_missing_parents_and_cycles(tmp_path):
    from nyxloom.session_extract.sessions import SessionNode

    project = tmp_path / "project"
    project.mkdir()
    nodes = [
        SessionNode("root", None, 0, "root", str(tmp_path / "root.jsonl"), cwd=str(project)),
        SessionNode("child", "root", 1, "child", str(tmp_path / "child.jsonl")),
        SessionNode("orphan", "absent", 1, "orphan", str(tmp_path / "orphan.jsonl"), cwd=str(project)),
        SessionNode("cycle-a", "cycle-b", 1, "a", str(tmp_path / "a.jsonl"), cwd=str(project)),
        SessionNode("cycle-b", "cycle-a", 1, "b", str(tmp_path / "b.jsonl"), cwd=str(project)),
    ]
    discovered = locate._project_families_from_nodes("codex", nodes, project)
    selected, issues = [], []
    locate._select_project_families(project, discovered, selected, issues)

    assert {family.root_session_id for family in selected} == {"root", "orphan", "cycle-a", "cycle-b"}
    assert {issue.code for issue in issues} == {
        "missing_member_cwd", "missing_parent", "parent_cycle",
    }
    assert next(family for family in selected if family.root_session_id == "root").status == "partial"
    assert any(family.status == "indeterminate" for family in selected)
    assert locate._family_issue_client(locate.FamilyIssue(
        "some_issue", project, "detail", "partial", "pi",
    )) == "pi"
    assert locate._family_issue_client(locate.FamilyIssue(
        "unclassified_issue", project, "detail", "partial",
    )) == "unknown"


def test_codex_source_metadata_uses_first_payload_only_after_supported_record(tmp_path):
    path = tmp_path / "rollout.jsonl"
    path.write_text("\n".join((
        '{"type":"session_meta"broken',
        json.dumps({"type": "event_msg", "payload": {"type": "session_meta"}}),
        json.dumps({"type": "session_meta", "payload": {"id": "first", "cwd": "/x"}}),
        json.dumps({"type": "session_meta", "payload": {"id": "later", "cli_version": "1"}}),
    )) + "\n", encoding="utf-8")

    assert locate._codex_source_metadata(path) == {"id": "first", "cwd": "/x"}
    unsupported = tmp_path / "unsupported.jsonl"
    unsupported.write_text(json.dumps({
        "type": "session_meta", "payload": {"id": "old"},
    }) + "\n", encoding="utf-8")
    assert locate._codex_source_metadata(unsupported) is None
    beyond_limit = tmp_path / "beyond-limit.jsonl"
    beyond_limit.write_text("\n".join(
        ['{"type":"event_msg"}'] * 10
        + [json.dumps({"type": "session_meta", "payload": {"id": "late", "cli_version": "1"}})]
    ) + "\n", encoding="utf-8")
    assert locate._codex_source_metadata(beyond_limit) is None


def test_project_codex_reports_unreadable_and_identityless_rollouts(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    root = tmp_path / "codex-sessions"
    root.mkdir()
    identityless = root / "rollout-identityless.jsonl"
    identityless.write_text(json.dumps({"type": "session_meta", "payload": {
        "cwd": str(project), "cli_version": "1",
    }}) + "\n", encoding="utf-8")
    unreadable = root / "rollout-unreadable.jsonl"
    unreadable.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(locate, "_codex_sessions_roots", lambda: [root])
    original_open = Path.open

    def fail_one(path, *args, **kwargs):
        if path == unreadable:
            raise PermissionError("rollout denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_one)
    families, issues = [], []
    locate._project_codex_families(project, families, issues)
    assert not families
    assert {issue.code for issue in issues} == {"missing_session_id", "unreadable_codex_transcript"}
    assert locate._family_issue_client(issues[0]) in {"codex", "unknown"}


def test_project_opencode_and_pi_discovery_keep_named_store_failures(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    bad_store = tmp_path / "broken.db"
    bad_store.write_text("not sqlite", encoding="utf-8")
    unreadable_store = tmp_path / "unreadable.db"
    unreadable_store.write_text("sqlite placeholder", encoding="utf-8")
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [bad_store, unreadable_store])
    from nyxloom.session_extract.adapters import opencode

    monkeypatch.setattr(opencode, "sniff", lambda path: path == unreadable_store)

    def fail_list_agents(_path):
        raise ValueError("bad session query")

    monkeypatch.setattr(opencode, "list_agents", fail_list_agents)
    monkeypatch.setattr(locate, "_sqlite_read_probe_error", lambda _path: "not a database")
    families, issues = [], []
    locate._project_opencode_families(project, families, issues)
    assert not families
    assert {issue.code for issue in issues} == {"unreadable_opencode_store"}
    assert all(issue.client == "opencode" for issue in issues)

    sessions = __import__("nyxloom.session_extract.sessions", fromlist=["unused"])
    def fail_pi_headers(_roots):
        raise OSError("Pi store denied")

    monkeypatch.setattr(sessions, "list_pi_session_headers_from_roots", fail_pi_headers)
    pi_issues = []
    locate._project_pi_families(project, [], pi_issues)
    assert pi_issues[0].code == "unreadable_pi_store"
    assert pi_issues[0].disposition == "indeterminate"


def test_claude_family_reports_identity_parent_and_sidecar_contract_edges(home, tmp_path):
    project = home / ".claude" / "projects" / "-workspaces-demo"
    requested_id = "12345678-1234-1234-1234-123456789abc"
    root = _claude_family_file(
        project / f"{requested_id}.jsonl", "declared-different-id",
    )
    subagents = project / requested_id / "subagents"
    agent_id = "aaaaaaaaaaaaaaaaa"
    _claude_family_file(subagents / f"agent-{agent_id}.jsonl", agent_id)
    (subagents / f"agent-{agent_id}.meta.json").write_text(json.dumps({
        "spawnDepth": True, "agentType": 42, "description": None,
        "parentAgentId": ["not", "text"],
    }), encoding="utf-8")
    (subagents / f"agent-{agent_id}-duplicate.meta.json").write_text("{}", encoding="utf-8")
    family = locate._claude_session_family(root)
    assert "primary_identity_mismatch" in {issue.code for issue in family.issues}
    member = next(item for item in family.members if item.subagent_id == agent_id)
    assert (member.spawn_depth, member.agent_type, member.description, member.parent_id) == (
        None, None, None, None,
    )

    child_only = tmp_path / "orphan" / "subagents" / f"agent-{agent_id}.jsonl"
    _claude_family_file(child_only, agent_id)
    missing_parent = locate._claude_session_family(child_only)
    assert "missing_primary" in {issue.code for issue in missing_parent.issues}
    assert missing_parent.primary is None


def test_claude_family_skips_unrecognized_transcripts_and_reports_invalid_sidecars(
    home, monkeypatch,
):
    project = home / ".claude" / "projects" / "-workspaces-demo"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    subagents = project / parent_id / "subagents"
    invalid_id = "aaaaaaaaaaaaaaaaa"
    invalid = subagents / f"agent-{invalid_id}.jsonl"
    invalid.parent.mkdir(parents=True, exist_ok=True)
    invalid.write_text("not a Claude transcript\n", encoding="utf-8")
    duplicate_id = "bbbbbbbbbbbbbbbbb"
    _claude_family_file(subagents / f"agent-{duplicate_id}.jsonl", duplicate_id)
    _claude_family_file(subagents / f"agent-{duplicate_id}.jsonl.copy", duplicate_id)
    (subagents / f"agent-{duplicate_id}.meta.json").write_text("[]", encoding="utf-8")
    (subagents / f"agent-{duplicate_id}.meta.json.copy").write_text("{}", encoding="utf-8")
    family = locate._claude_session_family(parent)
    assert {issue.code for issue in family.issues} >= {
        "invalid_subagent_transcript", "malformed_sidecar",
    }


def test_claude_family_names_identityless_primary_and_run_log_resolution_gaps(
    home, tmp_path, monkeypatch,
):
    from nyxloom.session_extract.adapters import claude_code

    project = home / ".claude" / "projects" / "-workspaces-demo"
    no_id = project / "no-id.jsonl"
    no_id.parent.mkdir(parents=True, exist_ok=True)
    no_id.write_text(json.dumps({"type": "user", "cwd": "/workspaces/demo",
                                 "message": {"content": "text"}}) + "\n", encoding="utf-8")
    with monkeypatch.context() as identityless_patch:
        identityless_patch.setattr(
            claude_code, "session_metadata", lambda _path: {"session_id": ""},
        )
        missing_id_family = locate._claude_session_family(no_id)
    assert "missing_primary_id" in {issue.code for issue in missing_id_family.issues}

    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = project / f"{parent_id}.jsonl"
    parent.write_text(json.dumps({"type": "user", "sessionId": parent_id,
        "parentUuid": None, "cwd": "/workspaces/demo",
        "message": {"content": "text"}}) + "\n", encoding="utf-8")
    agent_id = "aaaaaaaaaaaaaaaaa"
    child = _claude_family_file(
        project / parent_id / "subagents" / f"agent-{agent_id}.jsonl",
        agent_id, cwd="",
    )
    child.write_text(json.dumps({"type": "assistant", "sessionId": agent_id,
        "parentUuid": None, "cwd": "",
        "message": {"content": [{"type": "tool_use",
        "name": "Bash", "input": {"command": "scripts/controller/codex-impl.sh brief.md run-1"}}]}})
        + "\n", encoding="utf-8")
    (child.parent / f"agent-{agent_id}.meta.json").write_text("{}", encoding="utf-8")
    family = locate._claude_session_family(parent)
    assert {issue.code for issue in family.issues} >= {"unresolved_run_path"}

    run_root = tmp_path / "project" / "scripts" / "controller" / "runs"
    run_root.mkdir(parents=True)
    parent.write_text(json.dumps({"type": "user", "sessionId": parent_id,
        "parentUuid": None, "cwd": str(tmp_path / "project"),
        "message": {"content": "text"}}) + "\n", encoding="utf-8")
    child.write_text(json.dumps({"type": "assistant", "sessionId": agent_id,
        "parentUuid": None, "cwd": str(tmp_path / "project"),
        "message": {"content": [{"type": "tool_use",
        "name": "Bash", "input": {"command": "scripts/controller/codex-impl.sh brief.md run-2"}}]}})
        + "\n", encoding="utf-8")
    resolved = locate._claude_session_family(parent)
    assert any(issue.code == "missing_run_log" for issue in resolved.issues)
    assert resolved.run_logs == (run_root / "run-2.jsonl",)


def test_adapter_family_reports_bad_identity_missing_parent_and_cycles(tmp_path, monkeypatch):
    from nyxloom.session_extract.sessions import SessionNode

    pi_path = tmp_path / "pi.jsonl"
    pi_path.write_text("{}\n", encoding="utf-8")
    from nyxloom.session_extract.adapters import pi

    monkeypatch.setattr(pi, "session_header", lambda *_args, **_kwargs: None)
    with pytest.raises(LocateError, match="no valid native session id"):
        locate._adapter_session_family(locate.SessionRef(pi_path), "pi")

    root = SessionNode("a", None, 0, "a", str(tmp_path / "a.jsonl"))
    child = SessionNode("b", "missing", 1, "b", str(tmp_path / "b.jsonl"))
    codex_path = tmp_path / "selected.jsonl"
    codex_path.write_text("{}\n", encoding="utf-8")
    sessions = __import__("nyxloom.session_extract.sessions", fromlist=["unused"])
    monkeypatch.setattr(sessions, "list_agents", lambda *_args, **_kwargs: [root, child])
    family = locate._adapter_session_family(locate.SessionRef(codex_path, "b"), "codex")
    assert family.root_session_id == "b"
    assert any(issue.code == "missing_parent" for issue in family.issues)

    cycle_a = SessionNode("cycle-a", "cycle-b", 0, "a", str(tmp_path / "cycle-a.jsonl"))
    cycle_b = SessionNode("cycle-b", "cycle-a", 0, "b", str(tmp_path / "cycle-b.jsonl"))
    monkeypatch.setattr(sessions, "list_agents", lambda *_args, **_kwargs: [cycle_a, cycle_b])
    cycle = locate._adapter_session_family(locate.SessionRef(codex_path, "cycle-a"), "codex")
    assert cycle.root_session_id == "cycle-a"
    assert cycle.status == "indeterminate"


def test_client_scoped_lookup_checks_each_native_namespace_and_refuses_mismatch(
    home, tmp_path, monkeypatch,
):
    from types import SimpleNamespace

    claude_path = _claude_family_file(
        home / ".claude" / "projects" / "-workspaces-demo" / f"{_UUID}.jsonl", _UUID,
    )
    codex_path = _codex_rollout(home, _UUID)
    pi_path = _pi_session(home, _PI_UUID)
    opencode_path = _opencode_db(home / "opencode.db", [_OPENCODE_SID])
    monkeypatch.setattr(locate, "_claude_projects_root", lambda: claude_path.parent.parent)
    monkeypatch.setattr(locate, "_scan_directory", lambda _root, **_kwargs: [claude_path.parent])
    monkeypatch.setattr(locate, "_claude_matches_in", lambda *_args: [claude_path])
    monkeypatch.setattr(locate, "_codex_matches", lambda _ref: [codex_path])
    monkeypatch.setattr(locate, "_pi_matches", lambda _ref: [pi_path])
    monkeypatch.setattr(locate, "_opencode_matches", lambda _ref: [opencode_path])
    from nyxloom.session_extract import adapters

    names = {claude_path: "claude-code", codex_path: "codex", pi_path: "pi", opencode_path: "opencode"}
    monkeypatch.setattr(adapters, "detect", lambda path: SimpleNamespace(name=names[path]))
    assert locate._resolve_session_ref_for_client(_UUID, "claude", Path("/workspaces/demo")).path == claude_path
    assert locate._resolve_session_ref_for_client(_UUID, "codex", None).path == codex_path
    assert locate._resolve_session_ref_for_client(_PI_UUID, "pi", None).path == pi_path
    opencode = locate._resolve_session_ref_for_client(_OPENCODE_SID, "opencode", None)
    assert (opencode.path, opencode.session_id) == (opencode_path, _OPENCODE_SID)
    with pytest.raises(LocateError, match="unsupported.*reasonix"):
        locate._resolve_session_ref_for_client(_UUID, "reasonix", None)
    monkeypatch.setattr(adapters, "detect", lambda _path: SimpleNamespace(name="pi"))
    with pytest.raises(LocateError, match="resolved to 'pi' source"):
        locate._resolve_session_ref_for_client(_UUID, "codex", None)


def test_resolve_session_family_rejects_unreadable_or_wrong_sources(tmp_path, monkeypatch):
    path = tmp_path / "not-a-session.jsonl"
    path.write_text("not jsonl for an adapter\n", encoding="utf-8")
    with pytest.raises(LocateError, match="cannot detect session family"):
        locate.resolve_session_family(str(path))
    directory = tmp_path / "directory"
    directory.mkdir()
    with pytest.raises(LocateError, match="not a file"):
        locate.resolve_session_family(str(directory))


def test_project_scope_status_client_inference_and_unusable_cwds(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    partial_issue = locate.FamilyIssue(
        "missing_parent", project / "child.jsonl", "parent absent", "partial",
    )
    indeterminate_issue = locate.FamilyIssue(
        "unreadable_codex_transcript", project / "session.jsonl", "read denied",
        "indeterminate",
    )
    assert locate.ProjectScope(project, ()).status == "complete"
    assert locate.ProjectScope(project, (), (partial_issue,)).status == "partial"
    assert locate.ProjectScope(project, (), (indeterminate_issue,)).status == "indeterminate"
    assert locate._family_issue_client(indeterminate_issue) == "codex"
    assert not locate._cwd_matches("relative/project", project)
    assert not locate._cwd_matches(" ", project)

    broken = tmp_path / "broken-cwd"
    original_resolve = Path.resolve

    def reject_cwd(path, *args, **kwargs):
        if path == broken:
            raise PermissionError("cwd lookup denied")
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", reject_cwd)
    assert not locate._cwd_matches(str(broken), project)


def test_client_scoped_lookup_refuses_zero_and_multiple_native_matches(
    tmp_path, monkeypatch,
):
    project = tmp_path / "project"
    project.mkdir()
    project_store = tmp_path / "claude-project-store"
    project_store.mkdir()
    monkeypatch.setattr(locate, "_claude_projects_root", lambda: tmp_path)
    monkeypatch.setattr(locate, "_scan_directory", lambda *_args, **_kwargs: [project_store])
    monkeypatch.setattr(locate, "_entry_mode_if_present", lambda _path: stat.S_IFDIR)

    cases = (
        ("claude", "_claude_matches_in", "transcripts"),
        ("codex", "_codex_matches", "transcripts"),
        ("pi", "_pi_matches", "transcripts"),
        ("opencode", "_opencode_matches", "databases"),
    )
    for client, matcher_name, count_label in cases:
        lookup_cwd = project if client == "claude" else None

        def call(client=client, cwd=lookup_cwd):
            return locate._resolve_session_ref_for_client("wanted", client, cwd)

        if client == "claude":
            monkeypatch.setattr(locate, matcher_name, lambda *_args: [])
        else:
            monkeypatch.setattr(locate, matcher_name, lambda _ref: [])
        with pytest.raises(LocateError, match=f"resolved to 0 {count_label}"):
            call()
        first = tmp_path / f"{client}-one.jsonl"
        second = tmp_path / f"{client}-two.jsonl"
        first.write_text("candidate\n", encoding="utf-8")
        second.write_text("candidate\n", encoding="utf-8")
        if client == "claude":
            monkeypatch.setattr(
                locate, matcher_name,
                lambda *_args, paths=(first, second): list(paths),
            )
        else:
            monkeypatch.setattr(
                locate, matcher_name,
                lambda _ref, paths=(first, second): list(paths),
            )
        with pytest.raises(LocateError, match=f"resolved to 2 {count_label}"):
            call()

    explicit = tmp_path / "explicit.jsonl"
    explicit.write_text("{}\n", encoding="utf-8")
    from nyxloom.session_extract import adapters

    monkeypatch.setattr(adapters, "detect", lambda _path: (_ for _ in ()).throw(ValueError("bad header")))
    with pytest.raises(LocateError, match="could not detect codex session.*bad header"):
        locate._resolve_session_ref_for_client(str(explicit), "codex", None)


def test_project_claude_discovery_keeps_each_unreadable_store_named(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    root = tmp_path / "claude-root"
    root.mkdir()
    entry_error = root / "entry-error"
    not_directory = root / "not-directory"
    unreadable_store = root / "unreadable-store"
    escaped_store = root / escape_cwd(project)
    non_file = escaped_store / "candidate-dir.jsonl"
    metadata_error = escaped_store / "metadata-error.jsonl"
    no_metadata = escaped_store / "no-metadata.jsonl"
    incomplete = escaped_store / "incomplete.jsonl"
    for path in (entry_error, not_directory, unreadable_store, escaped_store):
        path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(locate, "_claude_projects_root", lambda: root)

    def scan(path, **_kwargs):
        if path == root:
            return [entry_error, not_directory, unreadable_store, escaped_store]
        if path == unreadable_store:
            raise LocateError("store listing denied")
        if path == escaped_store:
            return [non_file, metadata_error, no_metadata, incomplete]
        return []

    monkeypatch.setattr(locate, "_scan_directory", scan)

    def entry_mode(path):
        if path == entry_error:
            raise LocateError("entry metadata denied")
        if path == not_directory or path == non_file:
            return stat.S_IFREG
        if path in {unreadable_store, escaped_store}:
            return stat.S_IFDIR
        return stat.S_IFREG

    monkeypatch.setattr(locate, "_entry_mode_if_present", entry_mode)
    from nyxloom.session_extract.adapters import claude_code

    def metadata(path):
        if path == metadata_error:
            raise PermissionError("transcript denied")
        if path == no_metadata:
            return None
        if path == incomplete:
            return {"session_id": "incomplete", "cwd": str(project)}
        return None

    monkeypatch.setattr(claude_code, "session_metadata", metadata)
    monkeypatch.setattr(claude_code, "has_conversation_records", lambda path: path == no_metadata)
    monkeypatch.setattr(
        locate, "_claude_session_family",
        lambda _path: (_ for _ in ()).throw(LocateError("family changed during scan")),
    )
    families, issues = [], []
    locate._project_claude_families(project, families, issues)
    assert not families
    assert {issue.code for issue in issues} == {
        "unreadable_claude_store_entry", "unreadable_claude_project_store",
        "unreadable_claude_transcript", "missing_project_metadata",
        "incomplete_claude_family",
    }

    monkeypatch.setattr(
        locate, "_scan_directory",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(LocateError("root denied")),
    )
    issues = []
    locate._project_claude_families(project, [], issues)
    assert [issue.code for issue in issues] == ["unreadable_claude_store"]


def test_project_codex_discovery_skips_aliases_and_names_inspection_failures(
    tmp_path, monkeypatch,
):
    project = tmp_path / "project"
    project.mkdir()
    root = tmp_path / "codex"
    root.mkdir()
    unrelated = root / "notes.jsonl"
    unsupported = root / "rollout-unsupported.jsonl"
    vanished = root / "rollout-vanished.jsonl"
    unreadable = root / "rollout-unreadable.jsonl"
    missing_id = root / "rollout-missing-id.jsonl"
    first = root / "rollout-first.jsonl"
    alias = root / "rollout-alias.jsonl"
    for path in (unrelated, unsupported, vanished, unreadable, missing_id, first):
        path.write_text("fixture\n", encoding="utf-8")
    alias.hardlink_to(first)
    monkeypatch.setattr(locate, "_codex_sessions_roots", lambda: [root])
    monkeypatch.setattr(
        locate, "_walk_session_store_files",
        lambda _roots: [
            unrelated, unsupported, vanished, unreadable, missing_id, first, alias,
        ],
    )

    def source_metadata(path):
        if path == unsupported:
            return None
        if path == vanished:
            path.unlink()
            return {"id": "vanished", "cwd": str(project), "cli_version": "1"}
        if path == unreadable:
            return {"id": "unreadable", "cwd": str(project), "cli_version": "1"}
        if path in {first, alias}:
            return {"id": "same", "cwd": str(project), "cli_version": "1"}
        return {"cwd": str(project), "cli_version": "1"}

    monkeypatch.setattr(locate, "_codex_source_metadata", source_metadata)
    original_stat = Path.stat

    def fail_one_stat(path, *args, **kwargs):
        if path == unreadable:
            raise PermissionError("transcript identity denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_one_stat)
    families, issues = [], []
    locate._project_codex_families(project, families, issues)
    assert len(families) == 1
    assert [member.session_id for member in families[0].members] == ["same"]
    assert {issue.code for issue in issues} == {
        "missing_session_id", "unreadable_codex_transcript",
    }


def test_project_opencode_deduplicates_physical_stores_and_pi_filters_cwd(
    tmp_path, monkeypatch,
):
    from types import SimpleNamespace

    from nyxloom.session_extract.sessions import SessionNode

    project = tmp_path / "project"
    project.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    store = tmp_path / "opencode.db"
    alias = tmp_path / "opencode-alias.db"
    store.write_bytes(b"database fixture")
    alias.hardlink_to(store)
    directory_store = tmp_path / "directory.db"
    directory_store.mkdir()
    monkeypatch.setattr(
        locate, "_opencode_db_candidates",
        lambda: [directory_store, store, store, alias],
    )
    from nyxloom.session_extract.adapters import opencode

    monkeypatch.setattr(opencode, "sniff", lambda path: path in {store, alias})
    monkeypatch.setattr(opencode, "list_agents", lambda _path: [
        SessionNode("open-1", None, 0, "title", str(store), cwd=str(project)),
    ])
    families, issues = [], []
    locate._project_opencode_families(project, families, issues)
    assert [family.root_session_id for family in families] == ["open-1"]
    assert issues == []

    from nyxloom.session_extract import sessions

    monkeypatch.setattr(locate, "_pi_sessions_roots", lambda: [tmp_path / "pi"])
    monkeypatch.setattr(sessions, "list_pi_session_headers_from_roots", lambda _roots: [
        SimpleNamespace(id="pi-other", path=str(tmp_path / "pi.jsonl"), cwd=str(other)),
    ])
    families, issues = [], []
    locate._project_pi_families(project, families, issues)
    assert families == [] and issues == []


def test_session_store_walk_skips_missing_non_directory_and_directory_aliases(
    tmp_path, monkeypatch,
):
    root = tmp_path / "store"
    nested = root / "nested"
    nested.mkdir(parents=True)
    transcript = nested / "session.jsonl"
    transcript.write_text("fixture\n", encoding="utf-8")
    dangling_entry = nested / "vanished.jsonl"
    directory_alias = tmp_path / "nested-alias"
    directory_alias.symlink_to(nested, target_is_directory=True)
    missing_root = tmp_path / "missing"
    non_directory = tmp_path / "regular.jsonl"
    non_directory.write_text("fixture\n", encoding="utf-8")
    original_scan = locate._scan_directory

    def scan(path, **kwargs):
        if path == nested:
            return [transcript, dangling_entry]
        return original_scan(path, **kwargs)

    monkeypatch.setattr(locate, "_scan_directory", scan)
    assert locate._walk_session_store_files([
        missing_root, non_directory, root, directory_alias,
    ]) == [transcript]


def test_claude_family_names_unreadable_primary_child_and_launch_sources(
    tmp_path, monkeypatch,
):
    from nyxloom.session_extract.adapters import claude_code

    project = tmp_path / ".claude" / "projects" / "-workspaces-demo"
    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    child_id = "aaaaaaaaaaaaaaaaa"
    child = _claude_family_file(
        project / parent_id / "subagents" / f"agent-{child_id}.jsonl", child_id,
    )
    sidecar = child.parent / f"agent-{child_id}.meta.json"
    sidecar.write_text("{}", encoding="utf-8")
    original_metadata = claude_code.session_metadata

    def reject_parent(path):
        if path == parent:
            raise PermissionError("parent metadata denied")
        return original_metadata(path)

    monkeypatch.setattr(claude_code, "session_metadata", reject_parent)
    original_scan = locate._scan_directory

    def reject_subagents(path, **kwargs):
        if path == child.parent:
            raise LocateError("subagent scan denied")
        return original_scan(path, **kwargs)

    monkeypatch.setattr(locate, "_scan_directory", reject_subagents)
    family = locate._claude_session_family(parent)
    assert {issue.code for issue in family.issues} >= {
        "unreadable_primary", "unreadable_subagent_directory",
    }

    missing_primary_child = _claude_family_file(
        tmp_path / "no-parent" / "subagents" / f"agent-{child_id}.jsonl", child_id,
    )
    monkeypatch.setattr(claude_code, "session_metadata", original_metadata)
    missing = locate._claude_session_family(missing_primary_child)
    assert "missing_primary" in {issue.code for issue in missing.issues}

    identityless = project / "identityless.jsonl"
    identityless.write_text("{}\n", encoding="utf-8")
    without_identity = locate._claude_session_family(identityless)
    assert "unreadable_primary" in {issue.code for issue in without_identity.issues}

    monkeypatch.setattr(locate, "_scan_directory", original_scan)
    monkeypatch.setattr(
        claude_code, "launch_run_references",
        lambda _path: (_ for _ in ()).throw(PermissionError("launch read denied")),
    )
    launch_family = locate._claude_session_family(parent)
    assert "unreadable_launch_transcript" in {issue.code for issue in launch_family.issues}


def test_adapter_family_handles_empty_unsupported_duplicate_and_unreadable_nodes(
    tmp_path, monkeypatch,
):
    from types import SimpleNamespace

    from nyxloom.session_extract import adapters, sessions
    from nyxloom.session_extract.adapters import pi
    from nyxloom.session_extract.sessions import SessionNode

    source = tmp_path / "session.jsonl"
    source.write_text("{}\n", encoding="utf-8")
    target = locate.SessionRef(source, "selected")
    monkeypatch.setattr(adapters, "get_adapter", lambda _client: SimpleNamespace())
    single = locate._adapter_session_family(target, "reasonix")
    assert [member.session_id for member in single.members] == ["selected"]

    monkeypatch.setattr(
        adapters, "get_adapter", lambda _client: SimpleNamespace(list_agents=lambda: None),
    )
    monkeypatch.setattr(sessions, "list_agents", lambda *_args, **_kwargs: [])
    empty = locate._adapter_session_family(target, "codex")
    assert [member.session_id for member in empty.members] == ["selected"]

    first = SessionNode("selected", None, 0, "selected", str(source))
    alias = SessionNode("alias", "selected", 1, "alias", str(source))
    monkeypatch.setattr(sessions, "list_agents", lambda *_args, **_kwargs: [first, alias])
    deduplicated = locate._adapter_session_family(target, "codex")
    assert [member.session_id for member in deduplicated.members] == ["selected"]

    missing = SessionNode("other", None, 0, "other", str(source))
    monkeypatch.setattr(sessions, "list_agents", lambda *_args, **_kwargs: [missing])
    with pytest.raises(LocateError, match="did not return the selected session"):
        locate._adapter_session_family(target, "codex")

    monkeypatch.setattr(sessions, "list_agents", lambda *_args, **_kwargs: [first])
    original_stat = Path.stat

    def fail_source(path, *args, **kwargs):
        if path == source:
            raise PermissionError("node identity denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_source)
    with pytest.raises(LocateError, match="session lookup is indeterminate.*node identity denied"):
        locate._adapter_session_family(target, "codex")

    monkeypatch.setattr(pi, "session_header", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        PermissionError("header denied"),
    ))
    with pytest.raises(LocateError, match="could not read Pi session identity.*header denied"):
        locate._adapter_session_family(locate.SessionRef(source), "pi")


def test_claude_source_scans_skip_malformed_shapes_and_deduplicate_launch_references(
    tmp_path,
):
    from nyxloom.session_extract.adapters import claude_code

    conversation = tmp_path / "conversation.jsonl"
    conversation.write_text("\n".join((
        "not json",
        "[]",
        json.dumps({"type": "summary"}),
        json.dumps({"type": "user", "message": {"content": "prompt"}}),
    )) + "\n", encoding="utf-8")
    assert claude_code.has_conversation_records(conversation)

    beyond_prefix = tmp_path / "beyond-prefix.jsonl"
    beyond_prefix.write_text("\n".join(
        [json.dumps({"type": "summary"})] * 50
        + [json.dumps({"type": "user", "message": {"content": "later"}})]
    ) + "\n", encoding="utf-8")
    assert not claude_code.has_conversation_records(beyond_prefix)

    short_nonconversation = tmp_path / "short-nonconversation.jsonl"
    short_nonconversation.write_text(
        json.dumps({"type": "summary"}) + "\n" + json.dumps({"type": "metadata"}) + "\n",
        encoding="utf-8",
    )
    assert not claude_code.has_conversation_records(short_nonconversation)

    malformed_launch = '{"Bash": "tool_use"\n'
    launch_rows = (
        malformed_launch,
        "[]",
        json.dumps({"type": "user", "Bash": "tool_use"}),
        json.dumps({"type": "assistant", "Bash": "tool_use",
                    "message": {"content": "not a list"}}),
        json.dumps({"type": "user", "message": {"content": []}}),
        json.dumps({"type": "assistant", "message": {"content": "text"}}),
        json.dumps({"type": "assistant", "message": {"content": [
            "not a block",
            {"type": "text", "text": "not a tool call"},
            {"type": "tool_use", "name": "Read", "input": {"command": "ignored"}},
            {"type": "tool_use", "name": "Bash", "input": {"command": 7}},
            {"type": "tool_use", "name": "Bash", "input": {
                "command": "/tmp/controller/codex-impl.sh brief.md -invalid",
            }},
            {"type": "tool_use", "name": "Bash", "input": {
                "command": "/tmp/controller/codex-impl.sh brief.md run-1",
            }},
            {"type": "tool_use", "name": "Bash", "input": {
                "command": "/tmp/controller/codex-impl.sh brief.md run-1",
            }},
        ]}}),
    )
    launches = tmp_path / "launches.jsonl"
    launches.write_text("\n".join(launch_rows) + "\n", encoding="utf-8")
    assert claude_code.launch_run_references(launches) == ((
        "run-1", Path("/tmp/controller/runs/run-1.jsonl"),
    ),)


def test_agentcomms_launch_reference_fallbacks_preserve_run_identity(tmp_path, monkeypatch):
    from nyxloom.session_extract import agentcomms
    from nyxloom.session_extract.config import ExtractConfig
    from nyxloom.session_extract.events import EventKind

    launcher = Path("/tmp/controller/codex-impl.sh")
    assert agentcomms._launch_run_reference(launcher, [], None) is None
    assert agentcomms._launch_run_reference(launcher, ["brief.md"], None) is None
    assert agentcomms._launch_run_reference(launcher, ["brief.md", "-invalid"], None) is None
    assert agentcomms.launch_run_reference("echo no launcher", None) is None

    malformed_quote = '/tmp/controller/codex-impl.sh brief.md run-1 "unterminated'
    assert agentcomms.launch_run_reference(malformed_quote, None) == (
        "run-1", Path("/tmp/controller/runs/run-1.jsonl"),
    )

    monkeypatch.setattr(
        agentcomms, "_launch_run_reference",
        lambda *_args: ("run-2", Path("runs/run-2.jsonl")),
    )
    project = tmp_path / "project"
    resolved = agentcomms.launch_run_reference(
        "scripts/controller/codex-impl.sh brief.md run-2", str(project),
    )
    assert resolved == ("run-2", project / "runs/run-2.jsonl")

    monkeypatch.setattr(agentcomms, "_launch_run_reference", lambda *_args: None)
    events = agentcomms.launch_events(
        "/tmp/controller/codex-impl.sh brief.md run-3", None,
        ExtractConfig(agent_comms="summary"), 1, "marker", "",
    )
    assert [event.kind for event in events] == [EventKind.AGENT_OUT]


def test_project_claude_ignores_a_directory_named_like_a_transcript(home, tmp_path):
    project = tmp_path / "workspace"
    project.mkdir()
    store = home / ".claude" / "projects" / escape_cwd(project)
    (store / "not-a-transcript.jsonl").mkdir(parents=True)

    scope = locate.resolve_project_families(project, clients=("claude",))

    assert scope.families == ()
    assert scope.issues == ()


def test_opencode_project_discovery_reports_store_probe_errors(tmp_path, monkeypatch):
    from nyxloom.session_extract.adapters import opencode

    corrupt = tmp_path / "corrupt.db"
    unsupported = tmp_path / "unsupported.db"
    corrupt.write_bytes(b"corrupt")
    unsupported.write_bytes(b"unsupported")
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [corrupt, unsupported])
    monkeypatch.setattr(opencode, "sniff", lambda _path: False)
    monkeypatch.setattr(
        locate, "_sqlite_read_probe_error",
        lambda path: "database header denied" if path == corrupt else None,
    )

    families, issues = [], []
    locate._project_opencode_families(tmp_path, families, issues)

    assert families == []
    assert [(issue.code, issue.path) for issue in issues] == [
        ("unreadable_opencode_store", corrupt),
    ]


def test_opencode_project_discovery_names_unreadable_store_stat(tmp_path, monkeypatch):
    store = tmp_path / "unreadable.db"
    store.write_bytes(b"database")
    monkeypatch.setattr(locate, "_opencode_db_candidates", lambda: [store])
    original_stat = Path.stat

    def deny_store(path, *args, **kwargs):
        if path == store:
            raise PermissionError("store stat denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", deny_store)
    families, issues = [], []
    locate._project_opencode_families(tmp_path, families, issues)

    assert families == []
    assert issues[0].code == "unreadable_opencode_store"
    assert issues[0].disposition == "indeterminate"


def test_session_store_walk_names_stat_errors_and_skips_nonregular_entries(tmp_path, monkeypatch):
    import os

    root = tmp_path / "store"
    nested = root / "nested"
    nested.mkdir(parents=True)
    fifo = nested / "pipe"
    os.mkfifo(fifo)
    original_stat = Path.stat

    def deny_root(path, *args, **kwargs):
        if path == root:
            raise PermissionError("root stat denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", deny_root)
    with pytest.raises(LocateError, match="inspect.*root stat denied"):
        locate._walk_session_store_files([root])

    monkeypatch.setattr(Path, "stat", original_stat)
    assert locate._walk_session_store_files([root]) == []


@pytest.mark.parametrize(
    ("failure", "code", "disposition"),
    [
        (FileNotFoundError("parent disappeared"), "missing_primary", "partial"),
        (PermissionError("parent resolve denied"), "unreadable_primary", "indeterminate"),
    ],
)
def test_claude_family_reports_parent_disappearing_after_metadata_read(
    home, monkeypatch, failure, code, disposition,
):
    parent_id = "12345678-1234-1234-1234-123456789abc"
    parent = _claude_family_file(
        home / ".claude" / "projects" / "-workspace" / f"{parent_id}.jsonl",
        parent_id,
    )
    original_resolve = Path.resolve
    calls = 0

    def fail_second_resolve(path, *args, **kwargs):
        nonlocal calls
        if path == parent and kwargs.get("strict") is True:
            calls += 1
            if calls == 2:
                raise failure
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", fail_second_resolve)
    family = locate._claude_session_family(parent)

    issue = next(item for item in family.issues if item.code == code)
    assert issue.disposition == disposition
    assert family.primary is None


def test_claude_family_names_entries_that_vanish_or_cannot_be_inspected(
    home, monkeypatch,
):
    parent_id = "12345678-1234-1234-1234-123456789abc"
    project = home / ".claude" / "projects" / "-workspace"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    subagents = project / parent_id / "subagents"
    ignored_directory = subagents / "agent-directory.jsonl"
    ignored_directory.mkdir(parents=True)
    unreadable = _claude_family_file(subagents / "agent-unreadable.jsonl", "unreadable")
    vanished = _claude_family_file(subagents / "agent-vanished.jsonl", "vanished")
    vanished_before_mode = _claude_family_file(
        subagents / "agent-vanished-before-mode.jsonl", "vanished-before-mode",
    )
    denied = _claude_family_file(subagents / "agent-denied.jsonl", "denied")
    bad_metadata = _claude_family_file(subagents / "agent-metadata.jsonl", "metadata")
    original_mode = locate._entry_mode_if_present
    original_stat = Path.stat
    from nyxloom.session_extract.adapters import claude_code

    def inspect_entry(path):
        if path == unreadable:
            raise LocateError("entry permission denied")
        if path == vanished_before_mode:
            return None
        if path in {vanished, denied}:
            return stat.S_IFREG
        return original_mode(path)

    def fail_entry_stat(path, *args, **kwargs):
        if path == vanished:
            raise FileNotFoundError("entry vanished")
        if path == denied:
            raise PermissionError("entry stat denied")
        return original_stat(path, *args, **kwargs)

    original_metadata = claude_code.session_metadata

    def fail_metadata(path):
        if path == bad_metadata:
            raise PermissionError("transcript metadata denied")
        return original_metadata(path)

    monkeypatch.setattr(locate, "_entry_mode_if_present", inspect_entry)
    monkeypatch.setattr(Path, "stat", fail_entry_stat)
    monkeypatch.setattr(claude_code, "session_metadata", fail_metadata)
    family = locate._claude_session_family(parent)

    issue_codes = {issue.code for issue in family.issues}
    assert "unreadable_family_entry" in issue_codes
    assert "unreadable_subagent_transcript" in issue_codes
    vanished_issue = next(issue for issue in family.issues if issue.path == vanished)
    assert vanished_issue.code == "missing_family_entry"
    assert vanished_issue.disposition == "partial"
    early_vanished_issue = next(
        issue for issue in family.issues if issue.path == vanished_before_mode
    )
    assert early_vanished_issue.code == "missing_family_entry"
    assert early_vanished_issue.disposition == "partial"
    assert all(member.path != ignored_directory for member in family.members)


def test_claude_family_marks_a_child_that_disappears_during_stat_partial(
    home, monkeypatch,
):
    parent_id = "12345678-1234-1234-1234-123456789abc"
    child_id = "aaaaaaaaaaaaaaaaa"
    project = home / ".claude" / "projects" / "-workspace"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    child = _claude_family_file(
        project / parent_id / "subagents" / f"agent-{child_id}.jsonl", child_id,
    )
    original_stat = Path.stat

    def disappear_during_stat(path, *args, **kwargs):
        if path == child:
            raise FileNotFoundError("child disappeared after directory listing")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(locate, "_entry_mode_if_present", lambda path: (
        stat.S_IFREG if path == child else original_stat(path).st_mode
    ))
    monkeypatch.setattr(Path, "stat", disappear_during_stat)

    family = locate._claude_session_family(parent)

    assert family.status == "partial"
    assert all(member.subagent_id != child_id for member in family.members)
    [issue] = [item for item in family.issues if item.path == child]
    assert issue.code == "missing_family_entry"
    assert issue.disposition == "partial"


def test_claude_family_reports_duplicate_ids_from_repeated_directory_entries(
    home, monkeypatch,
):
    from types import SimpleNamespace

    parent_id = "12345678-1234-1234-1234-123456789abc"
    child_id = "aaaaaaaaaaaaaaaaa"
    project = home / ".claude" / "projects" / "-workspace"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    child = _claude_family_file(
        project / parent_id / "subagents" / f"agent-{child_id}.jsonl", child_id,
    )
    sidecar = child.parent / f"agent-{child_id}.meta.json"
    sidecar.write_text("{}", encoding="utf-8")
    original_scan = locate._scan_directory
    original_stat = Path.stat
    original_mode = locate._entry_mode_if_present
    inode = 0

    def repeated_scan(path, **kwargs):
        if path == child.parent:
            return [child, child, sidecar, sidecar]
        return original_scan(path, **kwargs)

    def unique_entry_stat(path, *args, **kwargs):
        nonlocal inode
        if path in {child, sidecar}:
            inode += 1
            return SimpleNamespace(st_dev=1, st_ino=inode, st_mode=stat.S_IFREG)
        return original_stat(path, *args, **kwargs)

    def regular_entry(path):
        if path in {child, sidecar}:
            return stat.S_IFREG
        return original_mode(path)

    monkeypatch.setattr(locate, "_scan_directory", repeated_scan)
    monkeypatch.setattr(Path, "stat", unique_entry_stat)
    monkeypatch.setattr(locate, "_entry_mode_if_present", regular_entry)
    family = locate._claude_session_family(parent)

    assert {issue.code for issue in family.issues} >= {
        "duplicate_subagent_id", "duplicate_sidecar_id",
    }


@pytest.mark.parametrize("failure", [FileNotFoundError("transcript vanished"),
                                      PermissionError("transcript resolve denied")])
def test_claude_family_handles_subagent_disappearing_at_resolution(
    home, monkeypatch, failure,
):
    parent_id = "12345678-1234-1234-1234-123456789abc"
    child_id = "aaaaaaaaaaaaaaaaa"
    project = home / ".claude" / "projects" / "-workspace"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    child = _claude_family_file(
        project / parent_id / "subagents" / f"agent-{child_id}.jsonl", child_id,
    )
    (child.parent / f"agent-{child_id}.meta.json").write_text("{}", encoding="utf-8")
    original_resolve = Path.resolve

    def fail_child_resolve(path, *args, **kwargs):
        if path == child and kwargs.get("strict") is True:
            raise failure
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", fail_child_resolve)
    family = locate._claude_session_family(parent)

    assert all(member.path != child for member in family.members)
    if isinstance(failure, FileNotFoundError):
        issue = next(
            item for item in family.issues
            if item.code == "missing_subagent_transcript"
        )
        assert issue.path == child
        assert issue.disposition == "partial"
        assert family.status == "partial"
    else:
        assert any(issue.code == "unreadable_subagent_transcript" for issue in family.issues)


def test_requested_unrecognized_claude_child_is_named_as_unlisted(home, monkeypatch):
    from nyxloom.session_extract.adapters import claude_code

    parent_id = "12345678-1234-1234-1234-123456789abc"
    child_id = "aaaaaaaaaaaaaaaaa"
    project = home / ".claude" / "projects" / "-workspace"
    _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    child = _claude_family_file(
        project / parent_id / "subagents" / f"agent-{child_id}.jsonl", child_id,
    )
    original_metadata = claude_code.session_metadata

    def reject_child(path):
        return None if path == child else original_metadata(path)

    monkeypatch.setattr(claude_code, "session_metadata", reject_child)
    family = locate._claude_session_family(child)

    assert {issue.code for issue in family.issues} >= {
        "invalid_subagent_transcript", "unlisted_requested_subagent",
    }


def test_claude_family_deduplicates_run_logs_and_names_unreadable_logs(
    home, tmp_path, monkeypatch,
):
    from nyxloom.session_extract.adapters import claude_code

    parent_id = "12345678-1234-1234-1234-123456789abc"
    child_id = "aaaaaaaaaaaaaaaaa"
    project = home / ".claude" / "projects" / "-workspace"
    parent = _claude_family_file(project / f"{parent_id}.jsonl", parent_id)
    _claude_family_file(
        project / parent_id / "subagents" / f"agent-{child_id}.jsonl", child_id,
    )
    run_log = tmp_path / "run-1.jsonl"
    run_alias = tmp_path / "run-2.jsonl"
    run_log.write_text("{}\n", encoding="utf-8")
    run_alias.hardlink_to(run_log)

    def references(path):
        if path == parent:
            return (("run-1", run_log),)
        return (("run-2", run_alias),)

    monkeypatch.setattr(claude_code, "launch_run_references", references)
    family = locate._claude_session_family(parent)
    assert family.run_logs == (run_log,)

    denied_log = tmp_path / "denied-run.jsonl"
    denied_log.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(claude_code, "launch_run_references", lambda _path: (("denied", denied_log),))
    original_stat = Path.stat

    def deny_run_stat(path, *args, **kwargs):
        if path == denied_log:
            raise PermissionError("run log stat denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", deny_run_stat)
    unreadable = locate._claude_session_family(parent)
    assert any(issue.code == "unreadable_run_log" for issue in unreadable.issues)


def test_adapter_family_wraps_agent_discovery_failures(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from nyxloom.session_extract import adapters, sessions

    source = tmp_path / "rollout.jsonl"
    source.write_text("{}\n", encoding="utf-8")
    target = locate.SessionRef(source, "session")
    monkeypatch.setattr(
        adapters, "get_adapter", lambda _client: SimpleNamespace(list_agents=True),
    )
    monkeypatch.setattr(
        sessions, "list_agents",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("agent store denied")),
    )

    with pytest.raises(LocateError, match="could not resolve codex session family.*agent store denied"):
        locate._adapter_session_family(target, "codex")


def test_resolve_session_family_preserves_or_supplies_explicit_session_identity(
    tmp_path, monkeypatch,
):
    from types import SimpleNamespace

    from nyxloom.session_extract import adapters

    source = tmp_path / "session.jsonl"
    source.write_text("{}\n", encoding="utf-8")
    target = locate.SessionRef(source)
    monkeypatch.setattr(locate, "resolve_session_ref", lambda *_args, **_kwargs: target)
    monkeypatch.setattr(adapters, "detect", lambda _path: SimpleNamespace(name="reasonix"))
    monkeypatch.setattr(adapters, "get_adapter", lambda _client: SimpleNamespace())

    supplied = locate.resolve_session_family("session", session_id="supplied")
    assert supplied.primary.session_id == "supplied"

    existing = locate.SessionRef(source, "native")
    monkeypatch.setattr(locate, "resolve_session_ref", lambda *_args, **_kwargs: existing)
    preserved = locate.resolve_session_family("session", session_id="ignored")
    assert preserved.primary.session_id == "native"


def test_claude_family_wraps_requested_transcript_resolution_errors(tmp_path, monkeypatch):
    missing = tmp_path / "missing.jsonl"
    with pytest.raises(LocateError, match="transcript disappeared"):
        locate._claude_session_family(missing)

    source = tmp_path / "unreadable.jsonl"
    source.write_text("{}\n", encoding="utf-8")
    original_resolve = Path.resolve

    def deny_source(path, *args, **kwargs):
        if path == source and kwargs.get("strict") is True:
            raise PermissionError("source resolve denied")
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", deny_source)
    with pytest.raises(LocateError, match="indeterminate.*source resolve denied"):
        locate._claude_session_family(source)
