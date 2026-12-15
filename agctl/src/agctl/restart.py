"""When a self-restart is due, and whether it may fire -- a policy, not a loop.

AGC-20's remaining want, and the one that decides whether the other two are safe. The pieces
exist and are proven separately: `agctl limits` reads a LIVE allowance window (AGC-11, no
inference spent), `selection.py` ranks the routes that could take over, and
`scripts/controller/route-relaunch.sh` performs ASK-EXIT -> WAIT-DEAD -> RELAUNCH. What was
missing is the thing that DECIDES when to ask it to, and this module is that decision -- in
`runmode.py`'s established shape, deciding and reporting and launching nothing.

**Why a decision and not a watcher.** A background poller that fires a relaunch is the shape
the estate has already been burned by: a stale figure, a transient read, or an unattended
monitor turns into a session restarted mid-turn. So the trigger is an explicit judgement with
a reason, and the CALLER (the agent, or a detached helper a controller arms) applies it.

**The rule has to survive the reader's own weaknesses, which are known and stated:**
* A window is `live` (the provider said so at `observed_at`) or `unknown` (no reader exists).
  **`unknown` NEVER fires.** An unknown allowance is not evidence of exhaustion, and treating
  "we could not measure" as "we are nearly out" is the same collapse this estate keeps fixing
  in the resume and preflight modules -- here it would restart a healthy session.
* A **stale** live window never fires either: a figure from an hour ago describes the window
  an hour ago. The caller states how old it may be.
* A figure that no longer exists (`used_percent is None`) is treated exactly like `unknown`.

**Hysteresis is deliberate.** `at_or_above` is the threshold to ACT, and `clear_at_or_below`
is the threshold at which a previously-fired decision stops being due. Without the second
number a restart that lands in the same window would fire again immediately -- the classic
threshold flapping, and here it would relaunch repeatedly during one exhausted window.

**Refusing is a first-class outcome.** No eligible route means NO restart, with the reason
naming every route and why it was rejected: a caller that relaunched onto a route with no
headroom has spent the operation and the context for nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

# The decision's three outcomes. `not_yet` is the common one and must not read as a failure:
# a healthy session under a healthy window is exactly what this module should say most days.
RESTART = "restart"
WAIT = "not-yet"
REFUSE = "refuse"

# The allowance classes the reader can return (AGC-11's vocabulary, restated rather than
# imported so this module's dependency on it is visible and one-sided).
LIVE = "live"
UNKNOWN = "unknown"


@dataclass(frozen=True)
class Allowance:
    """One account's allowance as the reader reported it, with its provenance.

    `used_percent` is `None` for anything that is not a `live` figure -- never `0`, because
    "we do not know" and "nothing is used" are different claims and a `0` reads as the second.
    """

    account: str
    klass: str
    used_percent: float | None
    observed_at: float | None
    detail: str = ""


@dataclass(frozen=True)
class Candidate:
    """A route that could take the work over, and whether the selector found it usable."""

    route: str
    eligible: bool
    reason: str = ""


@dataclass(frozen=True)
class Policy:
    """The caller's numbers. There are no defaults here on purpose.

    A threshold invented by this module is a launch policy nobody agreed to, so both numbers
    are required and a caller that supplies neither is refused rather than defaulted.
    """

    at_or_above: float
    clear_at_or_below: float
    max_age_seconds: float

    def __post_init__(self) -> None:
        if not 0 <= self.clear_at_or_below < self.at_or_above <= 100:
            raise ValueError(
                "the restart policy needs 0 <= clear_at_or_below < at_or_above <= 100; "
                f"got clear={self.clear_at_or_below} at={self.at_or_above} "
                "(a clear threshold at or above the act threshold would fire continuously)"
            )
        if self.max_age_seconds <= 0:
            raise ValueError("max_age_seconds must be positive; a window of zero age is always stale")


@dataclass(frozen=True)
class Decision:
    outcome: str
    reason: str
    account: str = ""
    used_percent: float | None = None
    route: str = ""


def decide(
    *,
    allowance: Allowance,
    candidates: Sequence[Candidate],
    policy: Policy,
    now: float,
) -> Decision:
    """Whether to restart this account's session now, and onto what.

    Order, each step a rule rather than a preference:

    1. `unknown` -- or a `live` figure carrying no number -- never fires: no measurement is
       not evidence of exhaustion;
    2. a `live` figure older than the policy's age never fires: it describes a past window;
    3. below `at_or_above` it does not fire (and says the figure, so a caller can see the gap);
    4. at or above it, the RESTART is due -- but only if a candidate route is eligible.
       Refusing here rather than restarting onto itself is the rule that stops a limit-driven
       restart from relaunching onto the account that is already out.
    """

    # 1. No usable measurement.
    if allowance.klass != LIVE:
        return Decision(
            outcome=WAIT,
            reason=(
                f"the allowance of {allowance.account} is {allowance.klass}, which is not a "
                "measurement: an unknown window is never evidence of exhaustion"
            ),
            account=allowance.account,
        )
    if allowance.used_percent is None:
        return Decision(
            outcome=WAIT,
            reason=(
                f"the live window of {allowance.account} carries no used_percent, which is "
                "treated exactly like unknown"
            ),
            account=allowance.account,
        )

    # 2. A stale measurement.
    if allowance.observed_at is None:
        return Decision(
            outcome=WAIT,
            reason=(
                f"the live window of {allowance.account} carries no observed_at, so its age "
                "cannot be established and it is treated as stale"
            ),
            account=allowance.account,
            used_percent=allowance.used_percent,
        )
    age = now - allowance.observed_at
    if age > policy.max_age_seconds:
        return Decision(
            outcome=WAIT,
            reason=(
                f"the window of {allowance.account} was observed {int(age)}s ago, older than "
                f"the {int(policy.max_age_seconds)}s a figure may be and still decide a restart; "
                "it describes a past window, not this one"
            ),
            account=allowance.account,
            used_percent=allowance.used_percent,
        )

    # 3. Below the act threshold. The clear threshold is NOT consulted here: it exists to stop
    #    a fired decision from re-firing, and a caller that never fired has nothing to clear.
    if allowance.used_percent < policy.at_or_above:
        return Decision(
            outcome=WAIT,
            reason=(
                f"{allowance.account} is at {allowance.used_percent}%, below the "
                f"{policy.at_or_above}% that makes a restart due"
            ),
            account=allowance.account,
            used_percent=allowance.used_percent,
        )

    # 4. Due -- and now the destination has to exist.
    eligible = [candidate for candidate in candidates if candidate.eligible]
    if not eligible:
        detail = "; ".join(f"{candidate.route}: {candidate.reason or 'not eligible'}"
                           for candidate in candidates) or "no candidates were supplied"
        return Decision(
            outcome=REFUSE,
            reason=(
                f"{allowance.account} is at {allowance.used_percent}%, so a restart is due, but "
                f"no eligible route would take it ({detail}); relaunching onto an exhausted "
                "account would spend the operation for nothing"
            ),
            account=allowance.account,
            used_percent=allowance.used_percent,
        )
    chosen = eligible[0]
    return Decision(
        outcome=RESTART,
        reason=(
            f"{allowance.account} is at {allowance.used_percent}% (>= {policy.at_or_above}%); "
            f"restart onto {chosen.route}"
        ),
        account=allowance.account,
        used_percent=allowance.used_percent,
        route=chosen.route,
    )


def payload(decision: Decision) -> dict[str, object]:
    """The JSON form, mirroring `runmode.payload`, `resume.payload` and `launch.payload`."""

    return {
        "outcome": decision.outcome,
        "reason": decision.reason,
        "account": decision.account,
        "used_percent": decision.used_percent,
        "route": decision.route,
    }


def render(decision: Decision) -> str:
    """One line a caller can act on, plus the reason when it is not obviously fine."""

    if decision.outcome == RESTART:
        return f"restart: DUE onto {decision.route}\n  {decision.reason}"
    if decision.outcome == REFUSE:
        return f"restart: REFUSED\n  {decision.reason}"
    return f"restart: {decision.outcome}\n  {decision.reason}"
