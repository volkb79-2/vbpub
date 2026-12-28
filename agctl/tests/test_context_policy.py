"""Shared context policy: canonical events, derived inputs, legacy ladder, dual-adapter parity."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agctl import controller_config as cc
from agctl.controller import context_policy as cp


def _snap(tmp_path: Path, *, host: str | None = None, env: dict[str, str] | None = None):
    host_path = tmp_path / "controller.toml"
    if host is not None:
        host_path.write_text(host, encoding="utf-8")
    return cc.snapshot(
        env=env or {},
        base=tmp_path,
        live=tmp_path / "nolive",
        host_path=host_path,
    )


class FakeSnapshot:
    """Minimal snapshot double: dotted key -> value, every source a fixed label."""

    schema_version = 1

    def __init__(self, values: dict[str, object], source: str = "host") -> None:
        self.values = values
        self.source_label = source

    def value(self, key: str):
        return self.values[key]

    def field(self, key: str):
        return SimpleNamespace(source=self.source_label)


def _dummy_snapshot(controller: dict[str, int] | None = None, worker: dict[str, int] | None = None,
                    texts: dict[str, str] | None = None):
    base_controller = {
        "inform_tokens": 200000,
        "urge_tokens": 250000,
        "force_tokens": 300000,
        "force_grace_calls": 0,
        "agent_soft_tokens": 200000,
    }
    base_worker = {
        "soft_tokens": 220000,
        "hard_tokens": 252000,
        "step_tokens": 20000,
        "window_reserve_tokens": 40000,
        "hard_grace_calls": 8,
        "hard_max_blocked": 8,
    }
    base_texts = {
        "status": "s {used}",
        "soft": "soft {used}",
        "soft_repeat": "repeat {used}",
        "hard": "hard {left}",
        "compacted": "compacted {left}",
        "blocked": "[context] Blocked {prime}",
        "blocked_repeat": "[context] Blocked repeat {prime}",
        "how": "how {prime}",
    }
    values: dict[str, object] = {}
    for key, value in (base_controller | (controller or {})).items():
        values[f"context.controller.{key}"] = value
    for key, value in (base_worker | (worker or {})).items():
        values[f"context.worker.{key}"] = value
    for key, value in (base_texts | (texts or {})).items():
        values[f"context.texts.{key}"] = value
    return FakeSnapshot(values)


# --- worker policy (E-021 contract) -------------------------------------------------------


def test_worker_policy_reads_typed_keys_and_env_overrides(tmp_path):
    snap = _snap(tmp_path)
    policy = cp.worker_policy(snap, {})
    assert policy["soft_tokens"] == 220000
    assert policy["hard_tokens"] == 252000
    assert policy["source"]["context.worker.soft_tokens"].endswith("controller.defaults.toml")
    assert policy["texts"]["how"].startswith("To yield:")

    overridden = cp.worker_policy(snap, {"E021_SOFT": "100000", "E021_HARD": ""})
    assert overridden["soft_tokens"] == 100000
    assert overridden["hard_tokens"] == 252000
    assert overridden["source"]["context.worker.soft_tokens"] == "env:E021_SOFT"
    assert overridden["source"]["context.worker.hard_tokens"].endswith("controller.defaults.toml")


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"E021_SOFT": "abc"}, "E021_SOFT must be an integer"),
        ({"E021_SOFT": "-1"}, "soft_tokens must be a non-negative integer"),
        ({"E021_SOFT": "0"}, "soft_tokens must be positive"),
        ({"E021_HARD": "0"}, "hard_tokens must be positive"),
        ({"E021_SOFT": "300000"}, "soft_tokens must not exceed hard_tokens"),
    ],
)
def test_worker_policy_refuses_bad_env_values(tmp_path, env, message):
    with pytest.raises(ValueError, match=message):
        cp.worker_policy(_snap(tmp_path), env)


def test_worker_policy_validates_snapshot_numbers_and_texts():
    with pytest.raises(ValueError, match="step_tokens must be positive"):
        cp.worker_policy(_dummy_snapshot(worker={"step_tokens": 0}), {})
    with pytest.raises(ValueError, match="context.worker.hard_tokens must be an integer"):
        cp.worker_policy(_dummy_snapshot(worker={"hard_tokens": True}), {})
    with pytest.raises(ValueError, match="context policy: texts.status is missing"):
        cp.worker_policy(_dummy_snapshot(texts={"status": None}), {})
    with pytest.raises(ValueError, match="texts.status names unknown field"):
        cp.worker_policy(_dummy_snapshot(texts={"status": "{bogus}"}), {})
    with pytest.raises(ValueError, match=r"texts\.how may not name \{how\}"):
        cp.worker_policy(_dummy_snapshot(texts={"how": "{how}"}), {})
    with pytest.raises(ValueError, match='texts.blocked must start with "\\[context\\] Blocked'):
        cp.worker_policy(_dummy_snapshot(texts={"blocked": "no prefix"}), {})


# --- legacy policy -------------------------------------------------------------------------


def test_legacy_policy_is_named_and_displays_each_source(tmp_path):
    policy = cp.legacy_policy(env={})
    assert policy["policy"] == "legacy"
    assert policy["controller"] == {
        "inform_tokens": 200000,
        "urge_tokens": 250000,
        "force_tokens": 300000,
        "force_grace_calls": 15,
        "agent_soft_tokens": 200000,
    }
    assert policy["source"]["context.controller.force_tokens"].endswith("controller.defaults.toml")
    assert policy["source"]["context.worker.hard_tokens"].endswith("controller.defaults.toml")

    snap = _snap(tmp_path, host="schema_version = 1\n[context.controller]\nforce_tokens = 310000\n")
    host = cp.legacy_policy(snap)
    assert host["controller"]["force_tokens"] == 310000
    assert host["source"]["context.controller.force_tokens"] == str(tmp_path / "controller.toml")


def test_legacy_policy_clamps_inverted_thresholds_and_validates_grace():
    inverted = _dummy_snapshot(controller={"inform_tokens": 200, "urge_tokens": 100, "force_tokens": 150})
    policy = cp.legacy_policy(inverted)
    assert policy["controller"]["inform_tokens"] == 200
    assert policy["controller"]["urge_tokens"] == 200
    assert policy["controller"]["force_tokens"] == 200
    assert policy["controller"]["force_grace_calls"] == 0
    with pytest.raises(ValueError, match="context.controller.inform_tokens must be an integer >= 1"):
        cp.legacy_policy(_dummy_snapshot(controller={"inform_tokens": 0}))
    with pytest.raises(ValueError, match="context.controller.force_grace_calls must be an integer >= 0"):
        cp.legacy_policy(_dummy_snapshot(controller={"force_grace_calls": -1}))


# --- derived inputs -----------------------------------------------------------------------


def test_resolve_model_window_requires_declared_agreement():
    config = SimpleNamespace(
        role_profiles=[
            SimpleNamespace(model="m1", provider="p1", context_window=100000),
            SimpleNamespace(model="m1", provider="p2", context_window=200000),
        ]
    )
    assert cp.resolve_model_window(config, "m1", "p1") == 100000
    assert cp.resolve_model_window(config, "other") is None
    with pytest.raises(ValueError, match="role profiles disagree on context_window"):
        cp.resolve_model_window(config, "m1")
    same = SimpleNamespace(role_profiles=[SimpleNamespace(model="m2", provider=None, context_window=64000)])
    assert cp.resolve_model_window(same, "m2") == 64000
    assert cp.resolve_model_window(same, "m2", "p1") is None


def test_hard_ceiling_from_window_reserve_and_smaller_harness_limit():
    derived = cp.hard_ceiling(1000000, 40000)
    assert derived == {
        "state": "available",
        "ceiling": 960000,
        "effective_window": 1000000,
        "limited_by": "model_window",
        "source": "derived",
        "evidence": {"model_window": 1000000, "harness_limit": None, "reserve": 40000,
                     "effective_window": 1000000, "limited_by": "model_window"},
    }
    smaller = cp.hard_ceiling(1000000, 40000, 328000)
    assert smaller["ceiling"] == 288000
    assert smaller["limited_by"] == "harness_limit"
    ignored = cp.hard_ceiling(1000000, 40000, 2000000)
    assert ignored["ceiling"] == 960000 and ignored["limited_by"] == "model_window"
    unknown = cp.hard_ceiling(None, 40000)
    assert unknown["state"] == "unavailable" and unknown["ceiling"] is None
    with pytest.raises(ValueError, match="reserve is required"):
        cp.hard_ceiling(1000000, None)
    with pytest.raises(ValueError, match="reserve must be less than the effective window"):
        cp.hard_ceiling(40000, 40000)
    with pytest.raises(ValueError, match="model_window must be"):
        cp.hard_ceiling(-1, 40000)
    with pytest.raises(ValueError, match="reserve must be"):
        cp.hard_ceiling(1000000, True)


def test_force_line_pays_measured_grace_cost_below_the_ceiling():
    line = cp.force_line(960000, 15, 1000.4)
    assert line["state"] == "available"
    assert line["grace_cost_tokens"] == 15006
    assert line["force_at"] == 944994
    assert line["source"] == "measured"
    assert cp.force_line(None, 15, 1000)["state"] == "unavailable"
    assert cp.force_line(960000, 15, None)["state"] == "unavailable"
    assert cp.force_line(100, 15, 100)["force_at"] == 0
    with pytest.raises(ValueError, match="ceiling must be"):
        cp.force_line(-1, 15, 100)
    with pytest.raises(ValueError, match="grace_calls must be"):
        cp.force_line(100, True, 100)
    with pytest.raises(ValueError, match="growth_per_call must be"):
        cp.force_line(100, 15, -0.5)


def test_growth_per_call_uses_consecutive_measured_tool_calls():
    assert cp.growth_per_call([]) is None
    events = [
        {"session_id": "s", "type": "startup"},
        {"session_id": "s", "type": "tool_call", "tokens": True},
        {"session_id": "s", "type": "tool_call"},
        {"session_id": "s", "type": "tool_call", "tokens": 1000},
        {"session_id": "s", "type": "tool_call", "tokens": 1500},
        {"session_id": "s", "type": "tool_call", "tokens": 1400},
        {"session_id": "s", "type": "request_usage", "tokens": 2000},
        {"session_id": "s", "type": "tool_call", "tokens": 1800},
    ]
    assert cp.growth_per_call(events) == 300.0


# --- canonical events and adapters ---------------------------------------------------------


def _pi_obs(**values):
    base = {"sessionId": "s1", "seq": 0, "type": "startup", "role": "controller", "model": "m",
            "ladder": "controller"}
    return {**base, **values}


def _feed_pi(observations):
    feed = cp.CanonicalFeed()
    for obs in observations:
        feed.accept(cp.canonical_from_pi_extension(obs))
    return feed


def _session_with_growth(boundaries: int = 3, growth_requests: int = 5):
    observations = [
        _pi_obs(seq=0),
        _pi_obs(seq=1, type="request_usage", tokens=1000),
        _pi_obs(seq=2, type="ready"),
    ]
    seq = 3
    tokens = 1000
    for index in range(growth_requests):
        tokens += 1000
        observations.append(_pi_obs(seq=seq, type="request_usage", tokens=tokens))
        seq += 1
        if index < boundaries:
            observations.append(_pi_obs(seq=seq, type="boundary", tag="semantic_boundary"))
            seq += 1
    return _feed_pi(observations)


def test_boundary_fit_and_voluntary_advice_need_measured_evidence():
    feed = _session_with_growth()
    session = feed.observer.sessions["s1"]
    fit = cp.boundary_fit(session, 10000)
    assert fit["state"] == "available"
    assert fit["next_boundary_tokens"] == 1000
    assert fit["fits"] is True
    assert fit["confidence"] == "high"

    advice = cp.voluntary_advice(feed.observer, "s1", 10000)
    assert advice["state"] == "available"
    assert advice["voluntary_from"] == 9000
    assert advice["resume_floor"] == 1000
    assert advice["recommendation"] == "continue"
    tight = cp.voluntary_advice(feed.observer, "s1", 6500)
    assert tight["recommendation"] == "wrap_up"
    assert tight["fits"] is False


def test_boundary_fit_and_advice_unavailable_cases():
    empty = _feed_pi([_pi_obs(seq=0)]).observer
    assert cp.voluntary_advice(empty, "s1", 1000)["state"] == "unavailable"
    with pytest.raises(ValueError, match="unknown session"):
        cp.voluntary_advice(empty, "nope", 1000)

    ready_only = _feed_pi([
        _pi_obs(seq=0),
        _pi_obs(seq=1, type="request_usage", tokens=1000),
        _pi_obs(seq=2, type="ready"),
    ]).observer
    session = ready_only.sessions["s1"]
    assert cp.boundary_fit(session, None)["reason"].startswith("ceiling, current prompt")
    assert cp.boundary_fit(session, 1000)["reason"].startswith("ceiling, current prompt")
    assert cp.voluntary_advice(ready_only, "s1", 1000)["state"] == "unavailable"
    # prompt None with growth present (a fake session exercises the operand order)
    fake = SimpleNamespace(prompt=None, growths=lambda: [1], ready_context=1)
    assert cp.boundary_fit(fake, 1000)["reason"].startswith("ceiling, current prompt")

    no_boundary = _feed_pi([
        _pi_obs(seq=0),
        _pi_obs(seq=1, type="request_usage", tokens=1000),
        _pi_obs(seq=2, type="ready"),
        _pi_obs(seq=3, type="request_usage", tokens=2000),
    ]).observer
    fit = cp.boundary_fit(no_boundary.sessions["s1"], 10000)
    assert fit["reason"] == "no completed semantic-boundary spacing has been observed"
    assert cp.voluntary_advice(no_boundary, "s1", 10000)["state"] == "unavailable"

    small = _session_with_growth(boundaries=1, growth_requests=1).observer
    assert cp.boundary_fit(small.sessions["s1"], 100000)["confidence"] == "low"
    assert cp.voluntary_advice(small, "s1", 1500)["reason"] == "the window cannot hold one resume floor plus one boundary"


def test_validate_canonical_refuses_each_malformed_field():
    base = {
        "schema": cp.EVENT_SCHEMA,
        "origin": "pi-extension",
        "session_id": "s",
        "seq": 0,
        "type": "startup",
        "role": "controller",
        "model": "m",
    }
    cp._validate_canonical(base)
    for change in (
        {"schema": "wrong"},
        {"session_id": ""},
        {"seq": True},
        {"seq": -1},
        {"type": "weird"},
        {"origin": ""},
        {"ladder": "weird"},
        {"role": None},
        {"model": ""},
    ):
        with pytest.raises(ValueError):
            cp._validate_canonical({**base, **change})
    with pytest.raises(ValueError, match="must be an object"):
        cp._validate_canonical([])


def test_adapter_normalisers_share_one_canonical_shape():
    hook = cp.canonical_from_claude_hook({
        "session_id": "s", "seq": 3, "kind": "tool_call", "origin": "ignored", "fill": 1500,
        "tool_name": "Bash", "text": "t", "tag": "semantic_boundary", "role": "controller",
        "model": "m", "ladder": "controller", "window": 200000, "handover": True, "yield_call": False,
    })
    pi = cp.canonical_from_pi_extension({
        "sessionId": "s", "seq": 3, "type": "tool_call", "generatedAt": 1, "tokens": 1500,
        "toolName": "Bash", "text": "t", "tag": "semantic_boundary", "role": "controller",
        "model": "m", "ladder": "controller", "contextWindow": 200000, "handover": True,
        "yield_call": False,
    })
    assert hook["origin"] == "claude-hook" and pi["origin"] == "pi-extension"
    assert {k: v for k, v in hook.items() if k != "origin"} == {k: v for k, v in pi.items() if k != "origin"}

    minimal = cp.canonical_from_claude_hook({"session_id": "s", "seq": 0, "kind": "ready"})
    assert minimal == {"schema": cp.EVENT_SCHEMA, "origin": "claude-hook", "session_id": "s", "seq": 0, "type": "ready"}
    assert cp.canonical_from_pi_extension({"sessionId": "s", "seq": 0, "type": "ready"})["origin"] == "pi-extension"
    with pytest.raises(ValueError, match="observation must be an object"):
        cp.canonical_from_claude_hook([])
    with pytest.raises(ValueError, match="observation must be an object"):
        cp.canonical_from_pi_extension(["x"])


def test_user_text_markers_and_observer_mapping():
    events = cp.user_marker_events(
        "s",
        "plain prose\nAGCTL_STATE v1 ready\nAGCTL_STATE v1 semantic_boundary id=a next=b\n"
        "AGCTL_STATE v1 handoff_complete\n",
        seq_start=5,
    )
    assert [(e["seq"], e["type"], e.get("tag")) for e in events] == [
        (5, "ready", None),
        (6, "boundary", "semantic_boundary"),
        (7, "boundary", "handoff_complete"),
    ]
    assert events[0]["origin"] == "user-text"
    assert cp.user_marker_events("s", "nothing") == []
    with pytest.raises(ValueError, match="session_id required"):
        cp.user_marker_events("", "x")
    with pytest.raises(ValueError, match="seq_start must be"):
        cp.user_marker_events("s", "x", seq_start=True)
    with pytest.raises(ValueError, match="seq_start must be"):
        cp.user_marker_events("s", "x", seq_start=-1)

    base = {"schema": cp.EVENT_SCHEMA, "origin": "o", "session_id": "s", "seq": 1}
    assert cp.to_observer_event({**base, "type": "startup", "role": "controller", "model": "m"})["type"] == "session_start"
    request = cp.to_observer_event({**base, "type": "request_usage", "tokens": 10})
    assert request["prompt_tokens"] == 10 and request["fresh_input"] == 10
    for bad in (0, True, None):
        with pytest.raises(ValueError, match="request_usage requires positive integer tokens"):
            cp.to_observer_event({**base, "type": "request_usage", "tokens": bad})
    assert cp.to_observer_event({**base, "type": "tool_call", "tokens": 10}) is None
    assert cp.to_observer_event({**base, "type": "ready"})["tag"] == "ready"
    assert cp.to_observer_event({**base, "type": "compaction"})["tag"] == "in_place_compaction"
    assert cp.to_observer_event({**base, "type": "boundary", "tag": "semantic_boundary"})["tag"] == "semantic_boundary"
    assert cp.to_observer_event({**base, "type": "boundary", "tag": "subtask_start"})["tag"] == "subtask_start"
    assert cp.to_observer_event({**base, "type": "boundary"})["tag"] == "semantic_boundary"
    assert cp.to_observer_event({**base, "type": "boundary", "tag": "bogus"})["tag"] == "semantic_boundary"


def test_canonical_feed_deduplicates_records_late_and_measures_origin():
    feed = cp.CanonicalFeed()
    startup = cp.canonical_from_pi_extension(_pi_obs(seq=0))
    assert feed.accept(startup) == "ingested"
    assert feed.accept(startup) == "duplicate"
    assert feed.duplicates == 1
    assert feed.origins == {"pi-extension": 2}
    tool = cp.canonical_from_pi_extension(_pi_obs(seq=3, type="tool_call", tokens=500))
    assert feed.accept(tool) == "ingested"
    late = cp.canonical_from_pi_extension(_pi_obs(seq=2, type="request_usage", tokens=100))
    assert feed.accept(late) == "late"
    assert feed.late == 1
    conflict = cp.canonical_from_pi_extension(_pi_obs(seq=3, type="tool_call", tokens=999))
    with pytest.raises(ValueError, match="conflicting canonical event"):
        feed.accept(conflict)
    assert feed.observer.sessions["s1"].seq == 0


def test_canonical_feed_handles_late_check_and_observer_errors():
    feed = cp.CanonicalFeed()
    feed.accept(cp.canonical_from_pi_extension(_pi_obs(seq=0)))
    ready = cp.canonical_from_pi_extension(_pi_obs(seq=2, type="ready"))
    with pytest.raises(ValueError, match="ready requires completed orientation requests"):
        feed.accept(ready)
    assert feed.late == 0


# --- PolicyEngine: one evaluator for both adapter shapes ----------------------------------


def _pi_decision(engine, **values):
    return engine.decision("pi-extension", _pi_obs(**values))


def _hook_decision(engine, **values):
    obs = {"session_id": "s1", "seq": values.pop("seq", 1),
           "kind": values.pop("type", "tool_call"), "fill": values.pop("tokens", None)}
    hook_map = {"toolName": "tool_name", "contextWindow": "window"}
    for key, mapped in hook_map.items():
        if key in values:
            values[mapped] = values.pop(key)
    return engine.decision("claude-hook", {**obs, **values})


def test_unknown_adapter_is_refused():
    engine = cp.PolicyEngine(env={})
    with pytest.raises(ValueError, match="unknown adapter"):
        engine.decision("codex", {})


def test_controller_legacy_ladder_threshold_grace_and_reset():
    engine = cp.PolicyEngine(env={})
    assert engine.policy["policy"] == "legacy"
    assert _pi_decision(engine, seq=0, type="startup", role="controller", model="m")["urgency"] == "reset"
    # unobserved fill
    assert _pi_decision(engine, seq=1, type="request_usage")["urgency"] == "unknown"
    # threshold boundaries (each a note on request_usage)
    assert _pi_decision(engine, seq=2, type="request_usage", tokens=199999)["urgency"] == "below_inform"
    assert _pi_decision(engine, seq=3, type="request_usage", tokens=200000)["urgency"] == "inform"
    assert _pi_decision(engine, seq=4, type="request_usage", tokens=250000)["urgency"] == "urge"
    forced_note = _pi_decision(engine, seq=5, type="request_usage", tokens=300000)
    assert forced_note["urgency"] == "forced" and forced_note["action"] == "note" and forced_note["left"] == 15

    # tool calls at force consume the grace, handover calls never do
    assert _pi_decision(engine, seq=6, type="tool_call", tokens=300000)["action"] == "allow"
    handover = _pi_decision(engine, seq=7, type="tool_call", tokens=300000, handover=True)
    assert handover["action"] == "allow" and handover["handover"] is True
    assert _pi_decision(engine, seq=8, type="tool_call", tokens=300000)["grace_used"] == 2
    assert _pi_decision(engine, seq=9, type="request_usage", tokens=305000)["left"] == 13
    for seq in range(10, 23):
        decision = _pi_decision(engine, seq=seq, type="tool_call", tokens=301000 + seq)
        assert decision["action"] == "allow", seq
    denied = _pi_decision(engine, seq=23, type="tool_call", tokens=310000)
    assert denied["action"] == "deny" and denied["left"] == 0 and denied["grace"] == 15

    # compaction resets the band; a later call below force also resets
    compacted = _pi_decision(engine, seq=24, type="compaction")
    assert compacted["urgency"] == "reset"
    assert _pi_decision(engine, seq=25, type="tool_call", tokens=300000)["grace_used"] == 1
    below = _pi_decision(engine, seq=26, type="tool_call", tokens=299999)
    assert below["action"] == "allow" and below["urgency"] == "urge"
    assert _pi_decision(engine, seq=27, type="tool_call", tokens=300000)["grace_used"] == 1

    # markers pass through
    assert _pi_decision(engine, seq=28, type="ready")["action"] == "allow"
    assert _pi_decision(engine, seq=29, type="boundary")["urgency"] == "marker"


def test_controller_grace_zero_denies_first_call_and_source_is_named():
    policy = cp.legacy_policy(env={})
    policy["controller"]["force_grace_calls"] = 0
    engine = cp.PolicyEngine(policy)
    decision = _pi_decision(engine, seq=0, type="tool_call", tokens=300000)
    assert decision["action"] == "deny" and decision["left"] == 0 and decision["grace_used"] == 1
    assert decision["policy"] == "legacy"
    assert decision["source"]["policy"] == "legacy"
    assert decision["source"]["key"] == "context.controller.force_tokens"
    assert decision["source"]["origin"].endswith("controller.defaults.toml")


def test_agent_ladder_is_marker_only():
    engine = cp.PolicyEngine(env={})
    unknown = _pi_decision(engine, seq=0, type="request_usage", ladder="agent")
    assert unknown["urgency"] == "unknown" and unknown["action"] == "note"
    assert _pi_decision(engine, seq=1, type="request_usage", tokens=1000, ladder="agent")["urgency"] == "below_soft"
    above = _pi_decision(engine, seq=2, type="tool_call", tokens=200000, ladder="agent")
    assert above["urgency"] == "agent_soft" and above["action"] == "allow" and above["soft"] == 200000
    assert above["source"]["key"] == "context.controller.agent_soft_tokens"


def test_worker_ladder_is_preserved_through_the_same_engine():
    policy = cp.legacy_policy(env={})
    policy["worker"]["hard_grace_calls"] = 2
    policy["worker"]["hard_max_blocked"] = 1
    engine = cp.PolicyEngine(policy)
    ladder = {"ladder": "worker", "contextWindow": None}
    assert _pi_decision(engine, seq=0, type="startup", role="controller", model="m", **ladder)["ladder"] == "worker"
    # ladder carried by state when the event omits it
    assert _pi_decision(engine, seq=1, type="request_usage", tokens=1000, ladder=None)["urgency"] == "below_soft"
    assert _pi_decision(engine, seq=2, type="tool_call", tokens=1000, ladder=None)["urgency"] == "below_soft"
    assert _pi_decision(engine, seq=3, type="request_usage", tokens=220000, ladder=None)["urgency"] == "soft"
    assert engine.apply(cp.canonical_from_pi_extension(_pi_obs(seq=4, type="request_usage", tokens=220000, ladder=None)))["urgency"] == "soft"
    # at hard: measure sets the forced state, tool calls count the grace
    at_hard = _pi_decision(engine, seq=5, type="request_usage", tokens=252000, ladder=None)
    assert at_hard["urgency"] == "forced" and at_hard["action"] == "note" and at_hard["hard"] == 252000
    assert _pi_decision(engine, seq=6, type="tool_call", tokens=252000, ladder=None)["action"] == "allow"
    yield_call = _pi_decision(engine, seq=7, type="tool_call", tokens=252000, ladder=None, yield_call=True)
    assert yield_call["action"] == "allow" and yield_call["urgency"] == "yield" and yield_call["grace_used"] == 1
    second = _pi_decision(engine, seq=8, type="tool_call", tokens=252000, ladder=None)
    assert second["action"] == "allow" and second["left"] == 0
    blocked = _pi_decision(engine, seq=9, type="tool_call", tokens=252000, ladder=None)
    assert blocked["action"] == "block" and blocked["terminate"] is False and blocked["left"] == 0
    blocked_again = _pi_decision(engine, seq=10, type="tool_call", tokens=252000, ladder=None)
    assert blocked_again["terminate"] is True
    # forced state stays when the reported size falls
    assert _pi_decision(engine, seq=11, type="tool_call", tokens=1000, ladder=None)["action"] == "block"
    assert _pi_decision(engine, seq=12, type="request_usage", tokens=1000, ladder=None)["action"] == "note"
    assert _pi_decision(engine, seq=13, type="compaction", ladder=None)["urgency"] == "reset"
    assert _pi_decision(engine, seq=14, type="tool_call", tokens=1000, ladder=None)["ladder"] == "worker"
    assert engine.apply(cp.canonical_from_pi_extension(_pi_obs(seq=15, type="compaction", ladder="worker")))["urgency"] == "reset"


def test_worker_ladder_clamps_to_smaller_and_unknown_windows():
    policy = cp.legacy_policy(env={})
    policy["source"] = {}
    engine = cp.PolicyEngine(policy)
    small = _pi_decision(engine, seq=0, type="request_usage", tokens=1, ladder="worker", contextWindow=128000)
    assert small["hard"] == 88000 and small["soft"] == 88000
    tiny = _pi_decision(engine, seq=1, type="request_usage", tokens=1, ladder="worker", contextWindow=60000)
    assert tiny["hard"] == 30000
    for bad in (0, True, "x"):
        null = _pi_decision(engine, seq=2, type="request_usage", tokens=1, ladder="worker", contextWindow=bad)
        assert null["hard"] == 252000 and null["soft"] == 220000
    assert small["source"]["origin"] == "supplied-policy"


def test_same_canonical_events_through_both_adapters_agree():
    def run(adapter):
        engine = cp.PolicyEngine(env={})
        decisions = []
        seq = 0

        def step(kind, **values):
            nonlocal seq
            base = {"seq": seq, "type": kind, "role": "controller", "model": "m", "ladder": "controller"}
            if kind in ("tool_call", "request_usage"):
                base["toolName"] = "Bash"
            values = {**base, **values}
            seq += 1
            if adapter == "claude-hook":
                return _hook_decision(engine, **values)
            return _pi_decision(engine, **values)

        decisions.append(step("startup"))
        decisions.append(step("request_usage", tokens=199999))
        decisions.append(step("request_usage", tokens=200000))
        decisions.append(step("request_usage", tokens=250000))
        decisions.append(step("request_usage", tokens=300000))
        decisions.append(step("tool_call", tokens=300000))
        decisions.append(step("tool_call", tokens=300000))
        decisions.append(step("tool_call", tokens=300000, handover=True))
        decisions.append(step("request_usage", tokens=301000))
        for _ in range(15):
            decisions.append(step("tool_call", tokens=300000))
        decisions.append(step("compaction"))
        decisions.append(step("tool_call", tokens=300000))
        return decisions

    hook = run("claude-hook")
    pi = run("pi-extension")
    assert len(hook) == len(pi)
    for left, right in zip(hook, pi):
        assert {k: v for k, v in left.items() if k not in ("origin", "source")} == {
            k: v for k, v in right.items() if k not in ("origin", "source")
        }
    assert hook[0]["origin"] == "claude-hook" and pi[0]["origin"] == "pi-extension"
    assert pi[-2]["urgency"] == "reset"
    assert pi[-1]["action"] == "allow" and pi[-1]["grace_used"] == 1
    denied = [d for d in pi if d["action"] == "deny"]
    assert len(denied) == 2 and denied[0]["grace"] == 15 and denied[0]["left"] == 0
    assert json.dumps(hook[0]) != ""
