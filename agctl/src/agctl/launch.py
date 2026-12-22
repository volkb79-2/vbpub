"""Launch legality: what a harness answered is a LEGALITY fact, never an AVAILABILITY one.

The last piece of AGC-6's Phase 1, and the one the backlog warns about in a sentence easy to
read past: *"`set_model` succeeding is not evidence the subscription will generate (it can
accept the switch and refuse at the first token), so a launch integration must treat a
successful introspection as a LEGALITY answer and never as an availability one."*

Written as code rather than as a comment because the failure it prevents is a **silent**
one: a launcher that asks pi "do you support this model at this effort?", gets a yes, and
reports the launch as preflighted. The launch then dies at the first token, and every record
says it was legal. The controller has been told the opposite of what happened.

**What the introspection actually answers.** `pi_rpc.introspect` reports whether the harness
will ACCEPT a `(provider, model, effort)` selection. That is a statement about the harness's
table of things it knows how to name. It says nothing about:

* whether the account's subscription is currently able to generate (quota, a lapsed key, a
  provider-side outage);
* whether the first token will come back, which is the only fact a caller actually wanted.

So this module reports the effort as **supported / unsupported / unknown** — an honest
statement about legality — and reports availability as **unverified**, always, with the
reason. It never manufactures an availability verdict from a legality answer, and there is
no parameter that would let a caller ask it to: `verify_availability` does not exist,
because the only way to establish availability is to generate a token, which is the launch
itself and not a preflight.

**A second hazard, kept apart deliberately.** An introspection whose state is `unreachable`
or `unreadable` is not "the model is unsupported". Collapsing them would let a transport
failure read as a policy answer — the same class of defect `resume.py` refuses for the
cached session. They stay distinct here too: an unreadable probe leaves the effort `unknown`
rather than `unsupported`, because "we could not ask" is not "the answer was no".
"""

from __future__ import annotations

from dataclasses import dataclass

# Effort legality, the ONLY thing the harness is authoritative about.
SUPPORTED = "supported"
UNSUPPORTED = "unsupported"
EFFORT_UNKNOWN = "unknown"

# Availability. There is exactly one value, and that is the point: no probe can establish
# it, so nothing here can claim to have done so.
UNVERIFIED = "unverified"

LEGAL = "legal"
ILLEGAL = "illegal"
# The launch may be legal or not; we could not establish which. Distinct from ILLEGAL for
# exactly the reason `resume.py` keeps error apart from refuse.
UNDECIDED = "undecided"


@dataclass(frozen=True)
class Verdict:
    """What a preflight can and cannot say, kept in separate fields so nothing merges them.

    `legality` is `legal | illegal | undecided`. `availability` is ALWAYS `unverified` — it
    is a field rather than a constant so that a reader sees the fact explicitly instead of
    inferring from its absence, and so that a future probe which really does measure
    availability has a place to land without anyone re-reading this module's prose.
    """

    legality: str
    effort: str
    effort_detail: str
    availability: str
    availability_detail: str
    probe_state: str
    model: str
    provider: str


# The states `pi_rpc.introspect` can carry that mean "we learned nothing about legality".
# Named as a set rather than an `if` chain so a NEW state upstream is a visible omission
# here instead of a silent fall-through into "supported".
_INCONCLUSIVE_PROBE_STATES = frozenset({"unreachable", "unreadable"})


def assess(
    *,
    provider: str,
    model: str,
    effort: str,
    probe_state: str,
    probe_levels: tuple[str, ...] | None,
    probe_detail: str | None,
    agent_dir: str | None,
) -> Verdict:
    """One preflight verdict from one introspection, with legality and availability apart.

    The arguments are the fields of `pi_rpc.EffortIntrospection` spelled out rather than the
    object itself: this module is about the CONTRACT between the two, and taking the object
    would silently couple it to fields that may grow.
    """

    availability_detail = (
        "the harness answered a LEGALITY question (does it accept this selection), not an "
        "availability one (will the subscription generate); only generating establishes "
        "availability, and that is the launch itself"
        + (f" (probe: {agent_dir})" if agent_dir else "")
    )

    # 1. The probe told us nothing we can use. NOT "unsupported": a transport failure is not
    #    a policy answer.
    if probe_state in _INCONCLUSIVE_PROBE_STATES:
        return Verdict(
            legality=UNDECIDED,
            effort=EFFORT_UNKNOWN,
            effort_detail=probe_detail or f"the probe was {probe_state}",
            availability=UNVERIFIED,
            availability_detail=availability_detail,
            probe_state=probe_state,
            model=model,
            provider=provider,
        )

    # 2. The probe answered, but not about the thing we asked. Any other non-`known` state
    #    (a refused model, a refused introspection) is authoritative about the MODEL, so it
    #    is `illegal` rather than `undecided` -- but the effort remains unknown, because the
    #    levels set was never obtained.
    if probe_levels is None:
        return Verdict(
            legality=ILLEGAL,
            effort=EFFORT_UNKNOWN,
            effort_detail=probe_detail or f"the probe answered {probe_state}",
            availability=UNVERIFIED,
            availability_detail=availability_detail,
            probe_state=probe_state,
            model=model,
            provider=provider,
        )

    # 3. The harness named its supported levels. This is the ONLY authoritative statement
    #    this module is willing to make, and it is about legality alone.
    if effort in probe_levels:
        return Verdict(
            legality=LEGAL,
            effort=SUPPORTED,
            effort_detail=f"the harness reports it supports: {', '.join(probe_levels)}",
            availability=UNVERIFIED,
            availability_detail=availability_detail,
            probe_state=probe_state,
            model=model,
            provider=provider,
        )
    return Verdict(
        legality=ILLEGAL,
        effort=UNSUPPORTED,
        effort_detail=(
            f"the harness reports it supports {', '.join(probe_levels)}, which does not "
            f"include {effort!r}"
        ),
        availability=UNVERIFIED,
        availability_detail=availability_detail,
        probe_state=probe_state,
        model=model,
        provider=provider,
    )


def payload(verdict: Verdict) -> dict[str, object]:
    """The JSON form, mirroring `runmode.payload` and `resume.payload`."""

    return {
        "legality": verdict.legality,
        "effort": verdict.effort,
        "effort_detail": verdict.effort_detail,
        "availability": verdict.availability,
        "availability_detail": verdict.availability_detail,
        "probe_state": verdict.probe_state,
        "provider": verdict.provider,
        "model": verdict.model,
    }


def render(verdict: Verdict) -> str:
    """Two lines that must never be read as one claim."""

    return "\n".join(
        (
            f"launch legality: {verdict.legality} "
            f"(provider={verdict.provider} model={verdict.model} effort={verdict.effort})",
            f"  {verdict.effort_detail}",
            f"  availability: {verdict.availability} -- {verdict.availability_detail}",
        )
    )
