"""Behavioral witnesses for the shared content-free usage projections."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from nyxloom.session_extract import usage_records as records


def _write_jsonl(path: Path, values: list[object]) -> Path:
    path.write_text("".join(json.dumps(value) + "\n" for value in values), encoding="utf-8")
    return path


def _codex_token_count(usage: dict) -> dict:
    return {
        "type": "event_msg",
        "timestamp": "2026-12-10T00:00:00Z",
        "payload": {"type": "token_count", "info": {"last_token_usage": usage}},
    }


def _claude_call_record(
    marker: str, message_id: str, *, sidechain: bool,
    input_tokens: int, output_tokens: int,
) -> dict:
    return {
        "type": "assistant",
        "uuid": marker,
        "isSidechain": sidechain,
        "timestamp": "2026-12-10T00:00:00Z",
        "message": {
            "id": message_id,
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        },
    }


def test_scalar_projection_and_claude_shapes_keep_only_safe_usage_fields():
    assert records._text("model-a") == "model-a"
    assert records._text("") is None
    assert records._text(2) is None
    assert records._trigger("auto-1") == "auto-1"
    assert records._trigger("not a trigger") is None
    assert records._count(0) == 0
    assert records._count(True) is None
    assert records._count(-1) is None
    assert records._count("2") is None
    assert records._cost(0) == 0.0
    assert records._cost(2) == 2.0
    assert records._cost(True) is None
    assert records._cost("2") is None
    assert records._cost(-1) is None
    assert records._cost(float("inf")) is None
    assert records._cost(10**10000) is None

    assert records.claude_compaction_metadata({"type": "assistant"}) is None
    assert records.claude_compaction_metadata({"type": "system", "subtype": "other"}) is None
    assert records.claude_compaction_metadata({
        "type": "system", "subtype": "compact_boundary", "compactMetadata": {},
    }) is None
    assert records.claude_usage_record({
        "type": "system", "subtype": "compact_boundary",
    }, marker="missing-metadata") is None
    compact = records.claude_compaction_metadata({
        "type": "system", "subtype": "compact_boundary", "timestamp": "t",
        "compactMetadata": {
            "trigger": "bad trigger", "preTokens": True, "postTokens": 12,
            "durationMs": -1,
        },
    })
    assert compact == {"trigger": None, "pre_tokens": None, "post_tokens": 12, "duration_ms": None}
    boundary = records.claude_usage_record({
        "type": "system", "subtype": "compact_boundary", "timestamp": "t",
        "compactMetadata": {"trigger": "auto", "preTokens": 40},
    }, marker="boundary")
    assert boundary is not None and boundary.kind == "compaction"
    assert boundary.compact_pre_tokens == 40
    assert records.claude_usage_record({"type": "user"}, marker="user") is None

    call = records.claude_usage_record({
        "type": "assistant", "timestamp": "2026-12-10T00:00:00Z", "effort": "high",
        "message": {
            "id": "message-a", "model": "model-a", "usage": {
                "input_tokens": 5, "cache_creation_input_tokens": 2,
                "cache_read_input_tokens": 3, "output_tokens": 4,
                "cache_creation": {"ephemeral_1h_input_tokens": 1,
                                   "ephemeral_5m_input_tokens": 1},
                "output_tokens_details": {"thinking_tokens": 2},
            },
            "content": [
                {"type": "tool_use", "name": "read", "input": {"path": "PRIVATE"}},
                {"type": "tool_use", "name": 8}, {"type": "text", "text": "PRIVATE"}, None,
            ],
        },
    }, marker="call")
    assert call is not None and call.assistant_call
    assert call.usage_payload_observed is True
    assert call.has_token_usage_observation is True
    assert call.message_id == "message-a"
    assert call.context_tokens == 10
    assert call.cache_creation_1h_tokens == 1 and call.cache_creation_5m_tokens == 1
    assert call.thinking_tokens == 2 and call.tool_names == ("read",)
    assert "PRIVATE" not in repr(call)

    unsafe_id = records.claude_usage_record({
        "type": "assistant", "message": {"id": "private id", "usage": {"input_tokens": 1}},
    }, marker="unsafe-id")
    assert unsafe_id is not None and unsafe_id.message_id is None

    absent_usage = records.claude_usage_record({
        "type": "assistant", "message": {"id": "message-absent"},
    }, marker="absent")
    assert absent_usage is not None and absent_usage.assistant_call
    assert absent_usage.usage_payload_observed is False
    assert absent_usage.has_token_usage_observation is False

    empty_usage = records.claude_usage_record({
        "type": "assistant", "message": {"usage": {}, "content": "not a block list"},
    }, marker="empty")
    assert empty_usage is not None and empty_usage.assistant_call
    assert empty_usage.usage_payload_observed is False
    assert empty_usage.has_token_usage_observation is False
    assert empty_usage.input_tokens is None and empty_usage.tool_names == ()
    malformed_message = records.claude_usage_record({"type": "assistant", "message": []}, marker="bad")
    assert malformed_message is not None and malformed_message.assistant_call
    assert malformed_message.usage_payload_observed is False
    assert malformed_message.has_token_usage_observation is False


def test_jsonl_iterator_skips_blank_invalid_and_non_object_records(tmp_path):
    source = tmp_path / "mixed.jsonl"
    source.write_text('\nnot-json\n[1, 2]\n{"type":"ok"}\n', encoding="utf-8")
    assert list(records.iter_jsonl_records(source)) == [(3, {"type": "ok"})]
    malformed_line_indexes = []
    assert list(records.iter_jsonl_records(
        source, on_malformed_line=malformed_line_indexes.append,
    )) == [(3, {"type": "ok"})]
    assert malformed_line_indexes == [1, 2]


def test_claude_usage_projection_matches_the_file_level_sidechain_policy(tmp_path):
    # Extraction keeps sidechain rows only when the file has no primary
    # thread: a mixed transcript drops them as noise, while an all-sidechain
    # file is a dedicated subagent transcript and is the conversation. The
    # usage projection must apply the same file-level selection or it
    # double-counts mixed files and loses dedicated subagent usage.
    mixed = _write_jsonl(tmp_path / "mixed-sidechain.jsonl", [
        _claude_call_record(
            "primary-marker", "primary-msg", sidechain=False,
            input_tokens=5, output_tokens=1,
        ),
        _claude_call_record(
            "sidechain-marker", "sidechain-msg", sidechain=True,
            input_tokens=7, output_tokens=2,
        ),
    ])
    observed = list(records.iter_usage_records(mixed, "claude-code"))
    assert [item.marker for item in observed] == ["primary-marker"]
    assert observed[0].input_tokens == 5 and observed[0].output_tokens == 1
    assert observed[0].is_sidechain is False

    subagent = _write_jsonl(tmp_path / "subagent-sidechain-only.jsonl", [
        _claude_call_record(
            "subagent-marker", "subagent-msg", sidechain=True,
            input_tokens=9, output_tokens=3,
        ),
    ])
    observed = list(records.iter_usage_records(subagent, "claude-code"))
    assert [item.marker for item in observed] == ["subagent-marker"]
    assert observed[0].input_tokens == 9 and observed[0].output_tokens == 3
    assert observed[0].is_sidechain is True


def test_claude_usage_discards_sidechain_rows_before_the_first_primary(tmp_path):
    # A transcript can open with sidechain rows and only later prove it has a
    # primary thread. The streaming reader must hold those projections until
    # the file-level policy is known instead of yielding them early, and must
    # still count every conversation row (including the skipped sidechain
    # ones) in source_seq and fallback marker positions.
    mixed = _write_jsonl(tmp_path / "leading-sidechain.jsonl", [
        {"type": "user", "uuid": "sidechain-prompt", "isSidechain": True},
        _claude_call_record(
            "sidechain-before-primary", "sidechain-before-msg", sidechain=True,
            input_tokens=11, output_tokens=4,
        ),
        _claude_call_record(
            "primary-after-sidechain", "primary-after-msg", sidechain=False,
            input_tokens=3, output_tokens=1,
        ),
    ])

    observed = list(records.iter_usage_records(mixed, "claude-code"))

    assert [item.marker for item in observed] == ["primary-after-sidechain"]
    assert observed[0].input_tokens == 3 and observed[0].output_tokens == 1
    assert observed[0].is_sidechain is False
    assert observed[0].source_seq == 2


def test_pi_projection_keeps_usage_cost_and_real_stored_compaction_metadata(tmp_path):
    call_record = {
        "type": "message", "id": "m1", "message": {
            "role": "assistant", "model": "model-pi", "effort": "medium",
            "timestamp": "2026-12-10T00:00:00Z",
            "usage": {"input": 10, "cacheRead": 2, "cacheWrite": 3,
                      "output": 4, "reasoning": 1, "totalTokens": 20,
                      "bad": True},
            "cost": {"input": 1, "output": 2.5, "cacheRead": True,
                     "cacheWrite": -1, "total": 3.5},
            "content": [{"type": "text", "text": "PRIVATE"}],
        },
    }
    call = records.pi_usage_record(1, call_record)
    assert call is not None and call.assistant_call
    assert call.context_tokens == 15
    assert call.pi_usage == {"input": 10, "cacheRead": 2, "cacheWrite": 3,
                             "output": 4, "reasoning": 1, "totalTokens": 20}
    assert call.pi_cost == {"input": 1, "output": 2.5, "total": 3.5}
    assert call.cost_unit == "unspecified" and "PRIVATE" not in repr(call)

    no_usage = records.pi_usage_record(2, {
        "type": "message", "message": {"role": "assistant", "model": "model-pi"},
    })
    assert no_usage is not None and no_usage.assistant_call
    assert no_usage.context_tokens is None and no_usage.pi_usage is None

    compact_summary = records.pi_usage_record(3, {
        "type": "message", "timestamp": "wrapper-time",
        "message": {"role": "compactionSummary", "summary": "PRIVATE",
                    "tokensBefore": 45},
    })
    assert compact_summary is None

    compact_end = records.pi_usage_record(4, {
        "type": "compaction_end", "reason": "threshold", "aborted": False,
        "willRetry": False, "result": {
            "summary": "PRIVATE SUMMARY", "tokensBefore": 50,
            "estimatedTokensAfter": 10,
            "usage": {"input": 7, "output": 2, "cost": 0.03},
        },
    })
    assert compact_end is not None and compact_end.compact_pre_tokens == 50
    assert compact_end.compact_trigger == "auto"
    assert compact_end.compact_post_tokens == 10 and compact_end.compact_post_estimated
    assert compact_end.compact_usage == {"input": 7, "output": 2}
    assert compact_end.compact_cost == 0.03
    assert "PRIVATE SUMMARY" not in repr(compact_end)
    assert records.pi_usage_record(5, {
        "type": "compaction_end", "reason": "manual", "aborted": False,
        "result": {"tokensBefore": 50, "estimatedTokensAfter": 10},
    }).compact_trigger == "manual"
    unknown_trigger = records.pi_usage_record(6, {
        "type": "compaction_end", "reason": "future-reason", "aborted": False,
        "result": {"tokensBefore": 50, "estimatedTokensAfter": 10},
    })
    assert unknown_trigger is not None and unknown_trigger.compact_trigger is None
    assert records.pi_usage_record(7, {
        "type": "compaction_end", "reason": "threshold", "aborted": True,
        "errorMessage": "Nothing to compact",
    }) is None
    assert records.pi_usage_record(8, {
        "type": "compaction_end", "reason": "threshold", "result": {},
    }) is None
    assert records.pi_usage_record(9, {
        "type": "compaction_end", "reason": "threshold", "aborted": False,
        "errorMessage": "retry compaction", "result": {"tokensBefore": 50},
    }) is None
    assert records.pi_usage_record(10, {
        "type": "compaction_end", "reason": "threshold", "aborted": False,
    }) is None
    stored_compaction = records.pi_usage_record(11, {
        "type": "compaction", "tokensBefore": 80,
        "usage": {"input": 3, "output": 1, "cost": 0.01},
    })
    assert stored_compaction is not None and stored_compaction.compact_pre_tokens == 80
    assert stored_compaction.compact_usage == {"input": 3, "output": 1}
    assert records.pi_usage_record(12, {"type": "compaction_start"}) is None
    assert records.pi_usage_record(13, {"type": "future_record"}) is None

    source = _write_jsonl(tmp_path / "pi.jsonl", [call_record, {"type": "compaction_start"}, {
        "type": "compaction", "summary": "PRIVATE", "tokensBefore": 80,
        "usage": {"input": 3, "output": 1},
    }])
    observed = list(records.iter_usage_records(source, "pi"))
    assert [item.kind for item in observed] == ["call", "compaction"]


def test_pi_usage_observation_distinguishes_absent_from_explicit_zero():
    absent = records.pi_usage_record(0, {
        "type": "message", "message": {"role": "assistant", "model": "model-pi"},
    })
    assert absent is not None and absent.assistant_call
    assert absent.has_token_usage_observation is False

    invalid = records.pi_usage_record(1, {
        "type": "message", "message": {
            "role": "assistant", "usage": {"input": "not-a-count"},
        },
    })
    assert invalid is not None and invalid.assistant_call
    assert invalid.has_token_usage_observation is False

    zero = records.pi_usage_record(2, {
        "type": "message", "message": {
            "role": "assistant", "model": "model-pi",
            "usage": {"input": 0, "cacheRead": 0, "cacheWrite": 0,
                      "output": 0, "reasoning": 0, "totalTokens": 0},
        },
    })
    assert zero is not None and zero.assistant_call
    assert zero.has_token_usage_observation is True
    assert zero.pi_usage == {"input": 0, "cacheRead": 0, "cacheWrite": 0,
                             "output": 0, "reasoning": 0, "totalTokens": 0}


def test_pi_usage_map_observes_total_tokens_without_ordinary_dimensions():
    only_total = records.pi_usage_record(0, {
        "type": "message", "message": {
            "role": "assistant", "model": "model-pi",
            "usage": {"totalTokens": 25},
        },
    })
    assert only_total is not None and only_total.assistant_call
    assert only_total.input_tokens is None
    assert only_total.cache_creation_tokens is None
    assert only_total.cache_read_tokens is None
    assert only_total.output_tokens is None
    assert only_total.context_tokens is None
    assert only_total.pi_usage == {"totalTokens": 25}
    assert only_total.has_token_usage_observation is True


def test_codex_usage_handles_both_cache_generations_and_compaction_events(tmp_path):
    assert records.codex_usage_record({"type": "other"}, marker="m", model=None) is None
    assert records.codex_usage_record({"type": "event_msg", "payload": []}, marker="m", model=None) is None
    assert records.codex_usage_record({
        "type": "event_msg", "payload": {"type": "wrong"},
    }, marker="m", model=None) is None

    old = records.codex_usage_record(
        _codex_token_count({"input_tokens": 100, "cached_input_tokens": 20,
                            "output_tokens": 3}),
        marker="old", model="model-codex", effort="high",
    )
    assert old is not None and old.input_tokens == 80 and old.context_tokens == 100
    assert old.cache_read_tokens == 20 and old.cache_creation_tokens is None
    new = records.codex_usage_record(
        _codex_token_count({"input_tokens": 300, "cached_input_tokens": 40,
                            "cache_write_input_tokens": 10, "output_tokens": 3}),
        marker="new", model=None,
    )
    assert new is not None and new.input_tokens == 250 and new.context_tokens == 300
    contradictory = records.codex_usage_record(
        _codex_token_count({"input_tokens": 20, "cached_input_tokens": 30,
                            "cache_write_input_tokens": 20, "output_tokens": 3}),
        marker="contradictory", model=None,
    )
    assert contradictory is not None
    assert contradictory.input_tokens is None
    assert contradictory.context_tokens == 20
    assert contradictory.cache_read_tokens == 30
    assert contradictory.cache_creation_tokens == 20
    assert contradictory.has_token_usage_observation is True
    missing_input = records.codex_usage_record(
        _codex_token_count({"cached_input_tokens": 20}), marker="missing", model=None,
    )
    assert missing_input is not None and missing_input.context_tokens is None

    source = _write_jsonl(tmp_path / "codex.jsonl", [
        {"type": "world_state", "payload": {}},
        {"type": "turn_context", "payload": []},
        {"type": "turn_context", "payload": {"model": "model-codex", "effort": "medium"}},
        {"type": "response_item", "payload": {}},
        _codex_token_count({"input_tokens": 10, "output_tokens": 2}),
        {"type": "event_msg", "payload": {"type": "context_compacted"}},
    ])
    observed = list(records.iter_usage_records(source, "codex"))
    assert [item.kind for item in observed] == ["call", "compaction"]
    assert [item.marker for item in observed] == ["0", "1"]
    assert observed[0].model == "model-codex" and observed[0].effort == "medium"


@pytest.mark.parametrize("record", [
    {"type": "turn.completed"},
    {"type": "turn.completed", "usage": None},
    {"type": "turn.completed", "usage": {}},
])
def test_codex_exec_completed_turn_without_usage_is_one_unknown_turn(record):
    observation = records.codex_exec_usage_record(7, record, scope_id="thread-1")
    assert observation is not None
    assert observation.kind == "call"
    assert observation.source_format == "codex-exec"
    assert observation.scope == "thread-cumulative"
    assert observation.scope_id == "thread-1"
    assert observation.assistant_call is False and observation.turn_count == 1
    assert observation.has_token_usage_observation is False
    assert observation.input_tokens is None
    assert observation.cache_creation_tokens is None
    assert observation.cache_read_tokens is None
    assert observation.output_tokens is None
    assert observation.thinking_tokens is None
    assert observation.context_tokens is None


def test_codex_exec_usage_ignores_non_completed_records(tmp_path):
    assert records.codex_exec_usage_record(0, {"type": "item.completed"}) is None
    assert records.codex_exec_usage_record(1, {"type": "turn.started"}) is None
    source = _write_jsonl(tmp_path / "codex-exec.jsonl", [
        {"type": "thread.started", "thread_id": "thread-1"},
        {"type": "turn.completed", "usage": {
            "input_tokens": 120, "cached_input_tokens": 80,
            "cache_write_input_tokens": 10, "output_tokens": 5,
            "reasoning_output_tokens": 2,
        }},
        {"type": "turn.completed", "usage": {
            "input_tokens": 300, "cached_input_tokens": 100,
            "cache_write_input_tokens": 50, "output_tokens": 25,
            "reasoning_output_tokens": 10,
        }},
    ])
    observed = list(records.iter_usage_records(source, "codex-exec"))
    assert [item.kind for item in observed] == ["metadata", "call", "call"]
    assert observed[0].source_format == "codex-exec"
    assert observed[0].scope_id == "thread-1"
    assert observed[1].source_format == "codex-exec"
    assert observed[1].scope == "thread-cumulative"
    assert observed[1].scope_id == "thread-1"
    assert observed[1].assistant_call is False and observed[1].turn_count == 1
    assert observed[1].input_tokens == 30
    assert observed[1].cache_read_tokens == 80
    assert observed[1].cache_creation_tokens == 10
    assert observed[1].context_tokens is None
    assert observed[2].input_tokens == 150
    assert observed[2].cache_read_tokens == 100
    with pytest.raises(ValueError, match="unsupported usage source"):
        list(records.iter_usage_records(source, "not-a-client"))


def test_codex_exec_stream_keeps_absent_turns_and_explicit_zero_distinct(tmp_path):
    source = _write_jsonl(tmp_path / "codex-exec-absent.jsonl", [
        {"type": "thread.started", "thread_id": "thread-1"},
        {"type": "turn.completed", "usage": None},
        {"type": "turn.completed", "usage": {}},
        {"type": "turn.completed", "usage": {
            "input_tokens": 0, "cached_input_tokens": 0,
            "cache_write_input_tokens": 0, "output_tokens": 0,
            "reasoning_output_tokens": 0,
        }},
    ])
    observed = list(records.iter_usage_records(source, "codex-exec"))
    assert [item.kind for item in observed] == ["metadata", "call", "call", "call"]
    absent, empty, zero = observed[1:]
    for turn in (absent, empty):
        assert turn.turn_count == 1
        assert turn.has_token_usage_observation is False
        assert turn.input_tokens is None
        assert turn.cache_read_tokens is None
        assert turn.cache_creation_tokens is None
        assert turn.output_tokens is None
        assert turn.thinking_tokens is None
    assert zero.turn_count == 1
    assert zero.has_token_usage_observation is True
    assert zero.input_tokens == 0
    assert zero.cache_read_tokens == 0
    assert zero.cache_creation_tokens == 0
    assert zero.output_tokens == 0
    assert zero.thinking_tokens == 0


def _open_code_store(path: Path, *, session_ids: tuple[str, ...] = ("root", "child")) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE session (
            id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, agent TEXT,
            time_created INTEGER, time_updated INTEGER, directory TEXT
        );
        CREATE TABLE message (
            id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER,
            time_updated INTEGER, data TEXT
        );
        CREATE TABLE part (
            id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT,
            time_created INTEGER, time_updated INTEGER, data TEXT
        );
    """)
    for session_id in session_ids:
        conn.execute(
            "INSERT INTO session VALUES (?, NULL, ?, 'assistant', 1000, 1000, '/tmp/project')",
            (session_id, session_id),
        )
    selected_session = session_ids[0]
    conn.execute(
        "INSERT INTO message VALUES ('user', ?, 1000, 1000, ?)",
        (selected_session, json.dumps({"role": "user"})),
    )
    call = json.dumps({
        "role": "assistant", "modelID": "model-open", "variant": "high",
        "cost": 0.25, "time": {"created": 2500},
        "tokens": {
            "input": 5, "output": 2, "reasoning": 1,
            "cache": {"read": 3, "write": 4},
        },
    })
    conn.execute(
        "INSERT INTO message VALUES ('call', ?, 2000, 2000, ?)",
        (selected_session, call),
    )
    conn.execute(
        "INSERT INTO message VALUES ('partial', ?, 3000, 3000, ?)",
        (selected_session, json.dumps({"role": "assistant", "tokens": {"input": 7}})),
    )
    conn.execute(
        "INSERT INTO message VALUES ('bad-json', ?, 4000, 4000, ?)",
        (selected_session, "{"),
    )
    conn.execute(
        "INSERT INTO message VALUES ('null-data', ?, 5000, 5000, NULL)",
        (selected_session,),
    )
    conn.execute(
        "INSERT INTO message VALUES ('array-data', ?, 6000, 6000, '[]')",
        (selected_session,),
    )
    conn.commit()
    conn.close()
    return path


