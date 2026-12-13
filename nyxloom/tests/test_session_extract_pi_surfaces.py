"""Behavioral coverage for Pi's shared extract, follow, list and report surfaces."""

from __future__ import annotations

import csv
import io
import json
import os
import stat
from pathlib import Path

import pytest

from nyxloom.session_extract import ExtractConfig
from nyxloom.session_extract import lossless, sessions, stats, usage_records
from nyxloom.session_extract.adapters import pi
from nyxloom.session_extract.events import EventKind
from nyxloom.session_extract.follow import JsonlSource
from nyxloom.session_extract.locate import LocateError


SESSION_ID = "0192a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b"
PROJECT = "/work/example-repo"


def _header() -> dict:
    return {
        "type": "session", "version": 3, "id": SESSION_ID,
        "timestamp": "2026-01-01T00:00:00.000Z", "cwd": PROJECT,
    }


def _write(path: Path, *records: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )
    return path


def _append(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf-8") as target:
        target.write(json.dumps(record) + "\n")


def _message(role: str, content, **fields) -> dict:
    return {"type": "message", "message": {"role": role, "content": content, **fields}}


def test_pi_record_stream_parser_matches_whole_file_events(tmp_path):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        _message("user", [{"type": "text", "text": "Synthetic prompt."}]),
        _message("assistant", [
            {"type": "thinking", "thinking": "Synthetic reasoning."},
            {"type": "text", "text": "Synthetic answer."},
            {"type": "toolCall", "id": "call-one", "name": "bash",
             "arguments": {"command": "print hello"}},
        ], stopReason="toolUse"),
        _message("toolResult", [{"type": "text", "text": "Synthetic failure."}],
                 toolCallId="call-one", toolName="bash", isError=True),
    )
    config = ExtractConfig(include_thinking=True, tool_errors="show")
    expected, _report = pi.parse_with_stats(path, str(path), config)
    state = pi.PiStreamState()
    streamed = []
    for line_index, record in pi.records(path):
        streamed.extend(pi.parse_record(record, line_index, f"line{line_index}", config, state))

    assert [(event.kind, event.text, event.marker) for event in streamed] == [
        (event.kind, event.text, event.marker) for event in expected
    ]
    assert any(event.kind is EventKind.TOOL_CALL and event.meta.get("tool_error") for event in streamed)


def test_pi_follow_rehydrates_tool_call_state_before_follow_offset(tmp_path):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        _message("assistant", [{
            "type": "toolCall", "id": "call-one", "name": "bash",
            "arguments": {"command": "print hello"},
        }], stopReason="toolUse"),
    )
    source = JsonlSource(path, "pi", path.stat().st_size, ExtractConfig(), False)
    _append(path, _message(
        "toolResult", [{"type": "text", "text": "Synthetic command failure."}],
        toolCallId="call-one", toolName="bash", isError=True,
    ))

    arrivals = source.poll()
    source.close()

    events = [event for arrival in arrivals for event in arrival.events]
    assert len(events) == 1
    assert events[0].kind is EventKind.TOOL_CALL
    assert "bash" in events[0].text
    assert "Synthetic command failure." in events[0].text


def test_pi_follow_lossless_emits_new_source_blocks(tmp_path):
    path = _write(tmp_path / "session.jsonl", _header())
    source = JsonlSource(path, "pi", path.stat().st_size, ExtractConfig(), True)
    _append(path, {"type": "branch_summary", "summary": "Synthetic new summary."})

    arrivals = source.poll()
    source.close()

    assert len(arrivals) == 1
    assert [block.text for block in arrivals[0].blocks] == ["Synthetic new summary."]


def test_pi_prime_state_skips_bad_lines_and_stops_before_partial_record(tmp_path):
    first = json.dumps(_message("assistant", [{
        "type": "toolCall", "id": "primed-call", "name": "bash",
        "arguments": {"command": "echo primed"},
    }])) + "\n"
    unknown_role = json.dumps({
        "type": "message", "message": {"role": "synthetic_unknown", "content": []},
    }) + "\n"
    malformed = "{not-json\n"
    non_object = "[]\n"
    later = json.dumps(_message("assistant", [{
        "type": "toolCall", "id": "not-primed", "name": "bash",
        "arguments": {"command": "echo later"},
    }])) + "\n"
    path = tmp_path / "stream.jsonl"
    path.write_text(first + unknown_role + malformed + non_object + later, encoding="utf-8")
    state = pi.PiStreamState()

    pi.prime_stream_state(
        path, state,
        len(first.encode()) + len(unknown_role.encode())
        + len(malformed.encode()) + len(non_object.encode()),
        ExtractConfig(),
    )

    assert "primed-call" in state.calls
    assert "not-primed" not in state.calls
    assert state.report.unknown_roles == {}


