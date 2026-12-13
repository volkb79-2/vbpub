"""Behavioral contract for content-free session-family usage reports."""

from __future__ import annotations

import csv
import importlib.util
import io
import itertools
import json
import sqlite3
import sys
import unicodedata
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from nyxloom.cli_harness import main as harness_main
from nyxloom.session_extract import locate, stats, usage_report
from nyxloom.session_extract.locate import FamilyIssue, FamilyMember, SessionFamily
from nyxloom.session_extract.usage_records import (
    UsageRecord,
    codex_usage_record,
    iter_unique_claude_messages,
    iter_usage_records,
)
from nyxloom.session_extract.usage_report import build_usage_report

_SYNTHETIC_MESSAGE_IDS = itertools.count(1)
_SYNTHETIC_UUIDS = itertools.count(1)


def _escaped_table_value(value: object) -> str:
    escaped: list[str] = []
    for character in str(value):
        category = unicodedata.category(character)
        if character == "|":
            escaped.append("\\|")
        elif character == "\r":
            escaped.append("\\r")
        elif character == "\n":
            escaped.append("\\n")
        elif character == "\t":
            escaped.append("\\t")
        elif category == "Cc":
            escaped.append(f"\\x{ord(character):02x}")
        elif category in {"Zl", "Zp", "Cs"}:
            escaped.append(f"\\u{ord(character):04x}")
        else:
            escaped.append(character)
    return "".join(escaped)


def _write_jsonl(path: Path, records: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    return path


def _claude_call(
    ts: str,
    model: str,
    usage: dict,
    *,
    effort: str = "high",
    message_id: str | None = None,
    include_message_id: bool = True,
) -> dict:
    message = {
        "role": "assistant",
        "model": model,
        "usage": usage,
        "content": [{"type": "text", "text": "PRIVATE TRANSCRIPT CONTENT"}],
    }
    if include_message_id:
        message["id"] = message_id or f"synthetic-message-{next(_SYNTHETIC_MESSAGE_IDS)}"
    return {
        "type": "assistant",
        "uuid": f"synthetic-row-{next(_SYNTHETIC_UUIDS)}",
        "sessionId": "synthetic-session",
        "parentUuid": None,
        "timestamp": ts,
        "effort": effort,
        "message": message,
    }


def _usage(input_tokens: int, cache_create: int, cache_read: int, output_tokens: int) -> dict:
    return {
        "input_tokens": input_tokens,
        "cache_creation_input_tokens": cache_create,
        "cache_read_input_tokens": cache_read,
        "output_tokens": output_tokens,
        "output_tokens_details": {"thinking_tokens": 2},
    }


def _family(tmp_path: Path) -> tuple[SessionFamily, Path]:
    root = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00.000Z", "claude-sonnet-5", _usage(100, 10, 20, 5)),
        {
            "type": "system", "subtype": "compact_boundary", "uuid": "compact-1",
            "timestamp": "2026-12-10T00:01:00.000Z",
            "compactMetadata": {"trigger": "auto", "preTokens": 140, "postTokens": 20},
        },
        _claude_call("2026-12-10T00:02:00.000Z", "claude-sonnet-5", _usage(200, 0, 30, 10)),
        {
            "type": "system", "subtype": "compact_boundary", "uuid": "compact-2",
            "timestamp": "2026-12-10T00:03:00.000Z",
            "compactMetadata": {"trigger": "manual", "preTokens": 250, "postTokens": 30},
        },
        _claude_call("2026-12-10T00:04:00.000Z", "claude-sonnet-5", _usage(50, 5, 5, 5)),
    ])
    root_member = FamilyMember("claude", "root-session", root, "primary")
    members = [root_member]
    for index, model in enumerate(("claude-haiku-5", "claude-opus-5", "claude-sonnet-5"), 1):
        path = _write_jsonl(tmp_path / f"agent-{index}.jsonl", [
            _claude_call(
                f"2026-12-10T00:0{index}:30.000Z",
                model,
                _usage(index * 10, index, index * 2, index * 3),
                effort="medium",
            ),
        ])
        members.append(FamilyMember(
            "claude", f"agent-{index}", path, "subagent", parent_id="root-session",
            subagent_id=f"agent-{index}", spawn_depth=1,
        ))

    runs_dir = tmp_path / "runs"
    _write_jsonl(runs_dir / "run-01.jsonl", [
        {
            "type": "session", "version": 3, "id": "pi-controller-run-01",
            "timestamp": "2026-12-10T00:06:00.000Z", "cwd": "/tmp/synthetic",
        },
        {
            "type": "message_end",
            "message": {
                "role": "assistant", "model": "gpt-6-sol",
                "timestamp": "2026-12-10T00:07:00.000Z",
                "usage": {
                    "input": 80, "cacheRead": 60, "cacheWrite": 5,
                    "output": 15, "reasoning": 4, "totalTokens": 160,
                },
                "cost": {"input": 0.1, "output": 0.05, "cacheRead": 0.01, "total": 0.16},
                "content": [{"type": "text", "text": "PRIVATE RUN TRANSCRIPT CONTENT"}],
            },
        },
        {
            "type": "compaction_end", "timestamp": "2026-12-10T00:08:00.000Z",
            "reason": "threshold", "aborted": False, "willRetry": False,
            "result": {
                "summary": "PRIVATE COMPACTION CONTENT",
                "firstKeptEntryId": "entry-after-compaction",
                "tokensBefore": 160,
                "estimatedTokensAfter": 40,
                "usage": {"input": 3, "output": 2, "cost": 0.02},
            },
        },
    ])
    _write_jsonl(runs_dir / "codex-run-02.jsonl", [
        {"type": "thread.started", "thread_id": "codex-run-02"},
        {
            "type": "turn.completed",
            "usage": {
                "input_tokens": 120,
                "cached_input_tokens": 80,
                "cache_write_input_tokens": 10,
                "output_tokens": 10,
                "reasoning_output_tokens": 4,
            },
        },
        {
            "type": "turn.completed",
            "usage": {
                "input_tokens": 300,
                "cached_input_tokens": 100,
                "cache_write_input_tokens": 50,
                "output_tokens": 25,
                "reasoning_output_tokens": 10,
            },
        },
    ])
    _write_jsonl(runs_dir / "codex-rollout.jsonl", [
        {"type": "session_meta", "payload": {
            "id": "codex-rollout-03", "cli_version": "0.154.0",
        }},
        {"type": "turn_context", "payload": {"model": "gpt-6-luna", "effort": "high"}},
        {
            "type": "event_msg", "timestamp": "2026-12-10T00:09:00Z",
            "payload": {
                "type": "token_count",
                "info": {"last_token_usage": {
                    "input_tokens": 30, "cached_input_tokens": 10,
                    "cache_write_input_tokens": 5, "output_tokens": 4,
                }},
            },
        },
    ])
    family = SessionFamily(
        client="claude",
        root_session_id="root-session",
        requested_path=root,
        primary=root_member,
        members=tuple(members),
        run_logs=tuple(sorted(runs_dir.glob("*.jsonl"))),
    )
    return family, runs_dir


def test_usage_report_v1_matches_published_json_schema(tmp_path):
    import jsonschema

    family, runs_dir = _family(tmp_path)
    report = build_usage_report(family, runs_dir=runs_dir)
    schema_path = (
        Path(__file__).resolve().parents[1] / "src" / "nyxloom" / "schemas"
        / "session-family-usage-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)

    assert validator.is_valid(report)
    invalid_code = json.loads(json.dumps(report))
    invalid_code["family"]["issues"] = [{
        "code": "future-unreviewed-issue", "disposition": "partial",
        "path": "/synthetic/source", "detail": "synthetic issue",
    }]
    assert not validator.is_valid(invalid_code)
    invalid_status = json.loads(json.dumps(report))
    invalid_status["family"]["status"] = "unknown"
    assert not validator.is_valid(invalid_status)
    invalid_role = json.loads(json.dumps(report))
    invalid_role["sessions"][0]["role"] = "future-role"
    assert not validator.is_valid(invalid_role)
    invalid_point = json.loads(json.dumps(report))
    invalid_point["parent_context_growth"]["points"][0]["kind"] = "future-point"
    assert not validator.is_valid(invalid_point)


def test_report_vocabulary_enums_cover_every_schema_enum_and_contract_strenum():
    """N-1/N-5: discover every schema enum node and every contract vocabulary.

    A new schema enum path, a stale path, or a new ``StrEnum`` in
    ``contracts.py`` that is not in ``REPORT_ENUMS`` must fail this test.
    Duplicate schema paths intentionally reuse ``Client`` and ``Role``, so the
    map is compared by path rather than by class name.
    """
    import enum

    from nyxloom.session_extract import contracts

    schema_path = (
        Path(__file__).resolve().parents[1] / "src" / "nyxloom" / "schemas"
        / "session-family-usage-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    def escape(pointer: str) -> str:
        return pointer.replace("~", "~0").replace("/", "~1")

    def discover(node: object, pointer: str = "") -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        if isinstance(node, dict):
            if "enum" in node:
                found[pointer] = node["enum"]
            for key, value in node.items():
                found.update(discover(value, f"{pointer}/{escape(key)}"))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                found.update(discover(value, f"{pointer}/{index}"))
        return found

    schema_enums = discover(schema)
    assert set(contracts.REPORT_ENUMS) == set(schema_enums)
    for pointer, published in schema_enums.items():
        vocabulary = contracts.REPORT_ENUMS[pointer]
        assert issubclass(vocabulary, enum.StrEnum), pointer
        assert vocabulary.__module__ == contracts.__name__, (
            f"{pointer} must map to an enum defined in session_extract.contracts"
        )
        assert {member.value for member in vocabulary} == set(published), pointer

    contract_enums = {
        value for value in vars(contracts).values()
        if isinstance(value, type)
        and issubclass(value, enum.StrEnum)
        and value.__module__ == contracts.__name__
    }
    assert contract_enums == set(contracts.REPORT_ENUMS.values())


def test_usage_report_refuses_a_family_client_outside_the_schema_vocabulary(tmp_path):
    """An unsupported family client is refused, never remapped to another value."""
    source = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="unknown-client", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    with pytest.raises(ValueError, match="'unknown-client' is not a valid Client"):
        build_usage_report(family)


def test_usage_report_v1_schema_accepts_a_linked_claude_run(tmp_path):
    import jsonschema

    root_record = _claude_call(
        "2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1),
    )
    root_record["sessionId"] = "root-session"
    root_path = _write_jsonl(tmp_path / "root.jsonl", [root_record])
    linked_record = _claude_call(
        "2026-12-10T00:01:00Z", "model-linked", _usage(2, 0, 0, 1),
    )
    linked_record["sessionId"] = "linked-session"
    linked_path = _write_jsonl(tmp_path / "claude-run.jsonl", [linked_record])
    root = FamilyMember("claude", "root-session", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root-session", requested_path=root_path,
        primary=root, members=(root,), run_logs=(linked_path,),
    )
    report = build_usage_report(family)
    schema_path = (
        Path(__file__).resolve().parents[1] / "src" / "nyxloom" / "schemas"
        / "session-family-usage-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    jsonschema.Draft202012Validator(schema).validate(report)
    linked = next(row for row in report["sessions"] if row["id"] == "linked-session")
    assert linked["client"] == "claude"
    assert linked["source_format"] == "claude-code"


def test_family_usage_summarizes_sessions_compactions_curve_and_model_day_totals(tmp_path):
    family, runs_dir = _family(tmp_path)
    report = build_usage_report(family, runs_dir=runs_dir, every=2)

    assert report["family"] == {
        "client": "claude",
        "root_session_id": "root-session",
        "status": "complete",
        "session_count": 7,
        "subagent_count": 3,
        "controller_run_count": 3,
        "codex_run_count": 2,
        "issues": [],
    }
    root = next(row for row in report["sessions"] if row["id"] == "root-session")
    assert root["role"] == "controller"
    assert root["model"] == "claude-sonnet-5"
    assert root["effort"] == "high"
    assert root["assistant_calls"] == 3
    assert root["tokens"]["input_tokens"]["total"] == 350
    assert root["tokens"]["cache_creation_tokens"]["total"] == 15
    assert root["tokens"]["cache_read_tokens"]["total"] == 55
    assert root["tokens"]["output_tokens"]["total"] == 20
    assert root["peak_context_tokens"] == 230
    assert root["last_context_tokens"] == 60
    assert root["wall_seconds"] == 240
    rendered = usage_report.render_usage_report(report)
    assert "First | Last | Wall" in rendered
    assert "2026-12-10T00:00:00Z" in rendered
    assert "2026-12-10T00:04:00Z" in rendered
    assert "240s" in rendered

    run = next(row for row in report["sessions"] if row["role"] == "controller-run")
    assert run["id"] == "pi-controller-run-01"
    assert run["model"] == "gpt-6-sol"
    assert run["tokens"]["cache_read_tokens"]["total"] == 60
    assert run["recorded_cost_dimensions"]["unit"] == "unspecified"
    assert run["recorded_cost_dimensions"]["totals"]["total"] == 0.16
    assert run["recorded_cost_dimensions"]["calls_reporting_by_dimension"]["total"] == 1

    codex_run = next(
        row for row in report["sessions"]
        if row["role"] == "codex-run" and row["source_format"] == "codex-exec"
    )
    assert codex_run["id"] == "codex-run-02"
    assert codex_run["source_format"] == "codex-exec"
    assert codex_run["assistant_calls"] == 0 and codex_run["turns"] == 2
    assert codex_run["model"] is None and codex_run["first_timestamp"] is None
    assert codex_run["thread_ids"] == ["codex-run-02"]
    assert codex_run["tokens"]["input_tokens"]["total"] == 150
    assert codex_run["tokens"]["cache_read_tokens"]["total"] == 100
    assert codex_run["tokens"]["cache_creation_tokens"]["total"] == 50
    assert codex_run["peak_context_tokens"] is None
    assert codex_run["last_context_tokens"] is None
    rollout = next(
        row for row in report["sessions"]
        if row["role"] == "codex-run" and row["source_format"] == "codex"
    )
    assert rollout["id"] == "codex-rollout-03"
    assert rollout["model"] == "gpt-6-luna" and rollout["effort"] == "high"
    assert rollout["tokens"]["input_tokens"]["total"] == 15

    assert len(report["compactions"]) == 3
    assert report["compactions"][1]["since_previous_seconds"] == 120
    assert report["compactions"][2]["since_previous_seconds"] == 300
    assert report["compactions"][2]["trigger"] == "auto"
    assert report["compactions"][2]["after_tokens"] == 40
    assert report["compactions"][2]["after_estimated"] is True
    assert report["compactions"][2]["summary_usage"] == {"input": 3, "output": 2}
    assert report["compactions"][2]["summary_cost"] == 0.02
    assert report["last_compaction"]["timestamp"] == "2026-12-10T00:08:00.000Z"
    points = report["parent_context_growth"]["points"]
    assert [point["kind"] for point in points] == ["compaction", "sample", "compaction", "final"]
    assert points[1]["call"] == 2 and points[1]["context_tokens"] == 230

    model_totals = {item["model"]: item for item in report["totals"]["by_model"]}
    assert model_totals["claude-sonnet-5"]["assistant_calls"] == 4
    assert model_totals["gpt-6-sol"]["assistant_calls"] == 1
    unknown_totals = next(
        row for row in report["totals"]["by_model"] if row["model"] == "unknown"
    )
    assert unknown_totals["assistant_calls"] == 0 and unknown_totals["turns"] == 2
    assert unknown_totals["tokens"]["input_tokens"]["total"] == 150
    assert unknown_totals["tokens"]["output_tokens"]["total"] == 25
    assert report["totals"]["by_day"][0]["day"] == "2026-12-10"
    unknown_day = next(row for row in report["totals"]["by_day"] if row["day"] == "unknown")
    assert unknown_day["tokens"]["input_tokens"]["total"] == 150


def test_extract_usage_cli_answers_family_questions_without_transcript_content(
    tmp_path, monkeypatch, capsys,
):
    family, runs_dir = _family(tmp_path)
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs: family)

    result = harness_main([
        "extract-usage", str(family.requested_path), "--runs-dir", str(runs_dir),
        "--every", "2", "--json",
    ])
    stdout = capsys.readouterr().out
    assert result == 0
    payload = json.loads(stdout)
    assert payload["last_compaction"]["timestamp"] == "2026-12-10T00:08:00.000Z"
    assert payload["family"]["subagent_count"] == 3
    assert [row["id"] for row in payload["sessions"] if row["role"] == "subagent"] == [
        "agent-1", "agent-2", "agent-3",
    ]
    assert "PRIVATE TRANSCRIPT CONTENT" not in stdout
    assert "PRIVATE RUN TRANSCRIPT CONTENT" not in stdout
    assert "PRIVATE COMPACTION CONTENT" not in stdout

    result = harness_main([
        "extract-usage", str(family.requested_path), "--runs-dir", str(runs_dir),
    ])
    text_output = capsys.readouterr().out
    assert result == 0
    assert "Native cost" in text_output
    assert "unspecified: cacheRead=0.01, input=0.1, output=0.05, total=0.16" in text_output
    assert "PRIVATE RUN TRANSCRIPT CONTENT" not in text_output


@pytest.mark.cli_case(
    "case:route:entrypoint:nyxloom-harness/extract-usage/option-spelling/"
    "option:route:entrypoint:nyxloom-harness/extract-usage/--runs-dir/--runs-dir",
)
def test_extract_usage_rejects_an_explicitly_empty_runs_dir(capsys, monkeypatch):
    def should_not_resolve(*_args, **_kwargs):
        raise AssertionError("argument validation must happen before session resolution")

    monkeypatch.setattr(locate, "resolve_session_family", should_not_resolve)
    result = harness_main(["extract-usage", "session-id", "--runs-dir", ""])
    output = capsys.readouterr()
    assert result != 0
    assert "path must not be empty" in output.err


@pytest.mark.cli_case(
    "case:route:entrypoint:nyxloom-harness/extract-usage/option-spelling/"
    "option:route:entrypoint:nyxloom-harness/extract-usage/--every/--every",
)
def test_extract_usage_rejects_nonpositive_every_before_session_resolution(capsys, monkeypatch):
    def should_not_resolve(*_args, **_kwargs):
        raise AssertionError("argument validation must happen before session resolution")

    monkeypatch.setattr(locate, "resolve_session_family", should_not_resolve)
    result = harness_main(["extract-usage", "missing-session", "--every", "0"])
    output = capsys.readouterr()
    assert result != 0
    assert "must be a positive integer" in output.err


@pytest.mark.cli_case(
    "case:route:entrypoint:nyxloom-harness/extract-usage/option-spelling/"
    "option:route:entrypoint:nyxloom-harness/extract-usage/--every/--every",
)
def test_extract_usage_rejects_non_integer_every_before_session_resolution(capsys, monkeypatch):
    def should_not_resolve(*_args, **_kwargs):
        raise AssertionError("argument validation must happen before session resolution")

    monkeypatch.setattr(locate, "resolve_session_family", should_not_resolve)
    result = harness_main(["extract-usage", "missing-session", "--every", "not-an-integer"])
    error = capsys.readouterr().err

    assert result != 0
    assert "must be a positive integer" in error


def test_shared_usage_projection_matches_extract_report_and_jsonl_metrics(tmp_path):
    first = _claude_call(
        "2026-12-10T00:00:01.000Z", "claude-opus-5", _usage(12, 3, 5, 7),
    )
    first["uuid"] = "usage-1"
    first["message"]["content"] = [{
        "type": "text", "text": "PRIVATE TRANSCRIPT CONTENT",
    }, {
        "type": "tool_use", "id": "tool-usage-1", "name": "read", "input": {"file_path": "/tmp/a"},
    }]
    invalid_time = _claude_call(
        "not-a-timestamp", "claude-opus-5", _usage(1, 0, 0, 1),
    )
    invalid_time["uuid"] = "usage-invalid-time"
    invalid_time["message"]["content"] = [{
        "type": "text", "text": "PRIVATE TRANSCRIPT CONTENT",
    }, {
        "type": "tool_use", "name": "write", "input": {"file_path": "/tmp/b"},
    }]
    naive_time = _claude_call(
        "2026-12-10T00:00:01", "claude-opus-5", _usage(1, 0, 0, 1),
    )
    naive_time["uuid"] = "usage-naive-time"
    naive_time["message"]["content"] = [{
        "type": "tool_use", "id": "tool-naive-time", "name": "read",
        "input": {"file_path": "/tmp/naive"},
    }]
    last = _claude_call(
        "2026-12-10T00:00:02.000Z", "claude-opus-5", _usage(2, 0, 0, 1),
    )
    last["uuid"] = "usage-2"
    last["message"]["content"] = [{
        "type": "text", "text": "PRIVATE TRANSCRIPT CONTENT",
    }, {
        "type": "tool_use", "id": "tool-usage-2", "name": "edit", "input": {"file_path": "/tmp/c"},
    }]
    no_blocks = _claude_call(
        "2026-12-10T00:00:03.000Z", "claude-opus-5", _usage(0, 0, 0, 0),
    )
    no_blocks["uuid"] = "usage-no-blocks"
    no_blocks["message"]["content"] = "PRIVATE TRANSCRIPT CONTENT"
    path = _write_jsonl(tmp_path / "claude.jsonl", [
        {"type": "user", "uuid": "user-1"},
        first, invalid_time, naive_time, last, no_blocks,
    ])
    report_row = next(
        row for row in stats.build_call_rows(path, fmt="claude-code")
        if row.marker == "usage-1"
    )
    assert (report_row.input_tokens, report_row.cache_creation_tokens,
            report_row.cache_read_tokens, report_row.output_tokens) == (12, 3, 5, 7)

    metrics_path = Path(__file__).resolve().parents[1] / "tools" / "jsonl-metrics.py"
    spec = importlib.util.spec_from_file_location("nl70_jsonl_metrics", metrics_path)
    assert spec is not None and spec.loader is not None
    metrics = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = metrics
    spec.loader.exec_module(metrics)
    call = metrics.load_calls(path)[0]
    assert (call.input_tokens, call.cache_creation, call.cache_read, call.output_tokens) == (12, 3, 5, 7)
    assert [(index, name) for index, name, _input in metrics.iter_tool_uses(path)] == [
        (0, "read"), (1, "edit"),
    ]
    full_tool_uses = list(metrics.iter_tool_uses_full(path))
    assert [(index, tool_id, name) for index, tool_id, name, _input in full_tool_uses] == [
        (0, "tool-usage-1", "read"), (1, "tool-usage-2", "edit"),
    ]


def test_jsonl_metrics_skips_non_calls_and_all_unknown_usage_without_shifting_indices(tmp_path):
    unknown = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", {
            "input_tokens": "invalid",
            "cache_creation_input_tokens": "invalid",
            "cache_read_input_tokens": "invalid",
            "output_tokens": "invalid",
        }, message_id="unknown-message",
    )
    unknown["uuid"] = "unknown-usage"
    unknown["message"]["content"] = [{
        "type": "tool_use", "id": "unknown-tool", "name": "read",
        "input": {"file_path": "/tmp/unknown"},
    }]
    counted = _claude_call(
        "2026-12-10T00:00:01Z", "model-a", _usage(12, 3, 5, 7),
        message_id="counted-message",
    )
    counted["uuid"] = "counted-usage"
    counted["message"]["content"] = [{
        "type": "tool_use", "id": "counted-tool", "name": "edit",
        "input": {"file_path": "/tmp/counted"},
    }]
    compaction = {
        "type": "system", "subtype": "compact_boundary", "uuid": "compact",
        "timestamp": "2026-12-10T00:00:02Z",
        "compactMetadata": {"trigger": "auto", "preTokens": 20, "postTokens": 5},
    }
    path = _write_jsonl(tmp_path / "claude-metrics-filters.jsonl", [
        {"type": "file-history-snapshot", "messageId": "metadata"},
        unknown, compaction, counted,
    ])

    metrics_path = Path(__file__).resolve().parents[1] / "tools" / "jsonl-metrics.py"
    spec = importlib.util.spec_from_file_location("nl70_jsonl_metrics_filters", metrics_path)
    assert spec is not None and spec.loader is not None
    metrics = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = metrics
    spec.loader.exec_module(metrics)

    calls = metrics.load_calls(path)
    assert len(calls) == 1
    assert calls[0].idx == 0
    assert calls[0].input_tokens == 12
    tool_uses = list(metrics.iter_tool_uses_full(path))
    assert [(index, tool_id, name) for index, tool_id, name, _input in tool_uses] == [
        (0, "counted-tool", "edit"),
    ]