def test_opencode_sqlite_reader_streams_assistant_rows_and_preserves_unknowns(tmp_path):
    store = _open_code_store(tmp_path / "opencode.db")
    observed = list(records.iter_usage_records(store, "opencode", session_id="root"))
    assert [item.marker for item in observed] == ["call", "partial"]
    first, partial = observed
    assert first.timestamp.endswith("+00:00")
    assert first.context_tokens == 12
    assert first.model == "model-open" and first.effort == "high"
    assert first.cost_usd == 0.25
    assert partial.timestamp.endswith("+00:00")
    assert partial.assistant_call and partial.input_tokens == 7
    assert partial.cache_creation_tokens is None and partial.cache_read_tokens is None

    only_one = _open_code_store(tmp_path / "one.db", session_ids=("only",))
    assert [item.marker for item in records.iter_usage_records(only_one, "opencode")] == [
        "call", "partial",
    ]
    assert records._opencode_timestamp(-1, None) == ""
    assert records._opencode_timestamp(None, 1_000).startswith("1970-01-01T00:00:01")
    assert records._opencode_timestamp(None, None) == ""
    assert records._opencode_timestamp(10**1000, None) == ""

    with pytest.raises(ValueError, match="not an opencode SQLite store"):
        list(records.iter_usage_records(tmp_path / "missing.db", "opencode", session_id="root"))
    with pytest.raises(ValueError, match="2 opencode sessions"):
        list(records.iter_usage_records(store, "opencode"))


def test_opencode_without_sessions_reports_the_missing_source(tmp_path):
    store = tmp_path / "empty.db"
    conn = sqlite3.connect(store)
    conn.executescript("""
        CREATE TABLE session (
            id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, agent TEXT,
            time_created INTEGER, time_updated INTEGER, directory TEXT
        );
        CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER,
                              time_updated INTEGER, data TEXT);
        CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT,
                           time_created INTEGER, time_updated INTEGER, data TEXT);
    """)
    conn.close()
    with pytest.raises(ValueError, match="no opencode sessions found"):
        list(records.iter_usage_records(store, "opencode"))
