"""Synthetic Claude Code transcript contract tests; no operator transcript is stored."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from cli_extended import CliIdentity

from agctl.cli import build_cli
from agctl.context.live import Observer
from agctl.context.claude_session import read_claude_compactions, read_claude_session_events

FIXTURES = Path(__file__).parent / "fixtures"


def _session_file(tmp_path: Path, *entries: object) -> Path:
    path = tmp_path / "claude.jsonl"
    path.write_text("\n".join(json.dumps(entry) for entry in entries) + "\n", encoding="utf-8")
    return path


def _assistant(
    *,
    usage: object = None,
    model: object = "synthetic-model",
    content: object = "redacted",
    message_id: object = None,
    api_error: bool = False,
) -> dict:
    message = {"role": "assistant", "model": model, "content": content}
    if message_id is not None:
        message["id"] = message_id
    if usage is not None:
        message["usage"] = usage
    entry = {"type": "assistant", "sessionId": "synthetic-session", "message": message}
    if api_error:
        entry["isApiErrorMessage"] = True
    return entry


def _usage(**overrides: object) -> dict:
    return {"input_tokens": 10, "output_tokens": 2, **overrides}


def _run(argv: list[str]) -> tuple[int, str, str]:
    app = build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))
    stdout, stderr = io.StringIO(), io.StringIO()
    status = app.run(argv=argv, stdout=stdout, stderr=stderr)
    return status, stdout.getvalue(), stderr.getvalue()


def test_clean_claude_session_emits_exact_canonical_events_and_compaction_measurement():
    path = FIXTURES / "claude-session-clean.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    assistant_lines = sum(1 for line in lines if '"type":"assistant"' in line)

    # The fixture's first response is written as TWO content-block lines sharing
    # `synthetic-msg-1` and repeating the same usage, which is the real stream's
    # shape. One request per `message.id` is the invariant: 4 assistant lines,
    # 3 responses, so the per-line reading would have counted 4 rows here (2.04x
    # on a real 18,074-line transcript).
    assert assistant_lines == 4
    events = read_claude_session_events(path, " implementer ")
    assert events == [
        {"session_id": "synthetic-claude-session", "seq": 0, "type": "session_start", "role": "implementer", "model": "synthetic-claude-model", "is_sidechain": False},
        {"session_id": "synthetic-claude-session", "seq": 1, "type": "marker", "tag": "orientation_read", "is_sidechain": False},
        {"session_id": "synthetic-claude-session", "seq": 2, "type": "request", "fresh_input": 2, "cache_read": 26577, "cache_write": 27094, "output": 5, "prompt_tokens": 53673, "tool_calls": 0, "is_sidechain": False},
        {"session_id": "synthetic-claude-session", "seq": 3, "type": "marker", "tag": "orientation_read", "is_sidechain": False},
        {"session_id": "synthetic-claude-session", "seq": 4, "type": "request", "fresh_input": 30, "cache_read": 0, "cache_write": 0, "output": 3, "prompt_tokens": 30, "tool_calls": 0, "is_sidechain": False},
        {"session_id": "synthetic-claude-session", "seq": 5, "type": "marker", "tag": "ready", "is_sidechain": False},
        {"session_id": "synthetic-claude-session", "seq": 6, "type": "request", "fresh_input": 200, "cache_read": 10, "cache_write": 2, "output": 11, "prompt_tokens": 212, "tool_calls": 0, "is_sidechain": False},
        {"session_id": "synthetic-claude-session", "seq": 7, "type": "marker", "tag": "in_place_compaction", "is_sidechain": False},
    ]
    assert sum(event["type"] == "request" for event in events) == 3
    assert read_claude_compactions(path) == [
        {"trigger": "auto", "pre_tokens": 267000, "post_tokens": 12000, "duration_ms": 76000}
    ]


def test_claude_events_keep_observer_contract_and_compaction_invalidates_generation():
    # The whole file's first request is warm (cache_read 26,577), so the observer
    # starts at line 4 and sees only the post-orientation segment.
    events = read_claude_session_events(FIXTURES / "claude-session-clean.jsonl", "implementer", start_point=4)
    observer = Observer()
    for event in events:
        observer.ingest(event)
    session = observer.sessions["synthetic-claude-session"]
    assert len(session.rows) == 2
    assert session.ready_context == 30
    assert session.invalidated is True
    assert session.markers[-1]["tag"] == "in_place_compaction"


def test_one_response_written_as_two_content_blocks_emits_exactly_one_request(tmp_path):
    # Claude repeats the whole response usage on every content-block line, so two
    # lines sharing one `message.id` are ONE request. Counting per line is the
    # 2.04x error measured on a real 18,074-line transcript.
    usage = _usage(cache_read_input_tokens=7, cache_creation_input_tokens=3, output_tokens=9)
    first = _assistant(usage=usage, content=[{"type": "thinking", "thinking": "redacted"}], message_id="msg-1")
    second = _assistant(usage=usage, content=[{"type": "text", "text": "redacted"}], message_id="msg-1")
    events = read_claude_session_events(_session_file(tmp_path, first, second), "reviewer")

    assert [event["type"] for event in events] == ["session_start", "request"]
    assert events[1]["prompt_tokens"] == 20
    assert events[1]["output"] == 9


def test_later_zero_usage_block_lines_use_the_first_members_usage(tmp_path):
    # The deepseek route writes the usage on the group's FIRST line and zero on
    # later block lines, so "first non-zero input_tokens" is the rule that keeps
    # one real row instead of inventing a phantom prompt-0 row.
    full = _usage(cache_read_input_tokens=5, cache_creation_input_tokens=1, output_tokens=9)
    zero = {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 0}
    first = _assistant(usage=full, message_id="msg-1")
    later = _assistant(usage=zero, message_id="msg-1")
    events = read_claude_session_events(_session_file(tmp_path, first, later), "reviewer")

    assert [event["type"] for event in events] == ["session_start", "request"]
    assert events[1] == {
        "session_id": "synthetic-session", "seq": 1, "type": "request", "fresh_input": 10,
        "cache_read": 5, "cache_write": 1, "output": 9, "prompt_tokens": 16, "tool_calls": 0,
        "is_sidechain": False,
    }


def test_a_group_with_zero_usage_throughout_is_not_a_request(tmp_path):
    zero = {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 0}
    silent = [_assistant(usage=zero, message_id="msg-zero"), _assistant(usage=zero, message_id="msg-zero")]
    path = _session_file(tmp_path, *silent, _assistant(usage=_usage(), message_id="msg-real"))
    events = read_claude_session_events(path, "reviewer")

    assert [event["type"] for event in events] == ["session_start", "request"]
    assert events[1]["fresh_input"] == 10


def test_a_single_zero_input_member_still_reports_its_cache_and_output_work(tmp_path):
    lone = _assistant(usage={"input_tokens": 0, "cache_read_input_tokens": 20, "output_tokens": 4})
    events = read_claude_session_events(_session_file(tmp_path, lone), "reviewer")

    assert events[1]["fresh_input"] == 0
    assert events[1]["prompt_tokens"] == 20 and events[1]["output"] == 4


def test_the_group_request_row_sits_at_the_groups_first_line(tmp_path):
    # The usage-bearing member is the SECOND block line here, so a row emitted
    # at the selected member would land after the interleaved marker. The row
    # belongs to the response and stays at the group's first line.
    zero = {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 0}
    first = _assistant(usage=zero, content=[{"type": "thinking", "thinking": "redacted"}], message_id="msg-1")
    marker = {"type": "user", "sessionId": "synthetic-session",
              "message": {"role": "user", "content": "AGCTL_STATE v1 subtask_start id=unit-1"}}
    second = _assistant(usage=_usage(), content=[{"type": "text", "text": "redacted"}], message_id="msg-1")
    events = read_claude_session_events(_session_file(tmp_path, first, marker, second), "reviewer")

    assert [event["type"] for event in events] == ["session_start", "request", "marker"]
    assert events[1]["prompt_tokens"] == 10 and events[2]["tag"] == "subtask_start"


@pytest.mark.parametrize("placeholder_first", [True, False])
def test_synthetic_placeholders_never_select_a_model_or_become_requests(tmp_path, placeholder_first):
    zero = {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 0}
    unflagged = _assistant(usage=zero, model="<synthetic>")
    flagged = _assistant(usage=zero, model="<synthetic>", api_error=True)
    real = _assistant(usage=_usage())
    entries = [real, unflagged, flagged] if placeholder_first else [unflagged, flagged, real]
    events = read_claude_session_events(_session_file(tmp_path, *entries), "reviewer")

    assert [event["type"] for event in events] == ["session_start", "request"]
    assert events[0]["model"] == "synthetic-model"


def test_a_placeholder_without_usage_is_skipped_before_the_usage_requirement(tmp_path):
    placeholder = {"type": "assistant", "sessionId": "synthetic-session", "isApiErrorMessage": True}
    events = read_claude_session_events(_session_file(tmp_path, placeholder, _assistant(usage=_usage())), "reviewer")

    assert [event["type"] for event in events] == ["session_start", "request"]


def test_a_real_model_switch_inside_the_segment_is_still_refused(tmp_path):
    first = _assistant(usage=_usage(), model="synthetic-models")
    changed = _assistant(usage=_usage(), model="other-model")
    with pytest.raises(ValueError, match="message.model differs from the session model"):
        read_claude_session_events(_session_file(tmp_path, first, changed), "reviewer")


def test_a_line_start_point_observes_only_the_segment(tmp_path):
    warm = _assistant(usage={"input_tokens": 2, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 200, "output_tokens": 5})
    cold = _assistant(usage=_usage())
    events = read_claude_session_events(_session_file(tmp_path, warm, cold), "reviewer", start_point=2)

    assert [event["type"] for event in events] == ["session_start", "request"]
    assert events[1]["cache_read"] == 0 and events[1]["prompt_tokens"] == 10


def test_a_uuid_start_point_observes_the_matching_entry_onward(tmp_path):
    warm = _assistant(usage={"input_tokens": 2, "cache_read_input_tokens": 100, "output_tokens": 5})
    start = {"type": "user", "sessionId": "synthetic-session", "uuid": "synthetic-start",
             "message": {"role": "user", "content": "AGCTL_STATE v1 ready"}}
    cold = _assistant(usage=_usage())
    events = read_claude_session_events(_session_file(tmp_path, warm, start, cold), "reviewer",
                                        start_point="synthetic-start")

    assert [event["type"] for event in events] == ["session_start", "marker", "request"]
    assert events[1]["tag"] == "ready" and events[2]["cache_read"] == 0


@pytest.mark.parametrize(
    ("bad", "match"),
    [
        (0, "start point line must be at least 1"),
        (-1, "start point line must be at least 1"),
        (True, "start point must be a 1-based line number or a non-empty entry uuid"),
        (1.5, "start point must be a 1-based line number or a non-empty entry uuid"),
        ("", "start point must be a 1-based line number or a non-empty entry uuid"),
        ("  ", "start point must be a 1-based line number or a non-empty entry uuid"),
    ],
)
def test_an_invalid_start_point_is_refused(tmp_path, bad, match):
    with pytest.raises(ValueError, match=match):
        read_claude_session_events(_session_file(tmp_path, _assistant(usage=_usage())), "reviewer",
                                   start_point=bad)


@pytest.mark.parametrize("missing", [99, "synthetic-absent"])
def test_a_start_point_that_matches_no_entry_is_refused(tmp_path, missing):
    with pytest.raises(ValueError, match="matches no entry in the transcript"):
        read_claude_session_events(_session_file(tmp_path, _assistant(usage=_usage())), "reviewer",
                                   start_point=missing)


def test_a_segment_with_no_assistant_entry_cannot_select_a_model(tmp_path):
    warm = _assistant(usage=_usage())
    user = {"type": "user", "sessionId": "synthetic-session", "message": {"role": "user", "content": "redacted"}}
    with pytest.raises(ValueError, match="no assistant request to select the session model"):
        read_claude_session_events(_session_file(tmp_path, warm, user, user), "reviewer", start_point=2)


def test_marker_in_a_user_tool_result_block_is_refused(tmp_path):
    # Witness for `_user_text`'s own refusal: user content blocks are text and
    # tool_result only, so this is the real shape the assistant scan cannot cover.
    user = {"type": "user", "sessionId": "synthetic-session",
            "message": {"role": "user", "content": [
                {"type": "tool_result", "content": [{"type": "text", "text": "AGCTL_STATE v1 ready"}]}]}}
    path = _session_file(tmp_path, _assistant(usage=_usage()), user)
    with pytest.raises(ValueError, match="AGCTL_STATE marker appears outside user text"):
        read_claude_session_events(path, "reviewer")


def test_stripped_fixture_uses_redacted_content_and_normalizes_four_usage_classes():
    events = read_claude_session_events(FIXTURES / "claude-session-stripped.jsonl", "reviewer")
    assert events == [
        {"session_id": "synthetic-claude-stripped", "seq": 0, "type": "session_start", "role": "reviewer", "model": "synthetic-claude-model", "is_sidechain": False},
        {"session_id": "synthetic-claude-stripped", "seq": 1, "type": "request", "fresh_input": 12, "cache_read": 8, "cache_write": 0, "output": 2, "prompt_tokens": 20, "tool_calls": 0, "is_sidechain": False},
    ]


def test_session_id_is_taken_from_entries_and_missing_ids_on_nonmessages_are_skipped(tmp_path):
    entries = [
        {"type": "file-history-delta", "snapshot": {"synthetic": True}},
        _assistant(usage=_usage()),
    ]
    events = read_claude_session_events(_session_file(tmp_path, *entries), "reviewer")
    assert events[0]["session_id"] == "synthetic-session"


def test_no_session_id_anywhere_is_refused_with_line(tmp_path):
    path = _session_file(tmp_path, {"type": "file-history-snapshot", "snapshot": {}})
    with pytest.raises(ValueError, match=r"claude\.jsonl:line 1: no session id found"):
        read_claude_session_events(path, "reviewer")


def test_distinct_session_ids_are_refused_and_both_are_named(tmp_path):
    first = _assistant(usage=_usage())
    second = _assistant(usage=_usage())
    second["sessionId"] = "other-session"
    path = _session_file(tmp_path, first, second)
    with pytest.raises(ValueError, match=r"mixed session ids 'synthetic-session' and 'other-session'"):
        read_claude_session_events(path, "reviewer")


@pytest.mark.parametrize("bad_id", ["", "  ", 3, None])
def test_blank_or_non_string_session_id_is_refused(tmp_path, bad_id):
    entry = _assistant(usage=_usage())
    entry["sessionId"] = bad_id
    with pytest.raises(ValueError, match="sessionId must be a non-empty string"):
        read_claude_session_events(_session_file(tmp_path, entry), "reviewer")


def test_supplied_session_id_must_match_transcript(tmp_path):
    path = _session_file(tmp_path, _assistant(usage=_usage()))
    with pytest.raises(ValueError, match="session id is 'synthetic-session', not 'expected'"):
        read_claude_session_events(path, "reviewer", "expected")
    assert read_claude_session_events(path, "reviewer", "synthetic-session")[0]["session_id"] == "synthetic-session"


def test_role_is_mandatory_nonempty_and_trimmed():
    path = FIXTURES / "claude-session-clean.jsonl"
    for role in (None, " \t "):
        with pytest.raises(ValueError, match="--role requires a non-empty role"):
            read_claude_session_events(path, role)
    assert read_claude_session_events(path, " reviewer ")[0]["role"] == "reviewer"


@pytest.mark.parametrize("bad_usage", [None, [], "invalid"])
def test_assistant_without_dictionary_usage_is_refused(tmp_path, bad_usage):
    path = _session_file(tmp_path, _assistant(usage=bad_usage))
    with pytest.raises(ValueError, match=r"claude\.jsonl:line 1: assistant entry requires usage"):
        read_claude_session_events(path, "reviewer")


def test_assistant_without_message_object_is_refused_for_missing_usage(tmp_path):
    path = _session_file(tmp_path, {"type": "assistant", "sessionId": "synthetic-session"})
    with pytest.raises(ValueError, match="assistant entry requires usage"):
        read_claude_session_events(path, "reviewer")


@pytest.mark.parametrize(
    ("field", "bad"),
    [(field, bad) for field in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
     for bad in (True, -1, 1.5, None)],
)
def test_negative_or_noninteger_usage_counts_are_refused(tmp_path, field, bad):
    path = _session_file(tmp_path, _assistant(usage=_usage(**{field: bad})))
    with pytest.raises(ValueError, match=f"non-negative integer {field}"):
        read_claude_session_events(path, "reviewer")


@pytest.mark.parametrize("missing", ["input_tokens", "output_tokens"])
def test_missing_required_usage_counts_are_refused(tmp_path, missing):
    usage = _usage()
    del usage[missing]
    path = _session_file(tmp_path, _assistant(usage=usage))
    with pytest.raises(ValueError, match=f"non-negative integer {missing}"):
        read_claude_session_events(path, "reviewer")


def test_missing_cache_counts_mean_zero_not_missing_input(tmp_path):
    path = _session_file(tmp_path, _assistant(usage=_usage(input_tokens=42)))
    request = read_claude_session_events(path, "reviewer")[1]
    assert request["cache_read"] == request["cache_write"] == 0
    assert request["prompt_tokens"] == 42


def test_no_assistant_request_cannot_select_a_model(tmp_path):
    path = _session_file(tmp_path, {"type": "user", "sessionId": "synthetic-session"})
    with pytest.raises(ValueError, match="no assistant request to select the session model"):
        read_claude_session_events(path, "reviewer")


def test_first_assistant_request_requires_a_model(tmp_path):
    path = _session_file(tmp_path, _assistant(usage=_usage(), model=None))
    with pytest.raises(ValueError, match="first assistant request requires a non-empty model"):
        read_claude_session_events(path, "reviewer")


def test_later_missing_model_is_allowed_but_a_different_or_invalid_model_refuses(tmp_path):
    first = _assistant(usage=_usage())
    no_later_model = _assistant(usage=_usage(), model=None)
    assert len(read_claude_session_events(_session_file(tmp_path, first, no_later_model), "reviewer")) == 3

    changed = _assistant(usage=_usage(), model="other-model")
    with pytest.raises(ValueError, match="message.model differs from the session model"):
        read_claude_session_events(_session_file(tmp_path, first, changed), "reviewer")

    invalid = _assistant(usage=_usage(), model=17)
    with pytest.raises(ValueError, match="message.model must be a non-empty string"):
        read_claude_session_events(_session_file(tmp_path, first, invalid), "reviewer")


def test_only_user_text_emits_markers_and_quoted_text_is_not_a_marker(tmp_path):
    content = "\n".join(
        (
            "AGCTL_STATE v1 orientation_read",
            "AGCTL_STATE v1 ready",
            "AGCTL_STATE v1 subtask_start id=unit-1",
            "AGCTL_STATE v1 semantic_boundary id=unit-1 next=unit-2",
            "AGCTL_STATE v1 preparing_handoff",
            "AGCTL_STATE v1 handoff_complete",
            "Quoted: `AGCTL_STATE v1 ready`",
        )
    )
    entry = {"type": "user", "sessionId": "synthetic-session", "message": {"role": "user", "content": content}}
    path = _session_file(tmp_path, _assistant(usage=_usage()), entry)
    assert [event["tag"] for event in read_claude_session_events(path, "reviewer")[2:]] == [
        "orientation_read", "ready", "subtask_start", "semantic_boundary", "preparing_handoff", "handoff_complete"
    ]


def test_malformed_user_marker_is_refused_line_anchored(tmp_path):
    marker = {"type": "user", "sessionId": "synthetic-session", "message": {"role": "user", "content": "AGCTL_STATE v1 unknown"}}
    path = _session_file(tmp_path, _assistant(usage=_usage()), marker)
    with pytest.raises(ValueError, match=r"claude\.jsonl:line 2: malformed AGCTL_STATE marker"):
        read_claude_session_events(path, "reviewer")


@pytest.mark.parametrize(
    "fixture",
    ["claude-session-thinking-marker.jsonl", "claude-session-tool-result-marker.jsonl"],
)
def test_marker_in_thinking_or_tool_result_is_refused(fixture):
    path = FIXTURES / fixture
    with pytest.raises(ValueError, match="AGCTL_STATE marker appears outside user text"):
        read_claude_session_events(path, "reviewer")


def test_marker_in_attachment_or_system_entry_is_refused(tmp_path):
    # Real attachment entries carry their content under `attachment`/`rendered`,
    # never as a top-level `content` field.
    attachment = {
        "type": "attachment",
        "sessionId": "synthetic-session",
        "attachment": {"content": [{"type": "text", "text": "AGCTL_STATE v1 ready"}]},
        "rendered": "redacted",
    }
    system = {"type": "system", "sessionId": "synthetic-session", "content": "AGCTL_STATE v1 ready"}
    for entry in (attachment, system):
        path = _session_file(tmp_path, _assistant(usage=_usage()), entry)
        with pytest.raises(ValueError, match="AGCTL_STATE marker appears outside user text"):
            read_claude_session_events(path, "reviewer")


def test_unknown_entry_types_and_assistant_plain_text_markers_are_not_scanned(tmp_path):
    ignored = {"type": "api-request-shape", "sessionId": "synthetic-session", "payload": "redacted"}
    assistant = _assistant(usage=_usage(), content="AGCTL_STATE v1 ready")
    path = _session_file(tmp_path, ignored, assistant)
    assert [event["type"] for event in read_claude_session_events(path, "reviewer")] == ["session_start", "request"]


def test_invalid_user_text_shapes_are_refused(tmp_path):
    user = {"type": "user", "sessionId": "synthetic-session", "message": {"role": "user", "content": None}}
    with pytest.raises(ValueError, match="user message content must be text or content blocks"):
        read_claude_session_events(_session_file(tmp_path, _assistant(usage=_usage()), user), "reviewer")

    user["message"]["content"] = [{"type": "text"}]
    with pytest.raises(ValueError, match="user text block requires string text"):
        read_claude_session_events(_session_file(tmp_path, _assistant(usage=_usage()), user), "reviewer")


def test_non_user_text_and_unknown_content_blocks_are_ignored(tmp_path):
    user = {"type": "user", "sessionId": "synthetic-session", "message": {"role": "user", "content": ["not a block", {"type": "image", "data": "redacted"}, {"type": "tool_result", "content": []}]}}
    not_user_role = {"type": "user", "sessionId": "synthetic-session", "message": {"role": "system", "content": "AGCTL_STATE v1 ready"}}
    assistant = _assistant(
        usage=_usage(),
        content=[{"type": "text", "text": "redacted"}, {"type": "thinking", "thinking": "no marker"}],
    )
    path = _session_file(tmp_path, assistant, user, not_user_role)
    assert len(read_claude_session_events(path, "reviewer")) == 2


def test_compaction_requires_object_and_all_three_nonnegative_integer_counts(tmp_path):
    base = {"trigger": "auto", "preTokens": 100, "postTokens": 20, "durationMs": 5}
    for key in ("preTokens", "postTokens", "durationMs"):
        metadata = dict(base)
        del metadata[key]
        path = _session_file(tmp_path, {"type": "system", "compactMetadata": metadata})
        with pytest.raises(ValueError, match=f"compactMetadata requires a non-negative integer {key}"):
            read_claude_compactions(path)
    for key in ("preTokens", "postTokens", "durationMs"):
        for bad in (True, -1):
            metadata = dict(base, **{key: bad})
            path = _session_file(tmp_path, {"type": "system", "compactMetadata": metadata})
            with pytest.raises(ValueError, match=f"compactMetadata requires a non-negative integer {key}"):
                read_claude_compactions(path)

    path = _session_file(tmp_path, {"type": "system", "compactMetadata": None})
    with pytest.raises(ValueError, match="compactMetadata must be an object"):
        read_claude_compactions(path)


def test_bad_compaction_fixture_refuses_with_source_line():
    path = FIXTURES / "claude-session-bad-compaction.jsonl"
    with pytest.raises(ValueError, match=r"claude-session-bad-compaction\.jsonl:line 2: compactMetadata requires.*durationMs"):
        read_claude_session_events(path, "reviewer")


def test_transcript_reader_refuses_malformed_json_nonobject_and_invalid_utf8(tmp_path):
    # Streaming validation reaches each line in order, so the first line is a
    # valid assistant entry and the malformed second line is what is refused.
    malformed = tmp_path / "malformed.jsonl"
    malformed.write_text(
        json.dumps(_assistant(usage=_usage())) + "\n{bad json\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"malformed\.jsonl:line 2: malformed JSON"):
        read_claude_session_events(malformed, "reviewer")

    not_object = _session_file(tmp_path, ["not", "an", "object"])
    with pytest.raises(ValueError, match=r"claude\.jsonl:line 1: entry must be a JSON object"):
        read_claude_session_events(not_object, "reviewer")

    invalid_utf8 = tmp_path / "invalid-utf8.jsonl"
    invalid_utf8.write_bytes(b"\xff\n")
    with pytest.raises(ValueError, match=r"invalid-utf8\.jsonl:line 1: line is not valid UTF-8"):
        read_claude_session_events(invalid_utf8, "reviewer")


def test_advise_claude_session_wiring_and_existing_input_mode_errors_remain_exact():
    examples = Path(__file__).resolve().parents[2] / "examples" / "context"
    config = examples / "advice-pi.json"
    fixture = FIXTURES / "claude-session-clean.jsonl"
    status, _, error = _run(["context", "advise", "--config", str(config)])
    assert status == 2
    assert error.splitlines()[0] == (
        "[ERROR] agctl context advise: one of the arguments --events --pi-session "
        "--claude-session is required"
    )
    status, _, error = _run(
        ["context", "advise", "--config", str(config), "--events", str(examples / "events.jsonl"),
         "--start-point", "4"]
    )
    assert status == 2 and error.splitlines()[0] == "[ERROR] --start-point requires --claude-session"

    status, _, error = _run(
        ["context", "advise", "--config", str(config), "--claude-session", str(fixture)]
    )
    assert status == 2
    assert error.splitlines()[0] == f"[ERROR] {fixture}: --role is required with --claude-session"

    # A whole transcript begins warm, so it is refused with the start-point remedy.
    status, _, error = _run(
        ["context", "advise", "--config", str(config), "--claude-session", str(fixture),
         "--role", "implementer", "--session", "synthetic-claude-session", "--json"]
    )
    assert status == 2
    assert error.splitlines()[0] == (
        f"[ERROR] {fixture}: first request violates cold-successor invariant: pass "
        "--start-point LINE|UUID to observe only a post-orientation segment "
        "(boundary semantics are the caller's)"
    )

    status, stdout, stderr = _run(
        ["context", "advise", "--config", str(config), "--claude-session", str(fixture),
         "--role", "implementer", "--session", "synthetic-claude-session",
         "--start-point", "4", "--json"]
    )
    assert status == 0 and stderr == ""
    report = json.loads(stdout)
    assert report["schema"] == "compaction-advice/1"
    assert report["session"]["invalidated"] is True
    assert report["reason"] == "not an active, un-compacted productive generation"

    # A start point does not excuse a warm segment: starting at the third
    # response (cache_read 10) is refused by the observer itself, unchanged.
    status, _, error = _run(
        ["context", "advise", "--config", str(config), "--claude-session", str(fixture),
         "--role", "implementer", "--start-point", "8", "--json"]
    )
    assert status == 2
    assert error.splitlines()[0] == "[ERROR] first request violates cold-successor invariant"

    status, _, error = _run(
        ["context", "advise", "--config", str(config), "--events", str(examples / "events.jsonl"), "--role", "reviewer"]
    )
    assert status == 2 and error.splitlines()[0] == "[ERROR] --role requires --pi-session or --claude-session"
    status, _, error = _run(
        ["context", "advise", "--config", str(config), "--events", str(examples / "events.jsonl")]
    )
    assert status == 2 and error.splitlines()[0] == "[ERROR] --session is required with --events"

    status, _, error = _run(
        ["context", "advise", "--config", str(config), "--pi-session", str(FIXTURES / "pi-session-v3.jsonl")]
    )
    assert status == 2
    assert error.splitlines()[0] == f"[ERROR] {FIXTURES / 'pi-session-v3.jsonl'}: --role is required with --pi-session"


def test_advise_transcript_flags_are_mutually_exclusive():
    examples = Path(__file__).resolve().parents[2] / "examples" / "context"
    config = examples / "advice.json"
    fixture = FIXTURES / "claude-session-clean.jsonl"
    status, _, error = _run(
        ["context", "advise", "--config", str(config), "--events", str(examples / "events.jsonl"),
         "--claude-session", str(fixture), "--role", "reviewer", "--session", "synthetic-claude-session"]
    )
    assert status == 2 and "not allowed with argument" in error

    status, _, error = _run(
        ["context", "advise", "--config", str(config), "--pi-session", str(FIXTURES / "pi-session-v3.jsonl"),
         "--claude-session", str(fixture), "--role", "reviewer"]
    )
    assert status == 2 and "not allowed with argument" in error


def test_every_canonical_event_states_its_sidechain_and_only_the_subagent_says_true():
    # Both directions, not merely the presence of a key: the subagent's request
    # and its marker are True, the main chain's session_start, markers and
    # requests are False. A key hardcoded to one value fails here.
    events = read_claude_session_events(FIXTURES / "claude-session-lifetimes.jsonl", "controller")
    assert events[0]["is_sidechain"] is False
    assert [event["seq"] for event in events if event["is_sidechain"] is True] == [7, 8]
    assert [event["seq"] for event in events if event["is_sidechain"] is False] == [
        0, 1, 2, 3, 4, 5, 6, 9, 10
    ]
    # On EVERY event type the reader emits, not only on requests.
    assert {event["type"] for event in events} == {"session_start", "request", "marker"}
    assert all("is_sidechain" in event for event in events)


def test_a_subagent_transcript_states_the_sidechain_on_its_own_session_start(tmp_path):
    entry = _assistant(usage=_usage())
    entry["isSidechain"] = True
    events = read_claude_session_events(_session_file(tmp_path, entry), "reviewer")
    assert events[0]["is_sidechain"] is True and events[1]["is_sidechain"] is True


def test_one_response_must_not_mix_sidechain_and_main_chain_lines(tmp_path):
    first = _assistant(usage=_usage(), message_id="msg-1")
    first["isSidechain"] = False
    second = _assistant(usage=_usage(), message_id="msg-1")
    second["isSidechain"] = True
    with pytest.raises(ValueError, match=r"claude\.jsonl:line 2: response id:msg-1 mixes"):
        read_claude_session_events(_session_file(tmp_path, first, second), "reviewer")


@pytest.mark.parametrize("bad", [1, 0, "true", None])
def test_a_non_boolean_isSidechain_is_refused(tmp_path, bad):
    entry = _assistant(usage=_usage())
    entry["isSidechain"] = bad
    with pytest.raises(ValueError, match=r"claude\.jsonl:line 1: isSidechain must be a boolean"):
        read_claude_session_events(_session_file(tmp_path, entry), "reviewer")


def test_tool_calls_are_summed_across_one_responses_content_block_lines(tmp_path):
    # One response written as two block lines; the tool calls belong to the
    # response, so they are counted over the group, not per line.
    first = _assistant(usage=_usage(), message_id="msg-1",
                       content=[{"type": "tool_use", "name": "synthetic-tool", "input": {}}])
    second = _assistant(usage=_usage(), message_id="msg-1",
                        content=[{"type": "tool_use", "name": "synthetic-tool", "input": {}},
                                 {"type": "tool_use", "name": "synthetic-tool", "input": {}}])
    events = read_claude_session_events(_session_file(tmp_path, first, second), "reviewer")

    assert events[1]["tool_calls"] == 3
    assert events[1]["is_sidechain"] is False
