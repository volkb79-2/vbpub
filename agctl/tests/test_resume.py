"""`resume.decide` against DESIGN section 4's strict-cached-resume contract.

Each test names the rule it holds, because the value of this module is that the rules stay
distinguishable: the defect it prevents is a caller that reads "we could not ask" and "the
answer was no" as the same fact.
"""

import pytest

from agctl import resume


SOURCE = resume.Source(
    run_id="impl-1",
    harness="pi",
    provider="openai-codex",
    account="github2",
    model="gpt-6-luna",
    effort="high",
    session_ref="session-abc",
)


def _attempt(**overrides):
    values = {"prompt": "continue the work"}
    values.update(overrides)
    return resume.Attempt(**values)


# --- 1. the vocabulary is closed --------------------------------------------------------


def test_an_answer_outside_the_vocabulary_is_an_error_not_a_cold_start():
    # The one answer this module must never invent is "unavailable": an unreadable
    # harness reply must not license the fallback that a cache miss licenses.
    decision = resume.decide(
        source=SOURCE, attempt=_attempt(cold_resume_allowed=True, cold_prompt="start over"),
        harness_answer="maybe",
    )
    assert decision.outcome == resume.ERROR
    assert decision.resume_mode is None
    assert decision.prompt is None


# --- 2. indeterminate is NOT absent: the distinction the module exists for --------------


@pytest.mark.parametrize("answer", ["indeterminate", "timeout"])
def test_an_indeterminate_answer_never_triggers_a_cold_start(answer):
    # Even with the flag AND the prompt, a timeout is not a cache miss. A cold start here
    # would discard a context that may still exist.
    decision = resume.decide(
        source=SOURCE,
        attempt=_attempt(cold_resume_allowed=True, cold_prompt="start over"),
        harness_answer=answer,
    )
    assert decision.outcome == resume.ERROR
    assert decision.resume_mode is None


def test_the_error_text_says_which_answer_was_unreadable():
    # A reason a caller cannot act on is the same as no reason; name the answer.
    decision = resume.decide(source=SOURCE, attempt=_attempt(), harness_answer="transport failure")
    assert "transport failure" in decision.reason
    assert "never evidence" in decision.reason


# --- 3. a cached answer proceeds, and the cold arguments are ignored --------------------


def test_a_cached_session_proceeds_and_ignores_the_cold_arguments():
    # A fallback that fired while the cache was available would throw away the context it
    # was handed. The cold prompt must not be used even though it was supplied.
    decision = resume.decide(
        source=SOURCE,
        attempt=_attempt(cold_resume_allowed=True, cold_prompt="start over"),
        harness_answer="cached",
    )
    assert decision.outcome == resume.PROCEED_CACHED
    assert decision.resume_mode == "cached"
    assert decision.prompt == "continue the work"


# --- 4. unavailable refuses unless a cold start was permitted ---------------------------


def test_an_unavailable_session_refuses_and_starts_nothing():
    decision = resume.decide(source=SOURCE, attempt=_attempt(), harness_answer="unavailable")
    assert decision.outcome == resume.REFUSE
    assert decision.resume_mode is None
    assert decision.prompt is None
    # The refusal names the way out, or it is just a wall.
    assert "--cold-resume-allowed" in decision.reason


def test_a_permitted_cold_start_proceeds_with_the_COLD_prompt():
    # The original prompt is NEVER reused for a cold start: it continues work, and a cold
    # start begins it. Reusing it would restart the work while the record said "resumed".
    decision = resume.decide(
        source=SOURCE,
        attempt=_attempt(cold_resume_allowed=True, cold_prompt="start the work over"),
        harness_answer="unavailable",
    )
    assert decision.outcome == resume.PROCEED_COLD
    assert decision.resume_mode == "cold"
    assert decision.prompt == "start the work over"
    assert decision.resume_source == SOURCE.run_id


def test_the_flag_without_a_cold_prompt_refuses():
    # Permitting a fallback without saying what it should do is not permission to reuse
    # the cached prompt.
    decision = resume.decide(
        source=SOURCE, attempt=_attempt(cold_resume_allowed=True), harness_answer="unavailable"
    )
    assert decision.outcome == resume.REFUSE
    assert "--cold-prompt" in decision.reason


# --- 5. the tuple is preserved unless the caller replaces it alongside the flag ---------


def test_a_cold_start_retains_the_source_tuple_by_default():
    decision = resume.decide(
        source=SOURCE,
        attempt=_attempt(cold_resume_allowed=True, cold_prompt="start over"),
        harness_answer="unavailable",
    )
    assert decision.identity == {
        "harness": "pi",
        "provider": "openai-codex",
        "account": "github2",
        "model": "gpt-6-luna",
        "effort": "high",
    }
    assert "the source tuple is retained" in decision.reason