def test_pi_lossless_dump_keeps_source_prose_and_summaries_with_line_bounds(tmp_path):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        _message("user", [{"type": "text", "text": "Synthetic operator prompt."}]),
        _message("assistant", [
            {"type": "thinking", "thinking": "Synthetic thought."},
            {"type": "text", "text": "Synthetic answer."},
            {"type": "toolCall", "id": "private-id", "name": "bash",
             "arguments": {"command": "PRIVATE COMMAND"}},
        ]),
        _message("assistant", [], stopReason="stop"),
        {"type": "branch_summary", "summary": "Synthetic branch summary."},
    )

    full = lossless.dump_pi(path)
    bounded = lossless.dump_pi(path, since_marker="line1", until_marker="line2")

    assert "Synthetic operator prompt." in full
    assert "Synthetic thought." in full
    assert "Synthetic answer." in full
    assert "Synthetic branch summary." in full
    assert "PRIVATE COMMAND" not in full
    assert "Synthetic operator prompt." not in bounded
    assert "Synthetic thought." in bounded
    assert "Synthetic answer." in bounded
    assert "Synthetic branch summary." not in bounded


def test_pi_lossless_supports_custom_and_summary_message_roles_and_invalid_markers(tmp_path):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        {"type": "message", "message": {
            "role": "custom", "content": "Synthetic extension context.",
        }},
        {"type": "message", "message": {
            "role": "system", "content": [{"type": "text", "text": "Synthetic system prompt."}],
        }},
        {"type": "message", "message": {
            "role": "branchSummary", "summary": "Synthetic branch role.",
        }},
        {"type": "message", "message": {
            "role": "compactionSummary", "summary": "Synthetic compaction role.",
        }},
        {"type": "message", "message": {
            "role": "compactionSummary", "summary": 42,
        }},
        {"type": "custom_message", "content": [{
            "type": "text", "text": "Synthetic custom record.",
        }]},
        {"type": "branch_summary", "summary": 42},
        {"type": "compaction", "summary": "Synthetic compaction record."},
        {"type": "compaction_end", "result": {"summary": "Synthetic run summary."}},
    )

    rendered = lossless.dump_pi(path)

    for expected in (
        "Synthetic extension context.", "Synthetic branch role.",
        "Synthetic compaction role.", "Synthetic custom record.",
        "Synthetic compaction record.", "Synthetic run summary.",
    ):
        assert expected in rendered
    assert "Synthetic system prompt." not in rendered
    with pytest.raises(ValueError, match="--since marker 'missing'"):
        lossless.dump_pi(path, since_marker="missing")
    with pytest.raises(ValueError, match="--until marker 'missing'"):
        lossless.dump_pi(path, until_marker="missing")


def test_pi_lossless_keeps_string_content_and_reports_unknown_blocks(tmp_path):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        {"type": "message", "message": {
            "role": "user", "content": "Synthetic string-form prompt.",
        }},
        _message("assistant", [{"type": "futureBlock", "payload": "hidden"}]),
    )

    rendered = lossless.dump_pi(path)

    assert "Synthetic string-form prompt." in rendered
    assert "hidden" not in rendered
    assert "[pi skipped content block(s): deliberate none; unknown futureBlock=1]" in rendered


def test_pi_lossless_uses_one_record_snapshot_for_output_and_skip_report(
    tmp_path, monkeypatch,
):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        _message("assistant", [{"type": "text", "text": "Synthetic reply."}]),
    )
    original_records = pi.records_and_skips
    reads = []

    def count_reads(candidate):
        reads.append(candidate)
        return original_records(candidate)

    monkeypatch.setattr(pi, "records_and_skips", count_reads)

    rendered = lossless.dump_pi(path)

    assert "Synthetic reply." in rendered
    assert reads == [path]