def test_claude_message_usage_deduplicates_across_extract_and_metrics(tmp_path):
    first = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(12, 3, 5, 7),
        message_id="shared-message",
    )
    first["uuid"] = "claude-first-copy"
    first["message"]["content"] = [{
        "type": "text", "text": "Synthetic first response.",
    }]
    repeated = _claude_call(
        "2026-12-10T00:00:01Z", "model-b", _usage(12, 3, 5, 7),
        message_id="shared-message",
    )
    repeated["uuid"] = "claude-tool-copy"
    repeated["timestamp"] = "not-a-timestamp"
    repeated["message"]["content"] = [{
        "type": "text", "text": "Synthetic tool-call row.",
    }, {
        "type": "tool_use", "id": "tool-first", "name": "read",
        "input": {"file_path": "/tmp/private-a"},
    }]
    last = _claude_call(
        "2026-12-10T00:00:02Z", "model-b", _usage(12, 3, 5, 7),
        message_id="shared-message",
    )
    last["uuid"] = "claude-last-copy"
    last["message"]["content"] = [{
        "type": "text", "text": "Synthetic final response.",
    }, {
        "type": "tool_use", "id": "tool-repeated", "name": "edit",
        "input": {"file_path": "/tmp/private-b"},
    }]
    identical_path = _write_jsonl(tmp_path / "claude-identical.jsonl", [
        {"type": "file-history-snapshot", "messageId": "metadata-before-calls"},
        {
            "type": "user", "uuid": "operator-prompt",
            "timestamp": "2026-12-09T23:59:59Z",
            "message": {"role": "user", "content": "Please inspect this."},
        },
        first,
        repeated,
        last,
    ])

    rows = stats.build_call_rows(identical_path, fmt="claude-code")
    first_rows = [row for row in rows if row.marker == "claude-first-copy"]
    repeated_rows = [
        row for row in rows
        if row.marker in {"claude-tool-copy", "claude-last-copy"}
    ]
    assert len(first_rows) == 1 and first_rows[0].input_tokens == 12
    assert repeated_rows and all(row.input_tokens is None for row in repeated_rows)
    assert all(row.usage_duplicate for row in repeated_rows)
    blocks = stats.build_blocks(rows)
    assert len(blocks) == 1
    assert blocks[0].first_response_input_tokens == 12
    assert blocks[0].sum_input_tokens is None
    assert blocks[0].sum_cache_read_tokens is None
    assert blocks[0].peak_context_size == 20
    assert blocks[0].n_trailing_calls == 0
    assert blocks[0].n_checkpoints == 0
    assert blocks[0].n_minor_updates == 1
    assert blocks[0].tool_call_counts == {"read": 1, "edit": 1}
    condensed = stats.render_condensed(blocks)
    assert "↳agents" in condensed
    assert "read×1" in condensed and "edit×1" in condensed
    import csv
    import io
    csv_rows = list(csv.DictReader(io.StringIO(stats.render_detailed_csv(rows))))
    csv_by_marker = {row["marker"]: row for row in csv_rows}
    assert csv_by_marker["claude-tool-copy"]["tools_called"] == "read"
    assert csv_by_marker["claude-last-copy"]["tools_called"] == "edit"
    footer = next(
        line for line in condensed.splitlines()
        if "rows shown" in line
    )
    assert "1 rows shown, 1 blocks total)" in footer
    assert "non-owner rows excluded: 2" in footer
    counted_row = replace(first_rows[0], cost_usd=0.25)
    duplicate_row = replace(repeated_rows[0], cost_usd=None)
    assert stats._sum_recorded([counted_row, duplicate_row], "input_tokens") == 12
    assert stats._block_cost([counted_row, duplicate_row]) == 0.25
    assert stats._peak_context([counted_row, duplicate_row]) == 20

    metrics_path = Path(__file__).resolve().parents[1] / "tools" / "jsonl-metrics.py"
    spec = importlib.util.spec_from_file_location("nl70_jsonl_metrics_dedupe", metrics_path)
    assert spec is not None and spec.loader is not None
    metrics = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = metrics
    spec.loader.exec_module(metrics)
    calls = metrics.load_calls(identical_path)
    assert len(calls) == 1
    assert calls[0].input_tokens == 12
    tool_uses = list(metrics.iter_tool_uses_full(identical_path))
    assert [(index, tool_id, name) for index, tool_id, name, _input in tool_uses] == [
        (0, "tool-first", "read"), (0, "tool-repeated", "edit"),
    ]
    malformed_first_path = _write_jsonl(
        tmp_path / "claude-malformed-timestamp-first.jsonl",
        [repeated, first, last],
    )
    malformed_first_calls = metrics.load_calls(malformed_first_path)
    assert len(malformed_first_calls) == 1
    assert malformed_first_calls[0].idx == 0
    assert malformed_first_calls[0].ts.isoformat() == "2026-12-10T00:00:00+00:00"
    malformed_first_tools = list(metrics.iter_tool_uses_full(malformed_first_path))
    assert [
        (index, tool_id, name)
        for index, tool_id, name, _input in malformed_first_tools
    ] == [(0, "tool-first", "read"), (0, "tool-repeated", "edit")]

    conflict = _claude_call(
        "2026-12-10T00:00:02Z", "model-c", _usage(99, 3, 5, 7),
        message_id="conflicting-message",
    )
    conflict["uuid"] = "claude-conflicting-copy"
    conflict_copy = _claude_call(
        "2026-12-10T00:00:03Z", "model-c", _usage(100, 3, 5, 7),
        message_id="conflicting-message",
    )
    conflict_copy["uuid"] = "claude-conflicting-repeat"
    conflict_path = _write_jsonl(tmp_path / "claude-conflict.jsonl", [conflict, conflict_copy])
    conflict_rows = stats.build_call_rows(conflict_path, fmt="claude-code")
    assert conflict_rows
    assert all(row.input_tokens is None for row in conflict_rows)
    assert metrics.load_calls(conflict_path) == []

    ambiguous_first = _claude_call(
        "2026-12-10T00:00:04Z", "model-a", _usage(12, 3, 5, 7),
        message_id="first-message",
    )
    ambiguous_first["uuid"] = "ambiguous-marker"
    ambiguous_second = _claude_call(
        "2026-12-10T00:00:05Z", "model-a", _usage(12, 3, 5, 7),
        message_id="second-message",
    )
    ambiguous_second["uuid"] = "ambiguous-marker"
    ambiguous_path = _write_jsonl(
        tmp_path / "claude-ambiguous-marker.jsonl",
        [ambiguous_first, ambiguous_second],
    )
    ambiguous_rows = stats.build_call_rows(ambiguous_path, fmt="claude-code")
    assert ambiguous_rows and all(row.input_tokens is None for row in ambiguous_rows)
    assert metrics.load_calls(ambiguous_path) == []


def test_identical_claude_source_row_keeps_tool_occurrences_once(tmp_path):
    call = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(12, 3, 5, 7),
        message_id="same-message",
    )
    call["uuid"] = "same-source-row"
    call["message"]["content"] = [{
        "type": "text", "text": "Synthetic response.",
    }, {
        "type": "tool_use", "id": "read-one", "name": "read",
        "input": {"file_path": "/tmp/private-a"},
    }, {
        "type": "tool_use", "id": "read-two", "name": "read",
        "input": {"file_path": "/tmp/private-b"},
    }]
    repeated = json.loads(json.dumps(call))
    prompt = {
        "type": "user", "uuid": "prompt-before-duplicate",
        "timestamp": "2026-12-09T23:59:59Z",
        "message": {"role": "user", "content": "Please inspect this."},
    }
    source = _write_jsonl(tmp_path / "claude-same-row.jsonl", [prompt, call, repeated])

    rows = stats.build_call_rows(source, fmt="claude-code")
    source_rows = [row for row in rows if row.marker == "same-source-row"]

    assert len(source_rows) == 2
    assert source_rows[0].usage_duplicate is False
    assert source_rows[1].usage_duplicate is True
    assert source_rows[0].tools_called == ["read", "read"]
    assert source_rows[1].tools_called == []
    blocks = stats.build_blocks(rows)
    assert blocks[0].n_trailing_calls == 0
    assert blocks[0].tool_call_counts == {"read": 2}
    csv_rows = list(
        csv.DictReader(io.StringIO(stats.render_detailed_csv(rows)))
    )
    repeated_csv = [row for row in csv_rows if row["marker"] == "same-source-row"]
    assert [row["tools_called"] for row in repeated_csv] == ["read;read", ""]


def test_tool_name_collection_skips_records_without_source_sequence():
    from nyxloom.session_extract.usage_records import ClaudeDedupeStats

    record = UsageRecord(
        marker="no-source-sequence", source_format="claude-code", kind="call",
        message_id="safe-message", tool_names=("read",),
    )
    dedupe = ClaudeDedupeStats()

    assert list(iter_unique_claude_messages(
        [record], dedupe, collect_tool_names=True,
    )) == [record]
    assert dedupe.tool_names_by_source_seq == {}


def test_usage_reader_yields_before_consuming_later_records(monkeypatch, tmp_path):
    from nyxloom.session_extract import usage_records

    def records(_path, *, on_malformed_line=None):
        assert on_malformed_line is None
        yield 0, {
            "type": "assistant", "uuid": "first", "timestamp": "2026-12-10T00:00:00.000Z",
            "message": {"role": "assistant", "usage": _usage(1, 0, 0, 1)},
        }
        raise AssertionError("the streaming reader consumed the next transcript record")

    monkeypatch.setattr(usage_records, "iter_jsonl_records", records)
    first = next(iter_usage_records(tmp_path / "unused.jsonl", "claude-code"))
    assert first.marker == "first"
    assert first.context_tokens == 1


def test_claude_usage_markers_match_filtered_adapter_positions(tmp_path):
    source = _write_jsonl(tmp_path / "claude.jsonl", [
        {"type": "file-history-snapshot", "messageId": "metadata-before-transcript"},
        {
            "type": "assistant", "timestamp": "2026-12-10T00:00:00Z",
            "message": {
                "role": "assistant", "model": "model-a",
                "usage": _usage(1, 0, 0, 1),
                "content": [{"type": "text", "text": "Synthetic response."}],
            },
        },
        {
            "type": "system", "subtype": "compact_boundary",
            "timestamp": "2026-12-10T00:01:00Z",
            "compactMetadata": {"trigger": "auto", "preTokens": 20, "postTokens": 5},
        },
    ])

    usage_markers = [item.marker for item in iter_usage_records(source, "claude-code")]
    rows = stats.build_call_rows(source, fmt="claude-code")
    compact = next(row for row in rows if row.kind == "lifecycle")

    assert usage_markers == ["line0", "line1"]
    assert compact.marker == "line1"
    assert compact.is_real_lifecycle
    assert compact.compact_pre_tokens == 20


def test_open_code_family_members_can_share_a_database_path(monkeypatch, tmp_path):
    store = tmp_path / "opencode.db"
    store.touch()
    root = FamilyMember("opencode", "root", store, "primary")
    child = FamilyMember("opencode", "child", store, "subagent", parent_id="root")
    family = SessionFamily(
        client="opencode", root_session_id="root", requested_path=store,
        primary=root, members=(root, child),
    )
    seen: list[str | None] = []

    def records(
        _path, source_format, *, session_id=None, on_malformed_line=None,
        on_malformed_row=None,
    ):
        assert source_format == "opencode"
        seen.append(session_id)
        yield UsageRecord(
            marker=session_id or "", source_format="opencode", kind="call",
            assistant_call=True, model="openai/gpt-test", input_tokens=3,
            cache_creation_tokens=0, cache_read_tokens=0, output_tokens=1,
        )

    monkeypatch.setattr(usage_report, "iter_usage_records", records)
    report = build_usage_report(family)
    assert seen == ["root", "child"]
    assert [row["id"] for row in report["sessions"]] == ["root", "child"]
    assert [row["role"] for row in report["sessions"]] == ["session", "subagent"]


def test_duplicate_member_is_skipped_with_an_informational_issue(tmp_path):
    source = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    primary = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=primary, members=(primary, primary),
    )
    report = build_usage_report(family)
    assert len(report["sessions"]) == 1
    assert report["family"]["status"] == "complete"
    assert report["family"]["issues"] == [{
        "code": "duplicate_member", "disposition": "informational",
        "path": str(source), "detail": "duplicate family member claude:root",
    }]
    rendered = usage_report.render_usage_report(report)
    assert "Deduplicated sources:" in rendered
    assert "Family coverage issues:" not in rendered


def test_duplicate_member_at_a_distinct_path_is_partial_coverage(tmp_path):
    first_path = _write_jsonl(tmp_path / "first.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    duplicate_path = _write_jsonl(tmp_path / "duplicate.jsonl", [
        _claude_call("2026-12-10T00:01:00Z", "model-b", _usage(2, 0, 0, 1)),
    ])
    primary = FamilyMember("claude", "root", first_path, "primary")
    duplicate = FamilyMember(
        "claude", "root", duplicate_path, "subagent", parent_id="root",
    )
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=first_path,
        primary=primary, members=(primary, duplicate),
    )

    report = build_usage_report(family)

    assert [row["id"] for row in report["sessions"]] == ["root"]
    assert report["sessions"][0]["source_path"] == str(first_path.resolve())
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "duplicate_member", "disposition": "partial",
        "path": str(duplicate_path.resolve()),
        "detail": (
            f"duplicate family member claude:root at {duplicate_path.resolve()} "
            f"conflicts with the same identity at {first_path.resolve()}; "
            "coverage is incomplete"
        ),
    }]
    rendered = usage_report.render_usage_report(report)
    assert "Family coverage issues:" in rendered
    assert "Deduplicated sources:" not in rendered


@pytest.mark.parametrize("code", ["duplicate_member", "duplicate_run"])
@pytest.mark.parametrize(
    ("disposition", "expected_status", "expected_section"),
    [
        ("informational", "complete", "Deduplicated sources:"),
        ("partial", "partial", "Family coverage issues:"),
    ],
)
def test_incoming_duplicate_issue_keeps_its_declared_disposition(
    tmp_path, code, disposition, expected_status, expected_section,
):
    source = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    primary = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=primary, members=(primary,),
        issues=(FamilyIssue(
            code, source, "synthetic duplicate identity", disposition,
        ),),
    )

    report = build_usage_report(family)

    assert report["family"]["status"] == expected_status
    assert report["family"]["issues"] == [{
        "code": code, "disposition": disposition,
        "path": str(source), "detail": "synthetic duplicate identity",
    }]
    rendered = usage_report.render_usage_report(report)
    assert expected_section in rendered
    assert f"  {code} ({disposition}) {source}: synthetic duplicate identity" in rendered