def test_a_cold_start_may_replace_part_of_the_tuple_and_says_which():
    decision = resume.decide(
        source=SOURCE,
        attempt=_attempt(
            cold_resume_allowed=True,
            cold_prompt="start over",
            replacement_effort="max",
            replacement_account="volker",
        ),
        harness_answer="unavailable",
    )
    assert decision.outcome == resume.PROCEED_COLD
    assert decision.identity["effort"] == "max"
    assert decision.identity["account"] == "volker"
    # Everything not replaced is retained, not defaulted.
    assert decision.identity["model"] == "gpt-6-luna"
    # The names follow the TUPLE's order (harness, provider, account, model, effort), not
    # the order the caller happened to pass them in: a reason that reordered itself with
    # the caller's argument order would be a different sentence each run.
    assert "replaced account, effort" in decision.reason


# --- 6. the cold start is SURFACED, not merely recorded --------------------------------


def test_a_cold_start_renders_a_prominent_marker():
    decision = resume.decide(
        source=SOURCE,
        attempt=_attempt(cold_resume_allowed=True, cold_prompt="start over"),
        harness_answer="unavailable",
    )
    text = resume.render(decision)
    assert text.splitlines()[0].startswith("COLD-RESUME source=impl-1")


def test_a_cached_resume_renders_no_cold_marker():
    decision = resume.decide(source=SOURCE, attempt=_attempt(), harness_answer="cached")
    assert "COLD-RESUME" not in resume.render(decision)


def test_a_refusal_renders_the_identity_it_would_have_resumed():
    # A refusal that does not say WHAT was refused sends the operator to the record.
    decision = resume.decide(source=SOURCE, attempt=_attempt(), harness_answer="unavailable")
    text = resume.render(decision)
    assert "resume: refuse" in text
    assert "impl-1" in text or "github2" in text


# --- 7. the payload is the report, and it never claims a prompt it did not give ---------


def test_an_error_payload_does_not_claim_a_prompt_was_given():
    decision = resume.decide(source=SOURCE, attempt=_attempt(), harness_answer="timeout")
    assert resume.payload(decision)["prompt_given"] is False


# --- 8. "nothing answered" is an ERROR with its OWN reason -----------------------------


def test_no_answer_is_an_error_that_does_not_name_a_timeout():
    # Same OUTCOME as indeterminate, different FACT. A caller who passed nothing must not
    # be sent hunting a transport failure that never happened.
    decision = resume.decide(source=SOURCE, attempt=_attempt(), harness_answer=resume.UNASKED)
    assert decision.outcome == resume.ERROR
    assert "no harness answer was supplied" in decision.reason
    assert "timeout" not in decision.reason
    assert "--cached-answer" in decision.reason


def test_unasked_and_indeterminate_share_an_outcome_but_not_a_reason():
    # The distinction is the module's whole premise; pin that it survives.
    unasked = resume.decide(source=SOURCE, attempt=_attempt(), harness_answer=resume.UNASKED)
    timed_out = resume.decide(
        source=SOURCE, attempt=_attempt(), harness_answer=resume.INDETERMINATE
    )
    assert unasked.outcome == timed_out.outcome == resume.ERROR
    assert unasked.reason != timed_out.reason


# --- 9. the CLI contract: exit codes a shell caller can act on --------------------------


def _cli():
    from agctl.cli import CliIdentity, build_cli

    return build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))


def _argv(*extra: str):
    return [
        "resume",
        "--resume", "impl-1",
        "--prompt", "continue.md",
        "--harness", "pi",
        "--provider", "openai-codex",
        "--account", "github2",
        "--model", "gpt-6-luna",
        "--effort", "high",
        *extra,
    ]


def test_the_cli_exit_map_separates_proceed_from_refuse_from_error(capsys):
    # 0 proceed, 2 refused, 3 error. A caller that had to parse prose to tell a
    # refusal from an error would be back to the guessing this unit removes.
    app = _cli()
    assert app.run(argv=_argv("--cached-answer", "cached")) == 0
    assert app.run(argv=_argv("--cached-answer", "unavailable")) == 2
    assert app.run(argv=_argv("--cached-answer", "indeterminate")) == 3
    capsys.readouterr()


def test_the_cli_cold_start_requires_both_flag_and_prompt(capsys):
    app = _cli()
    assert app.run(argv=_argv("--cached-answer", "unavailable", "--cold-resume-allowed")) == 2
    assert (
        app.run(
            argv=_argv(
                "--cached-answer", "unavailable",
                "--cold-resume-allowed", "--cold-prompt", "restart.md",
            )
        )
        == 0
    )
    capsys.readouterr()


def test_the_cli_ignores_an_empty_cached_answer_as_unasked(capsys):
    # An empty `--cached-answer ""` is not an answer; it must take the unasked path
    # rather than be read as a word the vocabulary does not contain.
    app = _cli()
    assert app.run(argv=_argv("--cached-answer", "")) == 3
    capsys.readouterr()
