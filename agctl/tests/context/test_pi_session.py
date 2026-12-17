"""Synthetic Pi session contract tests; no operator transcript is stored here."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agctl.context.live import Observer, read_events
from agctl.context.model import Pricing
from agctl.context.pi_session import read_pi_session_events


FIXTURES = Path(__file__).parent / "fixtures"


def _session_file(tmp_path: Path, *entries: object) -> Path:
    path = tmp_path / "session.jsonl"
    path.write_text("\n".join(json.dumps(entry) for entry in entries) + "\n", encoding="utf-8")
    return path


def _header(version: int = 3, session_id: str = "synthetic-session") -> dict:
    return {"type": "session", "version": version, "id": session_id}


def _assistant(*, usage: dict | None = None, stop_reason: str = "stop", content: object = "Done.") -> dict:
    return {
        "type": "message",
        "message": {
            "role": "assistant",
            "content": content,
            "usage": (
                {"input": 10, "output": 4, "cacheRead": 2, "cacheWrite": 3}
                if usage is None
                else usage
            ),
            "stopReason": stop_reason,
        },
    }


def _model(model_id: str = "synthetic-model") -> dict:
    return {"type": "model_change", "provider": "synthetic-provider", "modelId": model_id}


def test_synthetic_pi_session_normalizes_header_model_markers_and_exclusive_usage():
    events = read_pi_session_events(FIXTURES / "pi-session-v3.jsonl", "implementer")

    assert events == [
        {"session_id": "synthetic-pi-session", "seq": 0, "type": "session_start", "role": "implementer", "model": "synthetic-model", "is_sidechain": False},
        {"session_id": "synthetic-pi-session", "seq": 1, "type": "marker", "tag": "orientation_read", "is_sidechain": False},
        {"session_id": "synthetic-pi-session", "seq": 2, "type": "request", "fresh_input": 10, "cache_read": 0, "cache_write": 3, "output": 4, "prompt_tokens": 13, "tool_calls": 0, "is_sidechain": False},
        {"session_id": "synthetic-pi-session", "seq": 3, "type": "marker", "tag": "ready", "is_sidechain": False},
        {"session_id": "synthetic-pi-session", "seq": 4, "type": "request", "fresh_input": 6, "cache_read": 14, "cache_write": 1, "output": 3, "prompt_tokens": 21, "tool_calls": 0, "is_sidechain": False},
    ]
    # Pi documents reasoning as already included in output; it is not added again.
    assert events[2]["output"] == 4
    assert "cost_usd" not in events[2]


def test_pi_session_events_are_byte_stable_and_observer_matches_normalized_file(tmp_path):
    first = read_pi_session_events(FIXTURES / "pi-session-v3.jsonl", "implementer")
    second = read_pi_session_events(FIXTURES / "pi-session-v3.jsonl", "implementer")
    assert json.dumps(first) == json.dumps(second)

    normalized_path = tmp_path / "normalized-events.jsonl"
    normalized_path.write_text(
        "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in first),
        encoding="utf-8",
    )
    observer = Observer()
    for event in first:
        observer.ingest(event)
    explicit = read_events(normalized_path)
    pricing = Pricing(
        fresh=1,
        cache_read=0.1,
        cache_write=0.1,
        write_fraction=0,
        output=2,
    )
    assert observer.report("synthetic-pi-session", pricing) == explicit.report("synthetic-pi-session", pricing)
    assert observer.sessions["synthetic-pi-session"].phase == "productive"


def test_cost_absence_is_not_zero_or_pi_local_estimate():
    observer = Observer()
    for event in read_pi_session_events(FIXTURES / "pi-session-v3.jsonl", "implementer"):
        observer.ingest(event)
    pricing = Pricing(
        fresh=1,
        cache_read=0.1,
        cache_write=0.1,
        write_fraction=0,
        output=2,
    )
    report = observer.report("synthetic-pi-session", pricing)
    orientation = report["phases"]["orientation"]
    assert orientation["observed_cost_usd"] is None
    assert orientation["observed_cost_status"] == {
        "state": "unavailable",
        "reason": "one or more requests did not report observed cost",
    }
    assert orientation["cost_usd"] == pytest.approx(
        (10 + 3 * 0.1 + 4 * 2) / 1_000_000
    )
    assert orientation["cost_usd"] != 0.022


def test_provider_confirmed_positive_cost_is_preserved_and_zero_is_absent():
    confirmed = read_pi_session_events(FIXTURES / "pi-session-provider-cost.jsonl", "implementer")
    zero = read_pi_session_events(FIXTURES / "pi-session-zero-cost.jsonl", "implementer")
    assert confirmed[1]["cost_usd"] == 0.3
    assert "cost_usd" not in zero[1]


def test_missing_cost_is_absent(tmp_path):
    for index, cost in enumerate((None, {"total": 0.2})):
        usage = {"input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0}
        if cost is not None:
            usage["cost"] = cost
        path = tmp_path / f"session-{index}.jsonl"
        path.write_text(
            "\n".join(
                json.dumps(entry)
                for entry in (_header(), _model(), _assistant(usage=usage))
            )
            + "\n",
            encoding="utf-8",
        )
        assert "cost_usd" not in read_pi_session_events(path, "reviewer")[1]


def test_all_documented_marker_shapes_are_recognized_from_user_text(tmp_path):
    content = "\n".join(
        (
            "AGCTL_STATE v1 orientation_read",
            "AGCTL_STATE v1 ready",
            "AGCTL_STATE v1 subtask_start id=work-1",
            "AGCTL_STATE v1 semantic_boundary id=work-1 next=work-2",
            "AGCTL_STATE v1 preparing_handoff",
            "AGCTL_STATE v1 handoff_complete",
        )
    )
    path = _session_file(
        tmp_path,
        _header(),
        _model(),
        {"type": "message", "message": {"role": "user", "content": content}},
    )
    assert [event["tag"] for event in read_pi_session_events(path, "reviewer")[1:]] == [
        "orientation_read", "ready", "subtask_start", "semantic_boundary", "preparing_handoff", "handoff_complete"
    ]


def test_malformed_user_marker_names_file_and_transcript_line():
    path = FIXTURES / "pi-session-malformed-marker.jsonl"
    with pytest.raises(ValueError, match=r"pi-session-malformed-marker\.jsonl:line 3: malformed AGCTL_STATE marker"):
        read_pi_session_events(path, "reviewer")


def test_marker_in_assistant_message_is_not_accepted(tmp_path):
    path = _session_file(
        tmp_path,
        _header(),
        _model(),
        _assistant(content=[{"type": "text", "text": "AGCTL_STATE v1 ready"}]),
    )
    events = read_pi_session_events(path, "reviewer")
    assert [event["type"] for event in events] == ["session_start", "request"]


def test_unknown_version_is_refused_with_file_and_line():
    path = FIXTURES / "pi-session-unknown-version.jsonl"
    with pytest.raises(ValueError, match=r"pi-session-unknown-version\.jsonl:line 1: unsupported session version 99"):
        read_pi_session_events(path, "reviewer")


def test_missing_model_change_is_refused_at_first_request_line():
    path = FIXTURES / "pi-session-missing-model.jsonl"
    with pytest.raises(ValueError, match=r"pi-session-missing-model\.jsonl:line 2: no model_change before the first assistant request"):
        read_pi_session_events(path, "reviewer")


def test_missing_role_is_not_guessed():
    path = FIXTURES / "pi-session-v3.jsonl"
    with pytest.raises(ValueError) as caught:
        read_pi_session_events(path, None)
    assert "--role requires a non-empty role" in str(caught.value)
    assert path.name in str(caught.value)


def test_malformed_json_reports_line_number(tmp_path):
    path = tmp_path / "session.jsonl"
    path.write_text(json.dumps(_header()) + "\n{bad json\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"session\.jsonl:line 2: malformed JSON"):
        read_pi_session_events(path, "reviewer")


def test_unknown_entry_type_is_ignored_and_pending_assistant_is_not_a_request():
    path = FIXTURES / "pi-session-unknown-entry.jsonl"
    assert read_pi_session_events(path, "reviewer") == [
        {"session_id": "synthetic-unknown-entry", "seq": 0, "type": "session_start", "role": "reviewer", "model": "synthetic-model", "is_sidechain": False}
    ]


@pytest.mark.parametrize("bad", [True, -1, 1.5, None])
def test_invalid_exclusive_usage_counts_are_refused(tmp_path, bad):
    usage = {"input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0}
    usage["cacheRead"] = bad
    path = _session_file(tmp_path, _header(), _model(), _assistant(usage=usage))
    with pytest.raises(ValueError, match="non-negative integer cacheRead"):
        read_pi_session_events(path, "reviewer")


def test_model_change_to_another_model_after_first_request_is_refused(tmp_path):
    path = _session_file(tmp_path, _header(), _model(), _assistant(), _model("other-model"))
    with pytest.raises(ValueError, match="model_change differs from the session model"):
        read_pi_session_events(path, "reviewer")


def test_user_text_content_validation_and_ignored_non_text_blocks(tmp_path):
    path = _session_file(
        tmp_path,
        _header(),
        _model(),
        {"type": "message", "message": {"role": "user", "content": [{"type": "image", "data": "synthetic"}]}},
    )
    assert len(read_pi_session_events(path, "reviewer")) == 1
    bad_path = _session_file(
        tmp_path,
        _header(),
        _model(),
        {"type": "message", "message": {"role": "user", "content": None}},
    )
    with pytest.raises(ValueError, match="user message content must be text or content blocks"):
        read_pi_session_events(bad_path, "reviewer")


def test_reader_rejects_empty_non_object_and_non_utf8_lines(tmp_path):
    empty = tmp_path / "empty.jsonl"
    empty.write_bytes(b"")
    with pytest.raises(ValueError, match="line 1: missing session header"):
        read_pi_session_events(empty, "reviewer")

    not_object = tmp_path / "not-object.jsonl"
    not_object.write_text("[]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 1: entry must be a JSON object"):
        read_pi_session_events(not_object, "reviewer")

    invalid_utf8 = tmp_path / "invalid-utf8.jsonl"
    invalid_utf8.write_bytes(b"\xff\n")
    with pytest.raises(ValueError, match="line 1: line is not valid UTF-8"):
        read_pi_session_events(invalid_utf8, "reviewer")


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        (({"type": "other"},), "first line must be the session header"),
        ((_header(session_id=""),), "session header requires a non-empty id"),
        ((_header(session_id=17),), "session header requires a non-empty id"),
        ((_header(version=True),), "unsupported session version True"),
    ],
)
def test_reader_rejects_invalid_headers(tmp_path, entries, message):
    path = _session_file(tmp_path, *entries)
    with pytest.raises(ValueError, match=message):
        read_pi_session_events(path, "reviewer")


def test_blank_line_before_header_is_not_a_header(tmp_path):
    path = tmp_path / "blank-header.jsonl"
    path.write_text("\n" + json.dumps(_header()) + "\n" + json.dumps(_model()) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 1: first line must be the session header"):
        read_pi_session_events(path, "reviewer")


def test_invalid_model_change_and_model_change_after_first_request_without_initial_model(tmp_path):
    for model_change in ({"type": "model_change"}, _model("")):
        missing_model_id = _session_file(tmp_path, _header(), model_change)
        with pytest.raises(ValueError, match="model_change requires a non-empty modelId"):
            read_pi_session_events(missing_model_id, "reviewer")

    after_request = _session_file(tmp_path, _header(), _assistant(), _model())
    with pytest.raises(ValueError, match="no model_change before the first assistant request"):
        read_pi_session_events(after_request, "reviewer")


def test_latest_model_change_before_first_request_is_selected(tmp_path):
    path = _session_file(tmp_path, _header(), _model("old-model"), _model(), _assistant())
    assert read_pi_session_events(path, "reviewer")[0]["model"] == "synthetic-model"


def test_model_change_is_required_when_session_has_no_assistant_request(tmp_path):
    path = _session_file(tmp_path, _header())
    with pytest.raises(ValueError, match="line 1: no model_change before the first assistant request"):
        read_pi_session_events(path, "reviewer")


def test_invalid_assistant_finalization_and_usage_are_refused(tmp_path):
    invalid_stop = _session_file(tmp_path, _header(), _model(), _assistant(stop_reason="surprise"))
    with pytest.raises(ValueError, match="invalid stopReason 'surprise'"):
        read_pi_session_events(invalid_stop, "reviewer")

    invalid_usage = _session_file(tmp_path, _header(), _model(), _assistant(usage=[]))
    with pytest.raises(ValueError, match="finalized assistant message requires usage"):
        read_pi_session_events(invalid_usage, "reviewer")


@pytest.mark.parametrize(
    "cost",
    [
        "bad-cost-object",
        {"totalFromProvider": "yes", "total": 1},
        {"totalFromProvider": True},
        {"totalFromProvider": True, "total": "1"},
        {"totalFromProvider": True, "total": -1},
        {"totalFromProvider": True, "total": float("nan")},
    ],
)
def test_invalid_provider_cost_facts_are_refused(tmp_path, cost):
    usage = {"input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0}
    usage["cost"] = cost
    path = _session_file(tmp_path, _header(), _model(), _assistant(usage=usage))
    with pytest.raises(ValueError, match="cost"):
        read_pi_session_events(path, "reviewer")


def test_user_text_block_requires_text_and_unknown_message_entries_are_ignored(tmp_path):
    path = _session_file(
        tmp_path,
        _header(),
        _model(),
        {"type": "message", "message": []},
        {"type": "message", "message": {"role": "toolResult", "content": []}},
        {"type": "message", "message": {"role": "user", "content": ["not-a-block"]}},
        {"type": "message", "message": {"role": "user", "content": [{"type": "text"}]}},
    )
    with pytest.raises(ValueError, match="user text block requires string text"):
        read_pi_session_events(path, "reviewer")


def test_role_whitespace_is_rejected_without_guessing():
    with pytest.raises(ValueError, match="--role requires a non-empty role"):
        read_pi_session_events(FIXTURES / "pi-session-v3.jsonl", " \t ")


def test_pi_states_no_sidechain_on_any_event_and_counts_tool_calls(tmp_path):
    tool_call = {"type": "toolCall", "toolName": "synthetic-tool", "input": {"redacted": True}}
    tool_use = _assistant(content=[tool_call], stop_reason="toolUse")
    plain = _assistant(content="Done.", stop_reason="stop")
    events = read_pi_session_events(_session_file(tmp_path, _header(), _model(), tool_use, plain),
                                    "implementer")

    requests = [event for event in events if event["type"] == "request"]
    assert [request["tool_calls"] for request in requests] == [1, 0]
    # Pi records no sidechain boundary (measured 2026-12-17 over 12 real sessions), so
    # the reader states False on every event rather than guessing a flag.
    assert {event["is_sidechain"] for event in events} == {False}
    assert all("is_sidechain" in event for event in events)


def test_pi_fixture_events_all_state_the_single_chain_and_their_tool_call_counts():
    events = read_pi_session_events(FIXTURES / "pi-session-v3.jsonl", "implementer")
    assert all(event["is_sidechain"] is False for event in events)
    assert [event["tool_calls"] for event in events if event["type"] == "request"] == [0, 0]