def test_text_report_escapes_source_values_in_every_section(tmp_path):
    """Hostile source strings stay escaped in every text section; JSON keeps them.

    The adapters normalize today's trigger vocabulary, so a hostile trigger is
    placed at the rendering boundary itself: the renderer must not trust any
    report value, whatever produced it.
    """
    terminal_value = "\x1b[2K\x07\t\x9b31m\x85\u2028\u2029"
    root_id = "root|id\rnext\nID | Role | Model\nDeduplicated sources:"
    root_id += terminal_value
    root_model = "model|root\rnext\nTotals by model:\ud800"
    root_effort = "effort|root\rnext\nTotals by day (UTC when the source has a timezone):"
    root_timestamp = "ts|root\rnext\nParent context growth:"
    thread_id = "thread|id\rnext\nCodex exec thread totals:"
    run_model = "model|run\rnext\nTotals by model:"
    trigger_value = "trigger|auto\rnext\nCompactions:\nLast compaction:"
    unmatched_detail = "detail|line\rnext\nFamily coverage issues:"
    relocation_name = "reloc|run\rnext\nRun source resolutions:.jsonl"

    root_path = _write_jsonl(tmp_path / "root|src\rnext\nSymbols.jsonl", [
        _claude_call(root_timestamp, root_model, _usage(10, 1, 2, 3), effort=root_effort),
        {
            "type": "system", "subtype": "compact_boundary", "uuid": "compact-1",
            "timestamp": "2026-12-10T00:01:00.000Z",
            "compactMetadata": {"trigger": "manual", "preTokens": 100, "postTokens": 10},
        },
    ])
    ordinary_path = _write_jsonl(tmp_path / "ordinary.jsonl", [
        _claude_call("2026-12-10T00:02:00.000Z", "plain-model", _usage(2, 0, 0, 1)),
    ])
    empty_path = _write_jsonl(
        tmp_path / "empty|note\rnext\nInformational source notes:.jsonl", [],
    )
    linked_run = _write_jsonl(tmp_path / "linked-run.jsonl", [
        {"type": "thread.started", "thread_id": thread_id},
        {"type": "turn.completed", "model": run_model, "timestamp": root_timestamp,
         "usage": {"input_tokens": 5, "output_tokens": 1}},
    ])
    configured_runs = tmp_path / "configured-runs"
    relocation_run = _write_jsonl(configured_runs / relocation_name, [
        {"type": "thread.started", "thread_id": "reloc-thread"},
        {"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 1}},
    ])
    relocation_reference = tmp_path / "old-runs" / relocation_name
    unmatched_path = tmp_path / "missing|ref\rnext\nFamily coverage issues:.jsonl"

    root = FamilyMember("claude", root_id, root_path, "primary")
    ordinary = FamilyMember(
        "claude", "ordinary", ordinary_path, "subagent", parent_id=root_id,
    )
    empty = FamilyMember(
        "claude", "empty-note", empty_path, "subagent", parent_id=root_id,
    )
    duplicate = FamilyMember(
        "claude", root_id, root_path, "subagent", parent_id=root_id,
    )
    family = SessionFamily(
        client="claude", root_session_id=root_id, requested_path=root_path,
        primary=root, members=(root, ordinary, empty, duplicate),
        run_logs=(linked_run, relocation_reference),
        issues=(
            FamilyIssue(
                "missing_run_log", relocation_reference, "synthetic relocation", "partial",
            ),
            FamilyIssue(
                "missing_run_log", unmatched_path, unmatched_detail, "partial",
            ),
        ),
    )

    report = build_usage_report(family, runs_dir=configured_runs)
    assert report["last_compaction"] is not None
    assert report["parent_context_growth"]["points"][-1]["timestamp"] == root_timestamp
    assert {thread["scope_id"] for thread in report["thread_totals"]} == {
        thread_id, "reloc-thread",
    }
    assert run_model in {row["model"] for row in report["totals"]["by_model"]}
    duplicate_issue = next(
        issue for issue in report["family"]["issues"]
        if issue["code"] == "duplicate_member"
    )
    assert duplicate_issue["path"] == str(root_path)
    report["compactions"][0]["trigger"] = trigger_value
    report["last_compaction"]["trigger"] = trigger_value
    json_before = json.dumps(report, ensure_ascii=False, sort_keys=True)
    rendered = usage_report.render_usage_report(report)

    assert _escaped_table_value(root_id) in rendered.splitlines()[0]
    assert rendered.splitlines()[0].startswith(
        f"Session family {_escaped_table_value(root_id)} ("
    )
    source_values = (
        root_id, root_model, root_effort, root_timestamp, thread_id, run_model,
        trigger_value, unmatched_detail,
        root_path, empty_path, relocation_reference, relocation_run.resolve(),
        unmatched_path, "plain-model", "2026-12-10",
    )
    for value in source_values:
        assert _escaped_table_value(value) in rendered
    hostile_values = (
        root_id, root_model, root_effort, root_timestamp, thread_id, run_model,
        trigger_value, unmatched_detail,
    )
    for value in hostile_values:
        assert value not in rendered
    assert "\\nID \\| Role \\| Model\\nDeduplicated sources:" in rendered
    assert "\\x1b[2K\\x07\\t\\x9b31m\\x85\\u2028\\u2029" in rendered
    assert "\\ud800" in rendered
    assert not any(unicodedata.category(character) == "Cs" for character in rendered)
    assert not any(
        unicodedata.category(character) in {"Zl", "Zp"}
        or (
            unicodedata.category(character) == "Cc"
            and character != "\n"  # Newlines separate rendered report lines.
        )
        for character in rendered
    )
    assert rendered.encode("utf-8")
    headings = (
        "Session family ",
        "ID | Role |",
        "Codex exec thread totals:",
        "Last compaction:",
        "Compactions:",
        "Parent context growth:",
        "Totals by model:",
        "Totals by day (UTC when the source has a timezone):",
        "Family coverage issues:",
        "Run source resolutions:",
        "Deduplicated sources:",
        "Informational source notes:",
    )
    for heading in headings:
        assert sum(
            line.startswith(heading) for line in rendered.splitlines()
        ) == 1
    assert "  plain-model: " in rendered

    # The text boundary escapes; the structured report keeps source values.
    assert json.dumps(report, ensure_ascii=False, sort_keys=True) == json_before
    assert report["family"]["root_session_id"] == root_id
    unmatched_issue = next(
        issue for issue in report["family"]["issues"]
        if issue["path"] == str(unmatched_path)
    )
    assert unmatched_issue["detail"] == unmatched_detail
    assert report["compactions"][0]["trigger"] == trigger_value
    assert report["sessions"][0]["model"] == root_model
    assert report["sessions"][0]["effort"] == root_effort
    assert report["sessions"][0]["thread_ids"] == []
    linked = next(row for row in report["sessions"] if row["id"] == "linked-run")
    assert linked["thread_ids"] == [thread_id]
    assert linked["model"] == run_model


def test_session_table_escapes_pipes_and_line_breaks_in_ids_and_paths(tmp_path):
    special_id = "root|session\rnext\nrow"
    special_path = tmp_path / "source|path\rnext\nrow.jsonl"
    _write_jsonl(special_path, [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    primary = FamilyMember("claude", special_id, special_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id=special_id, requested_path=special_path,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family)
    rendered = usage_report.render_usage_report(report)

    header = next(
        line for line in rendered.splitlines() if line.startswith("ID | Role |")
    )
    escaped_id = _escaped_table_value(special_id)
    escaped_path = _escaped_table_value(special_path.resolve())
    summary_lines = [
        line for line in rendered.splitlines()
        if line.startswith("Session family ")
    ]
    assert len(summary_lines) == 1
    assert summary_lines[0].startswith(f"Session family {escaped_id} (")

    table_rows = [line for line in rendered.splitlines() if escaped_path in line]
    assert len(table_rows) == 1
    row = table_rows[0]
    assert row.startswith(f"{escaped_id} | ")
    assert row.count(" | ") == header.count(" | ")
    assert escaped_path in row
    assert "model-a" in row


def test_unsupported_member_source_is_partial_and_explains_the_path(tmp_path):
    source = tmp_path / "not-opencode.db"
    member = FamilyMember("opencode", "root", source, "primary")
    family = SessionFamily(
        client="opencode", root_session_id="root", requested_path=source,
        primary=member, members=(member, member), issues=(FamilyIssue(
            code="duplicate_member", path=source,
            detail="duplicate family member opencode:root",
            disposition="partial",
        ),),
    )
    report = build_usage_report(family)
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "duplicate_member", "disposition": "partial",
        "path": str(source), "detail": "duplicate family member opencode:root",
    }, {
        "code": "unsupported_session_source", "disposition": "partial",
        "path": str(source),
        "detail": f"ValueError: {source} is not an opencode SQLite store; after 0 normalized source records",
    }]


def test_dates_and_empty_family_report_keep_unknowns_explicit():
    from datetime import UTC, datetime

    assert usage_report._parse_time(None) is None
    assert usage_report._parse_time("bad timestamp") is None
    assert usage_report._parse_time("2026-12-10T00:00:00") is None
    assert usage_report._parse_time("2026-12-10T01:00:00+01:00") == datetime(
        2026, 12, 10, tzinfo=UTC,
    )
    assert usage_report._day(None) == "unknown"
    assert usage_report._day("bad timestamp") == "unknown"
    assert usage_report._day("2026-12-10T00:00:00") == "2026-12-10"
    assert usage_report._day("2026-12-10T00:00:00+02:00") == "2026-12-09"
    assert usage_report._format_time(None) is None
    assert usage_report._format_time(datetime(2026, 12, 10, tzinfo=UTC)) == "2026-12-10T00:00:00Z"

    family = SessionFamily(
        client="pi", root_session_id="missing-root", requested_path=Path("unused"),
        primary=None, members=(),
    )
    report = build_usage_report(family)
    assert report["sessions"] == []
    assert report["parent_context_growth"]["points"] == []
    assert report["last_compaction"] is None
    assert "no context observations" in usage_report.render_usage_report(report)
    with pytest.raises(ValueError, match="at least 1"):
        build_usage_report(family, every=0)


@pytest.mark.parametrize(
    ("second_usage", "expected_status", "expected_total", "expected_missing", "issue_code"),
    [
        (_usage(10, 2, 3, 4), "complete", 10, 0, "duplicate_claude_usage"),
        (_usage(20, 2, 3, 4), "indeterminate", None, 1, "conflicting_claude_usage"),
    ],
)
def test_claude_content_block_rows_count_one_message_usage(
    tmp_path, second_usage, expected_status, expected_total, expected_missing, issue_code,
):
    first = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(10, 2, 3, 4),
    )
    first["uuid"] = "message-copy-one"
    first["message"]["id"] = "message-1"
    second = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", second_usage,
    )
    # A repeated transcript row UUID is safe when all copies point to the
    # same message ID; usage remains an informational message duplicate.
    second["uuid"] = first["uuid"]
    second["message"]["id"] = "message-1"
    second["message"]["content"] = [{"type": "tool_use", "name": "read"}]
    source = _write_jsonl(tmp_path / "claude.jsonl", [first, second])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    report = build_usage_report(family)
    session = report["sessions"][0]
    assert report["family"]["status"] == expected_status
    assert session["assistant_calls"] == 1
    assert session["usage_records_observed"] == 1
    assert session["tokens"]["input_tokens"]["total"] == expected_total
    assert session["tokens"]["input_tokens"]["missing_records"] == expected_missing
    assert issue_code in {issue["code"] for issue in report["family"]["issues"]}
    if expected_status == "complete":
        assert "ambiguous_claude_usage" not in {
            issue["code"] for issue in report["family"]["issues"]
        }


@pytest.mark.parametrize(
    ("usage_state", "expected_usage_records"),
    [("absent", 1), ("null", 1), ("empty", 1), ("unrecognized", 2)],
)
def test_claude_assistant_rows_without_usable_usage_remain_calls(
    tmp_path, usage_state, expected_usage_records,
):
    measured = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(10, 2, 3, 4),
        message_id="measured-message",
    )
    missing = _claude_call(
        "2026-12-10T00:01:00Z", "model-a", {},
        message_id="unmeasured-message",
    )
    if usage_state == "absent":
        missing["message"].pop("usage")
    elif usage_state == "null":
        missing["message"]["usage"] = None
    elif usage_state == "empty":
        missing["message"]["usage"] = {}
    else:
        missing["message"]["usage"] = {"future_usage_field": "PRIVATE USAGE DATA"}

    source = _write_jsonl(tmp_path / "claude-mixed.jsonl", [measured, missing])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    report = build_usage_report(family)
    session = report["sessions"][0]
    model = report["totals"]["by_model"][0]
    day = report["totals"]["by_day"][0]
    expected_dimensions = {
        "input_tokens": (10, 1),
        "cache_creation_tokens": (2, 1),
        "cache_read_tokens": (3, 1),
        "output_tokens": (4, 1),
        "thinking_tokens": (2, 1),
    }
    for row in (session, model, day):
        assert row["assistant_calls"] == 2
        assert row["usage_records_observed"] == expected_usage_records
        for dimension, (recorded_total, missing_records) in expected_dimensions.items():
            assert row["tokens"][dimension] == {
                "total": None,
                "recorded_total": recorded_total,
                "missing_records": missing_records,
            }
    assert model["model"] == "model-a"
    assert day["day"] == "2026-12-10"
    assert report["family"]["status"] == "complete"
    assert report["family"]["issues"] == []

    rendered = usage_report.render_usage_report(report)
    session_line = next(
        line for line in rendered.splitlines() if line.startswith("root | ")
    )
    assert "10 (1/2 unknown)" in session_line
    assert "model-a: 2 calls, 0 turns, input=10 (1/2 unknown)" in rendered
    assert "2026-12-10: 2 calls, 0 turns, input=10 (1/2 unknown)" in rendered
    assert "PRIVATE TRANSCRIPT CONTENT" not in rendered
    assert "PRIVATE USAGE DATA" not in rendered
    assert "PRIVATE TRANSCRIPT CONTENT" not in json.dumps(report)
    assert "PRIVATE USAGE DATA" not in json.dumps(report)


@pytest.mark.parametrize("measured_first", [True, False])
def test_claude_no_usage_calls_do_not_conflict_with_measured_message_ids(
    tmp_path, measured_first,
):
    measured = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(10, 2, 3, 4),
        message_id="shared-message",
    )
    missing_copy = _claude_call(
        "2026-12-10T00:01:00Z", "model-a", {},
        message_id="shared-message",
    )
    missing_copy["message"].pop("usage")
    unlinked_call = _claude_call(
        "2026-12-10T00:02:00Z", "model-a", {}, include_message_id=False,
    )
    unlinked_call["message"].pop("usage")
    rows = [measured, missing_copy] if measured_first else [missing_copy, measured]
    source = _write_jsonl(tmp_path / "claude-duplicate-missing.jsonl", [*rows, unlinked_call])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    report = build_usage_report(family)
    session = report["sessions"][0]
    assert session["assistant_calls"] == 2
    assert session["usage_records_observed"] == 1
    assert session["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 10, "missing_records": 1,
    }
    assert report["family"]["status"] == "complete"
    assert report["family"]["issues"] == []
    rendered = usage_report.render_usage_report(report)
    assert "10 (1/2 unknown)" in rendered
    assert "PRIVATE TRANSCRIPT CONTENT" not in rendered


def test_claude_no_usage_message_ids_do_not_make_reused_uuid_ambiguous(tmp_path):
    measured = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(10, 2, 3, 4),
        message_id="message-a",
    )
    missing_b = _claude_call(
        "2026-12-10T00:01:00Z", "model-a", {}, message_id="message-b",
    )
    missing_b["message"].pop("usage")
    missing_c = _claude_call(
        "2026-12-10T00:02:00Z", "model-a", {}, message_id="message-c",
    )
    missing_c["message"].pop("usage")
    for row in (measured, missing_b, missing_c):
        row["uuid"] = "reused-row-uuid"

    source = _write_jsonl(
        tmp_path / "claude-no-usage-ids.jsonl", [measured, missing_b, missing_c],
    )
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    report = build_usage_report(family)
    session = report["sessions"][0]

    assert session["assistant_calls"] == 3
    assert session["usage_records_observed"] == 1
    assert session["usage_observed"] is True
    assert session["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 10, "missing_records": 2,
    }
    assert report["family"]["status"] == "complete"
    assert not any(
        issue["code"] == "ambiguous_claude_usage"
        for issue in report["family"]["issues"]
    )


def test_claude_duplicate_usage_ignores_model_and_effort_metadata_differences(tmp_path):
    first = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(10, 2, 3, 4), effort="high",
        message_id="shared-message",
    )
    second = _claude_call(
        "2026-12-10T00:00:00Z", "model-b", _usage(10, 2, 3, 4),
        effort="low", message_id="shared-message",
    )
    third = _claude_call(
        "2026-12-10T00:00:00Z", "model-c", _usage(10, 2, 3, 4),
        effort="medium", message_id="shared-message",
    )
    source = _write_jsonl(tmp_path / "claude.jsonl", [first, second, third])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    report = build_usage_report(family)

    assert report["family"]["status"] == "complete"
    assert report["family"]["issues"] == [{
        "code": "duplicate_claude_usage", "disposition": "informational",
        "path": str(source),
        "detail": "2 repeated Claude message usage rows were collapsed by message ID",
    }]
    assert report["sessions"][0]["assistant_calls"] == 1
    assert report["sessions"][0]["models"] == ["model-a"]
    assert report["sessions"][0]["efforts"] == ["high"]
    assert report["sessions"][0]["tokens"]["input_tokens"]["total"] == 10


