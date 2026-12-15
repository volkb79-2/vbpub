"""The deterministic selector: policy in, one ranked route and an explanation out (AGC-12).

The controller chooses a route name by hand today. Availability, reset order and task class
live in prose, in `model-defaults.json` and in three launcher `case` arms, so "resets first"
is ambiguous between "nearest future reset" (which can select a CURRENTLY BLOCKED account)
and "usable allowance that expires soonest". This module is the machine suitability model
the record asked for, and it is built to four rules that are binding, not stylistic.

**It reads; it never decides policy.** Role→task policy, the quality floor, the route
candidates and the availability tolerance are CONFIGURATION (`agctl.toml`), supplied by the
controller. This module ranks deterministically inside the class the policy admits and
states why every eligible route either survived or did not. It has no defaults of its own
for a policy it was not given — a missing policy refuses rather than inventing a preference,
because an invented preference is exactly the hand-choice this module replaces.

**The resolution order is the operator's, and the hint always wins** (record §7, binding):
a controller launched with a hint ("use openai github2 luna for impl") honours it for its
lifetime even when the config default would say otherwise. So the order is
**hint > policy > availability**, and a report may say the hint's route looks unavailable or
over cost but may NEVER substitute another route for it. `resolve()` therefore evaluates the
hint's route for SUITABILITY only when the policy names it a candidate, never to override it.

**Unknown allowance stays eligible and is LABELLED.** There is no live reader for a Pi
subscription (`limits.py` reports `unknown`); unknown must rank and must never be rendered
as a figure or as "0% used". The class is carried on every candidate so a reader can see
`measured`/`unknown` per route rather than one undifferentiated column.

**The selector never spends a probe.** It reads `limits.py`'s observations ONLY if a caller
already collected them; `select()` takes the observations as an argument and has no query of
its own. A selector that probed would spend the very window it is measuring.

Determinism: rank inside an accepted suitability class by
(1) **earliest usable reset** — the SOONEST reset among windows that are NOT exhausted,
which is the record's correction of "nearest future reset"; an exhausted account with a
near reset is no candidate at all, not a winner; (2) **readiness** — a known-ready
credential before an unknown one; (3) **fairness** — the route id, so two routes tied on
everything else never depend on dict order.

A refusal is a `ConfigError` (`.config`), never a second error type.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import capability
from .accounts import AccountRegistry, credential_state
from .config import ConfigError
from .limits import Observation
from .routes import Route, RouteRegistry

# The availability class of one route's ACCOUNT, as `limits.py` already labels it.
MEASURED = "measured"
UNKNOWN_ALLOWANCE = "unknown"

# A window at or above this used-percent is EXHAUSTED: the account admits no further launch
# on that window. `100` is the provider's own statement (used_percent); a value the provider
# reported above 100% is still exhausted, so the test is `>=`, not `==`.
EXHAUSTED_PERCENT = 100.0


@dataclass(frozen=True)
class Candidate:
    """One route considered, with the one reason it survived or the one that excluded it.

    `exclusions` is a MULTI-reason tuple only because a route can fail more than one test at
    once and a reader should see all of them; a route that survives carries an empty tuple
    and the ordering facts that placed it.
    """

    route: Route
    account: str
    allowance_class: str
    elapsed_reset: float | None
    credential_state: str
    exclusions: tuple[str, ...]

    @property
    def eligible(self) -> bool:
        return not self.exclusions


@dataclass(frozen=True)
class Decision:
    """The whole answer: the chosen route, or why none was, and every candidate's fate."""

    role: str
    selected: str | None
    source: str
    reason: str | None
    candidates: tuple[Candidate, ...]
    policy_route: str | None = None
    hint_route: str | None = None


@dataclass(frozen=True)
class Policy:
    """Controller-supplied selection policy: candidates, floor, tolerance, and the hint.

    `routes` is the ORDERED tuple of route ids the controller admits for this role. It is
    ordered so a policy that means "prefer this one" can say so, but the selector's ranking
    is by facts, not by this order — the order breaks a tie only when every ranked fact is
    equal, and the rank is still deterministic because the tie is resolved by route id.
    """

    role: str
    routes: tuple[str, ...]
    min_effort: str | None = None
    hint: str | None = None


