"""Behavioral contract for content-free session-family usage reports."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from nyxloom.cli_harness import main as harness_main
from nyxloom.session_extract import locate, stats, usage_report
from nyxloom.session_extract.locate import FamilyMember, SessionFamily
from nyxloom.session_extract.usage_records import (
    UsageRecord,
    codex_usage_record,
    iter_usage_records,
)
from nyxloom.session_extract.usage_report import build_usage_report


def _write_jsonl(path: Path, records: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    return path


def _claude_call(ts: str, model: str, usage: dict, *, effort: str = "high") -> dict:
    return {
        "type": "assistant",
        "uuid": f"call-{ts[-9:-1]}-{model}",
        "timestamp": ts,
        "effort": effort,
        "message": {
            "role": "assistant",
            "model": model,
            "usage": usage,
            "content": [{"type": "text", "text": "PRIVATE TRANSCRIPT CONTENT"}],
        },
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
            "trigger": "auto", "preTokens": 160, "postTokens": 40,
            "result": {"summary": "PRIVATE COMPACTION CONTENT"},
        },
    ])
    family = SessionFamily(
        client="claude",
        root_session_id="root-session",
        requested_path=root,
        primary=root_member,
        members=tuple(members),
    )
    return family, runs_dir


def test_family_usage_summarizes_sessions_compactions_curve_and_model_day_totals(tmp_path):
    family, runs_dir = _family(tmp_path)
    report = build_usage_report(family, runs_dir=runs_dir, every=2)

    assert report["family"] == {
        "client": "claude",
        "root_session_id": "root-session",
        "status": "complete",
        "session_count": 5,
        "subagent_count": 3,
        "controller_run_count": 1,
        "codex_run_count": 0,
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

    run = next(row for row in report["sessions"] if row["role"] == "controller-run")
    assert run["id"] == "pi-controller-run-01"
    assert run["model"] == "gpt-6-sol"
    assert run["tokens"]["cache_read_tokens"]["total"] == 60
    assert run["recorded_cost_dimensions"]["unit"] == "unspecified"
    assert run["recorded_cost_dimensions"]["totals"]["total"] == 0.16
    assert run["recorded_cost_dimensions"]["calls_reporting_by_dimension"]["total"] == 1

    assert len(report["compactions"]) == 3
    assert report["compactions"][1]["since_previous_seconds"] == 120
    assert report["compactions"][2]["since_previous_seconds"] == 300
    assert report["last_compaction"]["timestamp"] == "2026-12-10T00:08:00.000Z"
    points = report["parent_context_growth"]["points"]
    assert [point["kind"] for point in points] == ["compaction", "sample", "compaction", "final"]
    assert points[1]["call"] == 2 and points[1]["context_tokens"] == 230

    model_totals = {item["model"]: item for item in report["totals"]["by_model"]}
    assert model_totals["claude-sonnet-5"]["assistant_calls"] == 4
    assert model_totals["gpt-6-sol"]["assistant_calls"] == 1
    assert report["totals"]["by_day"][0]["day"] == "2026-12-10"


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


def test_shared_usage_projection_matches_extract_report_and_jsonl_metrics(tmp_path):
    first = _claude_call(
        "2026-12-10T00:00:01.000Z", "claude-opus-5", _usage(12, 3, 5, 7),
    )
    first["uuid"] = "usage-1"
    first["message"]["content"] = [{
        "type": "tool_use", "name": "read", "input": {"file_path": "/tmp/a"},
    }]
    invalid_time = _claude_call(
        "not-a-timestamp", "claude-opus-5", _usage(1, 0, 0, 1),
    )
    invalid_time["uuid"] = "usage-invalid-time"
    invalid_time["message"]["content"] = [{
        "type": "tool_use", "name": "write", "input": {"file_path": "/tmp/b"},
    }]
    last = _claude_call(
        "2026-12-10T00:00:02.000Z", "claude-opus-5", _usage(2, 0, 0, 1),
    )
    last["uuid"] = "usage-2"
    last["message"]["content"] = [{
        "type": "tool_use", "name": "edit", "input": {"file_path": "/tmp/c"},
    }]
    path = _write_jsonl(tmp_path / "claude.jsonl", [first, invalid_time, last])
    report_row = next(row for row in stats.build_call_rows(path) if row.marker == "usage-1")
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


def test_usage_reader_yields_before_consuming_later_records(monkeypatch, tmp_path):
    from nyxloom.session_extract import usage_records

    def records(_path):
        yield 0, {
            "type": "assistant", "uuid": "first", "timestamp": "2026-12-10T00:00:00.000Z",
            "message": {"role": "assistant", "usage": _usage(1, 0, 0, 1)},
        }
        raise AssertionError("the streaming reader consumed the next transcript record")

    monkeypatch.setattr(usage_records, "iter_jsonl_records", records)
    first = next(iter_usage_records(tmp_path / "unused.jsonl", "claude-code"))
    assert first.marker == "first"
    assert first.context_tokens == 1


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

    def records(_path, source_format, *, session_id=None):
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
    assert usage.input_tokens is None
    assert usage.cache_creation_tokens is None
    assert usage.cache_read_tokens is None