def test_claude_rows_without_safe_message_ids_are_counted_and_disclosed(tmp_path):
    import jsonschema

    first = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(10, 0, 0, 2),
        include_message_id=False,
    )
    second = _claude_call(
        "2026-12-10T00:00:01Z", "model-a", _usage(10, 0, 0, 2),
        include_message_id=False,
    )
    source = _write_jsonl(tmp_path / "claude.jsonl", [first, second])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    report = build_usage_report(family)

    assert report["family"]["status"] == "indeterminate"
    assert report["sessions"][0]["assistant_calls"] == 2
    assert report["sessions"][0]["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 2,
    }
    assert report["family"]["issues"] == [{
        "code": "unidentified_claude_usage", "disposition": "indeterminate",
        "path": str(source),
        "detail": (
            "2 Claude usage rows lacked a safe message.id. Token and cost usage "
            "are unknown because safe IDs are required for reliable deduplication"
        ),
    }]
    schema_path = (
        Path(__file__).resolve().parents[1] / "src" / "nyxloom" / "schemas"
        / "session-family-usage-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(report)


def test_single_claude_row_without_safe_message_id_is_disclosed(tmp_path):
    import jsonschema

    call = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(10, 0, 0, 2),
        include_message_id=False,
    )
    source = _write_jsonl(tmp_path / "claude-unidentified.jsonl", [call])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    report = build_usage_report(family)

    assert report["family"]["status"] == "indeterminate"
    assert report["sessions"][0]["tokens"]["input_tokens"]["missing_records"] == 1
    issue_codes = {issue["code"] for issue in report["family"]["issues"]}
    assert "unidentified_claude_usage" in issue_codes
    assert "ambiguous_claude_usage" not in issue_codes
    unidentified = next(
        issue for issue in report["family"]["issues"]
        if issue["code"] == "unidentified_claude_usage"
    )
    assert unidentified["detail"].startswith("1 Claude usage row lacked")
    schema_path = (
        Path(__file__).resolve().parents[1] / "src" / "nyxloom" / "schemas"
        / "session-family-usage-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(report)


def test_reused_claude_uuid_with_missing_and_safe_message_ids_reports_both(tmp_path):
    import jsonschema

    safe = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(10, 0, 0, 2),
        message_id="safe-message",
    )
    unidentified = _claude_call(
        "2026-12-10T00:00:01Z", "model-a", _usage(10, 0, 0, 2),
        include_message_id=False,
    )
    safe["uuid"] = unidentified["uuid"] = "safe-and-missing-message-uuid"
    source = _write_jsonl(tmp_path / "claude-mixed-identity.jsonl", [safe, unidentified])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    report = build_usage_report(family)

    assert report["family"]["status"] == "indeterminate"
    assert report["sessions"][0]["tokens"]["input_tokens"]["missing_records"] == 2
    issue_codes = {issue["code"] for issue in report["family"]["issues"]}
    assert {"unidentified_claude_usage", "ambiguous_claude_usage"} <= issue_codes
    schema_path = (
        Path(__file__).resolve().parents[1] / "src" / "nyxloom" / "schemas"
        / "session-family-usage-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(report)


def test_claude_rows_with_reused_uuid_are_withheld_and_disclosed(tmp_path):
    import jsonschema

    first = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(10, 0, 0, 2),
        message_id="message-a",
    )
    second = _claude_call(
        "2026-12-10T00:00:01Z", "model-a", _usage(10, 0, 0, 2),
        message_id="message-b",
    )
    first["uuid"] = second["uuid"] = "reused-row-uuid"
    source = _write_jsonl(tmp_path / "claude-ambiguous.jsonl", [first, second])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )

    report = build_usage_report(family)

    assert report["family"]["status"] == "indeterminate"
    assert report["sessions"][0]["assistant_calls"] == 2
    assert report["sessions"][0]["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 2,
    }
    assert report["family"]["issues"] == [{
        "code": "ambiguous_claude_usage", "disposition": "indeterminate",
        "path": str(source),
        "detail": (
            "1 Claude usage marker was reused across assistant rows; token and "
            "cost values for those calls are unknown"
        ),
    }]
    schema_path = (
        Path(__file__).resolve().parents[1] / "src" / "nyxloom" / "schemas"
        / "session-family-usage-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(report)


def test_claude_usage_is_deduplicated_in_one_ordered_source_pass(monkeypatch, tmp_path):
    root_path = tmp_path / "root.jsonl"
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,),
    )
    first = UsageRecord(
        marker="first", source_format="claude-code", kind="call",
        assistant_call=True, usage_payload_observed=True, message_id="message-1",
        timestamp="2026-12-10T00:00:00Z", model="model-a",
        effort="high", input_tokens=10, cache_creation_tokens=0, cache_read_tokens=0,
        output_tokens=2, context_tokens_override=10,
    )
    boundary = UsageRecord(
        marker="compact", source_format="claude-code", kind="compaction",
        timestamp="2026-12-10T00:00:01Z", compact_trigger="auto",
        compact_pre_tokens=10, compact_post_tokens=4,
    )
    conflicting_copy = replace(
        first, marker="conflicting-copy", input_tokens=20,
        timestamp="2026-12-10T00:00:02Z", model="model-b", effort="low",
        context_tokens_override=20,
    )
    later = replace(
        first, marker="later", message_id="message-2",
        timestamp="2026-12-10T00:00:03Z", input_tokens=5,
        context_tokens_override=5,
    )
    calls = 0

    def records(_path, source_format, *, session_id=None, on_malformed_line=None):
        nonlocal calls
        calls += 1
        assert source_format == "claude-code"
        yield first
        yield boundary
        yield conflicting_copy
        yield later

    monkeypatch.setattr(usage_report, "iter_usage_records", records)
    report = build_usage_report(family)

    session = report["sessions"][0]
    assert calls == 1
    assert session["assistant_calls"] == 2
    assert session["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 5, "missing_records": 1,
    }
    assert session["models"] == ["model-a"]
    assert session["efforts"] == ["high"]
    assert session["first_timestamp"] == "2026-12-10T00:00:00Z"
    assert session["peak_context_tokens"] == 10
    assert report["compactions"][0]["timestamp"] == "2026-12-10T00:00:01Z"
    assert report["parent_context_growth"]["points"][0] == {
        "call": 1, "timestamp": "2026-12-10T00:00:01Z",
        "context_tokens": 10, "after_tokens": 4,
        "after_estimated": False, "kind": "compaction", "estimated": False,
    }
    assert report["family"]["status"] == "indeterminate"
    assert report["family"]["issues"] == [
        {
            "code": "duplicate_claude_usage", "disposition": "informational",
            "path": str(root_path),
            "detail": "1 repeated Claude message usage row was collapsed by message ID",
        },
        {
            "code": "conflicting_claude_usage", "disposition": "indeterminate",
            "path": str(root_path),
            "detail": (
                "1 Claude message ID had conflicting repeated usage rows; token and "
                "cost values for those calls are unknown"
            ),
        },
    ]


def test_conflicts_for_all_claude_ids_make_usage_unknown_and_pluralize(monkeypatch, tmp_path):
    root_path = tmp_path / "root.jsonl"
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,),
    )
    first = UsageRecord(
        marker="first-1", source_format="claude-code", kind="call",
        assistant_call=True, usage_payload_observed=True,
        message_id="message-1", input_tokens=5,
        cache_creation_tokens=0, cache_read_tokens=0, output_tokens=1,
        cost_usd=0.25, cost_dimensions={"usd": 0.25}, cost_unit="USD",
    )
    second = replace(first, marker="first-2", message_id="message-2", input_tokens=10)
    records_to_read = [
        first,
        replace(first, marker="conflict-1", input_tokens=6, cost_usd=0.3,
                cost_dimensions={"usd": 0.3}),
        second,
        replace(second, marker="conflict-2", input_tokens=11, cost_usd=0.4,
                cost_dimensions={"usd": 0.4}),
    ]
    calls = 0

    def records(_path, source_format, *, session_id=None, on_malformed_line=None):
        nonlocal calls
        calls += 1
        assert source_format == "claude-code"
        yield from records_to_read

    monkeypatch.setattr(usage_report, "iter_usage_records", records)
    report = build_usage_report(family)

    session = report["sessions"][0]
    assert calls == 1
    assert session["assistant_calls"] == 2
    assert session["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 2,
    }
    assert session["recorded_cost_usd"] == {
        "total": None, "calls_reporting_usd": 0,
    }
    unknown_cost_dimensions = {
        "unit": None, "calls_reporting_dimensions": 0,
        "calls_reporting_by_dimension": {}, "totals": {},
    }
    assert session["recorded_cost_dimensions"] == unknown_cost_dimensions
    assert report["totals"]["by_model"][0]["recorded_cost_dimensions"] == unknown_cost_dimensions
    assert report["totals"]["by_day"][0]["recorded_cost_dimensions"] == unknown_cost_dimensions
    assert report["family"]["issues"] == [
        {
            "code": "duplicate_claude_usage", "disposition": "informational",
            "path": str(root_path),
            "detail": "2 repeated Claude message usage rows were collapsed by message ID",
        },
        {
            "code": "conflicting_claude_usage", "disposition": "indeterminate",
            "path": str(root_path),
            "detail": (
                "2 Claude message IDs had conflicting repeated usage rows; token and "
                "cost values for those calls are unknown"
            ),
        },
    ]


def test_claude_read_error_flushes_records_from_the_single_pass(monkeypatch, tmp_path):
    root_path = tmp_path / "root.jsonl"
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,),
    )
    first = UsageRecord(
        marker="first", source_format="claude-code", kind="call",
        assistant_call=True, usage_payload_observed=True,
        message_id="message-1", input_tokens=2,
        cache_creation_tokens=0, cache_read_tokens=0, output_tokens=1,
    )
    second = replace(first, marker="second", message_id="message-2", input_tokens=4)
    calls = 0

    def records(_path, source_format, *, session_id=None, on_malformed_line=None):
        nonlocal calls
        calls += 1
        assert source_format == "claude-code"
        yield first
        yield replace(first, marker="conflict", input_tokens=20)
        yield second
        raise OSError("synthetic source read failure")

    monkeypatch.setattr(usage_report, "iter_usage_records", records)
    report = build_usage_report(family)

    assert calls == 1
    assert report["sessions"][0]["assistant_calls"] == 2
    assert report["sessions"][0]["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 4, "missing_records": 1,
    }
    assert report["family"]["status"] == "indeterminate"
    assert report["family"]["issues"] == [
        {
            "code": "unreadable_session", "disposition": "indeterminate",
            "path": str(root_path),
            "detail": (
                "OSError: synthetic source read failure; after 3 normalized source records"
            ),
        },
        {
            "code": "duplicate_claude_usage", "disposition": "informational",
            "path": str(root_path),
            "detail": "1 repeated Claude message usage row was collapsed by message ID",
        },
        {
            "code": "conflicting_claude_usage", "disposition": "indeterminate",
            "path": str(root_path),
            "detail": (
                "1 Claude message ID had conflicting repeated usage rows; token and "
                "cost values for those calls are unknown"
            ),
        },
    ]


def test_malformed_jsonl_lines_are_disclosed_as_partial_source_coverage(tmp_path):
    import jsonschema

    first = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(3, 0, 0, 1),
        message_id="message-1",
    )
    second = _claude_call(
        "2026-12-10T00:00:02Z", "model-a", _usage(4, 0, 0, 1),
        message_id="message-2",
    )
    root_path = tmp_path / "root.jsonl"
    root_path.write_text(
        f"{json.dumps(first)}\n\nnot-json\n[1, 2]\n{json.dumps(second)}\n",
        encoding="utf-8",
    )
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,),
    )

    report = build_usage_report(family)

    assert report["family"]["status"] == "partial"
    assert report["sessions"][0]["assistant_calls"] == 2
    assert report["sessions"][0]["tokens"]["input_tokens"] == {
        "total": 7, "recorded_total": 7, "missing_records": 0,
    }
    assert report["family"]["issues"] == [{
        "code": "malformed_source_record", "disposition": "partial",
        "path": str(root_path),
        "detail": (
            "2 nonblank JSONL lines were skipped because they were invalid JSON or a non-object; "
            "first at physical line 3. "
            "Reported usage may be incomplete"
        ),
    }]
    schema_path = (
        Path(__file__).resolve().parents[1] / "src" / "nyxloom" / "schemas"
        / "session-family-usage-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(report)


def test_one_malformed_jsonl_line_uses_singular_detail_and_physical_line_number(tmp_path):
    first = _claude_call(
        "2026-12-10T00:00:00Z", "model-a", _usage(3, 0, 0, 1),
        message_id="message-1",
    )
    second = _claude_call(
        "2026-12-10T00:00:02Z", "model-a", _usage(4, 0, 0, 1),
        message_id="message-2",
    )
    source = tmp_path / "root.jsonl"
    source.write_text(
        f"{json.dumps(first)}\nnot-json\n{json.dumps(second)}\n",
        encoding="utf-8",
    )
    root = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=root, members=(root,),
    )

    report = build_usage_report(family)

    assert report["family"]["status"] == "partial"
    assert report["sessions"][0]["assistant_calls"] == 2
    assert report["family"]["issues"] == [{
        "code": "malformed_source_record", "disposition": "partial",
        "path": str(source),
        "detail": (
            "1 nonblank JSONL line was skipped because it was invalid JSON or a non-object; "
            "first at physical line 2. Reported usage may be incomplete"
        ),
    }]


def test_malformed_jsonl_and_source_read_error_are_both_disclosed(monkeypatch, tmp_path):
    source = tmp_path / "root.jsonl"
    root = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=root, members=(root,),
    )
    observed = UsageRecord(
        marker="observed", source_format="claude-code", kind="call",
        assistant_call=True, usage_payload_observed=True,
        message_id="message-1", input_tokens=3,
        cache_creation_tokens=0, cache_read_tokens=0, output_tokens=1,
    )

    def records(_path, source_format, *, session_id=None, on_malformed_line=None):
        assert source_format == "claude-code"
        assert on_malformed_line is not None
        on_malformed_line(0)
        yield observed
        raise OSError("synthetic read failure")

    monkeypatch.setattr(usage_report, "iter_usage_records", records)
    report = build_usage_report(family)

    assert report["sessions"][0]["assistant_calls"] == 1
    assert report["family"]["status"] == "indeterminate"
    assert report["family"]["issues"] == [
        {
            "code": "unreadable_session", "disposition": "indeterminate",
            "path": str(source),
            "detail": "OSError: synthetic read failure; after 1 normalized source record",
        },
        {
            "code": "malformed_source_record", "disposition": "partial",
            "path": str(source),
            "detail": (
                "1 nonblank JSONL line was skipped because it was invalid JSON or a non-object; "
                "first at physical line 1. Reported usage may be incomplete"
            ),
        },
    ]


def test_extract_usage_cli_formats_path_resolution_runtimeerror(monkeypatch, capsys, tmp_path):
    from nyxloom import cli

    def fail_build(*_args, **_kwargs):
        raise RuntimeError("symlink loop")

    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(usage_report, "build_usage_report", fail_build)
    args = SimpleNamespace(
        path=str(tmp_path / "session.jsonl"), format=None, opencode_session=None,
        runs_dir=None, every=25, json=False,
    )

    assert cli.cmd_extract_usage(args) == 1
    assert capsys.readouterr().err == "error: symlink loop\n"


def test_claude_parse_error_keeps_read_rows_and_marks_partial(monkeypatch, tmp_path):
    root_path = tmp_path / "root.jsonl"
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,),
    )
    observed = UsageRecord(
        marker="observed", source_format="claude-code", kind="call",
        assistant_call=True, usage_payload_observed=True,
        message_id="message-1", input_tokens=3,
        cache_creation_tokens=0, cache_read_tokens=0, output_tokens=1,
    )

    def records(_path, source_format, *, session_id=None, on_malformed_line=None):
        assert source_format == "claude-code"
        yield observed
        raise ValueError("synthetic malformed source record")

    monkeypatch.setattr(usage_report, "iter_usage_records", records)
    report = build_usage_report(family)

    assert report["sessions"][0]["assistant_calls"] == 1
    assert report["sessions"][0]["tokens"]["input_tokens"]["total"] == 3
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "unsupported_session_source", "disposition": "partial",
        "path": str(root_path),
        "detail": (
            "ValueError: synthetic malformed source record; after 1 normalized source record"
        ),
    }]


def test_codex_missing_cache_subsets_do_not_become_zeroes():
    record = {
        "type": "event_msg",
        "timestamp": "2026-12-10T00:00:00Z",
        "payload": {
            "type": "token_count",
            "info": {"last_token_usage": {"input_tokens": 100, "output_tokens": 5}},
        },
    }
    usage = codex_usage_record(record, marker="turn-1", model="gpt-test")
    assert usage is not None
    assert usage.input_tokens == 100
    assert usage.cache_creation_tokens is None
    assert usage.cache_read_tokens is None
    assert usage.context_tokens == 100


def test_codex_contradictory_cache_subsets_report_unknown_fresh_input(tmp_path):
    run_path = _write_jsonl(tmp_path / "codex-contradiction.jsonl", [
        {"type": "session_meta", "payload": {
            "id": "codex-contradiction", "cli_version": "0.154.0",
        }},
        {"type": "turn_context", "payload": {"model": "gpt-test", "effort": "high"}},
        {"type": "event_msg", "timestamp": "2026-12-10T00:00:00Z",
         "payload": {"type": "token_count", "info": {"last_token_usage": {
             "input_tokens": 20, "cached_input_tokens": 30,
             "cache_write_input_tokens": 20, "output_tokens": 3,
         }}}},
        {"type": "event_msg", "timestamp": "2026-12-10T00:01:00Z",
         "payload": {"type": "token_count", "info": {"last_token_usage": {
             "input_tokens": 20, "cached_input_tokens": 30,
             "cache_write_input_tokens": 20, "output_tokens": 3,
         }}}},
    ])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )

    report = build_usage_report(family)

    run = next(
        row for row in report["sessions"] if row["id"] == "codex-contradiction"
    )
    assert run["usage_records_observed"] == 2
    assert run["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 2,
    }
    assert run["peak_context_tokens"] == 20
    assert run["last_context_tokens"] == 20
    assert run["tokens"]["cache_read_tokens"]["total"] == 60
    assert run["tokens"]["cache_creation_tokens"]["total"] == 40
    assert run["tokens"]["output_tokens"]["total"] == 6
    assert report["family"]["status"] == "partial"
    malformed_issues = [
        item for item in report["family"]["issues"]
        if item["code"] == "malformed_source_record"
    ]
    assert len(malformed_issues) == 1
    issue = malformed_issues[0]
    assert issue["disposition"] == "partial"
    assert issue["path"] == str(run_path.resolve())
    assert "2 Codex token snapshots reported raw input smaller than" in issue["detail"]
    assert "first at record marker 0" in issue["detail"]


def test_opencode_family_reads_calls_without_inventing_missing_token_dimensions(tmp_path):
    store = tmp_path / "opencode.db"
    conn = sqlite3.connect(store)
    conn.execute(
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, "
        "time_created INTEGER, data TEXT)"
    )
    conn.execute(
        "INSERT INTO message VALUES ('root-call', 'root', 1000, ?)",
        (json.dumps({
            "role": "assistant", "modelID": "model-a", "variant": "high",
            "cost": 0.25,
            "tokens": {
                "input": 5, "output": 2, "reasoning": 1,
                "cache": {"read": 3, "write": 4},
            },
        }),),
    )
    conn.execute(
        "INSERT INTO message VALUES ('child-call', 'child', 2000, ?)",
        (json.dumps({"role": "assistant", "modelID": "model-b", "tokens": {"input": 7}}),),
    )
    conn.commit()
    conn.close()

    root = FamilyMember("opencode", "root", store, "primary")
    child = FamilyMember("opencode", "child", store, "subagent", parent_id="root")
    family = SessionFamily(
        client="opencode", root_session_id="root", requested_path=store,
        primary=root, members=(root, child),
    )
    report = build_usage_report(family)
    root_row, child_row = report["sessions"]

    assert root_row["assistant_calls"] == 1
    assert root_row["model"] == "model-a"
    assert root_row["effort"] == "high"
    assert root_row["recorded_cost_usd"]["total"] == 0.25
    assert child_row["assistant_calls"] == 1
    assert child_row["tokens"]["input_tokens"]["total"] == 7
    assert child_row["tokens"]["cache_creation_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 1,
    }
    assert child_row["tokens"]["cache_read_tokens"]["total"] is None


