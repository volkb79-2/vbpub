"""`restart.decide`: when a limit-driven self-restart is due, and when it must NOT fire.

The dangerous direction here is firing wrongly, not failing to fire: a restart that lands
mid-turn costs a working session. So most of these cases assert that something does NOT fire,
and each names the specific confusion it prevents.
"""

import pytest

from agctl import restart

NOW = 1_000_000.0


def _policy(**overrides):
    values = {"at_or_above": 90.0, "clear_at_or_below": 70.0, "max_age_seconds": 600}
    values.update(overrides)
    return restart.Policy(**values)


def _allowance(**overrides):
    values = {
        "account": "github2",
        "klass": restart.LIVE,
        "used_percent": 95.0,
        "observed_at": NOW - 10,
    }
    values.update(overrides)
    return restart.Allowance(**values)


def _candidates(*routes):
    return tuple(
        restart.Candidate(route=route, eligible=eligible, reason=reason)
        for route, eligible, reason in routes
    )


SPARE = _candidates(("deepseek-volker", True, ""))


# --- 1. the firing case ----------------------------------------------------------------


def test_a_nearly_exhausted_live_window_with_a_spare_route_fires():
    decision = restart.decide(
        allowance=_allowance(used_percent=95.0), candidates=SPARE, policy=_policy(), now=NOW
    )
    assert decision.outcome == restart.RESTART
    assert decision.route == "deepseek-volker"
    assert "95" in decision.reason


def test_exactly_at_the_threshold_fires():
    # "at or above" is the stated rule; a `>` here would silently move the operator's number.
    decision = restart.decide(
        allowance=_allowance(used_percent=90.0), candidates=SPARE, policy=_policy(), now=NOW
    )
    assert decision.outcome == restart.RESTART


# --- 2. the confusions that must never fire -------------------------------------------


def test_an_unknown_window_never_fires():
    # "We could not measure" is not "we are nearly out". This is the same collapse the resume
    # and preflight modules refuse, and here it would restart a healthy session.
    decision = restart.decide(
        allowance=_allowance(klass=restart.UNKNOWN, used_percent=None),
        candidates=SPARE, policy=_policy(), now=NOW,
    )
    assert decision.outcome == restart.WAIT
    assert "not a measurement" in decision.reason


def test_a_live_window_with_no_number_is_treated_as_unknown():
    decision = restart.decide(
        allowance=_allowance(used_percent=None), candidates=SPARE, policy=_policy(), now=NOW
    )
    assert decision.outcome == restart.WAIT


def test_a_stale_window_never_fires():
    decision = restart.decide(
        allowance=_allowance(observed_at=NOW - 3600), candidates=SPARE, policy=_policy(), now=NOW
    )
    assert decision.outcome == restart.WAIT
    assert "older than" in decision.reason


def test_a_window_without_an_observation_time_is_treated_as_stale():
    decision = restart.decide(
        allowance=_allowance(observed_at=None), candidates=SPARE, policy=_policy(), now=NOW
    )
    assert decision.outcome == restart.WAIT


def test_a_healthy_window_does_not_fire_and_says_the_gap():
    decision = restart.decide(
        allowance=_allowance(used_percent=40.0), candidates=SPARE, policy=_policy(), now=NOW
    )
    assert decision.outcome == restart.WAIT
    assert "40" in decision.reason
    assert "90" in decision.reason


# --- 3. due, but nowhere to go ---------------------------------------------------------


def test_a_due_restart_with_no_eligible_route_refuses_and_names_every_route():
    # Relaunching onto an exhausted account spends the operation for nothing.
    decision = restart.decide(
        allowance=_allowance(used_percent=99.0),
        candidates=_candidates(
            ("deepseek-volker", False, "also exhausted"),
            ("deepseek-github2", False, "the session's own account"),
        ),
        policy=_policy(), now=NOW,
    )
    assert decision.outcome == restart.REFUSE
    assert "deepseek-volker: also exhausted" in decision.reason
    assert "deepseek-github2" in decision.reason


def test_a_due_restart_with_no_candidates_at_all_refuses():
    decision = restart.decide(
        allowance=_allowance(used_percent=99.0), candidates=(), policy=_policy(), now=NOW
    )
    assert decision.outcome == restart.REFUSE
    assert "no candidates were supplied" in decision.reason


# --- 4. the policy refuses numbers that would flap -------------------------------------


def test_a_clear_threshold_at_or_above_the_act_threshold_is_refused():
    # It would fire every poll for the whole exhausted window.
    with pytest.raises(ValueError, match="fire continuously"):
        _policy(at_or_above=80.0, clear_at_or_below=80.0)


def test_a_zero_age_bound_is_refused():
    with pytest.raises(ValueError, match="always stale"):
        _policy(max_age_seconds=0)


def test_thresholds_outside_percent_are_refused():
    with pytest.raises(ValueError, match="0 <= clear"):
        _policy(at_or_above=120.0)


# --- 5. the report keeps the three outcomes distinguishable ---------------------------


def test_the_three_outcomes_render_differently():
    a = restart.render(restart.decide(allowance=_allowance(used_percent=95.0), candidates=SPARE, policy=_policy(), now=NOW))
    b = restart.render(restart.decide(allowance=_allowance(used_percent=10.0), candidates=SPARE, policy=_policy(), now=NOW))
    c = restart.render(restart.decide(allowance=_allowance(used_percent=95.0), candidates=(), policy=_policy(), now=NOW))
    assert a.startswith("restart: DUE")
    assert "REFUSED" not in a
    assert "DUE" not in b
    assert "REFUSED" in c


def test_the_payload_names_the_outcome_and_the_route():
    body = restart.payload(
        restart.decide(allowance=_allowance(used_percent=95.0), candidates=SPARE, policy=_policy(), now=NOW)
    )
    assert body["outcome"] == restart.RESTART
    assert body["route"] == "deepseek-volker"
