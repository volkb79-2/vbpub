"""One builder for next action / growth note / bounded orientation (step 6 slice 2)."""

from __future__ import annotations

import pytest

from agctl.context import Pricing
from agctl.controller import context_policy as cp
from agctl.controller import orientation as o


# --- growth note: the ctx-hooks.py wording --------------------------------------------------


def test_growth_note_matches_the_legacy_hook_wording():
    assert o.growth_note(150000, None, 20, 300000, "forced yield") == "[ctx 150k]"
    assert o.growth_note(150000, 0, 20, 300000, "forced yield") == "[ctx 150k]"
    text = o.growth_note(150000, 112000, 20, 300000, "forced yield")
    assert text == (
        "[ctx 150k | +38k over 20 tool calls since the last marker "
        "(~1900 tokens/call) | ~78 calls to the 300k forced yield at this rate]"
    )
    # no extrapolation when calls are zero, growth is not positive, or the target is reached
    assert o.growth_note(150000, 112000, 0, 300000, "forced yield") == (
        "[ctx 150k | +38k over 0 tool calls since the last marker]"
    )
    assert o.growth_note(100000, 120000, 5, 300000, "forced yield") == (
        "[ctx 100k | +-20k over 5 tool calls since the last marker]"
    )
    assert o.growth_note(300000, 250000, 5, 300000, "forced yield") == (
        "[ctx 300k | +50k over 5 tool calls since the last marker]"
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ((True, None, 1, 300000, "forced yield"), "fill must be"),
        ((-1, None, 1, 300000, "forced yield"), "fill must be"),
        ((100, True, 1, 300000, "forced yield"), "previous must be"),
        ((100, -1, 1, 300000, "forced yield"), "previous must be"),
        ((100, 50, True, 300000, "forced yield"), "calls must be"),
        ((100, 50, -1, 300000, "forced yield"), "calls must be"),
        ((100, 50, 1, True, "forced yield"), "target must be"),
        ((100, 50, 1, 0, "forced yield"), "target must be"),
        ((100, 50, 1, 300000, ""), "label must be"),
    ],
)
def test_growth_note_refuses_malformed_arguments(args, message):
    with pytest.raises(ValueError, match=message):
        o.growth_note(*args)


# --- next action from an engine decision -----------------------------------------------------


def test_next_action_covers_controller_and_worker_ladders_and_never_agent():
    controller = cp.PolicyEngine(env={})
    assert o.next_action(controller.decision("claude-hook", {
        "session_id": "s", "seq": 0, "kind": "request_usage", "fill": 1000})) is None
    inform = controller.decision("claude-hook", {
        "session_id": "s", "seq": 1, "kind": "request_usage", "fill": 200000})
    assert inform["urgency"] == "inform"
    assert o.next_action(inform).startswith("finish the current unit of work")
    urge = controller.decision("claude-hook", {
        "session_id": "s", "seq": 2, "kind": "request_usage", "fill": 250000})
    assert "STOP voluntarily" in o.next_action(urge)
    forced = controller.decision("claude-hook", {
        "session_id": "s", "seq": 3, "kind": "tool_call", "fill": 300000})
    assert o.next_action(forced).startswith("FORCED YIELD")

    worker = {"sessionId": "s", "seq": 0, "type": "startup", "role": "controller", "model": "m",
              "ladder": "worker"}
    soft = controller.decision("pi-extension", {**worker, "seq": 1, "type": "request_usage",
                                                 "tokens": 220000})
    assert "subtask boundary" in o.next_action(soft)
    forced_worker = controller.decision("pi-extension", {**worker, "seq": 2, "type": "request_usage",
                                                          "tokens": 252000})
    assert "priming brief" in o.next_action(forced_worker)
    # grace is 8: calls 1..8 pass, the 9th is blocked
    for seq in range(3, 12):
        blocked = controller.decision("pi-extension", {**worker, "seq": seq, "type": "tool_call",
                                                       "tokens": 252000})
    assert blocked["action"] == "block"
    assert o.next_action(blocked).startswith("this run must yield now")

    agent = controller.decision("pi-extension", {"sessionId": "s2", "seq": 0, "type": "request_usage",
                                                  "tokens": 200000, "ladder": "agent"})
    assert o.next_action(agent) is None


def test_next_action_refuses_bad_decisions():
    with pytest.raises(ValueError, match="decision must be a mapping"):
        o.next_action("nope")
    with pytest.raises(ValueError, match="unknown ladder"):
        o.next_action({"ladder": "weird", "urgency": "inform"})
    assert o.next_action({"ladder": "controller", "urgency": "marker"}) is None
    assert o.next_action({"ladder": "controller", "urgency": "reset"}) is None


# --- bounded orientation: pending work and the once-only delivery ---------------------------