# What a candidate's fate is, in the words a reader sees. Each names WHAT is wrong.
def _exclude_effort(route: Route, floor: str | None) -> str | None:
    if floor is None:
        return None
    if capability.effort_rank(route.effort) < capability.effort_rank(floor):
        return (
            f"effort {route.effort!r} is below the policy floor {floor!r}"
        )
    return None


def _exclude_credential(account_state: Mapping[str, Any]) -> str | None:
    if account_state["state"] != "ready":
        return f"credential is not ready ({account_state['reason']})"
    return None


def _exclude_capability(route: Route, dialect: str) -> str | None:
    """A route whose harnesses cannot all be launched is not a candidate at all.

    A `Route` carries a provider ID, not a dialect, so the caller resolves the dialect from
    the provider registry and passes it here; this module never re-loads that registry.
    """

    for harness in route.harnesses:
        refusal = capability.check(harness, dialect)
        if refusal is not None:
            return (
                f"harness/dialect pair '{harness}/{dialect}' is not enabled; "
                f"the enabled pairs are: {', '.join(refusal.valid)}"
            )
    return None


def _elapsed_reset(observation: Observation | None, now: float) -> float | None:
    """The soonest reset among NON-exhausted windows, or None when none is usable.

    This is the record's correction of "nearest future reset": a window that is already
    exhausted is NOT usable, so its near reset must not make the account win. A measured
    account with every window exhausted has no usable reset and is excluded; an unknown
    account has no figure at all and its reset rank is None (it orders after a measured one
    that is usable, per the ranking rule below).
    """

    if observation is None:
        return None
    soonest: float | None = None
    for window in (observation.primary, observation.secondary):
        if window is None or window.used_percent >= EXHAUSTED_PERCENT:
            continue
        if window.resets_at is None:
            continue
        elapsed = max(0.0, window.resets_at - now)
        if soonest is None or elapsed < soonest:
            soonest = elapsed
    return soonest


def _exclude_allowance(observation: Observation | None) -> str | None:
    """A measured account with EVERY window exhausted is excluded; unknown is not."""

    if observation is None:
        return None
    windows = [window for window in (observation.primary, observation.secondary) if window is not None]
    if not windows:
        return None
    if all(window.used_percent >= EXHAUSTED_PERCENT for window in windows):
        return (
            "every window the provider reported is exhausted; the account admits no launch"
        )
    return None


def build_policy(raw: Mapping[str, Any], *, path: Path) -> Policy:
    """One `[selection]` policy table from `agctl.toml`, strictly.

    An unknown key refuses: a mistyped `min_effort` that silently did nothing would rank
    routes by a floor the controller believes it set, which is the masked-default hazard.
    """

    label = "[selection]"
    known = {"role", "routes", "min_effort", "hint"}
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ConfigError(f"{path}: {label} has unknown key(s): {', '.join(unknown)}")
    role = raw.get("role")
    if not isinstance(role, str) or not role.strip():
        raise ConfigError(f"{path}: {label}.role must be a non-empty string")
    routes = raw.get("routes")
    if (
        not isinstance(routes, list)
        or not routes
        or not all(isinstance(item, str) and item.strip() for item in routes)
    ):
        raise ConfigError(
            f"{path}: {label}.routes must be a non-empty list of route ids, found {routes!r}"
        )
    floor = raw.get("min_effort")
    if floor is not None:
        if not isinstance(floor, str):
            raise ConfigError(f"{path}: {label}.min_effort must be a string")
        try:
            capability.check_effort(floor)
        except ConfigError as error:
            raise ConfigError(f"{path}: {label}.min_effort: {error}") from None
    hint = raw.get("hint")
    if hint is not None and (not isinstance(hint, str) or not hint.strip()):
        raise ConfigError(f"{path}: {label}.hint must be a non-empty string when present")
    return Policy(
        role=role.strip(),
        routes=tuple(routes),
        min_effort=floor,
        hint=hint.strip() if hint is not None else None,
    )


def _observation_for(observations: Sequence[Observation], account_label: str) -> Observation | None:
    for observation in observations:
        if observation.account == account_label:
            return observation
    return None


