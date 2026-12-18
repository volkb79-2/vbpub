"""Lifetime grouping tests: resume-to-yield intervals, sidechain scoping, fail-closed keys."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from cli_extended import CliIdentity

from agctl.cli import build_cli
from agctl.context.claude_session import read_claude_session_events
from agctl.context.lifetime import group_lifetimes, load_events, render_lifetimes
from agctl.context.pi_session import read_pi_session_events

FIXTURES = Path(__file__).parent / "fixtures"
EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "context"


def _run(argv: list[str]) -> tuple[int, str, str]:
    app = build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))
    stdout, stderr = io.StringIO(), io.StringIO()
    status = app.run(argv=argv, stdout=stdout, stderr=stderr)
    return status, stdout.getvalue(), stderr.getvalue()


def _start(seq: int = 0, *, session_id: str = "synthetic-chain", sidechain: bool = False,
           role: str = "implementer", model: str = "synthetic-model") -> dict:
    return {"session_id": session_id, "seq": seq, "type": "session_start", "role": role,
            "model": model, "is_sidechain": sidechain}


def _request(seq: int, *, session_id: str = "synthetic-chain", sidechain: bool = False,
             tool_calls: object = 0, fresh: int = 10, cache_read: int = 0,
             cache_write: int = 0, output: int = 1) -> dict:
    event = {"session_id": session_id, "seq": seq, "type": "request", "fresh_input": fresh,
             "cache_read": cache_read, "cache_write": cache_write, "output": output,
             "prompt_tokens": fresh + cache_read + cache_write, "is_sidechain": sidechain}
    if tool_calls is not None:
        event["tool_calls"] = tool_calls
    return event


def _marker(seq: int, tag: str, *, session_id: str = "synthetic-chain",
            sidechain: bool = False) -> dict:
    return {"session_id": session_id, "seq": seq, "type": "marker", "tag": tag,
            "is_sidechain": sidechain}


def test_claude_sidechain_fixture_reports_parent_and_sidechain_intervals_separately():
    events = read_claude_session_events(FIXTURES / "claude-session-lifetimes.jsonl", "controller")
    report = group_lifetimes(events)

    assert report["schema"] == "context-lifetime/1"
    intervals = report["intervals"]
    # Two resume-to-yield intervals on the main chain, and the subagent's one
    # interval beside them: the sidechain is never pooled with its parent.
    assert [(row["is_sidechain"], row["closed_by"], row["requests"]) for row in intervals] == [
        (False, "handoff_complete", 2),
        (False, "handoff_complete", 1),
        (True, "handoff_complete", 1),
    ]
    parent_first, parent_second, subagent = intervals
    assert (parent_first["fresh_input"], parent_first["cache_read"],
            parent_first["cache_write"], parent_first["output"]) == (30, 10, 0, 3)
    assert parent_first["tool_calls"] == 2 and parent_first["start_seq"] == 2
    assert parent_second["fresh_input"] == 30 and parent_second["tool_calls"] == 0
    assert (subagent["fresh_input"], subagent["output"], subagent["tool_calls"]) == (5, 1, 1)
    # The parent chain's own session_start names role/model; the interleaved
    # sidechain has no session_start of its own, so its key says `unknown`
    # instead of borrowing the parent's identity.
    assert (parent_first["group"]["role"], parent_first["group"]["model"]) == (
        "controller", "synthetic-lifetime-model")
    assert subagent["group"]["role"] == "unknown" and subagent["group"]["model"] == "unknown"


def test_two_resume_to_yield_intervals_carry_their_own_token_counts_and_tool_calls():
    events = [
        _start(),
        _request(1, fresh=100, cache_read=0, cache_write=5, output=10, tool_calls=1),
        _request(2, fresh=200, cache_read=100, cache_write=0, output=20, tool_calls=3),
        _marker(3, "handoff_complete"),
        _request(4, fresh=7, cache_read=300, cache_write=0, output=70, tool_calls=0),
        _marker(5, "session_end"),
    ]
    report = group_lifetimes(events)

    first, second = report["intervals"]
    assert (first["fresh_input"], first["cache_read"], first["cache_write"], first["output"],
            first["tool_calls"], first["requests"]) == (300, 100, 5, 30, 4, 2)
    assert (second["fresh_input"], second["cache_read"], second["cache_write"], second["output"],
            second["tool_calls"], second["requests"]) == (7, 300, 0, 70, 0, 1)
    assert (first["closed"], first["closed_by"], first["last_seq"]) == (True, "handoff_complete", 3)
    assert (second["closed"], second["closed_by"], second["last_seq"]) == (True, "session_end", 5)


def test_an_interval_still_open_at_the_end_of_the_input_says_so():
    report = group_lifetimes([_start(), _request(1), _request(2)])
    row = report["intervals"][0]
    assert row["closed"] is False and row["closed_by"] is None
    assert (row["start_seq"], row["last_seq"], row["requests"]) == (1, 2, 2)


def test_consecutive_enders_close_once_and_never_open_an_empty_interval():
    events = [
        _marker(1, "handoff_complete"),      # end before any request: nothing to close
        _request(2, fresh=4),
        _marker(3, "handoff_complete"),      # closes the only interval
        _marker(4, "session_end"),          # already closed: closes nothing
        _marker(5, "semantic_boundary"),    # a boundary INSIDE a lifetime, no interval
    ]
    report = group_lifetimes(events)
    assert len(report["intervals"]) == 1
    assert report["intervals"][0]["closed_by"] == "handoff_complete"
    assert report["intervals"][0]["requests"] == 1


def test_a_self_compaction_also_ends_a_lifetime():
    events = [_start(), _request(1), _marker(2, "in_place_compaction"), _request(3)]
    first, second = group_lifetimes(events)["intervals"]
    assert first["closed_by"] == "in_place_compaction"
    assert second["closed_by"] is None and second["closed"] is False


def test_undeliverable_grouping_components_are_reported_as_unknown_not_guessed():
    events = [_start(role="reviewer", model="synthetic-model"), _request(1, tool_calls=None)]
    report = group_lifetimes(events)
    row = report["intervals"][0]

    # The literal `unknown`, in the key itself, for every component the canonical
    # events do not carry. A substituted guess (the model's name, the role, a
    # default effort, a "0 tool calls") would pass a weaker assertion and fail here.
    assert row["group"] == {
        "role": "reviewer",
        "model": "synthetic-model",
        "effort": "unknown",
        "blocks": "unknown",
        "task_class": "unknown",
    }
    assert row["tool_calls"] == "unknown"
    for field in ("effort", "blocks", "task_class"):
        assert report["derivation"][field].startswith("unavailable:")
    assert "cannot derive it" in report["derivation"]["effort"]
    assert report["derivation"]["role"].startswith("this chain's own session_start")


def test_a_pi_session_lifetime_is_one_chain_and_reports_the_tool_calls_it_measured():
    events = read_pi_session_events(FIXTURES / "pi-session-v3.jsonl", "implementer")
    row = group_lifetimes(events)["intervals"][0]
    assert row["is_sidechain"] is False and row["closed"] is False
    assert (row["fresh_input"], row["cache_read"], row["cache_write"], row["output"]) == (16, 14, 4, 7)
    assert row["tool_calls"] == 0
    assert row["group"]["role"] == "implementer" and row["group"]["model"] == "synthetic-model"


@pytest.mark.parametrize(
    ("events", "match"),
    [
        ([{"seq": 0, "type": "marker", "tag": "ready", "is_sidechain": False}],
         "session_id required"),
        (["not an event"], "event must be an object"),
        ([dict(_start(), seq=1.5)], "seq must be a non-negative integer"),
        ([dict(_start(), seq=-1)], "seq must be a non-negative integer"),
        ([{"session_id": "synthetic-chain", "seq": 0, "type": "marker", "tag": "ready"}],
         "no is_sidechain; a lifetime cannot be scoped without it"),
        ([dict(_start(), is_sidechain=1)], "is_sidechain must be a boolean"),
        ([_start(), _start(seq=1)], "duplicate session_start"),
        ([dict(_start(), role="  ")], "session_start requires a non-empty role"),
        ([dict(_start(), model=None)], "session_start requires a non-empty model"),
        ([_start(), _request(1), dict(_request(1))], "duplicate seq 1"),
        ([_start(), _marker(1, "not_a_marker")], "unknown marker tag 'not_a_marker'"),
        ([_start(), {"session_id": "synthetic-chain", "seq": 1, "type": "usage",
                     "is_sidechain": False}], "unknown event type 'usage'"),
        ([_start(), {k: v for k, v in _request(1).items() if k != "output"}],
         "request requires a non-negative integer output"),
        ([_start(), dict(_request(1), fresh_input=True)],
         "request requires a non-negative integer fresh_input"),
        ([_start(), dict(_request(1), tool_calls=-1)],
         "request tool_calls must be a non-negative integer"),
    ],
)
def test_an_unscopable_or_malformed_event_is_refused(events, match):
    with pytest.raises(ValueError, match=match):
        group_lifetimes(events)


def test_render_names_each_interval_and_its_grouping_key():
    events = [_start(), _request(1), _marker(2, "handoff_complete"), _request(3)]
    rendered = render_lifetimes(group_lifetimes(events)).splitlines()
    assert len(rendered) == 2
    assert rendered[0].startswith("synthetic-chain sidechain=no: interval 1 seq 1-2 closed by handoff_complete;")
    assert "tool_calls 0" in rendered[0] and "role=implementer model=synthetic-model" in rendered[0]
    assert " open;" in rendered[1] and "effort=unknown" in rendered[1]
    assert render_lifetimes({"intervals": []}) == "no interval (no request in the input)"


def test_lifetime_verb_reads_a_claude_transcript_and_keeps_the_sidechain_apart():
    status, stdout, stderr = _run(
        ["context", "lifetime", "--claude-session",
         str(FIXTURES / "claude-session-lifetimes.jsonl"), "--role", "controller", "--json"]
    )
    assert status == 0 and stderr == ""
    report = json.loads(stdout)
    assert report["schema"] == "context-lifetime/1"
    assert [(row["is_sidechain"], row["requests"]) for row in report["intervals"]] == [
        (False, 2), (False, 1), (True, 1)
    ]

    status, stdout, _ = _run(
        ["context", "lifetime", "--claude-session",
         str(FIXTURES / "claude-session-lifetimes.jsonl"), "--role", "controller"]
    )
    assert status == 0
    assert stdout.splitlines()[0].startswith("synthetic-lifetime-session sidechain=no: interval 1")


def test_lifetime_verb_reads_a_pi_transcript_and_names_the_file_on_a_grouping_refusal(tmp_path: Path):
    status, stdout, _ = _run(
        ["context", "lifetime", "--pi-session", str(FIXTURES / "pi-session-v3.jsonl"),
         "--role", "implementer", "--json"]
    )
    assert status == 0 and json.loads(stdout)["intervals"][0]["tool_calls"] == 0

    event_file = tmp_path / "lifetime-unscopable.jsonl"
    event_file.write_text(
        json.dumps({"session_id": "synthetic-chain", "seq": 0, "type": "marker",
                    "tag": "ready"}) + "\n",
        encoding="utf-8",
    )
    status, _, error = _run(["context", "lifetime", "--events", str(event_file), "--json"])
    assert status == 2
    assert error.splitlines()[0] == (
        f"[ERROR] {event_file}: session 'synthetic-chain' seq 0: no is_sidechain; "
        "a lifetime cannot be scoped without it"
    )


def test_lifetime_verb_wiring_errors_are_exact():
    status, _, error = _run(["context", "lifetime"])
    assert status == 2
    assert error.splitlines()[0] == (
        "[ERROR] agctl context lifetime: one of the arguments --events --pi-session "
        "--claude-session is required"
    )
    status, _, error = _run(
        ["context", "lifetime", "--claude-session", str(FIXTURES / "pi-session-v3.jsonl")]
    )
    assert status == 2 and error.splitlines()[0] == (
        f"[ERROR] {FIXTURES / 'pi-session-v3.jsonl'}: --role is required with --claude-session"
    )
    status, _, error = _run(
        ["context", "lifetime", "--pi-session", str(FIXTURES / "pi-session-v3.jsonl")]
    )
    assert status == 2 and error.splitlines()[0] == (
        f"[ERROR] {FIXTURES / 'pi-session-v3.jsonl'}: --role is required with --pi-session"
    )
    status, _, error = _run(
        ["context", "lifetime", "--events", str(EXAMPLES / "events.jsonl"),
         "--pi-session", str(FIXTURES / "pi-session-v3.jsonl"), "--role", "implementer"]
    )
    assert status == 2 and "not allowed with argument" in error


def test_events_input_groups_the_committed_reference_file():
    report = group_lifetimes(load_events(EXAMPLES / "events.jsonl"))
    assert [(row["session_id"], row["closed_by"]) for row in report["intervals"]] == [
        ("impl-1", "handoff_complete"),
        ("impl-2", "handoff_complete"),
        ("impl-3", "handoff_complete"),
        ("impl-live", None),
    ]
    # The reference file states no tool-call counts, so the verb says `unknown`
    # rather than reporting a zero it never measured.
    assert {row["tool_calls"] for row in report["intervals"]} == {"unknown"}