def test_pi_sniff_non_strict_ignores_read_error_but_strict_propagates(tmp_path, monkeypatch):
    path = tmp_path / "unreadable.jsonl"
    path.touch()
    original_open = Path.open

    def fail_open(candidate, *args, **kwargs):
        if candidate == path:
            raise PermissionError("fixture denied read")
        return original_open(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_open)
    assert pi.sniff(path) is False
    with pytest.raises(PermissionError, match="fixture denied read"):
        pi.sniff(path, strict=True)


def test_pi_sessions_are_flat_and_can_be_selected_by_recorded_project(tmp_path, monkeypatch):
    pi_root = tmp_path / "pi-sessions"
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    header = _header()
    header["cwd"] = str(project_dir)
    session_file = _write(
        pi_root / "encoded-project" / f"2026-01-01_{SESSION_ID}.jsonl",
        header,
        _message("user", [{"type": "text", "text": "Synthetic prompt."}]),
    )
    nodes = sessions.list_agents(pi_root, fmt="pi")
    assert [(node.id, node.parent_id, node.depth, node.record_count) for node in nodes] == [
        (SESSION_ID, None, 0, 2),
    ]

    monkeypatch.setattr(
        "nyxloom.session_extract.locate._pi_sessions_roots",
        lambda: [pi_root],
    )
    assert sessions.list_agents(project_dir, fmt="pi") == nodes
    assert session_file.exists()


def test_pi_sessions_skip_dangling_aliases_and_refuse_incomplete_directory_scans(
    tmp_path, monkeypatch,
):
    root = tmp_path / "pi-sessions"
    _write(root / "valid.jsonl", _header())
    (root / "dangling.jsonl").symlink_to(root / "missing.jsonl")

    nodes = sessions.list_agents(root, fmt="pi")
    assert [node.id for node in nodes] == [SESSION_ID]

    def failed_scan(directory, **_kwargs):
        raise LocateError(f"could not scan {directory}")

    monkeypatch.setattr("nyxloom.session_extract.locate._scan_directory", failed_scan)
    try:
        sessions.list_agents(root, fmt="pi")
    except ValueError as exc:
        assert "could not scan" in str(exc)
    else:
        raise AssertionError("an incomplete Pi directory scan must be reported")


def test_pi_directory_with_jsonl_candidates_does_not_fall_back_to_project_roots(
    tmp_path, monkeypatch,
):
    root = tmp_path / "jsonl-store"
    _write(root / "other-app.jsonl", {"type": "other"})
    _write(root / "another-app.jsonl", {"type": "not-pi"})
    monkeypatch.setattr(
        sessions, "list_pi_sessions_from_roots",
        lambda *_args, **_kwargs: pytest.fail("must not treat this store as a project cwd"),
    )

    with pytest.raises(ValueError, match="no valid Pi session files found under"):
        sessions.list_agents(root, fmt="pi")


def test_pi_directory_with_only_disappearing_candidate_uses_project_roots(
    tmp_path, monkeypatch,
):
    root = tmp_path / "project"
    candidate = _write(root / "vanished.jsonl", _header())
    marker = object()

    def disappear(path, **_kwargs):
        if path == candidate:
            raise FileNotFoundError("fixture disappeared during header read")
        return None, False

    monkeypatch.setattr(pi, "session_header_info", disappear)
    monkeypatch.setattr(
        "nyxloom.session_extract.locate._pi_sessions_roots",
        lambda: [tmp_path / "configured-pi-root"],
    )

    def project_fallback(_roots, *, project, recurse):
        assert project == root
        assert recurse is True
        return [marker]

    monkeypatch.setattr(sessions, "list_pi_sessions_from_roots", project_fallback)
    assert sessions.list_agents(root, fmt="pi") == [marker]


def test_empty_configured_pi_root_does_not_fall_back_to_project_roots(
    tmp_path, monkeypatch,
):
    root = tmp_path / "pi-store"
    root.mkdir()
    monkeypatch.setattr("nyxloom.session_extract.locate._pi_sessions_roots", lambda: [root])
    monkeypatch.setattr(
        sessions, "list_pi_sessions_from_roots",
        lambda *_args, **_kwargs: pytest.fail(
            "a Pi store root must not be treated as a project cwd"
        ),
    )

    with pytest.raises(
        ValueError, match="no Pi sessions found under configured Pi session root",
    ):
        sessions.list_agents(root, fmt="pi")


