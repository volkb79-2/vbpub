"""Resume policy: a cached resume is STRICT, and a cold start is never a silent fallback.

AGC-6's remaining Phase-1 unit, and the half that has to be got right before anything
launches. `docs/design/agctl/DESIGN.md` states the contract (lines 36-37) and the operator
approved it on 2026-12-05; this module is that contract as a decision, not as a launch. Like
`runmode.py` it decides and reports, and it launches nothing -- but here the deciding IS the
work, because the failure mode is a run that quietly starts a fresh session and reports
success.

**Why the policy matters, stated as the harm it prevents.** A cached resume preserves the
run's identity: `(harness, provider/account, model, effort)` and the harness session that
already holds the context. A cold start is a DIFFERENT run. DESIGN therefore requires:

* **Cached resume is strict by default.** If the harness authoritatively reports that the
  cached session is unavailable, the run ends `RESUME-UNAVAILABLE` and **no fresh session is
  started**. Silently falling back would bill a lost-context run as a resume.
* **Indeterminate is not absent.** A timeout, a transport failure or any answer this module
  cannot read is an ERROR -- never evidence that the cache is gone, and never a trigger for
  fallback. This is the distinction the whole module exists for: "we could not ask" and "the
  answer was no" produce different outcomes and must never collapse.
* **Cold fallback is explicit.** `--cold-resume-allowed` together with a SEPARATE
  `--cold-prompt`. The original prompt is never reused for a cold start, because a cached
  resume's prompt and a cold start's prompt answer different questions (one continues, one
  begins), and reusing it would start the work over while the record still says "resumed".
* **The tuple is preserved unless a replacement is supplied alongside the flag.** A cold
  start on a different route/harness/effort is a deliberate act, never a side effect.
* **The record says which happened.** `resume_mode=cached|cold`, `resume_source=<source run>`,
  and a cold start is marked prominently for the controller.

Raw session tokens are never carried in a record or in an event: the harness keeps them in
its own protected store, and this module only ever handles the session REFERENCE.
"""

from __future__ import annotations

from dataclasses import dataclass

# The three outcomes a caller's resume attempt can have. `refuse` and `error` are
# deliberately different words: a REFUSAL is a decision the run is over, and an ERROR is a
# fact this module could not establish. Collapsing them is the defect the design names.
PROCEED_CACHED = "cached"
PROCEED_COLD = "cold"
REFUSE = "refuse"
ERROR = "error"

# How an attempt's harness answer reads. Only UNAVAILABLE licenses a cold start; INDETERMINATE
# specifically does not, however similar the two look to a caller in a hurry.
CACHED = "cached"
UNAVAILABLE = "unavailable"
INDETERMINATE = "indeterminate"
# The caller supplied no answer at all. It is the same OUTCOME as INDETERMINATE -- we
# could not establish the cache -- but a different FACT, and a reason that said "a timeout
# or a transport failure" to a caller who passed nothing would send them hunting a network
# that was never involved.
UNASKED = "unasked"


@dataclass(frozen=True)
class Source:
    """The run a resume continues: its identity tuple and its harness session reference."""

    run_id: str
    harness: str
    provider: str
    account: str
    model: str
    effort: str
    session_ref: str | None


@dataclass(frozen=True)
class Attempt:
    """What the caller asked for, kept apart from what the run will actually do.

    `cold_prompt` is a SEPARATE argument from `prompt` on purpose: with the flag absent the
    cached prompt is the only prompt, and with the flag present a caller must also say what
    the cold start should do. There is no path on which this module reaches for `prompt`
    when it starts cold.
    """

    prompt: str
    cold_resume_allowed: bool = False
    cold_prompt: str | None = None
    # An explicit replacement tuple for a cold start. Each field alone is not enough:
    # the caller replaces the identity it means to replace, and the rest is retained.
    replacement_harness: str | None = None
    replacement_provider: str | None = None
    replacement_account: str | None = None
    replacement_model: str | None = None
    replacement_effort: str | None = None


@dataclass(frozen=True)
class Decision:
    """The resume's outcome, its reason, and the record fields it asks the launcher to write.

    `resume_mode` and `resume_source` are None for a refusal: a refused resume writes no
    run, so it has no resume to describe. `identity` is always present -- on a refusal it
    names what WOULD have been resumed, which is what makes the refusal readable.
    """

    outcome: str
    reason: str
    identity: dict[str, str]
    resume_mode: str | None
    resume_source: str | None
    prompt: str | None


def _identity(source: Source, attempt: Attempt) -> dict[str, str]:
    """The tuple a cold start runs under: the source's, with any explicit replacement applied."""

    return {
        "harness": attempt.replacement_harness or source.harness,
        "provider": attempt.replacement_provider or source.provider,
        "account": attempt.replacement_account or source.account,
        "model": attempt.replacement_model or source.model,
        "effort": attempt.replacement_effort or source.effort,
    }


