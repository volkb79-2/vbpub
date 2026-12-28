"""The typed resolved launch specification and its ONE builder (AGC-84, review row 2).

`build_launch_spec(request, inputs)` is called by BOTH dry resolution and real placement.
It calls `selection.select` internally and never re-implements the selection rule, so the
handle's chosen `(harness, provider, account, model, effort)` tuple is, by construction, the
same tuple `agctl select` reports for the same request (the AGC-84 structural requirement).

Refusal rules (operator, verbatim in AGC-84) — the axis is NAMED vs HINTED:

* a NAMED route that cannot be served (exhausted, not-ready credential, undeclared) REFUSES,
  naming both the ask and the obstacle;
* a NAMED route that can be served though it is not the policy default is HONOURED;
* a HINT may be substituted by the policy winner, and the substitution AND its reason are
  carried on the spec (`substitution`), so nothing is silently corrected.

The credential is carried as a REFERENCE only (`Credential`: account label and the declared
credential locator fields) — never material. The harness adapter receives that data; it never
derives a credential home from a naming convention.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from typing import Mapping

from .. import selection
from ..accounts import Account, AccountRegistry
from ..config import Config, ConfigError
from ..limits import Observation
from ..providers import ProviderRegistry
from ..routes import Route, RouteRegistry

ROLES = ("controller", "implementer", "reviewer", "series-reviewer")
SESSION_KINDS = ("controller", "spawned")
OPERATIONS = ("start", "resume")
# Placement preference: the harness is a placement decision, never part of identity; codex
# offers the least, so it is last (DECISION-2026-12-22-agctl-owns-the-session).
HARNESS_PREFERENCE = ("pi", "claude", "codex")
CREDENTIAL_REFERENCE_SCHEMA = "agctl-credential-reference/1"


@dataclass(frozen=True)
class Credential:
    """A reference to where a credential lives — never the material itself."""

    account: str
    harness: str
    provider: str
    home: str | None
    key_var: str | None
    env_file: str | None
    credential_file: str

    def as_dict(self) -> dict[str, object]:
        return {
            "schema": CREDENTIAL_REFERENCE_SCHEMA,
            "account": self.account,
            "harness": self.harness,
            "provider": self.provider,
            "home": self.home,
            "key_var": self.key_var,
            "env_file": self.env_file,
            "credential_file": self.credential_file,
        }


@dataclass(frozen=True)
class LaunchRequest:
    """What the caller asks for. `route` is NAMED; `hint` is HINTED; never both."""

    operation: str
    topic: str
    role: str
    session_kind: str
    route: str | None = None
    hint: str | None = None
    policy_role: str | None = None
    state_root: str = ""
    conversation: str | None = None
    pane: str | None = None


@dataclass(frozen=True)
class LaunchSpec:
    """The resolved tuple, identical for dry resolution and placement."""

    operation: str
    topic: str
    role: str
    session_kind: str
    harness: str
    provider: str
    account: str
    model: str
    effort: str
    credential: Credential
    state_root: str
    conversation: str | None
    pane: str | None
    config_revision: str
    route: str
    selection_source: str
    substitution: str | None

    def as_dict(self) -> dict[str, object]:
        return {
            "operation": self.operation,
            "topic": self.topic,
            "role": self.role,
            "session_kind": self.session_kind,
            "harness": self.harness,
            "provider": self.provider,
            "account": self.account,
            "model": self.model,
            "effort": self.effort,
            "credential": self.credential.as_dict(),
            "state_root": self.state_root,
            "conversation": self.conversation,
            "pane": self.pane,
            "config_revision": self.config_revision,
            "route": self.route,
            "selection_source": self.selection_source,
            "substitution": self.substitution,
        }

    def tuple(self) -> tuple[str, str, str, str, str]:
        """The selection tuple: (route, provider, account, model, effort)."""
        return (self.route, self.provider, self.account, self.model, self.effort)


@dataclass(frozen=True)
class Inputs:
    """Everything the builder reads: loaded registries and already-collected observations."""

    config: Config
    providers: ProviderRegistry
    routes: RouteRegistry
    accounts: AccountRegistry
    environment: Mapping[str, str]
    observations: tuple[Observation, ...] = ()
    now: float = 0.0


def _validate(request: LaunchRequest) -> None:
    if request.role not in ROLES:
        raise ConfigError(
            f"role {request.role!r} is not a placement role; the roles are: {', '.join(ROLES)}"
        )
    if request.session_kind not in SESSION_KINDS:
        raise ConfigError(
            f"session_kind {request.session_kind!r} is not one of: {', '.join(SESSION_KINDS)}"
        )
    if request.operation not in OPERATIONS:
        raise ConfigError(
            f"operation {request.operation!r} is not one of: {', '.join(OPERATIONS)}"
        )
    if not request.topic.strip():
        raise ConfigError("a placement request needs a non-empty topic")
    if request.route is not None and request.hint is not None:
        raise ConfigError(
            f"request names both the route {request.route!r} and the hint {request.hint!r}; "
            "a route is honoured-or-refused and a hint may be substituted, so name one of them"
        )


def _policy(inputs: Inputs, request: LaunchRequest) -> selection.Policy:
    from .. import config as ag_config

    policies = {policy.role: policy for policy in ag_config.selection_policies(inputs.config)}
    role = request.policy_role or request.role
    policy = policies.get(role)
    if policy is None:
        declared = ", ".join(sorted(policies)) or "(none)"
        raise ConfigError(
            f"{inputs.config.toml_path}: no [[selection]] policy declares role {role!r}; "
            f"the declared roles are: {declared}"
        )
    return policy


def _dialects(inputs: Inputs) -> dict[str, str]:
    return {pid: p.api_dialect for pid, p in inputs.providers.providers.items()}


def _select(inputs: Inputs, policy: selection.Policy, *, requested: str | None):
    return selection.select(
        inputs.routes,
        inputs.accounts,
        policy,
        _dialects(inputs),
        observations=inputs.observations,
        environment=inputs.environment,
        now=inputs.now,
        requested=requested,
    )


def _candidate(decision: selection.Decision, route_id: str | None) -> selection.Candidate | None:
    for candidate in decision.candidates:
        if candidate.route.id == route_id:
            return candidate
    return None


def _choose(
    request: LaunchRequest, inputs: Inputs, policy: selection.Policy
) -> tuple[selection.Decision, str | None]:
    """The one selection step, with NAMED refused-if-impossible and HINT reported-if-substituted."""

    if request.route is not None:
        decision = _select(inputs, policy, requested=request.route)
        if decision.selected is None:
            raise ConfigError(
                f"named route {request.route!r} cannot be placed: {decision.reason}"
            )
        candidate = _candidate(decision, decision.selected)
        if candidate is not None and not candidate.eligible:
            raise ConfigError(
                f"named route {request.route!r} cannot be placed: "
                + "; ".join(candidate.exclusions)
            )
        return decision, None
    if request.hint is not None:
        hinted = _select(inputs, replace(policy, hint=request.hint), requested=None)
        candidate = _candidate(hinted, hinted.selected)
        if hinted.selected is not None and (candidate is None or candidate.eligible):
            return hinted, None
        obstacle = hinted.reason or f"route {request.hint!r} is not declared"
        fallback = _select(inputs, policy, requested=None)
        if fallback.selected is None:
            raise ConfigError(
                f"hint {request.hint!r} could not be honoured ({obstacle}) and no policy "
                f"route can be placed: {fallback.reason}"
            )
        return fallback, (
            f"hint {request.hint!r} was not used ({obstacle}); placed {fallback.selected!r} "
            "by policy"
        )
    decision = _select(inputs, policy, requested=None)
    if decision.selected is None:
        raise ConfigError(
            f"no route can be placed for role {policy.role!r}: {decision.reason}"
        )
    return decision, None


def _account_label(route: Route, accounts: AccountRegistry) -> str:
    family = "codex" if route.provider == "openai-codex" else route.provider
    label = f"{family}:{route.account}"
    if label not in accounts.accounts:
        declared = ", ".join(sorted(accounts.accounts)) or "(none)"
        raise ConfigError(
            f"{accounts.path}: route {route.id!r} names {route.provider!r}/{route.account!r}, "
            f"which resolves to account label {label!r}; the declared labels are: {declared}"
        )
    return label


def _harness(route: Route, account: Account) -> str:
    chosen = next((name for name in HARNESS_PREFERENCE if name in route.harnesses), None)
    if chosen is None:
        raise ConfigError(
            f"route {route.id!r} declares harnesses {', '.join(route.harnesses)}, none of the "
            f"placement harnesses: {', '.join(HARNESS_PREFERENCE)}"
        )
    if account.harness != chosen:
        raise ConfigError(
            f"route {route.id!r} places on harness {chosen!r}, but account {account.label!r} "
            f"declares harness {account.harness!r}"
        )
    return chosen


def _account_facts(account: Account) -> dict[str, object]:
    return {
        "id": account.id,
        "label": account.label,
        "harness": account.harness,
        "provider": account.provider,
        "auth_home": account.auth_home,
        "key_var": account.key_var,
        "env_file": None if account.env_file is None else str(account.env_file),
        "credential_file": account.credential_file,
    }


def _revision(inputs: Inputs, policy: selection.Policy) -> str:
    """A content revision of the registry facts and policy — never an env value."""

    document = {
        "routes": {rid: asdict(route) for rid, route in sorted(inputs.routes.routes.items())},
        "accounts": {
            label: _account_facts(account)
            for label, account in sorted(inputs.accounts.accounts.items())
        },
        "policy": asdict(policy),
    }
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def build_launch_spec(request: LaunchRequest, inputs: Inputs) -> LaunchSpec:
    """Build ONE resolved launch specification; dry resolution and placement BOTH call this."""

    _validate(request)
    policy = _policy(inputs, request)
    decision, substitution = _choose(request, inputs, policy)
    selected = decision.selected
    route = inputs.routes.routes[selected]
    label = _account_label(route, inputs.accounts)
    account = inputs.accounts.accounts[label]
    harness = _harness(route, account)
    credential = Credential(
        account=account.label,
        harness=account.harness,
        provider=account.provider,
        home=account.auth_home,
        key_var=account.key_var,
        env_file=None if account.env_file is None else str(account.env_file),
        credential_file=account.credential_file,
    )
    return LaunchSpec(
        operation=request.operation,
        topic=request.topic,
        role=request.role,
        session_kind=request.session_kind,
        harness=harness,
        provider=route.provider,
        account=route.account,
        model=route.model,
        effort=route.effort,
        credential=credential,
        state_root=request.state_root,
        conversation=request.conversation,
        pane=request.pane,
        config_revision=_revision(inputs, policy),
        route=route.id,
        selection_source=decision.source,
        substitution=substitution,
    )