def _resolve_account(
    route: Route, registry: AccountRegistry, *, path: Path
) -> str:
    """The account label this route's provider/account pair names, by PROVIDER family.

    A route names `provider` + `account` (the providers registry's spelling). The account
    registry spells a label `prefix:account` where the prefix is the provider FAMILY, so a
    route on `openai-codex`/`github2` is the `codex:github2` label. Two accounts can share a
    bare id across families (`volker` under openai-codex and under opendesign), so a route
    that matches no single label refuses rather than picking the first.
    """

    family = _family_of(route.provider)
    label = f"{family}:{route.account}"
    if label in registry.accounts:
        return label
    raise ConfigError(
        f"{path}: route {route.id!r} names {route.provider!r}/{route.account!r}, which spells the "
        f"account label {label!r} that the account registry does not declare; the declared "
        f"labels are: {', '.join(sorted(registry.accounts))}"
    )


def _family_of(provider: str) -> str:
    """The label prefix for a provider family.

    `openai-codex` is spelled `codex:` in the registry and `opendesign` is `opendesign:`; the
    one irregular one is openai-codex, and it is named here once rather than joined by a rule
    that would silently mis-spell it.
    """

    return "codex" if provider == "openai-codex" else provider


def select(
    registry: RouteRegistry,
    accounts: AccountRegistry,
    policy: Policy,
    dialects: Mapping[str, str],
    *,
    observations: Sequence[Observation] = (),
    environment: Mapping[str, str],
    now: float,
    requested: str | None = None,
) -> Decision:
    """Rank the policy's candidate routes and explain every one, never spending a probe.

    `dialects` maps a provider id to its `api_dialect`; the caller reads it from the
    provider registry, so a route's capability check uses the provider's declared dialect
    and this module never re-loads that registry.

    `requested` is the EXPLICIT route pin (a controller/operator hint, or a resume key). It
    is audited identity, so it is honoured: an explicit pin is reported as the selection and
    only its SUITABILITY is stated, never swapped for another route. The policy's own
    `hint` is the same contract supplied by configuration rather than the command line.
    """

    hint = requested if requested is not None else policy.hint
    candidates = tuple(
        _candidate(route_id, registry, accounts, dialects, observations=observations,
                   environment=environment, now=now, policy=policy)
        for route_id in policy.routes
    )
    eligible = [candidate for candidate in candidates if candidate.eligible]
    if hint is not None:
        return _hint_decision(hint, candidates, policy, registry)
    if not eligible:
        reasons = sorted({reason for candidate in candidates for reason in candidate.exclusions})
        return Decision(
            role=policy.role,
            selected=None,
            source="policy",
            reason="no candidate route satisfies the policy: " + "; ".join(reasons)
            if reasons else "the policy declares no candidate route",
            candidates=candidates,
            policy_route=None,
            hint_route=None,
        )
    ranked = sorted(eligible, key=_rank_key)
    chosen = ranked[0]
    return Decision(
        role=policy.role,
        selected=chosen.route.id,
        source="policy",
        reason=None,
        candidates=candidates,
        policy_route=chosen.route.id,
        hint_route=None,
    )


def _candidate(
    route_id: str,
    registry: RouteRegistry,
    accounts: AccountRegistry,
    dialects: Mapping[str, str],
    *,
    observations: Sequence[Observation],
    environment: Mapping[str, str],
    now: float,
    policy: Policy,
) -> Candidate:
    route = registry.routes.get(route_id)
    if route is None:
        raise ConfigError(
            f"{registry.path}: the policy's candidate route {route_id!r} is not declared; the "
            f"declared routes are: {', '.join(sorted(registry.routes))}"
        )
    dialect = dialects.get(route.provider, "")
    try:
        label = _resolve_account(route, accounts, path=accounts.path)
    except ConfigError as error:
        return Candidate(
            route=route,
            account=f"{route.provider}/{route.account}",
            allowance_class=UNKNOWN_ALLOWANCE,
            elapsed_reset=None,
            credential_state="not_ready",
            exclusions=(str(error),),
        )
    account = accounts.accounts[label]
    state = credential_state(account, environment)
    observation = _observation_for(observations, label)
    exclusions: list[str] = []
    for reason in (
        _exclude_capability(route, dialect),
        _exclude_effort(route, policy.min_effort),
        _exclude_credential(state),
        _exclude_allowance(observation),
    ):
        if reason is not None:
            exclusions.append(reason)
    return Candidate(
        route=route,
        account=label,
        allowance_class=MEASURED if observation is not None else UNKNOWN_ALLOWANCE,
        elapsed_reset=_elapsed_reset(observation, now),
        credential_state=state["state"],
        exclusions=tuple(exclusions),
    )