def test_pending_work_tracks_jobs_wakeups_and_monitors_and_survives_compaction():
    work = o.PendingWork()
    assert work.render() == []
    work.add_job("run-1", "/wt/a").add_wakeup("w1", 600).add_monitor("gate-watch")
    assert work.render() == [
        "- job run-1 (/wt/a) [running]",
        "- wake-up w1 after 600s",
        "- monitor gate-watch",
    ]
    work.finish_job("run-1")
    work.fire_wakeup("w1")
    work.stop_monitor("gate-watch")
    assert work.render() == []

    # the orientation carries the pending list and delivers once per (session, event)
    orientation = o.Orientation()
    orientation.pending("s1").add_job("run-2", "/wt/b").add_wakeup("w2", 30).add_monitor("m")
    first = orientation.render("s1", "ev-1", growth="[ctx 150k]", next_action="continue")
    assert first is not None
    assert first.splitlines() == [
        "[ctx 150k]",
        "NEXT ACTION: continue",
        o.IN_FLIGHT_HEADER.rstrip("\n"),
        "- job run-2 (/wt/b) [running]",
        "- wake-up w2 after 30s",
        "- monitor m",
    ]
    assert orientation.render("s1", "ev-1", growth="[ctx 150k]", next_action="continue") is None
    assert orientation.render("s1", "ev-2") is not None  # a new event is delivered

    # a supported compaction re-emits the same pending work as a NEW event
    compacted = orientation.on_compaction("s1", "compact-1")
    assert compacted is not None
    assert compacted.startswith(o.COMPACTED_PREFIX)
    assert "- job run-2 (/wt/b) [running]" in compacted
    assert "- wake-up w2 after 30s" in compacted
    assert "- monitor m" in compacted
    assert orientation.on_compaction("s1", "compact-1") is None  # once, even for the re-emission
    with_extra = orientation.on_compaction("s1", "compact-2", extra="RESUME READ: handover")
    lines = with_extra.splitlines()
    assert lines[0] == o.COMPACTED_PREFIX
    assert lines[-1] == "RESUME READ: handover"
    assert "- monitor m" in lines

    # a decision passed to on_compaction contributes the NEXT ACTION line
    with_decision = orientation.on_compaction(
        "s2", "compact-3", decision={"ladder": "controller", "urgency": "urge"})
    assert "NEXT ACTION: at the next semantic boundary STOP voluntarily" in with_decision
    agent_decision = {"ladder": "agent", "urgency": "agent_soft"}
    marker_only = orientation.render("s3", "ev-1", next_action=o.next_action(agent_decision))
    assert marker_only is None  # a spawned session gets no NEXT ACTION at all

    # pending() is per session and validates the id
    assert orientation.pending("s1") is not orientation.pending("s2")
    with pytest.raises(ValueError, match="session_id must be"):
        orientation.pending("")


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda w: w.add_job("", "/wt"), "run must be"),
        (lambda w: w.add_job("r", ""), "worktree must be"),
        (lambda w: w.finish_job("missing"), "unknown job"),
        (lambda w: w.add_wakeup("", 10), "wakeup id must be"),
        (lambda w: w.add_wakeup("w", 0), "after_seconds must be"),
        (lambda w: w.add_wakeup("w", True), "after_seconds must be"),
        (lambda w: w.fire_wakeup("missing"), "unknown wake-up"),
        (lambda w: w.add_monitor(""), "monitor name must be"),
        (lambda w: w.stop_monitor("missing"), "unknown monitor"),
    ],
)
def test_pending_work_refuses_unknown_or_malformed_items(call, message):
    with pytest.raises(ValueError, match=message):
        call(o.PendingWork())


def test_pending_work_refuses_a_duplicate_monitor():
    work = o.PendingWork().add_monitor("m")
    with pytest.raises(ValueError, match="already pending"):
        work.add_monitor("m")


def test_bound_and_build_orientation_are_bounded_and_ordered():
    assert o.bound("short", 10) == "short"
    cut = o.bound("x" * 20 + " in-panel text", 30)
    assert cut.startswith("x" * (30 - len(o.TRUNCATED_MARKER))) and cut.endswith(o.TRUNCATED_MARKER)
    assert len(cut) <= 30
    tiny = o.bound("abcdef", 3)
    assert tiny == o.TRUNCATED_MARKER  # keep drops to 0: the marker itself
    with pytest.raises(ValueError, match="text must be a string"):
        o.bound(None, 10)
    with pytest.raises(ValueError, match="max_chars must be a positive integer"):
        o.bound("x", 0)

    assert o.build_orientation() == ""
    assert o.build_orientation(growth="[ctx 10k]") == "[ctx 10k]"
    assert o.build_orientation(growth="[ctx 10k]", extra="tail").splitlines() == ["[ctx 10k]", "tail"]
    pending = o.PendingWork().add_monitor("m")
    full = o.build_orientation(growth="[ctx 10k]", next_action="continue", pending=pending, extra="tail")
    assert full.splitlines() == ["[ctx 10k]", "NEXT ACTION: continue",
                                 o.IN_FLIGHT_HEADER.rstrip("\n"), "- monitor m", "tail"]
    # empty pending renders no header; empty extra renders nothing
    assert o.build_orientation(pending=o.PendingWork(), extra="") == ""
    assert o.build_orientation(extra="only-extra") == "only-extra"
    # the next action line goes through the templates builder (a blank action refuses)
    with pytest.raises(Exception, match="non-empty action"):
        o.build_orientation(next_action="  ")