def test_pi_assistant_rows_without_usage_are_calls_but_not_usage_records(tmp_path):
    absent_path = _write_jsonl(tmp_path / "pi-absent.jsonl", [
        {"type": "session", "version": 3, "id": "pi-absent", "cwd": "/tmp/synthetic"},
        {"type": "message", "message": {
            "role": "assistant", "model": "model-absent",
            "timestamp": "2026-12-10T00:00:00Z",
        }},
    ])
    zero_path = _write_jsonl(tmp_path / "pi-zero.jsonl", [
        {"type": "session", "version": 3, "id": "pi-zero", "cwd": "/tmp/synthetic"},
        {"type": "message", "message": {
            "role": "assistant", "model": "model-zero",
            "timestamp": "2026-12-10T00:01:00Z",
            "usage": {"input": 0, "cacheRead": 0, "cacheWrite": 0,
                      "output": 0, "reasoning": 0, "totalTokens": 0},
        }},
    ])
    primary = FamilyMember("pi", "pi-absent", absent_path, "primary")
    zero = FamilyMember("pi", "pi-zero", zero_path, "subagent", parent_id="pi-absent")
    family = SessionFamily(
        client="pi", root_session_id="pi-absent", requested_path=absent_path,
        primary=primary, members=(primary, zero),
    )

    report = build_usage_report(family)

    absent_row, zero_row = report["sessions"]
    assert absent_row["assistant_calls"] == 1
    assert absent_row["usage_observed"] is False
    assert absent_row["usage_records_observed"] == 0
    assert absent_row["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 1,
    }
    assert zero_row["assistant_calls"] == 1
    assert zero_row["usage_observed"] is True
    assert zero_row["usage_records_observed"] == 1
    for dimension in zero_row["tokens"].values():
        assert dimension["total"] == 0
    assert report["family"]["issues"] == [{
        "code": "no_usage_recorded", "disposition": "informational",
        "path": str(absent_path),
        "detail": "source contains no recognized token-usage records; token totals are unknown",
    }]
    rendered = usage_report.render_usage_report(report)
    absent_line = next(
        line for line in rendered.splitlines() if line.startswith("pi-absent | ")
    )
    zero_line = next(
        line for line in rendered.splitlines() if line.startswith("pi-zero | ")
    )
    assert absent_line.split(" | ")[8] == stats._display_count(None)
    assert zero_line.split(" | ")[8] == "0"


def test_mixed_pi_calls_keep_the_recorded_subtotal_and_disclose_the_unknown_call(tmp_path):
    source = _write_jsonl(tmp_path / "pi-mixed.jsonl", [
        {"type": "session", "version": 3, "id": "pi-mixed", "cwd": "/tmp/synthetic"},
        {"type": "message", "message": {
            "role": "assistant", "model": "model-mixed",
            "timestamp": "2026-12-10T00:00:00Z",
            "usage": {"input": 7},
        }},
        {"type": "message", "message": {
            "role": "assistant", "model": "model-mixed",
            "timestamp": "2026-12-10T00:01:00Z",
        }},
    ])
    primary = FamilyMember("pi", "pi-mixed", source, "primary")
    family = SessionFamily(
        client="pi", root_session_id="pi-mixed", requested_path=source,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family)
    session = report["sessions"][0]
    assert session["assistant_calls"] == 2
    assert session["usage_records_observed"] == 1
    assert session["usage_observed"] is True
    assert session["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 7, "missing_records": 1,
    }
    assert session["tokens"]["output_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 2,
    }

    model_row = next(row for row in report["totals"]["by_model"] if row["model"] == "model-mixed")
    assert model_row["assistant_calls"] == 2
    assert model_row["usage_records_observed"] == 1
    assert model_row["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 7, "missing_records": 1,
    }
    day_row = next(row for row in report["totals"]["by_day"] if row["day"] == "2026-12-10")
    assert day_row["assistant_calls"] == 2
    assert day_row["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 7, "missing_records": 1,
    }

    rendered = usage_report.render_usage_report(report)
    session_line = next(
        line for line in rendered.splitlines() if line.startswith("pi-mixed | ")
    )
    assert session_line.split(" | ")[8] == "7 (1/2 unknown)"
    assert "model-mixed: 2 calls, 0 turns, input=7 (1/2 unknown)" in rendered
    assert "2026-12-10: 2 calls, 0 turns, input=7 (1/2 unknown)" in rendered
    assert report["family"]["issues"] == []
    assert report["family"]["status"] == "complete"


def test_opencode_assistant_rows_without_tokens_are_calls_but_not_usage_records(tmp_path):
    store = tmp_path / "opencode.db"
    conn = sqlite3.connect(store)
    conn.execute(
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, "
        "time_created INTEGER, data TEXT)"
    )
    conn.executemany(
        "INSERT INTO message VALUES (?, ?, ?, ?)",
        [
            ("absent-call", "absent", 1000, json.dumps({
                "role": "assistant", "modelID": "model-absent",
            })),
            ("zero-call", "zero", 2000, json.dumps({
                "role": "assistant", "modelID": "model-zero",
                "tokens": {
                    "input": 0, "output": 0, "reasoning": 0,
                    "cache": {"read": 0, "write": 0},
                },
            })),
        ],
    )
    conn.commit()
    conn.close()

    primary = FamilyMember("opencode", "absent", store, "primary")
    zero = FamilyMember("opencode", "zero", store, "subagent", parent_id="absent")
    family = SessionFamily(
        client="opencode", root_session_id="absent", requested_path=store,
        primary=primary, members=(primary, zero),
    )

    report = build_usage_report(family)

    absent_row, zero_row = report["sessions"]
    assert absent_row["assistant_calls"] == 1
    assert absent_row["usage_observed"] is False
    assert absent_row["usage_records_observed"] == 0
    assert absent_row["tokens"]["input_tokens"]["total"] is None
    assert absent_row["tokens"]["input_tokens"]["missing_records"] == 1
    assert zero_row["assistant_calls"] == 1
    assert zero_row["usage_observed"] is True
    assert zero_row["usage_records_observed"] == 1
    for dimension in zero_row["tokens"].values():
        assert dimension["total"] == 0
    assert report["family"]["issues"] == [{
        "code": "no_usage_recorded", "disposition": "informational",
        "path": str(store),
        "detail": "source contains no recognized token-usage records; token totals are unknown",
    }]


def test_opencode_malformed_rows_are_disclosed_for_each_family_session(tmp_path):
    store = tmp_path / "opencode.db"
    conn = sqlite3.connect(store)
    conn.execute(
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, "
        "time_created INTEGER, data TEXT)"
    )
    conn.executemany(
        "INSERT INTO message VALUES (?, ?, ?, ?)",
        [
            ("root-user", "root", 500, json.dumps({"role": "user"})),
            ("root-call-before-error", "root", 750, json.dumps({
                "role": "assistant", "modelID": "model-root", "tokens": {"input": 2},
            })),
            ("root-bad-json", "root", 1000, "PRIVATE OPENCODE BAD JSON"),
            ("root-non-object", "root", 2000, json.dumps(["PRIVATE OPENCODE ARRAY"])),
            ("root-call", "root", 3000, json.dumps({
                "role": "assistant", "modelID": "model-root", "tokens": {"input": 5},
            })),
            ("child-user", "child", 3500, json.dumps({"role": "user"})),
            ("child-call-before-error", "child", 3750, json.dumps({
                "role": "assistant", "modelID": "model-child", "tokens": {"input": 3},
            })),
            ("child-bad-json", "child", 4000, "PRIVATE CHILD BAD JSON"),
            ("child-call", "child", 5000, json.dumps({
                "role": "assistant", "modelID": "model-child", "tokens": {"input": 7},
            })),
        ],
    )
    conn.commit()
    conn.close()

    root = FamilyMember("opencode", "root", store, "primary")
    child = FamilyMember("opencode", "child", store, "subagent", parent_id="root")
    family = SessionFamily(
        client="opencode", root_session_id="root", requested_path=store,
        primary=root, members=(root, child),
    )

    report = build_usage_report(family)
    assert report["family"]["status"] == "partial"
    assert [row["assistant_calls"] for row in report["sessions"]] == [2, 2]
    assert [row["tokens"]["input_tokens"]["total"] for row in report["sessions"]] == [7, 10]
    assert report["family"]["issues"] == [
        {
            "code": "malformed_source_record", "disposition": "partial",
            "path": str(store),
            "detail": (
                "2 OpenCode message rows for session root were skipped because their data was invalid JSON or a non-object; "
                "first at one-based query row 3. Reported usage may be incomplete"
            ),
        },
        {
            "code": "malformed_source_record", "disposition": "partial",
            "path": str(store),
            "detail": (
                "1 OpenCode message row for session child was skipped because its data was invalid JSON or a non-object; "
                "first at one-based query row 3. Reported usage may be incomplete"
            ),
        },
    ]
    rendered = usage_report.render_usage_report(report)
    assert "PRIVATE OPENCODE" not in rendered
    assert "PRIVATE CHILD" not in rendered


def test_pi_synthetic_compaction_summary_is_ignored_and_curve_keeps_source_order(tmp_path):
    source = _write_jsonl(tmp_path / "pi-session.jsonl", [
        {"type": "session", "version": 3, "id": "pi-root", "cwd": "/tmp/synthetic"},
        {
            "type": "message", "id": "call-1", "parentId": None,
            "message": {
                "role": "assistant", "model": "model-a",
                "timestamp": "2026-12-10T00:02:00Z",
                "usage": {"input": 10, "cacheRead": 2, "cacheWrite": 1, "output": 1},
            },
        },
        {
            "type": "message", "id": "compact-1", "parentId": "call-1",
            "message": {
                "role": "compactionSummary", "summary": "PRIVATE SUMMARY",
                "tokensBefore": 50, "timestamp": "2026-12-10T00:01:00Z",
            },
        },
        {
            "type": "message", "id": "call-2", "parentId": "compact-1",
            "message": {
                "role": "assistant", "model": "model-a",
                "timestamp": "2026-12-10T00:03:00Z",
                "usage": {"input": 20, "cacheRead": 2, "cacheWrite": 1, "output": 1},
            },
        },
        {
            "type": "compaction_end", "reason": "manual", "aborted": False,
            "willRetry": False, "timestamp": "2026-12-10T00:04:00Z",
            "result": {
                "summary": "PRIVATE RUN SUMMARY", "tokensBefore": 60,
                "estimatedTokensAfter": 20,
                "usage": {"input": 4, "output": 2, "cost": 0.01},
            },
        },
        {
            "type": "compaction_end", "reason": "threshold", "aborted": True,
            "errorMessage": "Nothing to compact", "timestamp": "2026-12-10T00:05:00Z",
        },
    ])
    primary = FamilyMember("pi", "pi-root", source, "primary")
    family = SessionFamily(
        client="pi", root_session_id="pi-root", requested_path=source,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family, every=1)
    points = report["parent_context_growth"]["points"]
    assert [point["kind"] for point in points] == ["sample", "sample", "compaction"]
    assert len(report["compactions"]) == 1
    assert report["compactions"][0]["trigger"] == "manual"
    assert report["compactions"][0]["before_tokens"] == 60
    assert report["compactions"][0]["after_tokens"] == 20
    assert report["compactions"][0]["after_estimated"] is True
    assert report["compactions"][0]["summary_usage"] == {"input": 4, "output": 2}
    assert report["compactions"][0]["summary_cost"] == 0.01
    assert report["last_compaction_status"] == "available"
    rendered = usage_report.render_usage_report(report)
    assert "PRIVATE SUMMARY" not in rendered
    assert "PRIVATE RUN SUMMARY" not in rendered
    assert "Nothing to compact" not in rendered


def test_pi_run_stream_as_primary_keeps_controller_run_role_and_counts(tmp_path):
    source = _write_jsonl(tmp_path / "pi-run.jsonl", [
        {"type": "session", "version": 3, "id": "pi-run", "cwd": "/tmp/synthetic"},
        {"type": "message_end", "message": {
            "role": "assistant", "timestamp": "2026-12-10T00:00:00Z",
            "model": "model-pi", "usage": {
                "input": 10, "cacheRead": 2, "cacheWrite": 1, "output": 1,
            },
        }},
    ])
    primary = FamilyMember("pi", "pi-run", source, "primary")
    family = SessionFamily(
        client="pi", root_session_id="pi-run", requested_path=source,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family)
    row = report["sessions"][0]
    assert row["role"] == "controller-run"
    assert row["source_format"] == "pi"
    assert report["family"]["controller_run_count"] == 1
    assert report["family"]["codex_run_count"] == 0


def test_unresolvable_family_reference_is_reported_without_aborting(monkeypatch, tmp_path):
    import jsonschema

    source = _write_jsonl(tmp_path / "claude.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    loop = tmp_path / "self-loop"
    loop.symlink_to(loop)
    original_resolve = Path.resolve

    def fail_loop_resolution(path, *args, **kwargs):
        if path == loop:
            raise RuntimeError("synthetic path resolution failure")
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", fail_loop_resolution)
    primary = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=primary, members=(primary,),
        issues=(FamilyIssue(
            code="missing_run_log", path=loop, detail="synthetic unresolved path",
            disposition="partial",
        ),),
    )

    report = build_usage_report(family, runs_dir=loop)

    assert report["family"]["status"] == "indeterminate"
    assert any(issue["code"] == "path_resolution_failed" for issue in report["family"]["issues"])
    schema_path = (
        Path(__file__).resolve().parents[1] / "src" / "nyxloom" / "schemas"
        / "session-family-usage-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert jsonschema.Draft202012Validator(schema).is_valid(report)


def test_pi_extract_report_projection_matches_family_totals_with_partial_fields(tmp_path):
    source = _write_jsonl(tmp_path / "pi-cross-surface.jsonl", [
        {"type": "session", "version": 3, "id": "pi-cross", "cwd": "/tmp/synthetic"},
        {"type": "message_end", "message": {
            "role": "assistant", "model": "model-pi",
            "timestamp": "2026-12-10T00:00:00Z",
            "usage": {
                "input": 12, "cacheRead": 3, "cacheWrite": 4,
                "output": 5, "reasoning": 2, "totalTokens": 26,
            },
            "cost": {
                "input": 0.1, "output": 0.2, "cacheRead": 0.03,
                "cacheWrite": 0.04, "total": 0.37,
            },
        }},
        {"type": "compaction_end", "reason": "threshold", "aborted": False,
         "timestamp": "2026-12-10T00:01:00Z", "result": {
             "summary": "PRIVATE COMPACTION SUMMARY", "tokensBefore": 50,
             "estimatedTokensAfter": 10,
             "usage": {"input": 2, "output": 1, "cost": 0.01},
         }},
        {"type": "message", "message": {
            "role": "compactionSummary", "timestamp": "2026-12-10T00:01:01Z",
            "tokensBefore": 50, "content": "PRIVATE COMPACTION SUMMARY",
        }},
        {"type": "message_end", "message": {
            "role": "assistant", "model": "model-pi",
            "timestamp": "2026-12-10T00:02:00Z",
            "usage": {
                "input": 6, "cacheRead": 1, "cacheWrite": -1,
                "output": 2, "reasoning": 1,
            },
            "cost": {"input": -0.1, "output": 0.1, "cacheRead": "bad"},
        }},
    ])
    primary = FamilyMember("pi", "pi-cross", source, "primary")
    family = SessionFamily(
        client="pi", root_session_id="pi-cross", requested_path=source,
        primary=primary, members=(primary,),
    )

    rows = stats.build_call_rows(source, fmt="pi")
    assistant_rows = [row for row in rows if getattr(row, "pi_is_assistant", False)]
    report = build_usage_report(family, every=1)
    session = report["sessions"][0]

    assert len(assistant_rows) == session["assistant_calls"] == 2
    assert len(report["compactions"]) == 1
    assert report["compactions"][0]["trigger"] == "auto"
    assert "PRIVATE COMPACTION SUMMARY" not in usage_report.render_usage_report(report)
    token_projection = {
        "input": "input_tokens",
        "cacheWrite": "cache_creation_tokens",
        "cacheRead": "cache_read_tokens",
        "output": "output_tokens",
        "reasoning": "thinking_tokens",
    }
    for pi_key, report_key in token_projection.items():
        values = [(row.pi_usage or {}).get(pi_key) for row in assistant_rows]
        dimension = session["tokens"][report_key]
        assert dimension["recorded_total"] == sum(value or 0 for value in values)
        assert dimension["missing_records"] == sum(value is None for value in values)
        assert dimension["total"] == (
            dimension["recorded_total"] if dimension["missing_records"] == 0 else None
        )

    reported_costs = session["recorded_cost_dimensions"]
    cost_keys = set().union(*(row.pi_cost or {} for row in assistant_rows))
    for key in cost_keys:
        values = [(row.pi_cost or {}).get(key) for row in assistant_rows]
        assert reported_costs["totals"][key] == round(sum(value or 0 for value in values), 8)
        assert reported_costs["calls_reporting_by_dimension"][key] == sum(
            value is not None for value in values
        )


def test_pi_role_falls_back_when_source_classification_cannot_read(monkeypatch, tmp_path):
    from nyxloom.session_extract.adapters import pi

    source = _write_jsonl(tmp_path / "pi-root.jsonl", [{
        "type": "session", "version": 3, "id": "pi-root", "cwd": "/tmp/synthetic",
    }])
    primary = FamilyMember("pi", "pi-root", source, "primary")
    family = SessionFamily(
        client="pi", root_session_id="pi-root", requested_path=source,
        primary=primary, members=(primary,),
    )

    def unreadable(_path):
        raise OSError("synthetic classification read error")

    monkeypatch.setattr(pi, "classify_source_kind", unreadable)
    report = build_usage_report(family)
    assert report["family"]["status"] == "complete"
    assert report["sessions"][0]["role"] == "session"


def test_naive_compaction_timestamp_is_not_claimed_as_chronologically_last(tmp_path):
    source = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
        {
            "type": "system", "subtype": "compact_boundary",
            "timestamp": "2026-12-10T00:01:00",
            "compactMetadata": {"trigger": "auto", "preTokens": 10, "postTokens": 2},
        },
        {
            "type": "system", "subtype": "compact_boundary",
            "timestamp": "2026-12-10T00:02:00Z",
            "compactMetadata": {"trigger": "manual", "preTokens": 12, "postTokens": 3},
        },
    ])
    primary = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family)
    assert report["last_compaction"] is None
    assert report["last_compaction_status"] == "timezone-unqualified"
    assert report["compactions_with_naive_timestamps"] == 1
    assert [row["since_previous_seconds"] for row in report["compactions"]] == [None, None]
    rendered = usage_report.render_usage_report(report)
    assert "lack a timezone" in rendered
    assert "no timestamped compaction" not in rendered


def test_missing_compaction_timestamp_keeps_latest_order_and_gap_unknown(tmp_path):
    source = _write_jsonl(tmp_path / "root.jsonl", [
        {
            "type": "system", "subtype": "compact_boundary",
            "compactMetadata": {"trigger": "auto", "preTokens": 10, "postTokens": 2},
        },
        {
            "type": "system", "subtype": "compact_boundary",
            "timestamp": "not-a-timestamp",
            "compactMetadata": {"trigger": "manual", "preTokens": 12, "postTokens": 3},
        },
    ])
    primary = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family)
    assert report["last_compaction"] is None
    assert report["last_compaction_status"] == "missing-or-invalid-timestamp"
    assert [row["since_previous_seconds"] for row in report["compactions"]] == [None, None]
    assert "timestamps are missing or invalid" in usage_report.render_usage_report(report)


