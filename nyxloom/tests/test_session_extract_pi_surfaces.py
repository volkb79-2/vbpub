"""Behavioral coverage for Pi's shared extract, follow, list and report surfaces."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from nyxloom.session_extract import ExtractConfig
from nyxloom.session_extract import lossless, sessions, stats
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


def test_pi_sessions_report_unreadable_session_files(tmp_path, monkeypatch):
    root = tmp_path / "pi-sessions"
    _write(root / "candidate.jsonl", _header())

    def unreadable(_path, *, strict=False):
        assert strict
        raise PermissionError("fixture denied read")

    monkeypatch.setattr(pi, "sniff", unreadable)
    with pytest.raises(
        ValueError,
        match=r"could not read .*/candidate\.jsonl.*fixture denied read",
    ):
        sessions.list_agents(root, fmt="pi")


def test_pi_report_preserves_source_dimensions_and_unknown_values(tmp_path):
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
    assert zero_cost.cost_usd == 0.0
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


def test_pi_cost_overflow_is_reported_as_unknown():
    assert stats._pi_cost_value({"total": 10 ** 10000}, "total") is None