def decide(*, source: Source, attempt: Attempt, harness_answer: str) -> Decision:
    """What this resume does, or why it does nothing.

    `harness_answer` is the harness's own verdict on the cached session, and the judge is
    the vocabulary above -- a caller that passes a free-form string is REFUSED rather than
    guessed at, because the one answer this module must never invent is "unavailable".

    Order, each step a rule:

    1. an answer outside the vocabulary is an ERROR -- we could not read the harness;
    2. an INDETERMINATE answer is an ERROR, never a cold start: a timeout is not a cache miss;
    3. a CACHED answer proceeds, and the cold arguments are IGNORED (a fallback that fired
       while the cache was available would throw away the context it was given);
    4. an UNAVAILABLE answer refuses, UNLESS the caller permitted a cold start;
    5. a permitted cold start REQUIRES a separate cold prompt -- the original prompt is
       never silently reused.
    """

    if harness_answer == UNASKED:
        return Decision(
            outcome=ERROR,
            reason=(
                "no harness answer was supplied, so whether the cached session exists is "
                "UNKNOWN -- never a cache miss: pass --cached-answer with the harness's own "
                "verdict (cached, unavailable, indeterminate)"
            ),
            identity=_identity(source, attempt),
            resume_mode=None,
            resume_source=None,
            prompt=None,
        )

    if harness_answer not in (CACHED, UNAVAILABLE, INDETERMINATE):
        return Decision(
            outcome=ERROR,
            reason=(
                f"the harness answered {harness_answer!r}, which is not one of "
                f"{sorted((CACHED, UNAVAILABLE, INDETERMINATE))}; an unreadable answer is a "
                "fact we could not establish, and it is never evidence that the cache is gone"
            ),
            identity=_identity(source, attempt),
            resume_mode=None,
            resume_source=None,
            prompt=None,
        )

    if harness_answer == INDETERMINATE:
        return Decision(
            outcome=ERROR,
            reason=(
                "the attempt was indeterminate (a timeout or a transport failure), which is "
                "NOT a cache miss: a cold start here would silently discard a context that "
                "may still exist (DESIGN section 4)"
            ),
            identity=_identity(source, attempt),
            resume_mode=None,
            resume_source=None,
            prompt=None,
        )

    if harness_answer == CACHED:
        return Decision(
            outcome=PROCEED_CACHED,
            reason="the harness reports the cached session available, so the resume continues it",
            identity=_identity(source, attempt),
            resume_mode="cached",
            resume_source=source.run_id,
            prompt=attempt.prompt,
        )

    # From here the cached session is authoritatively unavailable.
    if not attempt.cold_resume_allowed:
        return Decision(
            outcome=REFUSE,
            reason=(
                f"the harness reports the cached session of {source.run_id} unavailable, so the "
                "run ends RESUME-UNAVAILABLE and no fresh session is started; pass "
                "--cold-resume-allowed with --cold-prompt to permit a cold start instead"
            ),
            identity=_identity(source, attempt),
            resume_mode=None,
            resume_source=None,
            prompt=None,
        )

    if not attempt.cold_prompt:
        return Decision(
            outcome=REFUSE,
            reason=(
                "--cold-resume-allowed was given without --cold-prompt; a cold start must say "
                "what it should do, because the original --prompt answers a different question "
                "(it continues work) and reusing it would begin the work over while the record "
                "still read as a resume"
            ),
            identity=_identity(source, attempt),
            resume_mode=None,
            resume_source=None,
            prompt=None,
        )

    replaced = [
        name
        for name, value in (
            ("harness", attempt.replacement_harness),
            ("provider", attempt.replacement_provider),
            ("account", attempt.replacement_account),
            ("model", attempt.replacement_model),
            ("effort", attempt.replacement_effort),
        )
        if value
    ]
    reason = (
        f"the harness reports the cached session of {source.run_id} unavailable, and a cold "
        "start was explicitly permitted, so a NEW session is being started"
    )
    if replaced:
        reason += f"; the caller replaced {', '.join(replaced)} for this cold start"
    else:
        reason += "; the source tuple is retained"
    return Decision(
        outcome=PROCEED_COLD,
        reason=reason,
        identity=_identity(source, attempt),
        resume_mode="cold",
        resume_source=source.run_id,
        prompt=attempt.cold_prompt,
    )


def payload(decision: Decision) -> dict[str, object]:
    """The JSON a caller renders, mirroring `runmode.payload` so both decisions read alike."""

    return {
        "outcome": decision.outcome,
        "reason": decision.reason,
        "identity": dict(decision.identity),
        "resume_mode": decision.resume_mode,
        "resume_source": decision.resume_source,
        "prompt_given": decision.prompt is not None,
    }


def render(decision: Decision) -> str:
    """One gold line plus the reason. The cold marker is prominent, as DESIGN section 4 asks."""

    lines = []
    if decision.outcome == PROCEED_COLD:
        # A cold start must never be mistaken for the resume it replaced: this is the
        # marker the controller renders prominently, and a detached caller reads it from
        # the record rather than from this line.
        lines.append(f"COLD-RESUME source={decision.resume_source}")
    lines.append(f"resume: {decision.outcome}")
    identity = decision.identity
    lines.append(
        f"  identity: harness={identity['harness']} provider={identity['provider']} "
        f"account={identity['account']} model={identity['model']} effort={identity['effort']}"
    )
    if decision.resume_mode is not None:
        lines.append(f"  resume_mode={decision.resume_mode} resume_source={decision.resume_source}")
    lines.append(f"  {decision.reason}")
    return "\n".join(lines)