def test_unestimated_latest_compaction_renders_source_token_count_without_tilde(tmp_path):
    source = _write_jsonl(tmp_path / "root.jsonl", [{
        "type": "system", "subtype": "compact_boundary",
        "timestamp": "2026-12-10T00:01:00Z",
        "compactMetadata": {"trigger": "auto", "preTokens": 10, "postTokens": 2},
    }])
    primary = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family)
    assert report["last_compaction"]["after_estimated"] is False
    assert "10→2 tokens" in usage_report.render_usage_report(report)


def test_codex_exec_stream_as_primary_is_counted_as_a_codex_run(tmp_path):
    source = _write_jsonl(tmp_path / "codex-thread.jsonl", [
        {"type": "thread.started", "thread_id": "thread-primary"},
        {"type": "turn.completed", "usage": {
            "input_tokens": 30, "cached_input_tokens": 10, "output_tokens": 4,
        }},
    ])
    primary = FamilyMember("codex-exec", str(source), source, "primary")
    family = SessionFamily(
        client="codex-exec", root_session_id=str(source), requested_path=source,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family)
    assert report["sessions"][0]["role"] == "codex-run"
    assert report["sessions"][0]["assistant_calls"] == 0
    assert report["sessions"][0]["turns"] == 1
    assert report["family"]["controller_run_count"] == 1
    assert report["family"]["codex_run_count"] == 1


def test_codex_rollout_as_primary_is_counted_as_a_codex_run(tmp_path):
    source = _write_jsonl(tmp_path / "codex-rollout.jsonl", [
        {"type": "session_meta", "payload": {
            "id": "rollout-primary", "cli_version": "0.154.0",
        }},
        {"type": "turn_context", "payload": {"model": "gpt-6-sol", "effort": "high"}},
        {
            "type": "event_msg", "timestamp": "2026-12-10T00:00:00Z",
            "payload": {"type": "token_count", "info": {"last_token_usage": {
                "input_tokens": 30, "cached_input_tokens": 10,
                "output_tokens": 4,
            }}},
        },
    ])
    primary = FamilyMember("codex", "rollout-primary", source, "primary")
    family = SessionFamily(
        client="codex", root_session_id="rollout-primary", requested_path=source,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family)
    assert report["sessions"][0]["role"] == "codex-run"
    assert report["family"]["controller_run_count"] == 1
    assert report["family"]["codex_run_count"] == 1


def test_codex_exec_cumulative_snapshots_continue_across_linked_files(tmp_path):
    first = _write_jsonl(tmp_path / "resume-01.jsonl", [
        {"type": "thread.started", "thread_id": "shared-thread"},
        {"type": "turn.completed", "usage": {
             "input_tokens": 100, "cached_input_tokens": 10,
             "cache_write_input_tokens": 5, "output_tokens": 4,
             "reasoning_output_tokens": 2,
         }},
    ])
    derived_second = tmp_path / "project-runs" / "resume-02.jsonl"
    configured_runs = tmp_path / "controller-state" / "runs"
    second = _write_jsonl(configured_runs / derived_second.name, [
        {"type": "thread.started", "thread_id": "shared-thread"},
        {"type": "turn.completed", "usage": {
             "input_tokens": 200, "cached_input_tokens": 30,
             "cache_write_input_tokens": 10, "output_tokens": 10,
             "reasoning_output_tokens": 5,
         }},
    ])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(first, derived_second),
        issues=(FamilyIssue(
            "missing_run_log", derived_second, "synthetic relocated reference", "partial",
        ),),
    )

    report = build_usage_report(family, runs_dir=configured_runs)
    assert [row["id"] for row in report["sessions"]] == ["root", "resume-01", "resume-02"]
    first_row = next(row for row in report["sessions"] if row["id"] == "resume-01")
    second_row = next(row for row in report["sessions"] if row["id"] == "resume-02")
    assert first_row["tokens"]["input_tokens"]["total"] == 85
    assert first_row["tokens"]["cache_read_tokens"]["total"] == 10
    assert first_row["tokens"]["output_tokens"]["total"] == 4
    assert first_row["turns"] == 1
    assert first_row["model"] is None and first_row["first_timestamp"] is None
    assert first_row["source_path"] == str(first.resolve())
    assert first_row["thread_ids"] == ["shared-thread"]
    assert second_row["tokens"]["input_tokens"]["total"] == 75
    assert second_row["tokens"]["cache_read_tokens"]["total"] == 20
    assert second_row["tokens"]["cache_creation_tokens"]["total"] == 5
    assert second_row["tokens"]["output_tokens"]["total"] == 6
    assert second_row["turns"] == 1
    assert second_row["model"] is None and second_row["first_timestamp"] is None
    assert second_row["source_path"] == str(second.resolve())
    assert second_row["thread_ids"] == ["shared-thread"]

    thread = report["thread_totals"][0]
    assert thread["scope_id"] == "shared-thread"
    assert thread["turns"] == 2
    assert thread["tokens"]["input_tokens"]["total"] == 160
    assert thread["tokens"]["cache_read_tokens"]["total"] == 30
    assert thread["tokens"]["cache_creation_tokens"]["total"] == 10
    assert thread["tokens"]["output_tokens"]["total"] == 10
    assert thread["model"] is None and thread["last_timestamp"] is None

    by_model = {row["model"]: row for row in report["totals"]["by_model"]}
    assert by_model["unknown"]["tokens"]["input_tokens"]["total"] == 160
    by_day = {row["day"]: row for row in report["totals"]["by_day"]}
    assert by_day["unknown"]["tokens"]["input_tokens"]["total"] == 160
    assert by_day["2026-12-10"]["tokens"]["input_tokens"]["total"] == 1
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "run_source_relocated", "disposition": "partial",
        "path": str(derived_second),
        "detail": (
            f"resolved to {second.resolve()} by filename match only; "
            "source identity is unverified"
        ),
    }]
    rendered = usage_report.render_usage_report(report)
    assert "Codex exec thread totals:" in rendered
    assert "shared-thread" in rendered and "input=160" in rendered
    assert "Source | Thread" in rendered
    assert str(first.resolve()) in rendered
    assert "Run source resolutions:" in rendered
    assert str(second.resolve()) in rendered


def test_codex_exec_thread_totals_use_latest_snapshot_and_render_usage_records_legend(tmp_path):
    """N-3: a final cumulative snapshot supersedes earlier dimension values.

    Three snapshots report reasoning, but the third omits it. The thread total
    must show the final snapshot's unknown dimension rather than the earlier
    values, and the legend must keep the shared no-records and latest-snapshot
    wording, with the per-call gap denominator naming accounted calls/turns.
    """
    glyph = stats._display_count(None)
    run_path = _write_jsonl(tmp_path / "three-snapshots.jsonl", [
        {"type": "thread.started", "thread_id": "thread-three"},
        {"type": "turn.completed", "usage": {
            "input_tokens": 100, "cached_input_tokens": 10,
            "cache_write_input_tokens": 5, "output_tokens": 4,
            "reasoning_output_tokens": 2,
        }},
        {"type": "turn.completed", "usage": {
            "input_tokens": 200, "cached_input_tokens": 30,
            "cache_write_input_tokens": 10, "output_tokens": 10,
            "reasoning_output_tokens": 5,
        }},
        {"type": "turn.completed", "usage": {
            "input_tokens": 250, "cached_input_tokens": 40,
            "cache_write_input_tokens": 15, "output_tokens": 12,
        }},
    ])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )

    report = build_usage_report(family)
    thread = report["thread_totals"][0]
    assert thread["turns"] == 3
    assert thread["tokens"]["thinking_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 1,
    }
    rendered = usage_report.render_usage_report(report)
    thread_line = next(
        line for line in rendered.splitlines() if line.startswith("  thread-three (")
    )
    assert thread_line == (
        "  thread-three (?, 3 observed turns): input=195, cache-create=15, "
        f"cache-read=40, output=12, thinking={glyph} "
        "(latest snapshot omitted; 3 snapshots observed)"
    )
    assert usage_report._TOKEN_LEGEND in rendered.splitlines()
    assert usage_report._OTHER_LEGEND in rendered.splitlines()
    project_root = Path(__file__).resolve().parents[1]
    normalized_marker = " ".join(
        usage_report._LATEST_SNAPSHOT_OMISSION_TEMPLATE.split()
    )
    for document in (
        project_root / "CHANGES.md",
        project_root / "docs" / "CONSUMERS.md",
        project_root / "src" / "nyxloom" / "session_extract" / "README.md",
    ):
        normalized_text = " ".join(document.read_text(encoding="utf-8").split())
        assert normalized_marker in normalized_text, (
            f"{document} must quote the shared snapshot-omission marker "
            "(whitespace-normalized)"
        )
    assert "0s" in rendered
    legend_lines = [
        line for line in rendered.splitlines()
        if line.startswith(("  Token cells:", "  Other cells:"))
    ]
    assert legend_lines
    assert all("observed calls" not in line for line in legend_lines)


def test_single_cumulative_snapshot_omitting_a_dimension_renders_unknown_not_zero(tmp_path):
    """F2: the latest-snapshot omission form also covers a one-snapshot thread."""
    glyph = stats._display_count(None)
    run_path = _write_jsonl(tmp_path / "one-snapshot.jsonl", [
        {"type": "thread.started", "thread_id": "thread-one"},
        {"type": "turn.completed", "usage": {"input_tokens": 7, "output_tokens": 3}},
    ])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )

    report = build_usage_report(family)
    thread = next(row for row in report["thread_totals"] if row["scope_id"] == "thread-one")
    assert thread["turns"] == 1
    assert thread["usage_records_observed"] == 1
    assert thread["tokens"]["thinking_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 1,
    }
    rendered = usage_report.render_usage_report(report)
    thread_line = next(
        line for line in rendered.splitlines() if line.startswith("  thread-one (")
    )
    assert thread_line == (
        f"  thread-one (?, 1 observed turn): input=7, cache-create={glyph} "
        "(latest snapshot omitted; 1 snapshot observed), "
        f"cache-read={glyph} (latest snapshot omitted; 1 snapshot observed), "
        f"output=3, thinking={glyph} (latest snapshot omitted; 1 snapshot observed)"
    )


def test_cumulative_token_text_keeps_the_no_records_guard_and_plain_counts():
    """NIT-1/NIT-2: the cumulative arm shares the guard and count formatting."""
    glyph = stats._display_count(None)
    assert usage_report._token_text(
        {"total": None, "recorded_total": 0, "missing_records": 0},
        0,
        cumulative=True,
    ) == glyph
    assert usage_report._token_text(
        {"total": None, "recorded_total": 0, "missing_records": 1},
        1000,
        cumulative=True,
    ) == f"{glyph} (latest snapshot omitted; 1000 snapshots observed)"


def test_cumulative_token_text_reads_the_published_total_field():
    """F2 property: a cumulative cell is unknown when its total is null or no
    record was observed; the shared no-records guard deliberately wins even when
    a stale total is supplied.
    """
    glyph = stats._display_count(None)
    cases = [
        # `_token_dimension` publishes total=None when observed == 0 or
        # missing_records > 0, and total == recorded_total when observed > 0
        # with no records missing. The list mixes valid producer states with
        # deliberately contradictory ones; only the contradictory combinations
        # are renderer-source-of-truth fixtures, proving the text follows the
        # published input rather than the accumulator's private gap count. Do
        # not normalise the contradictory cases.
        (
            {"total": None, "recorded_total": 5, "missing_records": 0},
            2,
            f"{glyph} (latest snapshot omitted; 2 snapshots observed)",
        ),
        (
            {"total": None, "recorded_total": 0, "missing_records": 1},
            1,
            f"{glyph} (latest snapshot omitted; 1 snapshot observed)",
        ),
        (
            {"total": 0, "recorded_total": 0, "missing_records": 0},
            3,
            "0",
        ),
        (
            {"total": 0, "recorded_total": 0, "missing_records": 2},
            3,
            "0",
        ),
        (
            {"total": 1234, "recorded_total": 1234, "missing_records": 0},
            3,
            "1,234",
        ),
        (
            {"total": 7, "recorded_total": 7, "missing_records": 4},
            3,
            "7",
        ),
        (
            {"total": 9, "recorded_total": 9, "missing_records": 0},
            0,
            glyph,
        ),
    ]
    for dimension, observed, expected in cases:
        assert usage_report._token_text(
            dimension, observed, cumulative=True,
        ) == expected


@given(
    total=st.one_of(st.none(), st.integers(min_value=0)),
    recorded_total=st.integers(min_value=0),
    missing_records=st.integers(min_value=0),
    observed=st.integers(min_value=0),
)
@settings(max_examples=50, deadline=None)
def test_cumulative_token_text_contract_over_total_and_observed(
    total, recorded_total, missing_records, observed,
):
    """Property: unknown iff the total is null or no record was observed.

    Stale `recorded_total` and `missing_records` bookkeeping must never leak
    into the cumulative arm, so a non-null total always renders as its value.
    """
    glyph = stats._display_count(None)
    rendered = usage_report._token_text(
        {
            "total": total,
            "recorded_total": recorded_total,
            "missing_records": missing_records,
        },
        observed,
        cumulative=True,
    )
    if observed == 0:
        assert rendered == glyph
    elif total is None:
        snapshots = "1 snapshot" if observed == 1 else f"{observed} snapshots"
        assert rendered == (
            f"{glyph} (latest snapshot omitted; {snapshots} observed)"
        )
    else:
        assert rendered == f"{total:,}"


def test_question_mark_legend_covers_nullable_compaction_token_counts(tmp_path):
    """F1: the ? legend must cover token counts, not only non-token values.

    A Claude compaction boundary whose compactMetadata omits preTokens and
    postTokens renders ?→? tokens, and an unmeasured parent context renders
    context=?. The legend printed in the same report must describe ? as a
    value the source did not report, covering token counts, and must not
    restrict it to non-token values.
    """
    source = _write_jsonl(tmp_path / "null-compaction.jsonl", [
        {
            "type": "system", "subtype": "compact_boundary", "uuid": "compact-null",
            "timestamp": "2026-12-10T00:00:00Z",
            "compactMetadata": {"trigger": "auto"},
        },
        _claude_call("2026-12-10T00:01:00Z", "model-null-compaction", _usage(10, 0, 0, 2)),
    ])
    primary = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=primary, members=(primary,),
    )

    report = build_usage_report(family)
    latest = report["last_compaction"]
    assert latest is not None
    assert latest["before_tokens"] is None
    assert latest["after_tokens"] is None
    rendered = usage_report.render_usage_report(report)
    assert "trigger=auto ?→? tokens" in rendered
    assert "context=?" in rendered
    other_legend = next(
        line for line in rendered.splitlines() if line.startswith("  Other cells:")
    )
    assert "token count" in other_legend
    assert "compaction token count" in other_legend
    assert "a non-token value the source did not report" not in other_legend
    assert "partial subtotal" in other_legend
    assert "complete total" in other_legend


def test_codex_exec_snapshots_without_thread_id_use_only_source_local_deltas(tmp_path):
    run_path = _write_jsonl(tmp_path / "unscoped-run.jsonl", [
        {"type": "thread.started", "thread_id": ""},
        {"type": "item.started", "item": {"type": "message"}},
        {"type": "turn.completed", "model": "model-a", "usage": {
            "input_tokens": 10, "output_tokens": 2,
        }},
        {"type": "turn.completed", "model": "model-a", "usage": {
            "input_tokens": 20, "output_tokens": 5,
        }},
    ])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )

    report = build_usage_report(family)
    run = next(row for row in report["sessions"] if row["id"] == "unscoped-run")
    assert run["turns"] == 2
    assert run["tokens"]["input_tokens"]["total"] == 20
    assert run["tokens"]["output_tokens"]["total"] == 5
    assert report["thread_totals"] == []
    assert any(
        note.endswith("may overcount when the same thread resumes in another file without a thread ID.")
        for note in report["estimates"]
    )


def test_codex_exec_with_no_usage_records_is_unknown_but_explicit_zero_is_measured(tmp_path):
    no_usage = _write_jsonl(tmp_path / "no-usage.jsonl", [
        {"type": "thread.started", "thread_id": "thread-empty"},
        {"type": "item.started", "item": {"type": "message"}},
    ])
    absent_turn = _write_jsonl(tmp_path / "absent-usage-turn.jsonl", [
        {"type": "thread.started", "thread_id": "thread-absent"},
        {"type": "turn.completed", "usage": None},
    ])
    zero_usage = _write_jsonl(tmp_path / "zero-usage.jsonl", [
        {"type": "thread.started", "thread_id": "thread-zero"},
        {"type": "turn.completed", "usage": {
            "input_tokens": 0, "cached_input_tokens": 0,
            "cache_write_input_tokens": 0, "output_tokens": 0,
            "reasoning_output_tokens": 0,
        }},
    ])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(no_usage, absent_turn, zero_usage),
    )

    report = build_usage_report(family)
    empty_row = next(row for row in report["sessions"] if row["id"] == "no-usage")
    absent_row = next(row for row in report["sessions"] if row["id"] == "absent-usage-turn")
    zero_row = next(row for row in report["sessions"] if row["id"] == "zero-usage")
    assert report["family"]["status"] == "complete"
    assert empty_row["usage_observed"] is False
    assert empty_row["usage_records_observed"] == 0
    assert empty_row["turns"] == 0
    assert empty_row["tokens"]["input_tokens"]["total"] is None
    assert empty_row["tokens"]["input_tokens"]["recorded_total"] == 0
    assert empty_row["thread_ids"] == ["thread-empty"]

    assert absent_row["usage_observed"] is False
    assert absent_row["usage_records_observed"] == 0
    assert absent_row["turns"] == 1
    assert absent_row["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 1,
    }
    assert absent_row["thread_ids"] == ["thread-absent"]
    absent_thread = next(
        item for item in report["thread_totals"] if item["scope_id"] == "thread-absent"
    )
    assert absent_thread["turns"] == 1
    assert absent_thread["usage_records_observed"] == 0
    assert absent_thread["tokens"]["input_tokens"]["total"] is None

    assert zero_row["usage_observed"] is True
    assert zero_row["usage_records_observed"] == 1
    assert zero_row["turns"] == 1
    assert zero_row["tokens"]["input_tokens"]["total"] == 0
    zero_thread = next(
        item for item in report["thread_totals"] if item["scope_id"] == "thread-zero"
    )
    assert zero_thread["usage_records_observed"] == 1
    assert zero_thread["tokens"]["input_tokens"]["total"] == 0
    no_usage_text = next(
        line for line in usage_report.render_usage_report(report).splitlines()
        if line.startswith("no-usage | ")
    )
    assert no_usage_text.split(" | ")[8] == stats._display_count(None)
    absent_text = next(
        line for line in usage_report.render_usage_report(report).splitlines()
        if line.startswith("absent-usage-turn | ")
    )
    assert absent_text.split(" | ")[8] == stats._display_count(None)
    rendered = usage_report.render_usage_report(report)
    assert "no_usage_recorded" in rendered
    assert "thread-absent (?, 1 observed turn): input=" in rendered
    assert report["family"]["issues"] == [{
        "code": "no_usage_recorded", "disposition": "informational",
        "path": str(no_usage),
        "detail": "source contains no recognized token-usage records; token totals are unknown",
    }, {
        "code": "no_usage_recorded", "disposition": "informational",
        "path": str(absent_turn),
        "detail": "source contains no recognized token-usage records; token totals are unknown",
    }]