def test_pi_session_listing_handles_non_directories_recursion_aliases_and_project_filter(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    project = tmp_path / "wanted-project"
    project.mkdir()
    other_project = tmp_path / "other-project"
    other_project.mkdir()
    header = _header()
    header["cwd"] = str(project)
    session_file = _write(root / "nested" / "session.jsonl", header)
    (session_file.parent / "alias.jsonl").symlink_to(session_file)
    (session_file.parent / "hard-link.jsonl").hardlink_to(session_file)
    other = _header()
    other["id"] = "other-session"
    other["cwd"] = str(other_project)
    _write(root / "other.jsonl", other)
    (root / "notes.txt").write_text("not a session", encoding="utf-8")
    os.mkfifo(root / "pipe.jsonl")
    (root / "nested" / "back-to-root").symlink_to(root, target_is_directory=True)

    nodes = sessions.list_pi_sessions_from_roots([root], project=project)
    assert [node.id for node in nodes] == [SESSION_ID]
    assert sessions._list_pi_directory(root / "absent", recurse=True) == []
    regular = tmp_path / "not-a-directory"
    regular.touch()
    assert sessions._list_pi_directory(regular, recurse=True) == []
    assert [node.id for node in sessions._list_pi_directory(root, recurse=False)] == [
        "other-session",
    ]
    with pytest.raises(ValueError, match="no Pi sessions for project directory"):
        sessions.list_pi_sessions_from_roots([root], project=tmp_path / "missing-project")


def test_pi_session_file_rejects_missing_header_and_invalid_fields(tmp_path):
    not_pi = tmp_path / "not-pi.jsonl"
    not_pi.write_text('{"type":"other"}\n', encoding="utf-8")
    assert sessions._pi_session_file(not_pi, records=[]) is None
    assert sessions._pi_session_file(
        tmp_path / "bad-header.jsonl",
        records=[(0, {"type": "session", "id": "", "cwd": "/tmp"})],
    ) is None
    assert sessions._pi_session_file(
        tmp_path / "bad-cwd.jsonl",
        records=[(0, {"type": "session", "id": "id", "cwd": None})],
    ) is None
    with pytest.raises(ValueError, match="not a Pi session file"):
        sessions.list_agents(not_pi, fmt="pi")


def test_pi_session_header_validator_rejects_non_session_records():
    assert pi.valid_session_header(None) is False
    assert pi.valid_session_header({"type": "message"}) is False
    assert pi.valid_session_header(_header()) is True


@pytest.mark.parametrize("header", [
    {"type": "session", "version": 3, "id": "", "cwd": "/tmp"},
    {"type": "session", "version": 3, "id": "empty-cwd", "cwd": ""},
    {"type": "session", "version": 3, "id": "blank-cwd", "cwd": "   "},
    {"type": "session", "id": "missing-version", "cwd": "/tmp"},
    {"type": "session", "version": 3, "id": "missing-cwd"},
])
def test_pi_store_listing_refuses_malformed_headers_with_an_accurate_diagnostic(
    tmp_path, header,
):
    root = tmp_path / "sessions"
    malformed = _write(root / "broken.jsonl", header)

    with pytest.raises(ValueError, match="invalid Pi session header") as exc_info:
        sessions.list_pi_sessions_from_roots([root])
    assert str(malformed) in str(exc_info.value)
    assert "no Pi sessions found" not in str(exc_info.value)

    with pytest.raises(ValueError, match="invalid Pi session header"):
        sessions.list_pi_session_headers_from_roots([root])

    with pytest.raises(ValueError, match="invalid Pi session header"):
        sessions.list_agents(root, fmt="pi")

    with pytest.raises(ValueError, match="invalid Pi session header") as file_exc:
        sessions.list_agents(malformed, fmt="pi")
    assert str(malformed) in str(file_exc.value)


def test_pi_session_file_reports_unreadable_header_instead_of_non_session(
    tmp_path, monkeypatch,
):
    path = tmp_path / "candidate.jsonl"
    path.write_text("", encoding="utf-8")

    def unreadable(_path, *, strict=False):
        assert strict
        raise PermissionError("fixture denied header read")

    monkeypatch.setattr(pi, "session_header_info", unreadable)
    with pytest.raises(
        ValueError,
        match=r"could not read .*/candidate\.jsonl.*fixture denied header read",
    ):
        sessions.list_agents(path, fmt="pi")


def test_pi_session_listing_translates_root_entry_and_file_identity_errors(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    root.mkdir()
    path = _write(root / "candidate.jsonl", _header())
    from nyxloom.session_extract import locate

    original_entry_mode = locate._entry_mode_if_present

    def fail_root_mode(candidate):
        if candidate == root:
            raise LocateError("root mode is indeterminate")
        return original_entry_mode(candidate)

    monkeypatch.setattr(locate, "_entry_mode_if_present", fail_root_mode)
    with pytest.raises(ValueError, match="root mode is indeterminate"):
        sessions._list_pi_directory(root, recurse=True)
    monkeypatch.setattr(locate, "_entry_mode_if_present", original_entry_mode)

    original_stat = Path.stat
    candidate_stat_calls = 0

    def fail_file_identity(candidate, *args, **kwargs):
        nonlocal candidate_stat_calls
        if candidate == path:
            candidate_stat_calls += 1
            if candidate_stat_calls == 2:
                raise PermissionError("fixture denied identity")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_file_identity)
    with pytest.raises(ValueError, match="could not inspect .*fixture denied identity"):
        sessions._list_pi_directory(root, recurse=True)


def test_pi_session_listing_reports_root_stat_and_record_read_failures(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    root.mkdir()
    path = _write(root / "candidate.jsonl", _header())
    original_stat = Path.stat

    root_stat_calls = 0

    def fail_directory_stat(candidate, *args, **kwargs):
        nonlocal root_stat_calls
        if candidate == root:
            root_stat_calls += 1
            if root_stat_calls == 2:
                raise PermissionError("fixture denied directory stat")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_directory_stat)
    with pytest.raises(ValueError, match="could not inspect .*fixture denied directory stat"):
        sessions._list_pi_directory(root, recurse=True)
    monkeypatch.setattr(Path, "stat", original_stat)

    monkeypatch.setattr(pi, "sniff", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(pi, "records", lambda _path: (_ for _ in ()).throw(
        PermissionError("fixture denied records"),
    ))
    with pytest.raises(ValueError, match="could not read .*fixture denied records"):
        sessions._list_pi_directory(root, recurse=True)


def test_pi_session_listing_handles_directory_replacement_and_no_header_races(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    root.mkdir()
    file_path = tmp_path / "replacement"
    file_path.touch()
    original_stat = Path.stat
    root_stat_calls = 0

    def replace_with_file(candidate, *args, **kwargs):
        nonlocal root_stat_calls
        if candidate == root:
            root_stat_calls += 1
            if root_stat_calls == 2:
                return original_stat(file_path, *args, **kwargs)
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", replace_with_file)
    assert sessions._list_pi_directory(root, recurse=True) == []
    assert root_stat_calls == 2
    monkeypatch.setattr(Path, "stat", original_stat)

    candidate = _write(root / "appeared.jsonl", _header())
    monkeypatch.setattr(pi, "sniff", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(pi, "records", lambda _path: [])
    assert sessions._list_pi_directory(root, recurse=True) == []


def test_pi_session_listing_skips_entries_that_disappear_before_identity_check(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    root.mkdir()
    candidate = _write(root / "candidate.jsonl", _header())
    original_stat = Path.stat
    candidate_stat_calls = 0

    def disappear(candidate_path, *args, **kwargs):
        nonlocal candidate_stat_calls
        if candidate_path == candidate:
            candidate_stat_calls += 1
            if candidate_stat_calls == 2:
                raise FileNotFoundError("fixture disappeared before identity check")
        return original_stat(candidate_path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", disappear)
    assert sessions._list_pi_directory(root, recurse=True) == []


@pytest.mark.parametrize("reader", ["header", "records"])
def test_pi_session_listing_skips_candidates_that_disappear_during_read(
    tmp_path, monkeypatch, reader,
):
    root = tmp_path / "sessions"
    root.mkdir()
    candidate = _write(root / "candidate.jsonl", _header())
    survivor = _write(root / "survivor.jsonl", _header())
    original_header_info = pi.session_header_info
    original_records = pi.records

    if reader == "header":
        def session_header_info(path, **kwargs):
            if path == candidate:
                raise FileNotFoundError("fixture disappeared during header read")
            return original_header_info(path, **kwargs)

        monkeypatch.setattr(pi, "session_header_info", session_header_info)
    else:
        def records(path):
            if path == candidate:
                raise FileNotFoundError("fixture disappeared during records")
            return original_records(path)

        monkeypatch.setattr(pi, "records", records)

    nodes = sessions._list_pi_directory(root, recurse=True)
    assert [node.path for node in nodes] == [str(survivor)]


def test_pi_session_listing_skips_child_directory_that_disappears_before_visit(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    root.mkdir()
    survivor = _write(root / "survivor.jsonl", _header())
    disappearing = root / "2026-12-09"
    _write(disappearing / "session.jsonl", _header())
    original_stat = Path.stat
    disappearing_stat_calls = 0

    def disappear(candidate, *args, **kwargs):
        nonlocal disappearing_stat_calls
        if candidate == disappearing:
            disappearing_stat_calls += 1
            raise FileNotFoundError("fixture directory disappeared before visit")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", disappear)
    nodes = sessions._list_pi_directory(root, recurse=True)
    assert disappearing_stat_calls == 1
    assert [node.id for node in nodes] == [SESSION_ID]
    assert nodes[0].path == str(survivor)


def test_pi_directory_walk_skips_a_disappeared_pending_directory(tmp_path, monkeypatch):
    root = tmp_path / "sessions"
    root.mkdir()
    disappearing = root / "vanished-after-enumeration"
    from nyxloom.session_extract import locate

    monkeypatch.setattr(
        locate, "_entry_mode_if_present", lambda _path: stat.S_IFDIR,
    )
    monkeypatch.setattr(
        locate, "_scan_directory",
        lambda path, **_kwargs: [disappearing] if path == root else [],
    )
    original_stat = Path.stat
    stat_calls = 0

    def disappear(candidate, *args, **kwargs):
        nonlocal stat_calls
        if candidate == disappearing:
            stat_calls += 1
            raise FileNotFoundError("fixture disappeared before visit")
        return original_stat(candidate, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", disappear)

    assert sessions._list_pi_directory(root, recurse=True) == []
    assert stat_calls == 1


def test_pi_directory_walk_skips_child_that_disappears_during_scan(tmp_path, monkeypatch):
    root = tmp_path / "sessions"
    survivor = _write(root / "survivor.jsonl", _header())
    disappearing = root / "vanished-during-scan"
    _write(disappearing / "session.jsonl", _header())
    from nyxloom.session_extract import locate

    original_iterdir = Path.iterdir

    def disappear_during_scan(path):
        if path == disappearing:
            raise FileNotFoundError("fixture directory disappeared during scan")
        return original_iterdir(path)

    monkeypatch.setattr(locate.Path, "iterdir", disappear_during_scan)

    nodes = sessions._list_pi_directory(root, recurse=True)

    assert [node.path for node in nodes] == [str(survivor)]


def test_pi_session_listing_skips_non_pi_files_and_reports_incomplete_entry_reads(
    tmp_path, monkeypatch,
):
    root = tmp_path / "sessions"
    root.mkdir()
    path = _write(root / "candidate.jsonl", _header())
    monkeypatch.setattr(pi, "session_header_info", lambda *_args, **_kwargs: (None, False))
    assert sessions._list_pi_directory(root, recurse=True) == []

    from nyxloom.session_extract import locate

    original_entry_mode = locate._entry_mode_if_present

    def fail_file_mode(candidate):
        if candidate == path:
            raise LocateError("file metadata is indeterminate")
        return original_entry_mode(candidate)

    monkeypatch.setattr(locate, "_entry_mode_if_present", fail_file_mode)
    with pytest.raises(ValueError, match="file metadata is indeterminate"):
        sessions._list_pi_directory(root, recurse=True)


def test_pi_header_search_skips_other_project_headers(tmp_path):
    root = tmp_path / "sessions"
    wanted_project = tmp_path / "wanted"
    other_project = tmp_path / "other"
    wanted_project.mkdir()
    other_project.mkdir()
    other = _header()
    other["id"] = "other-project-session"
    other["cwd"] = str(other_project)
    _write(root / "other.jsonl", other)
    wanted = _header()
    wanted["id"] = "wanted-project-session"
    wanted["cwd"] = str(wanted_project)
    _write(root / "wanted.jsonl", wanted)

    headers = sessions._list_pi_directory(
        root, recurse=True, project_identity=wanted_project.resolve(), header_only=True,
    )

    assert [header.id for header in headers] == ["wanted-project-session"]


def test_pi_sessions_report_unreadable_session_files(tmp_path, monkeypatch):
    root = tmp_path / "pi-sessions"
    _write(root / "candidate.jsonl", _header())

    def unreadable(_path, *, strict=False):
        assert strict
        raise PermissionError("fixture denied read")

    monkeypatch.setattr(pi, "session_header_info", unreadable)
    with pytest.raises(
        ValueError,
        match=r"could not read .*/candidate\.jsonl.*fixture denied read",
    ):
        sessions.list_agents(root, fmt="pi")


def test_pi_report_preserves_known_dimensions_and_filters_untrusted_values(tmp_path):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        _message("user", [{"type": "text", "text": "Synthetic prompt."}]),
        _message("assistant", [{"type": "text", "text": "Synthetic answer."}],
                 timestamp="2026-01-01T00:00:01.000Z", model="synthetic-model",
                 usage={"input": 10, "output": 0}, cost={"total": 0.0}),
        _message("assistant", [], timestamp="2026-01-01T00:00:02.000Z",
                 usage={"input": 5}),
    )

    rows = stats.build_call_rows(path, fmt="pi")
    assistant_rows = [row for row in rows if isinstance(row, stats.PiCallRow) and row.pi_is_assistant]
    assert len(assistant_rows) == 2
    zero_cost, missing_cost = assistant_rows
    assert zero_cost.pi_usage == {"input": 10, "output": 0}
    assert zero_cost.pi_cost == {"total": 0.0}
    assert zero_cost.output_tokens == 0
    assert zero_cost.pi_total_tokens is None
    assert zero_cost.cost_usd is None
    assert missing_cost.pi_cost is None
    assert missing_cost.cost_usd is None
    assert stats.pi_call_ledger(rows) == [
        {"marker": zero_cost.marker, "usage": {"input": 10, "output": 0}, "cost": {"total": 0.0}},
        {"marker": missing_cost.marker, "usage": {"input": 5}, "cost": None},
    ]

    output = io.StringIO(stats.render_detailed_csv(rows))
    csv_rows = list(csv.DictReader(output))
    assert "pi_usage_input" in csv_rows[0]
    assert "pi_cost_total" in csv_rows[0]
    csv_by_marker = {row["marker"]: row for row in csv_rows}
    assert csv_by_marker[zero_cost.marker]["pi_usage_output"] == "0"
    assert csv_by_marker[missing_cost.marker]["pi_cost_total"] == ""
    assert csv_by_marker[zero_cost.marker]["context_size"] == ""


def test_pi_report_handles_record_and_message_summary_rows_and_renders_all_views(tmp_path):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        _message("user", [{"type": "text", "text": "Synthetic prompt."}]),
        _message("custom", [{"type": "text", "text": "Synthetic custom role."}]),
        {"type": "message", "message": {
            "role": "branchSummary", "summary": "Synthetic branch role.",
        }},
        {"type": "message", "message": {
            "role": "compactionSummary", "summary": 9,
        }},
        {"type": "custom_message", "content": [{
            "type": "text", "text": "Synthetic custom record.",
        }]},
        {"type": "branch_summary", "summary": "Synthetic branch record."},
        {"type": "compaction_end", "result": {"summary": "Synthetic compaction record."}},
        _message("assistant", [{"type": "thinking", "thinking": "Synthetic thought."}],
                 timestamp="2026-01-01T00:00:01Z",
                 usage={"input": True, "cacheWrite": -2, "cacheRead": 3,
                        "output": "4", "reasoning": 1, "totalTokens": 8,
                        "provider_token": "secret"},
                 cost={"input": False, "output": 0.02, "total": 0.02,
                       "extraCost": 0.03, "api_key": "secret"}),
        _message("assistant", [{"type": "toolCall", "id": "call", "name": "bash",
                                "arguments": {"command": "echo done"}}],
                 timestamp="2026-01-01T00:00:02Z", usage="invalid", cost="invalid"),
    )

    rows = stats.build_call_rows(path, fmt="pi")
    assistants = [row for row in rows if isinstance(row, stats.PiCallRow) and row.pi_is_assistant]
    assert len(assistants) == 2
    assert assistants[0].input_tokens is None
    assert assistants[0].cache_read_tokens == 3
    assert assistants[0].output_tokens is None
    assert assistants[0].thinking_tokens == 1
    assert assistants[0].pi_total_tokens == 8
    assert assistants[0].cost_usd is None
    assert assistants[0].pi_usage == {"cacheRead": 3, "reasoning": 1, "totalTokens": 8}
    assert assistants[0].pi_cost == {"output": 0.02, "total": 0.02}
    assert assistants[1].pi_usage is None and assistants[1].pi_cost is None
    assert assistants[1].tools_called == ["bash"]
    assert any("Synthetic custom role" in row.text_preview for row in rows)
    assert any("Synthetic custom record" in row.text_preview for row in rows)
    assert any("Synthetic branch role" in row.text_preview for row in rows)
    assert any("Synthetic branch record" in row.text_preview for row in rows)
    assert any("Synthetic compaction record" in row.text_preview for row in rows)

    blocks = stats.build_blocks(rows)
    assert blocks
    assert "PI_USAGE_totalTokens" in stats.render_detailed_text(rows)
    rendered = stats.render_detailed_text(rows)
    assert "PI_COST_total" in rendered
    assert "extraCost" not in rendered and "secret" not in rendered
    assert "Pi recorded per-call usage and cost" in stats.render_pi_call_ledger(rows)
    assert "rows shown" in stats.render_condensed(blocks)
    assert stats.render_pi_call_ledger([row for row in rows if not row.pi_is_assistant]) == ""


def test_pi_report_keeps_raw_message_projection_for_summary_roles(tmp_path):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        {"type": "message", "message": {
            "role": "compactionSummary", "summary": "Synthetic summary role.",
            "model": "synthetic-model", "usage": {"input": 7, "output": 2},
            "cost": {"input": 0.1, "total": 0.2},
        }},
    )

    rows = stats.build_call_rows(path, fmt="pi")
    summary = next(row for row in rows if "Synthetic summary role." in row.text_preview)

    assert summary.model == "synthetic-model"
    assert summary.pi_usage == {"input": 7, "output": 2}
    assert summary.pi_cost == {"input": 0.1, "total": 0.2}
    assert not summary.pi_is_assistant
    assert summary.input_tokens == 0


@pytest.mark.parametrize(
    ("usage", "key", "expected"),
    [
        (None, "input", None),
        ({"input": 0}, "input", 0),
        ({"input": True}, "input", None),
        ({"input": -1}, "input", None),
        ({"input": "3"}, "input", None),
        ({}, "missing", None),
    ],
)
def test_pi_token_dimension_accepts_only_nonnegative_integers(usage, key, expected):
    projected = usage_records.pi_usage_record(1, {
        "type": "message",
        "message": {"role": "assistant", "usage": usage},
    })
    assert projected is not None
    assert (projected.pi_usage or {}).get(key) == expected


@pytest.mark.parametrize(
    ("cost", "key", "expected"),
    [
        (None, "total", None),
        ({"total": True}, "total", None),
        ({"total": "0.1"}, "total", None),
        ({"total": float("nan")}, "total", None),
        ({"total": float("inf")}, "total", None),
        ({"total": -0.1}, "total", None),
        ({"input": 0.25}, "input", 0.25),
    ],
)
def test_pi_cost_dimensions_keep_only_finite_numeric_values(cost, key, expected):
    projected = usage_records.pi_usage_record(1, {
        "type": "message",
        "message": {"role": "assistant", "usage": {}, "cost": cost},
    })
    assert projected is not None
    assert (projected.pi_cost or {}).get(key) == expected


def test_pi_block_cost_stays_unknown_without_a_verified_currency(tmp_path):
    path = _write(
        tmp_path / "session.jsonl",
        _header(),
        _message("user", [{"type": "text", "text": "Synthetic prompt."}]),
        _message("assistant", [{"type": "text", "text": "Synthetic answer."}],
                 cost={"total": 0.125}),
        _message("user", [{"type": "text", "text": "Second prompt."}]),
        _message("assistant", [{"type": "text", "text": "Second answer."}]),
    )
    rows = stats.build_call_rows(path, fmt="pi")
    assistants = [row for row in rows if isinstance(row, stats.PiCallRow) and row.pi_is_assistant]
    assert stats._block_cost(assistants[:1]) is None
    assert stats._block_cost(assistants) is None
    assert stats._block_cost([row for row in rows if not row.pi_is_assistant]) is None


def test_pi_cost_overflow_is_reported_as_unknown():
    projected = usage_records.pi_usage_record(1, {
        "type": "message",
        "message": {
            "role": "assistant", "usage": {},
            "cost": {"total": 10 ** 10000, "input": 7},
        },
    })
    assert projected is not None
    assert projected.pi_cost == {"input": 7}
    assert type(projected.pi_cost["input"]) is int
    assert usage_records._cost(10 ** 10000) is None
