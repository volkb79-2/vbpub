"""`launch.assess`: legality and availability are different facts and never merge.

The module exists because AGC-6's backlog warns, in one sentence, that a successful
`set_model` introspection is a LEGALITY answer and not an AVAILABILITY one. That sentence
prevents a silent defect -- a launcher reporting a preflighted run that dies at the first
token -- so these tests hold it as behaviour rather than as a comment.
"""

from agctl import launch


LEVELS = ("off", "minimal", "low", "medium", "high", "xhigh", "max")


def _assess(**overrides):
    values = {
        "provider": "openai-codex",
        "model": "gpt-6-luna",
        "effort": "high",
        "probe_state": "known",
        "probe_levels": LEVELS,
        "probe_detail": None,
        "agent_dir": "~/.pi-codex-github2",
    }
    values.update(overrides)
    return launch.assess(**values)


# --- 1. the one thing the harness IS authoritative about ------------------------------


def test_a_supported_effort_is_legal():
    verdict = _assess()
    assert verdict.legality == launch.LEGAL
    assert verdict.effort == launch.SUPPORTED


def test_an_effort_outside_the_harnesss_set_is_illegal_and_quotes_the_set():
    # The reason must let an operator see WHAT the harness supports, or the refusal sends
    # them to re-run the probe by hand.
    verdict = _assess(effort="ultra")
    assert verdict.legality == launch.ILLEGAL
    assert verdict.effort == launch.UNSUPPORTED
    assert "max" in verdict.effort_detail


# --- 2. the whole point: availability is NEVER derived from legality -------------------


def test_a_legal_selection_does_not_claim_availability():
    # The defect this module exists to prevent: `set_model` said yes, so the launcher
    # reported the launch as preflighted, and it died at the first token.
    verdict = _assess()
    assert verdict.legality == launch.LEGAL
    assert verdict.availability == launch.UNVERIFIED
    assert "not an availability one" in verdict.availability_detail


def test_every_outcome_leaves_availability_unverified():
    # Exhaustive over the inputs that could plausibly be mistaken for an availability
    # signal. If any of these ever reports anything but `unverified`, a legality answer
    # has been promoted into an availability claim.
    for overrides in (
        {},
        {"effort": "ultra"},
        {"probe_state": "unreachable", "probe_levels": None, "probe_detail": "no dir"},
        {"probe_state": "unreadable", "probe_levels": None, "probe_detail": "no answer"},
        {"probe_state": "model-refused", "probe_levels": None, "probe_detail": "refused"},
    ):
        verdict = _assess(**overrides)
        assert verdict.availability == launch.UNVERIFIED, overrides


def test_the_module_offers_no_way_to_assert_availability():
    # There is no `verify_availability` because the only way to establish it is to
    # generate a token, which is the launch itself. A helper named for it would invite
    # someone to call it and believe the result.
    assert not hasattr(launch, "verify_availability")
    assert not any(
        name.startswith("verify_") or name.endswith("_availability")
        for name in dir(launch)
    )


# --- 3. inconclusive is not unsupported ------------------------------------------------


def test_an_unreachable_probe_is_undecided_not_illegal():
    # "We could not ask" must never read as "the answer was no" -- the same class of
    # collapse `resume.py` refuses for a cached session.
    verdict = _assess(
        probe_state="unreachable", probe_levels=None, probe_detail="the agent directory does not exist"
    )
    assert verdict.legality == launch.UNDECIDED
    assert verdict.effort == launch.EFFORT_UNKNOWN
    assert verdict.effort_detail == "the agent directory does not exist"


def test_an_unreadable_probe_is_undecided_not_illegal():
    verdict = _assess(probe_state="unreadable", probe_levels=None, probe_detail="no response")
    assert verdict.legality == launch.UNDECIDED
    assert verdict.effort == launch.EFFORT_UNKNOWN


def test_undecided_and_illegal_are_different_words():
    # The distinction must survive in the vocabulary, not only in a comment.
    assert launch.UNDECIDED != launch.ILLEGAL
    assert launch.EFFORT_UNKNOWN != launch.UNSUPPORTED


# --- 4. a refused model is authoritative about the model, not about the effort ---------


def test_a_refused_model_is_illegal_but_says_nothing_about_effort():
    # pi refused the model, so no levels set was ever obtained. Claiming the effort
    # unsupported would be inventing a second fact from one answer.
    verdict = _assess(
        probe_state="model-refused", probe_levels=None, probe_detail="model not offered"
    )
    assert verdict.legality == launch.ILLEGAL
    assert verdict.effort == launch.EFFORT_UNKNOWN


# --- 5. the report keeps the two facts visibly apart -----------------------------------


def test_the_render_prints_legality_and_availability_on_separate_lines():
    text = launch.render(_assess())
    legality_line, _, availability_line = text.partition("\n  availability:")
    assert "legality: legal" in legality_line
    assert "unverified" in availability_line


def test_the_payload_carries_both_fields():
    body = launch.payload(_assess())
    assert body["legality"] == launch.LEGAL
    assert body["availability"] == launch.UNVERIFIED
    assert body["probe_state"] == "known"