def test_usage_report_text_distinguishes_partial_all_missing_and_no_observed_tokens(tmp_path):
    """N4: three token-dimension states must not collapse into one glyph.

    Zero observed usage records render the shared unknown glyph; a dimension
    every observed record omits renders that glyph plus the unknown-record
    count; a partially recorded dimension keeps its recorded subtotal and
    reports only the omitted count. The JSON keeps its three-field shape and
    numeric values, and both text renderers share one unknown glyph.
    """
    glyph = stats._display_count(None)

    def family_for(path: Path) -> SessionFamily:
        root = FamilyMember("claude", "root", path, "primary")
        return SessionFamily(
            client="claude", root_session_id="root", requested_path=path,
            primary=root, members=(root,),
        )

    def session_cells(report: dict) -> list[str]:
        row = next(
            line for line in usage_report.render_usage_report(report).splitlines()
            if line.startswith("root | ")
        )
        return row.split(" | ")

    partial_path = _write_jsonl(tmp_path / "partial.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-partial", {
            "input_tokens": 100, "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0, "output_tokens": 10,
            "output_tokens_details": {"thinking_tokens": 3},
        }),
        _claude_call("2026-12-10T00:01:00Z", "model-partial", {
            "input_tokens": 200, "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0, "output_tokens": 20,
            "output_tokens_details": {"thinking_tokens": 5},
        }),
        _claude_call("2026-12-10T00:02:00Z", "model-partial", {
            "input_tokens": 300, "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0, "output_tokens": 30,
        }),
    ])
    partial_report = build_usage_report(family_for(partial_path))
    partial_session = partial_report["sessions"][0]
    assert partial_session["usage_records_observed"] == 3
    assert partial_session["tokens"]["input_tokens"] == {
        "total": 600, "recorded_total": 600, "missing_records": 0,
    }
    assert partial_session["tokens"]["thinking_tokens"] == {
        "total": None, "recorded_total": 8, "missing_records": 1,
    }
    partial_cells = session_cells(partial_report)
    assert partial_cells[8] == "600"
    assert partial_cells[12] == "8 (1/3 unknown)"
    partial_text = usage_report.render_usage_report(partial_report)
    assert "thinking=8 (1/3 unknown)" in partial_text
    assert any(
        " | " not in line and glyph in line and "unknown" in line
        for line in partial_text.splitlines()
    ), "the text report must carry one legend for the unknown and partial forms"

    all_missing_path = _write_jsonl(tmp_path / "all-missing.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-missing", {
            "input_tokens": 100, "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0, "output_tokens": 10,
        }),
        _claude_call("2026-12-10T00:01:00Z", "model-missing", {
            "input_tokens": 100, "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0, "output_tokens": 10,
        }),
        _claude_call("2026-12-10T00:02:00Z", "model-missing", {
            "input_tokens": 100, "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0, "output_tokens": 10,
        }),
    ])
    all_missing_report = build_usage_report(family_for(all_missing_path))
    all_missing_session = all_missing_report["sessions"][0]
    assert all_missing_session["tokens"]["thinking_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 3,
    }
    all_missing_cells = session_cells(all_missing_report)
    assert all_missing_cells[8] == "300"
    assert all_missing_cells[12] == f"{glyph} (3 unknown)"

    no_usage_path = _write_jsonl(tmp_path / "no-usage.jsonl", [
        {
            "type": "user", "uuid": "operator-prompt",
            "timestamp": "2026-12-10T00:00:00Z",
            "message": {"role": "user", "content": "PRIVATE synthetic prompt"},
        },
    ])
    no_usage_report = build_usage_report(family_for(no_usage_path))
    no_usage_session = no_usage_report["sessions"][0]
    assert no_usage_session["usage_records_observed"] == 0
    assert no_usage_session["tokens"]["thinking_tokens"] == {
        "total": None, "recorded_total": 0, "missing_records": 0,
    }
    no_usage_cells = session_cells(no_usage_report)
    assert no_usage_cells[8] == glyph
    assert no_usage_cells[12] == glyph


def test_compaction_only_source_has_no_token_usage_not_no_records(tmp_path):
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    compaction_only = _write_jsonl(tmp_path / "compact-only.jsonl", [{
        "type": "system", "subtype": "compact_boundary",
        "timestamp": "2026-12-10T00:01:00Z",
        "compactMetadata": {"trigger": "auto", "preTokens": 90, "postTokens": 12},
    }])
    root = FamilyMember("claude", "root", root_path, "primary")
    compact_member = FamilyMember(
        "claude", "compact-only", compaction_only, "subagent", parent_id="root",
    )
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root, compact_member),
    )

    report = build_usage_report(family)
    run = next(row for row in report["sessions"] if row["id"] == "compact-only")
    assert run["usage_observed"] is False
    assert len(report["compactions"]) == 1
    assert report["family"]["issues"] == [{
        "code": "no_usage_recorded", "disposition": "informational",
        "path": str(compaction_only),
        "detail": "source contains no recognized token-usage records; token totals are unknown",
    }]


def test_runs_dir_does_not_ingest_unlinked_pool_files(tmp_path):
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    linked_name = "wanted-run.jsonl"
    linked_directory = tmp_path / "configured-runs"
    _write_jsonl(linked_directory / linked_name, [
        {"type": "thread.started", "thread_id": "wanted-thread"},
        {"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 1}},
    ])
    _write_jsonl(linked_directory / "unrelated.jsonl", [
        {"type": "step-start", "content": "PRIVATE unrelated transcript"},
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    missing = tmp_path / "project-runs" / linked_name
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(missing,),
        issues=(FamilyIssue("missing_run_log", missing, "synthetic missing ref", "partial"),),
    )

    report = build_usage_report(family, runs_dir=linked_directory)
    assert [row["id"] for row in report["sessions"]] == ["root", "wanted-run"]
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "run_source_relocated", "disposition": "partial",
        "path": str(missing),
        "detail": (
            f"resolved to {(linked_directory / linked_name).resolve()} by filename match only; "
            "source identity is unverified"
        ),
    }]
    assert all("unrelated" not in row["id"] for row in report["sessions"])


def test_configured_runs_dir_replaces_an_existing_derived_run_file(tmp_path):
    """The configured same-basename file wins when the derived sibling exists."""
    name = "run-A.jsonl"
    derived = _write_jsonl(tmp_path / "project-runs" / name, [
        {"type": "thread.started", "thread_id": "derived-thread"},
        {"type": "turn.completed", "usage": {"input_tokens": 11, "output_tokens": 2}},
    ])
    configured_runs = tmp_path / "controller-state" / "runs"
    configured = _write_jsonl(configured_runs / name, [
        {"type": "thread.started", "thread_id": "configured-thread"},
        {"type": "turn.completed", "usage": {
            "input_tokens": 30, "cached_input_tokens": 10,
            "cache_write_input_tokens": 5, "output_tokens": 7,
        }},
    ])
    _write_jsonl(configured_runs / "unrelated.jsonl", [
        {"type": "thread.started", "thread_id": "unrelated-thread"},
        {"type": "turn.completed", "usage": {"input_tokens": 999, "output_tokens": 99}},
    ])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(derived,),
    )

    report = build_usage_report(family, runs_dir=configured_runs)

    run = next(row for row in report["sessions"] if row["id"] == "run-A")
    assert run["source_path"] == str(configured.resolve())
    assert run["thread_ids"] == ["configured-thread"]
    assert run["tokens"]["input_tokens"]["total"] == 15
    assert run["tokens"]["output_tokens"]["total"] == 7
    assert run["turns"] == 1
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "run_source_relocated", "disposition": "partial",
        "path": str(derived),
        "detail": (
            f"resolved to {configured.resolve()} by filename match only; "
            "source identity is unverified"
        ),
    }]
    assert [row["id"] for row in report["sessions"]] == ["root", "run-A"]
    assert [thread["scope_id"] for thread in report["thread_totals"]] == [
        "configured-thread",
    ]


def test_pi_family_member_and_linked_run_stream_with_same_id_are_counted_once(tmp_path):
    stored = _write_jsonl(tmp_path / "stored-pi.jsonl", [
        {"type": "session", "version": 3, "id": "shared-pi", "cwd": "/tmp/synthetic"},
        {"type": "message", "message": {
            "role": "assistant", "model": "model-pi", "usage": {"input": 10, "output": 2},
        }},
    ])
    configured_runs = tmp_path / "configured-runs"
    _write_jsonl(configured_runs / "linked-pi.jsonl", [
        {"type": "session", "version": 3, "id": "shared-pi", "cwd": "/tmp/synthetic"},
        {"type": "message_end", "message": {
            "role": "assistant", "model": "model-pi", "usage": {"input": 999, "output": 99},
        }},
    ])
    missing = tmp_path / "project-runs" / "linked-pi.jsonl"
    primary = FamilyMember("pi", "shared-pi", stored, "primary")
    family = SessionFamily(
        client="pi", root_session_id="shared-pi", requested_path=stored,
        primary=primary, members=(primary,), run_logs=(missing,),
        issues=(FamilyIssue("missing_run_log", missing, "synthetic missing ref", "partial"),),
    )

    report = build_usage_report(family, runs_dir=configured_runs)
    assert report["family"]["status"] == "partial"
    assert [row["id"] for row in report["sessions"]] == ["shared-pi"]
    assert report["sessions"][0]["tokens"]["input_tokens"]["total"] == 10
    linked_path = configured_runs / "linked-pi.jsonl"
    assert report["family"]["issues"] == [{
        "code": "run_source_relocated", "disposition": "partial",
        "path": str(missing),
        "detail": (
            f"resolved to {linked_path.resolve()} "
            "by filename match only; source identity is unverified"
        ),
    }, {
        "code": "duplicate_run", "disposition": "partial",
        "path": str(linked_path),
        "detail": (
            f"duplicate pi run id shared-pi at {linked_path.resolve()} conflicts with the "
            f"same identity counted as a family member at {stored.resolve()}; "
            "coverage is incomplete"
        ),
    }]
    rendered = usage_report.render_usage_report(report)
    assert "Deduplicated sources:" not in rendered
    assert "Run source resolutions:" in rendered
    assert "Family coverage issues:" in rendered


def test_cumulative_usage_deltas_keep_missing_and_decreasing_dimensions_unknown():
    previous = UsageRecord(
        marker="turn-1", source_format="codex-exec", kind="call",
        scope="thread-cumulative", scope_id="thread-1", turn_count=1,
        input_tokens=100, cache_creation_tokens=None, cache_read_tokens=20,
        output_tokens=10, thinking_tokens=2,
    )
    current = UsageRecord(
        marker="turn-2", source_format="codex-exec", kind="call",
        scope="thread-cumulative", scope_id="thread-1", turn_count=1,
        input_tokens=120, cache_creation_tokens=6, cache_read_tokens=18,
        output_tokens=None, thinking_tokens=3,
    )

    delta = usage_report._cumulative_delta(current, previous)
    assert delta.input_tokens == 20
    assert delta.cache_creation_tokens is None
    assert delta.cache_read_tokens is None
    assert delta.output_tokens is None
    assert delta.thinking_tokens == 1
    assert delta.context_tokens is None


def test_thread_totals_preserve_latest_known_metadata():
    thread = usage_report._ThreadTotals("thread-1")
    thread.observe(UsageRecord(
        marker="first", source_format="codex-exec", kind="call",
        scope="thread-cumulative", scope_id="thread-1", turn_count=1,
        model="model-a", effort="high", timestamp="2026-12-10T00:00:00Z",
        input_tokens=10,
    ))
    thread.observe(UsageRecord(
        marker="second", source_format="codex-exec", kind="call",
        scope="thread-cumulative", scope_id="thread-1", turn_count=1,
        input_tokens=20,
    ))

    report = thread.to_dict()
    assert report["model"] == "model-a"
    assert report["effort"] == "high"
    assert report["last_timestamp"] == "2026-12-10T00:00:00Z"


def test_decreasing_and_missing_cumulative_dimensions_do_not_add_positive_usage(tmp_path):
    run_path = _write_jsonl(tmp_path / "decreasing.jsonl", [
        {"type": "thread.started", "thread_id": "thread-1"},
        {"type": "turn.completed", "usage": {
            "input_tokens": 20, "cached_input_tokens": 0,
            "cache_write_input_tokens": 0, "output_tokens": 10,
        }},
        {"type": "turn.completed", "usage": {
            "input_tokens": 10, "cached_input_tokens": 0,
            "cache_write_input_tokens": 0,
        }},
    ])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )

    report = build_usage_report(family)
    run = next(row for row in report["sessions"] if row["id"] == "decreasing")
    assert run["tokens"]["input_tokens"] == {
        "total": None, "recorded_total": 20, "missing_records": 1,
    }
    assert run["tokens"]["output_tokens"] == {
        "total": None, "recorded_total": 10, "missing_records": 1,
    }
    assert report["thread_totals"][0]["tokens"]["input_tokens"]["total"] == 10
    assert report["thread_totals"][0]["tokens"]["output_tokens"]["total"] is None


def test_bad_member_stream_keeps_prior_rows_and_reports_indeterminate_source(monkeypatch, tmp_path):
    root_path = tmp_path / "root.jsonl"
    child_path = tmp_path / "child.jsonl"
    root = FamilyMember("claude", "root", root_path, "primary")
    child = FamilyMember("claude", "child", child_path, "subagent", parent_id="root")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root, child),
    )

    def records(path, source_format, *, session_id=None, on_malformed_line=None):
        yield UsageRecord(
            marker="first", source_format=source_format, kind="call",
            assistant_call=True, usage_payload_observed=source_format == "claude-code",
            message_id="first-message", model="model-a", input_tokens=1,
            cache_creation_tokens=0, cache_read_tokens=0, output_tokens=1,
        )
        if path == root_path:
            raise OSError("synthetic unreadable tail")

    monkeypatch.setattr(usage_report, "iter_usage_records", records)
    report = build_usage_report(family)

    assert report["family"]["status"] == "indeterminate"
    assert [row["id"] for row in report["sessions"]] == ["root", "child"]
    assert sum(row["assistant_calls"] for row in report["sessions"]) == 2
    assert report["family"]["issues"] == [{
        "code": "unreadable_session", "disposition": "indeterminate",
        "path": str(root_path),
        "detail": "OSError: synthetic unreadable tail; after 1 normalized source record",
    }]


def test_run_issues_keep_safe_path_details_and_duplicate_sources_are_reported(
    tmp_path,
):
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    unsupported = _write_jsonl(tmp_path / "open-code-run.jsonl", [
        {"type": "step-start", "content": "PRIVATE EVENT BODY"},
    ])
    claude_run = _write_jsonl(tmp_path / "claude-run.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    stored_pi = _write_jsonl(tmp_path / "stored-pi.jsonl", [
        {"type": "session", "version": 3, "id": "stored", "cwd": "/tmp/synthetic"},
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,),
        run_logs=(unsupported, unsupported, unsupported, claude_run, stored_pi),
    )
    report = build_usage_report(family)

    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [
        {
            "code": "unsupported_run_log", "disposition": "partial",
            "path": str(unsupported), "detail": "no supported usage adapter matched",
        },
        {
            "code": "duplicate_run", "disposition": "informational",
            "path": str(unsupported),
            "detail": "run source was resolved from more than one family reference",
        },
        {
            "code": "unsupported_run_log", "disposition": "partial",
            "path": str(stored_pi), "detail": "no supported usage adapter matched",
        },
    ]
    assert any(row["id"] == "synthetic-session" for row in report["sessions"])
    rendered = usage_report.render_usage_report(report)
    assert str(unsupported) in rendered
    assert str(stored_pi) in rendered
    assert "PRIVATE EVENT BODY" not in rendered


def test_runs_dir_resolves_controller_launches_from_the_configured_run_location(tmp_path):
    from nyxloom.session_extract import agentcomms

    project = tmp_path / "project"
    launcher = project / "scripts" / "controller" / "codex-impl.sh"
    launcher.parent.mkdir(parents=True)
    launcher.touch()
    reference = agentcomms.launch_run_reference(
        f"bash {launcher} /tmp/brief.md resumed-run", str(project),
    )
    assert reference == (
        "resumed-run", project / "scripts" / "controller" / "runs" / "resumed-run.jsonl",
    )
    derived_path = reference[1]
    configured_runs = tmp_path / "controller-state" / "runs"
    run_path = _write_jsonl(configured_runs / "resumed-run.jsonl", [
        {"type": "thread.started", "thread_id": "thread-resumed"},
        {"type": "turn.completed", "usage": {
            "input_tokens": 30, "cached_input_tokens": 10,
            "output_tokens": 4,
        }},
    ])
    _write_jsonl(configured_runs / "unrelated.jsonl", [
        {"type": "step-start", "content": "PRIVATE unrelated transcript"},
    ])
    assert run_path != derived_path

    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(),
        issues=(FamilyIssue(
            "missing_run_log", derived_path,
            "controller launch 'resumed-run' names a run log that is not present",
            "partial",
        ),),
    )

    report = build_usage_report(family, runs_dir=configured_runs)
    assert report["family"]["status"] == "partial"
    run = next(row for row in report["sessions"] if row["role"] == "codex-run")
    assert run["id"] == "resumed-run"
    assert run["turns"] == 1
    assert len(report["sessions"]) == 2
    assert report["family"]["issues"] == [{
        "code": "run_source_relocated", "disposition": "partial",
        "path": str(derived_path),
        "detail": (
            f"resolved to {run_path.resolve()} by filename match only; "
            "source identity is unverified"
        ),
    }]


def test_relative_runs_dir_issue_paths_match_resolved_session_sources(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    relative_runs_dir = Path("controller-state") / "runs"
    run_path = _write_jsonl(tmp_path / relative_runs_dir / "resumed-run.jsonl", [
        {"type": "thread.started", "thread_id": "thread-resumed"},
        {"type": "turn.completed", "usage": {
            "input_tokens": 30, "cached_input_tokens": 10,
            "output_tokens": 4,
        }},
    ])
    with run_path.open("a", encoding="utf-8") as stream:
        stream.write("not-json\n")

    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    missing_reference = tmp_path / "project-runs" / "resumed-run.jsonl"
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,),
        issues=(FamilyIssue(
            "missing_run_log", missing_reference,
            "controller launch names a missing run log", "partial",
        ),),
    )

    report = build_usage_report(family, runs_dir=relative_runs_dir)

    run = next(row for row in report["sessions"] if row["role"] == "codex-run")
    malformed = next(
        issue for issue in report["family"]["issues"]
        if issue["code"] == "malformed_source_record"
    )
    assert report["family"]["status"] == "partial"
    assert run["source_path"] == str(run_path.resolve())
    assert malformed["path"] == run["source_path"]


def test_unmatched_runs_dir_keeps_unlisted_missing_reference_partial(tmp_path):
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    runs_dir = tmp_path / "configured-runs"
    runs_dir.mkdir()
    missing = tmp_path / "project-runs" / "not-present.jsonl"
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,),
        issues=(FamilyIssue("missing_run_log", missing, "synthetic missing ref", "partial"),),
    )

    report = build_usage_report(family, runs_dir=runs_dir)
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "missing_run_log", "disposition": "partial",
        "path": str(missing), "detail": "synthetic missing ref",
    }]