def _rank_key(candidate: Candidate) -> tuple[int, float, int, str]:
    """Deterministic order inside the accepted class: soonest usable reset, then readiness.

    A measured route with a usable reset sorts before one with none (`0` vs `1` on the first
    element), an unknown one sorts with "no usable reset"; a known-ready credential sorts
    before an unreadied one; the route id is the final stab, so dict order never decides.

    `elapsed_reset` is already `max(0, ...)`, so a reset in the past is `0` and ties at the
    front — the account is usable NOW, which is the soonest possible.
    """

    return (
        0 if candidate.elapsed_reset is not None else 1,
        candidate.elapsed_reset if candidate.elapsed_reset is not None else float("inf"),
        0 if candidate.credential_state == "ready" else 1,
        candidate.route.id,
    )


def _hint_decision(
    hint: str, candidates: tuple[Candidate, ...], policy: Policy, registry: RouteRegistry
) -> Decision:
    """The hint's route is the selection, and the report only STATES its suitability.

    The operator's rule is that a suggestion or availability report may say the hint's route
    is unavailable or over cost but NEVER overrides the hint. So this returns the hint as
    `selected` whatever its exclusions say, and puts those exclusions in `reason` (rendered
    as a warning) rather than letting them change the answer.
    """

    for candidate in candidates:
        if candidate.route.id == hint:
            reason = (
                None
                if candidate.eligible
                else "the hint's route is not suitable by the policy, but the hint is honoured: "
                + "; ".join(candidate.exclusions)
            )
            return Decision(
                role=policy.role,
                selected=hint,
                source="hint",
                reason=reason,
                candidates=candidates,
                policy_route=None,
                hint_route=hint,
            )
    if hint in registry.routes:
        return Decision(
            role=policy.role,
            selected=hint,
            source="hint",
            reason=(
                "the hint's route is declared but not one of the policy's candidates, so its "
                "suitability was not evaluated; the hint is honoured"
            ),
            candidates=candidates,
            policy_route=None,
            hint_route=hint,
        )
    return Decision(
        role=policy.role,
        selected=None,
        source="hint",
        reason=(
            f"the hint names route {hint!r}, which the route registry does not declare; the "
            f"declared routes are: {', '.join(sorted(registry.routes))}"
        ),
        candidates=candidates,
        policy_route=None,
        hint_route=hint,
    )


def render(decision: Decision) -> str:
    """The human report: the choice, its source, and every candidate's fate with its class."""

    lines: list[str] = []
    choice = (
        f"{decision.role}: {decision.selected} ({decision.source})"
        if decision.selected is not None
        else f"{decision.role}: no route selected ({decision.source})"
    )
    lines.append(choice)
    if decision.reason is not None:
        lines.append(f"  {decision.reason}")
    for candidate in sorted(decision.candidates, key=lambda item: item.route.id):
        if candidate.eligible:
            reset = (
                "none" if candidate.elapsed_reset is None else f"{int(candidate.elapsed_reset)}s"
            )
            lines.append(
                f"  eligible  {candidate.route.id} account={candidate.account} "
                f"allowance={candidate.allowance_class} usable_reset={reset} "
                f"credential={candidate.credential_state}"
            )
        else:
            lines.append(
                f"  excluded  {candidate.route.id} account={candidate.account} "
                f"allowance={candidate.allowance_class} "
                + "; ".join(candidate.exclusions)
            )
    return "\n".join(lines)


def payload(decision: Decision) -> dict[str, Any]:
    """The JSON form: the classes, the ages-at-read, and no invented figure anywhere."""

    return {
        "schema": "agctl-selection/1",
        "role": decision.role,
        "selected": decision.selected,
        "source": decision.source,
        "reason": decision.reason,
        "policy_route": decision.policy_route,
        "hint_route": decision.hint_route,
        "candidates": [
            {
                "route": candidate.route.id,
                "account": candidate.account,
                "eligible": candidate.eligible,
                "allowance_class": candidate.allowance_class,
                "usable_reset_seconds": candidate.elapsed_reset,
                "credential": candidate.credential_state,
                "exclusions": list(candidate.exclusions),
            }
            for candidate in sorted(decision.candidates, key=lambda item: item.route.id)
        ],
    }