def test_delivery_once_validates_and_dedupes():
    delivery = o.Delivery()
    assert delivery.once("s", "e", "text") == "text"
    assert delivery.once("s", "e", "text") is None
    assert delivery.once("s", "e2", "text") == "text"
    with pytest.raises(ValueError, match="session_id must be"):
        delivery.once("", "e", "text")
    with pytest.raises(ValueError, match="event_id must be"):
        delivery.once("s", "", "text")
    with pytest.raises(ValueError, match="text must be a non-empty string"):
        delivery.once("s", "e3", "")


# --- orientation attribution and spawned-session advice ------------------------------------


def test_orientation_cost_attributes_rows_to_their_source():
    pricing = Pricing(fresh=1.0, cache_read=0.1, output=2.0)
    ledger = o.orientation_cost(
        [
            {"source": "AGENTS.md", "fresh_tokens": 74203, "output_tokens": 0},
            {"source": "STATE.md", "fresh_tokens": 10000, "output_tokens": 500},
            {"source": "STATE.md", "fresh_tokens": 2000, "output_tokens": 0},
        ],
        pricing,
        miss_fraction=0.0,
    )
    assert ledger["ready_context"] == 74203 + 10000 + 2000
    assert [row["source"] for row in ledger["rows"]] == ["AGENTS.md", "STATE.md", "STATE.md"]
    assert ledger["rows"][0]["prompt_tokens"] == 74203
    assert ledger["sources"]["AGENTS.md"]["requests"] == 1
    assert ledger["sources"]["STATE.md"]["requests"] == 2
    assert ledger["sources"]["STATE.md"]["fresh_tokens"] == 12000
    assert ledger["sources"]["STATE.md"]["output_tokens"] == 500
    assert ledger["sources"]["STATE.md"]["cost_usd"] == pytest.approx(
        ledger["rows"][1]["cost_usd"] + ledger["rows"][2]["cost_usd"]
    )
    # a dict pricing is accepted through the context model's own type
    as_dict = o.orientation_cost(
        [{"fresh_tokens": 1000, "output_tokens": 10}],
        {"fresh": 1.0, "cache_read": 0.1, "output": 2.0},
        0.0,
    )
    assert as_dict["rows"][0]["source"] == "unspecified"
    assert as_dict["sources"]["unspecified"]["fresh_tokens"] == 1000


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        (["not a mapping"], "orientation entry must be a mapping"),
        ([{"source": "", "fresh_tokens": 1, "output_tokens": 0}], "source must be a non-empty string"),
        ([{"fresh_tokens": 1}], "missing 'output_tokens'"),
        ([{"fresh_tokens": -1, "output_tokens": 0}], "fresh_tokens must be"),
    ],
)
def test_orientation_cost_refuses_malformed_entries(entries, message):
    with pytest.raises(ValueError, match=message):
        o.orientation_cost(entries, {"fresh": 1.0, "cache_read": 0.1, "output": 2.0}, 0.0)


def test_spawned_advice_is_marker_only_with_the_forward_handoff_path():
    assert o.spawned_advice(None, 200000) == {
        "ladder": "agent", "soft_tokens": 200000, "forced": False, "action": "allow",
        "state": "unknown", "advice": None,
    }
    below = o.spawned_advice(199999, 200000)
    assert below["state"] == "below_soft" and below["advice"] is None
    at = o.spawned_advice(200000, 200000)
    assert at["state"] == "agent_soft" and at["action"] == "note" and at["forced"] is False
    assert at["advice"].startswith("[agent] Past 200k: at the next semantic boundary")
    assert o.FORWARD_HANDOFF_PATH in at["advice"]
    assert o.WEIGH in at["advice"]
    with pytest.raises(ValueError, match="soft_tokens must be a positive integer"):
        o.spawned_advice(1, 0)
    with pytest.raises(ValueError, match="fill must be"):
        o.spawned_advice(-1, 200000)
    with pytest.raises(ValueError, match="fill must be"):
        o.spawned_advice(True, 200000)


# --- WEIGH equality with ctx-hooks.py (step 6 slice 4) ------------------------------------


def test_weigh_equals_the_ctx_hooks_module_weigh():
    """The hook's WEIGH sentence and orientation.WEIGH are one text (a test holds them equal)."""
    import importlib.util
    from pathlib import Path

    hook = Path(__file__).resolve().parents[2] / "scripts" / "controller" / "hooks" / "ctx-hooks.py"
    spec = importlib.util.spec_from_file_location("ctx_hooks_weigh_probe", hook)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.WEIGH == o.WEIGH