@pytest.mark.parametrize("reference_surface", ["run_logs", "missing_run_log_issue"])
def test_broken_symlink_relocation_keys_on_the_resolved_target_name(
    tmp_path, reference_surface,
):
    """N1: a broken run-log symlink relocates by its resolved basename.

    ``runs_dir_by_name`` is keyed by the name present in ``--runs-dir`` while
    the membership set is keyed by ``Path.resolve``. A broken symlink makes
    those keys differ: the ``run_logs`` branch raised ``KeyError`` and the
    issue-only branch silently dropped the linked run while the family stayed
    complete. Both surfaces must read the relocated run and disclose it as
    partial coverage because the source identity is unverified.
    """
    runs_dir = tmp_path / "configured-runs"
    relocated = _write_jsonl(runs_dir / "run-B.jsonl", [
        {"type": "thread.started", "thread_id": "thread-run-b"},
        {"type": "turn.completed", "usage": {
            "input_tokens": 30, "cached_input_tokens": 10,
            "output_tokens": 4,
        }},
    ])
    absent_target = tmp_path / "old" / "run-B.jsonl"
    alias = tmp_path / "project-runs" / "run-A.jsonl"
    alias.parent.mkdir(parents=True)
    alias.symlink_to(absent_target)
    assert alias.is_symlink() and not absent_target.exists()

    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    missing = FamilyIssue(
        "missing_run_log", alias,
        "controller launch names a run log that is not present", "partial",
    )
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,),
        run_logs=(alias,) if reference_surface == "run_logs" else (),
        issues=(missing,),
    )

    report = build_usage_report(family, runs_dir=runs_dir)

    assert [row["id"] for row in report["sessions"]] == ["root", "run-B"]
    run = next(row for row in report["sessions"] if row["id"] == "run-B")
    assert run["role"] == "codex-run"
    assert run["source_format"] == "codex-exec"
    assert run["usage_records_observed"] == 1
    assert run["turns"] == 1
    assert run["tokens"]["output_tokens"]["total"] == 4
    assert run["source_path"] == str(relocated.resolve())
    relocation_issues = [
        issue for issue in report["family"]["issues"]
        if issue["code"] == "run_source_relocated"
    ]
    assert [issue["path"] for issue in relocation_issues] == [str(alias)]
    assert [issue["disposition"] for issue in relocation_issues] == ["partial"]
    assert not [
        issue for issue in report["family"]["issues"]
        if issue["code"] == "missing_run_log"
    ]
    assert report["family"]["status"] == "partial"


def test_run_id_read_failure_is_reported_without_aborting_family(monkeypatch, tmp_path):
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    run_path = _write_jsonl(tmp_path / "codex-rollout.jsonl", [
        {"type": "session_meta", "payload": {"id": "run-1", "cli_version": "0.154.0"}},
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )

    from nyxloom.session_extract.adapters import codex

    def fail(_path):
        raise OSError("synthetic metadata read failure")

    monkeypatch.setattr(codex, "_first_session_meta", fail)
    report = build_usage_report(family)
    assert report["family"]["status"] == "indeterminate"
    assert len(report["sessions"]) == 1
    assert report["family"]["issues"] == [{
        "code": "unreadable_run_log", "disposition": "indeterminate",
        "path": str(run_path), "detail": "OSError: synthetic metadata read failure",
    }]


def test_missing_nonregular_and_member_overlap_runs_are_reported(tmp_path):
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    nonregular = tmp_path / "directory.jsonl"
    nonregular.mkdir()
    missing = tmp_path / "missing.jsonl"
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(missing, nonregular, root_path),
    )
    report = build_usage_report(family)
    assert [issue["code"] for issue in report["family"]["issues"]] == [
        "missing_run_log", "unsupported_run_log", "duplicate_run",
    ]
    assert "does not exist" in report["family"]["issues"][0]["detail"]
    assert "not a regular file" in report["family"]["issues"][1]["detail"]
    assert "already counted" in report["family"]["issues"][2]["detail"]


def test_run_stat_and_open_failures_are_indeterminate(monkeypatch, tmp_path):
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    stat_path = _write_jsonl(tmp_path / "stat.jsonl", [
        {"type": "thread.started", "thread_id": "stat-run"},
    ])
    open_path = _write_jsonl(tmp_path / "open.jsonl", [
        {"type": "thread.started", "thread_id": "open-run"},
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(stat_path, open_path),
    )

    original_stat = Path.stat
    original_open = Path.open

    def fail_stat(path, *args, **kwargs):
        if path == stat_path:
            raise PermissionError("synthetic stat failure")
        return original_stat(path, *args, **kwargs)

    def fail_open(path, *args, **kwargs):
        if path == open_path:
            raise PermissionError("synthetic open failure")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_stat)
    monkeypatch.setattr(Path, "open", fail_open)
    report = build_usage_report(family)
    assert report["family"]["status"] == "indeterminate"
    assert report["family"]["issues"] == [
        {
            "code": "unreadable_run_log", "disposition": "indeterminate",
            "path": str(stat_path), "detail": "PermissionError: synthetic stat failure",
        },
        {
            "code": "unreadable_run_log", "disposition": "indeterminate",
            "path": str(open_path), "detail": "PermissionError: synthetic open failure",
        },
    ]


def test_unreadable_adapter_probe_is_indeterminate_not_unsupported(monkeypatch, tmp_path):
    from nyxloom.session_extract.adapters import claude_code

    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    run_path = _write_jsonl(tmp_path / "run.jsonl", [
        {"type": "step-start", "content": "fixture"},
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )
    original_open = Path.open
    binary_run_opens = 0
    original_metadata = claude_code.session_metadata

    def fail_claude_probe(path):
        if path == run_path:
            raise PermissionError("synthetic adapter sniff failure")
        return original_metadata(path)

    def fail_detection_reprobe(path, mode="r", *args, **kwargs):
        nonlocal binary_run_opens
        if path == run_path and mode == "rb":
            binary_run_opens += 1
            if binary_run_opens == 2:
                raise PermissionError("synthetic detection read failure")
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(claude_code, "session_metadata", fail_claude_probe)
    monkeypatch.setattr(Path, "open", fail_detection_reprobe)
    report = build_usage_report(family)
    assert report["family"]["status"] == "indeterminate"
    assert report["family"]["issues"] == [{
        "code": "unreadable_run_log", "disposition": "indeterminate",
        "path": str(run_path),
        "detail": "PermissionError: synthetic detection read failure",
    }]


def test_codex_exec_resumed_thread_files_remain_distinct_runs(tmp_path):
    first = _write_jsonl(tmp_path / "first.jsonl", [
        {"type": "thread.started", "thread_id": "same-run"},
    ])
    second = _write_jsonl(tmp_path / "second.jsonl", [
        {"type": "thread.started", "thread_id": "same-run"},
    ])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(first, first, second),
    )
    report = build_usage_report(family)
    assert [row["id"] for row in report["sessions"]] == ["root", "first", "second"]
    assert report["family"]["status"] == "complete"
    assert report["family"]["issues"] == [{
        "code": "no_usage_recorded", "disposition": "informational",
        "path": str(first),
        "detail": "source contains no recognized token-usage records; token totals are unknown",
    }, {
        "code": "duplicate_run", "disposition": "informational",
        "path": str(first),
        "detail": "run source was resolved from more than one family reference",
    }, {
        "code": "no_usage_recorded", "disposition": "informational",
        "path": str(second),
        "detail": "source contains no recognized token-usage records; token totals are unknown",
    }]


def test_duplicate_codex_rollout_identity_at_distinct_paths_is_partial(tmp_path):
    metadata = {"type": "session_meta", "payload": {
        "id": "shared-rollout", "cli_version": "0.154.0",
    }}
    first = _write_jsonl(tmp_path / "first-rollout.jsonl", [metadata])
    second = _write_jsonl(tmp_path / "second-rollout.jsonl", [metadata])
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(first, second),
    )

    report = build_usage_report(family)
    assert [row["id"] for row in report["sessions"]] == ["root", "shared-rollout"]
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "no_usage_recorded", "disposition": "informational",
        "path": str(first),
        "detail": "source contains no recognized token-usage records; token totals are unknown",
    }, {
        "code": "duplicate_run", "disposition": "partial",
        "path": str(second),
        "detail": (
            f"duplicate codex run id shared-rollout at {second.resolve()} conflicts with "
            f"the same identity at {first.resolve()}; coverage is incomplete"
        ),
    }]


def test_adapter_io_failure_is_indeterminate_not_unsupported(monkeypatch, tmp_path):
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    run_path = _write_jsonl(tmp_path / "pi-run.jsonl", [
        {"type": "session", "version": 3, "id": "pi-run", "cwd": "/tmp/synthetic"},
        {"type": "message_end", "message": {"role": "assistant", "usage": {}}},
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )

    from nyxloom.session_extract.adapters import pi

    def fail(_path):
        raise OSError("synthetic Pi format scan failure")

    monkeypatch.setattr(pi, "classify_source_kind", fail)
    report = build_usage_report(family)
    assert report["family"]["status"] == "indeterminate"
    assert report["family"]["issues"] == [{
        "code": "unreadable_run_log", "disposition": "indeterminate",
        "path": str(run_path), "detail": "OSError: synthetic Pi format scan failure",
    }]


def test_run_iterator_value_error_is_a_partial_issue(monkeypatch, tmp_path):
    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    run_path = _write_jsonl(tmp_path / "codex-exec.jsonl", [
        {"type": "thread.started", "thread_id": "run-1"},
    ])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )

    original_iter = usage_report.iter_usage_records

    def fail_run(path, source_format, *, session_id=None, on_malformed_line=None):
        if path == run_path:
            raise ValueError("synthetic unsupported run shape")
        yield from original_iter(
            path, source_format, session_id=session_id,
            on_malformed_line=on_malformed_line,
        )

    monkeypatch.setattr(usage_report, "iter_usage_records", fail_run)
    report = build_usage_report(family)
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "unsupported_run_log", "disposition": "partial",
        "path": str(run_path),
        "detail": (
            "ValueError: synthetic unsupported run shape; after 0 normalized source records"
        ),
    }]


def test_parent_compaction_without_source_count_carries_estimated_context(monkeypatch, tmp_path):
    source = tmp_path / "root.jsonl"
    primary = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=primary, members=(primary,),
    )
    non_assistant = UsageRecord(
        marker="no-usage", source_format="claude-code", kind="call",
        assistant_call=False,
    )
    call = UsageRecord(
        marker="call", source_format="claude-code", kind="call", assistant_call=True,
        usage_payload_observed=True,
        message_id="call-message",
        timestamp="2026-12-10T00:00:00Z", model="model-a", effort="high", input_tokens=8,
        cache_creation_tokens=1, cache_read_tokens=2, output_tokens=3,
    )
    other_call = UsageRecord(
        marker="call-2", source_format="claude-code", kind="call", assistant_call=True,
        usage_payload_observed=True,
        message_id="other-call-message",
        timestamp="2026-12-10T00:00:01Z", model="model-b", effort="medium", input_tokens=5,
        cache_creation_tokens=0, cache_read_tokens=0, output_tokens=1,
    )
    compact = UsageRecord(
        marker="compact", source_format="claude-code", kind="compaction",
        timestamp="2026-12-10T00:01:00Z",
    )

    monkeypatch.setattr(
        usage_report, "iter_usage_records",
        lambda *_args, **_kwargs: iter((non_assistant, call, other_call, compact)),
    )
    report = build_usage_report(family, every=1)
    point = next(
        item for item in report["parent_context_growth"]["points"]
        if item["kind"] == "compaction"
    )
    assert point == {
        "call": 2, "timestamp": "2026-12-10T00:01:00Z", "context_tokens": 5,
        "after_tokens": None, "after_estimated": False,
        "kind": "compaction", "estimated": True,
    }
    assert report["compactions"][0]["context_estimated"] is True
    assert report["sessions"][0]["model"] == "mixed"
    assert report["sessions"][0]["effort"] == "mixed"


def test_extract_usage_cli_reports_location_errors(monkeypatch, capsys):
    from nyxloom.session_extract.locate import LocateError

    def fail(*_args, **_kwargs):
        raise LocateError("synthetic unresolved session")

    monkeypatch.setattr(locate, "resolve_session_family", fail)
    result = harness_main(["extract-usage", "missing-session", "--format", "pi"])
    captured = capsys.readouterr()
    assert result == 1
    assert captured.out == ""
    assert captured.err == "error: synthetic unresolved session\n"


def test_run_id_fallbacks_do_not_hide_adapter_read_errors(monkeypatch, tmp_path):
    from nyxloom.session_extract.adapters import codex, pi

    claude_no_id = _write_jsonl(tmp_path / "claude-no-id.jsonl", [{
        "type": "metadata", "sessionId": 42, "parentUuid": None,
    }])
    claude_no_metadata = _write_jsonl(tmp_path / "claude-no-metadata.jsonl", [{
        "type": "metadata",
    }])
    assert usage_report._run_id(claude_no_id, "claude-code") == "claude-no-id"
    assert usage_report._run_id(claude_no_metadata, "claude-code") == "claude-no-metadata"

    pi_path = tmp_path / "pi-run.jsonl"

    def fail_header(_path):
        raise OSError("synthetic Pi header error")

    monkeypatch.setattr(pi, "session_header", fail_header)
    assert usage_report._run_id(pi_path, "pi") == "pi-run"

    monkeypatch.setattr(codex, "_first_session_meta", lambda _path: {
        "session_id": "fallback-codex-id",
    })
    assert usage_report._run_id(tmp_path / "rollout.jsonl", "codex") == "fallback-codex-id"
    monkeypatch.setattr(codex, "_first_session_meta", lambda _path: {"id": 7})
    assert usage_report._run_id(tmp_path / "rollout.jsonl", "codex") == "rollout"
    monkeypatch.setattr(codex, "_first_session_meta", lambda _path: None)
    assert usage_report._run_id(tmp_path / "missing-meta.jsonl", "codex") == "missing-meta"

    exec_path = _write_jsonl(tmp_path / "empty-thread.jsonl", [
        {"type": "item.started"}, {"type": "thread.started", "thread_id": ""},
    ])
    assert usage_report._run_id(exec_path, "codex-exec") == "empty-thread"
    assert usage_report._run_id(tmp_path / "plain.jsonl", "unknown") == "plain"


def test_claude_linked_run_is_supported_and_deduplicated_by_session_id(tmp_path):
    root_record = _claude_call(
        "2026-12-10T00:00:00Z", "model-root", _usage(1, 0, 0, 1),
    )
    root_record["sessionId"] = "root-session"
    root_path = _write_jsonl(tmp_path / "root.jsonl", [root_record])
    linked_record = _claude_call(
        "2026-12-10T00:01:00Z", "model-linked", _usage(2, 0, 0, 1),
    )
    linked_record["sessionId"] = "linked-session"
    first_link = _write_jsonl(tmp_path / "linked-one.jsonl", [linked_record])
    second_link = _write_jsonl(tmp_path / "linked-two.jsonl", [linked_record])
    root = FamilyMember("claude", "root-session", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root-session", requested_path=root_path,
        primary=root, members=(root,), run_logs=(first_link, second_link),
    )

    report = build_usage_report(family)
    linked = next(row for row in report["sessions"] if row["id"] == "linked-session")
    assert linked["source_format"] == "claude-code"
    assert linked["tokens"]["input_tokens"]["total"] == 2
    assert report["family"]["status"] == "partial"
    assert [issue["code"] for issue in report["family"]["issues"]] == ["duplicate_run"]
    assert report["family"]["issues"][0]["disposition"] == "partial"
    assert "duplicate claude-code run id linked-session" in report["family"]["issues"][0]["detail"]
    assert str(first_link.resolve()) in report["family"]["issues"][0]["detail"]


def test_ambiguous_linked_run_detection_is_partial_with_specific_issue(monkeypatch, tmp_path):
    from nyxloom.session_extract import adapters

    root_path = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    run_path = _write_jsonl(tmp_path / "ambiguous.jsonl", [{"synthetic": True}])
    root = FamilyMember("claude", "root", root_path, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=root_path,
        primary=root, members=(root,), run_logs=(run_path,),
    )
    monkeypatch.setattr(adapters, "ADAPTERS", [
        SimpleNamespace(name="fixture-a", sniff=lambda _path: True),
        SimpleNamespace(name="fixture-b", sniff=lambda _path: True),
    ])

    report = build_usage_report(family)
    assert report["family"]["status"] == "partial"
    assert report["family"]["issues"] == [{
        "code": "unsupported_run_log", "disposition": "partial",
        "path": str(run_path),
        "detail": "ambiguous usage source: "
                  f"{run_path} matches more than one known format (fixture-a, fixture-b)",
    }]


def test_ambiguous_detect_suggests_format_but_linked_report_does_not(monkeypatch, tmp_path):
    from nyxloom.session_extract import adapters

    run_path = _write_jsonl(tmp_path / "ambiguous.jsonl", [{"synthetic": True}])
    monkeypatch.setattr(adapters, "ADAPTERS", [
        SimpleNamespace(name="fixture-a", sniff=lambda _path: True),
        SimpleNamespace(name="fixture-b", sniff=lambda _path: True),
    ])
    with pytest.raises(adapters.DetectionError, match="pass --format explicitly"):
        adapters.detect(run_path)
    # A linked run is autodetected independently; the root's --format does
    # not choose a parser for this path.
    with pytest.raises(usage_report._AmbiguousUsageSource) as caught:
        usage_report._run_format(run_path)
    assert "pass --format explicitly" not in str(caught.value)


def test_run_format_rejects_detected_but_unsupported_usage_adapter(monkeypatch, tmp_path):
    from nyxloom.session_extract import adapters

    monkeypatch.setattr(
        adapters, "detect", lambda _path: SimpleNamespace(name="opencode"),
    )
    assert usage_report._run_format(tmp_path / "open-code-run.jsonl") is None


def test_totals_do_not_treat_identity_metadata_as_token_usage():
    totals = usage_report._Totals()
    totals.add(UsageRecord(
        marker="thread", source_format="codex-exec", kind="metadata",
        scope_id="thread-safe-id",
    ))

    assert totals.to_dict()["usage_observed"] is False
    assert totals.to_dict()["usage_records_observed"] == 0


def test_claude_assistant_call_without_usage_flag_is_not_observed():
    call = UsageRecord(
        marker="call", source_format="claude-code", kind="call",
        assistant_call=True,
    )

    assert call.usage_payload_observed is None
    assert call.has_token_usage_observation is False
    totals = usage_report._Totals()
    totals.add(call)
    result = totals.to_dict()
    assert result["assistant_calls"] == 1
    assert result["usage_records_observed"] == 0
    assert result["usage_observed"] is False


def test_run_directory_must_exist_as_a_directory(tmp_path):
    source = _write_jsonl(tmp_path / "root.jsonl", [
        _claude_call("2026-12-10T00:00:00Z", "model-a", _usage(1, 0, 0, 1)),
    ])
    member = FamilyMember("claude", "root", source, "primary")
    family = SessionFamily(
        client="claude", root_session_id="root", requested_path=source,
        primary=member, members=(member,),
    )
    missing = tmp_path / "missing-runs"
    report = build_usage_report(family, runs_dir=missing)

    assert report["family"]["status"] == "indeterminate"
    assert report["sessions"][0]["assistant_calls"] == 1
    assert report["family"]["issues"] == [{
        "code": "runs_dir_unavailable", "disposition": "indeterminate",
        "path": str(missing),
        "detail": f"ValueError: runs directory is not a directory: {missing}",
    }]
