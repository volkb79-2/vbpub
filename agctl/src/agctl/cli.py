"""The ``agctl`` command line: a thin cli-extended shell over the read-only readers.

Every verb here is a READER except the caller-owned writes DEC-007 names: `state emit`,
`job register|event` and `watch add|remove` rewrite only the caller's own record, and they
reach no host and the network nowhere (DESIGN sections 4a, 1f and 8 1d).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping

from cli_extended import (
    CliFailure,
    CliIdentity,
    CliRegistry,
    CliRuntime,
    OptionSpec,
    VerbSpec,
    VersionLookupError,
)

from . import config as ag_config
from .config import ConfigError

if TYPE_CHECKING:
    # Only for the annotation: the readers themselves are imported lazily inside the handlers,
    # so a broken reader cannot break `--help` or `--version`.
    from .providers import Account

PROG = "agctl"
DISTRIBUTION = "agctl"
LONG_NAME = "agent control: controller state and the estate view"


def identity() -> CliIdentity:
    """The one identity: the installed ``agctl`` distribution, never a literal fallback.

    A source checkout that was never built or installed therefore refuses to run (one
    actionable line, exit 2) instead of reporting an invented version. The version itself
    comes from the ``agctl-v*`` tag at build time (``tool.setuptools_scm``).
    """

    return CliIdentity.resolve(
        name="AGCTL", long_name=LONG_NAME, command=PROG, distribution=DISTRIBUTION
    )


def _estate(args: argparse.Namespace, runtime: CliRuntime) -> int:
    # Imported here so a broken reader cannot break `--help` or `--version`, and so the
    # reader module's own imports stay out of the process until a verb needs them.
    from . import estate as estate_reader

    return estate_reader.run(args, runtime)


def _registry(
    name: str,
    declared: str | Path | None,
    config: ag_config.Config,
    env: Mapping[str, str] | None = None,
    *,
    option: str = "--registry",
    partner: ag_config.Source | None = None,
) -> ag_config.Source:
    """Choose one registry file through the ONE resolver (`config.resolve`).

    Precedence, implemented once for every reader: the caller's `--registry` >
    `~/.config/agctl/<name>` > `$CONTROLLER_HOME/<name>` (WARN: legacy, naming the file) > the
    shipped `<name>.defaults.toml` (WARN: shipped default, naming it). A named but EMPTY value is
    refused: `Path('')` would become the current directory and silently load whatever registry
    happens to be its neighbour. The path is expanded by `config.expand` inside the resolver —
    the one place a caller-supplied path enters.
    """

    return ag_config.resolve(
        name,
        env=os.environ if env is None else env,
        home=config.home,
        live=config.live_config_dir,
        explicit=declared,
        option=option,
        partner=partner,
    )


def _credential(account: Account, environment: Mapping[str, str]) -> dict[str, Any]:
    """One account's credential readiness; the ONE implementation is the registry's.

    This wrapper exists only so `providers_payload` keeps its old call shape. The body moved
    to `accounts.credential_state` when the AGC-12 selector needed the same answer — two
    copies would eventually disagree, and the disagreement would read as `providers`
    calling an account ready while the selector excluded it.
    """

    from . import accounts as account_registry

    return account_registry.credential_state(account, environment)


def providers_payload(path: Path, environment: Mapping[str, str]) -> dict[str, Any]:
    """The provider view: registry facts plus each account's credential readiness.

    `default_effort` is reported as the documentation it is (DESIGN §5.4), and a credential's
    readiness is its own field — a model-availability claim is never derived from it.
    """

    from . import providers as provider_registry

    registry = provider_registry.load(path)
    return {
        "schema": "agctl-providers/1",
        "registry": str(registry.path),
        "providers": [
            {
                "id": provider.id,
                "kind": provider.kind,
                "api_dialect": provider.api_dialect,
                "base_url": provider.base_url,
                "documented_default_effort": {
                    "value": provider.default_effort,
                    "inherited": False,
                },
                "accounts": [
                    {
                        "id": account.id,
                        "auth_home": account.auth_home,
                        "key_var": account.key_var,
                        "env_file": None if account.env_file is None else str(account.env_file),
                        "credential": _credential(account, environment),
                    }
                    for account in provider.accounts.values()
                ],
            }
            for provider in registry.providers.values()
        ],
    }


def routes_payload(routes_path: Path, *, providers_path: Path) -> dict[str, Any]:
    """The route view: every route's resolved effort, marked as the route's own choice.

    Both files arrive RESOLVED. A route is only meaningful against a provider registry, and
    the pairing decision belongs to `config.resolve` (an explicitly named routes file takes
    `providers.toml` from its own directory); joining `routes_path.parent` here would be a
    second, silently different rule — and it reads the wrong name once a path is the SHIPPED
    `routes.defaults.toml`.
    """

    from . import providers as provider_registry
    from . import routes as route_registry

    providers = provider_registry.load(providers_path)
    registry = route_registry.load(routes_path, providers)
    return {
        "schema": "agctl-routes/1",
        "registry": str(registry.path),
        "providers_registry": str(providers.path),
        "routes": [
            {
                "id": route.id,
                "provider": route.provider,
                "account": route.account,
                "model": route.model,
                "effort": {"value": route.effort, "stated_by": "route"},
                "harnesses": list(route.harnesses),
            }
            for route in registry.routes.values()
        ],
    }


def status_providers_payload(
    routes_path: Path,
    providers_path: Path,
    environment: Mapping[str, str],
    *,
    run: Any = None,
) -> dict[str, Any]:
    """The availability view: each route's configured tuple plus the LIVE effort set (AGC-6).

    Two facts are kept apart on purpose, because DESIGN §5.3 and §5.4 refuse to let one
    imply the other:

    * `configured_effort` is the route's OWN stated value, marked `stated_by: route` — never
      a provider default, which is documentation only (`inherited: false` below).
    * `supported_efforts` is what the harness itself just reported for the route's
      `(provider, model)`, via the RPC adapter, with its state and its reason. Where the
      adapter could not answer, this says `unknown` **and why**, which is §5.3's milestone-1
      answer rather than a shortfall to be papered over.

    A route whose configured effort is outside the live set is reported as a MISMATCH. It is
    a fact to surface, not a defect to hide: the launch path performs its own fresh
    introspection and refuses with the set the harness gave it (§5.4 source 3), so this view
    must be able to show that the refusal is coming.
    """

    from . import pi_rpc
    from . import providers as provider_registry
    from . import routes as route_registry

    providers = provider_registry.load(providers_path)
    registry = route_registry.load(routes_path, providers)
    rows: list[dict[str, Any]] = []
    for route in registry.routes.values():
        # BOTH references are resolved by the route loader before this runs: it refuses a
        # provider it cannot find and an account that provider does not declare, naming what
        # it WOULD have accepted. So these lookups cannot miss, and a `.get()` with a fallback
        # branch here would be unreachable code pretending to be defensive.
        account = providers.providers[route.provider].accounts[route.account]
        agent_dir = account.auth_home
        # A key-var account has no agent directory to point pi at, so there is nothing this
        # adapter could ask about its models. That is an honest `unknown`, not a probe of some
        # other account's directory.
        if agent_dir is None:
            harness_state = "unknown"
            harness_detail = (
                f"the account {route.account!r} declares no auth_home, so there is no "
                "pi agent directory to introspect"
            )
            intro = None
        else:
            intro = pi_rpc.introspect(
                route.provider, route.model, agent_dir=agent_dir, env=environment, run=run
            )
            harness_state = intro.state
            harness_detail = intro.detail
        level_values = None if intro is None or intro.levels is None else list(intro.levels)
        mismatch = (
            level_values is not None and route.effort not in level_values
        )
        rows.append(
            {
                "route": route.id,
                "provider": route.provider,
                "account": route.account,
                "model": route.model,
                "harnesses": list(route.harnesses),
                "configured_effort": {"value": route.effort, "stated_by": "route"},
                "supported_efforts": {
                    "state": harness_state,
                    "levels": level_values,
                    "detail": harness_detail,
                    "source": "pi --mode rpc: get_available_thinking_levels",
                },
                "effort_mismatch": mismatch,
            }
        )
    return {
        "schema": "agctl-status-providers/1",
        "registry": str(registry.path),
        "routes": rows,
    }


def render_status_providers(payload: dict[str, Any]) -> str:
    """Human rows: the configured tuple, then the live set or the reason it is unknown."""

    lines: list[str] = [f"{payload['registry']}"]
    for row in payload["routes"]:
        effort = row["configured_effort"]["value"]
        supported = row["supported_efforts"]
        if supported["levels"] is None:
            answered = f"efforts unknown ({supported['state']}): {supported['detail']}"
        else:
            answered = "efforts " + ", ".join(supported["levels"])
            if row["effort_mismatch"]:
                answered += f"  MISMATCH: the route states {effort!r}"
        lines.append(
            f"{row['route']}  {row['provider']}/{row['model']}  effort={effort}  {answered}"
        )
    return "\n".join(lines)


def status_providers_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    """The `status providers` handler (AGC-6): the live, read-only availability view."""

    resolved = ag_config.load(env) if config is None else config
    environment = os.environ if env is None else env
    routes = _registry("routes.toml", args.registry, resolved, environment)
    providers = _registry("providers.toml", None, resolved, environment, partner=routes)
    payload = status_providers_payload(routes.path, providers.path, environment)
    runtime.output.primary(
        payload if runtime.json_mode else render_status_providers(payload)
    )
    return 0


def _select(
    payload: dict[str, Any], table: str, kind: str, selector: str | None
) -> dict[str, Any]:
    """Keep only the selected entry, or refuse naming the undeclared id and the declared ones.

    An unknown selector is a refusal (exit 2), never an empty table rendered as success: an
    empty view would look exactly like a registry that declares nothing.
    """

    if selector is None:
        return payload
    rows = [row for row in payload[table] if row["id"] == selector]
    if not rows:
        declared = ", ".join(sorted(row["id"] for row in payload[table])) or "(none)"
        raise CliFailure(
            f"{kind} {selector!r} is not declared in {payload['registry']}; "
            f"the declared {kind}s are: {declared}",
            exit_code=2,
        )
    payload[table] = rows
    return payload


def render_providers(payload: Mapping[str, Any]) -> str:
    """Human rows: provider facts, then each account with its own credential readiness."""

    if not payload["providers"]:
        return "no provider is declared"
    lines: list[str] = []
    for provider in payload["providers"]:
        lines.append(f"provider {provider['id']}")
        facts = [f"kind={provider['kind']}", f"api_dialect={provider['api_dialect']}"]
        if provider["base_url"] is not None:
            facts.append(f"base_url={provider['base_url']}")
        lines.append("  " + " ".join(facts))
        documented = provider["documented_default_effort"]["value"]
        if documented is not None:
            lines.append(f"  documented default (not inherited)={documented}")
        if not provider["accounts"]:
            lines.append("  no account is declared")
        for account in provider["accounts"]:
            lines.append(f"  account {account['id']}")
            credential = account["credential"]
            if credential["state"] == "ready":
                lines.append("    credential=ready")
            else:
                lines.append(f"    credential=not_ready:{credential['reason']}")
    return "\n".join(lines)


def render_routes(payload: Mapping[str, Any]) -> str:
    """Human rows: each route's own assignment, with its effort as its stated choice."""

    if not payload["routes"]:
        return "no route is declared"
    lines: list[str] = []
    for route in payload["routes"]:
        lines.append(f"route {route['id']}")
        lines.append(
            f"  provider={route['provider']} account={route['account']} "
            f"model={route['model']}"
        )
        lines.append(f"  effort={route['effort']['value']} (route's own stated choice)")
        lines.append(f"  harnesses={', '.join(route['harnesses'])}")
    return "\n".join(lines)


def auth_reseed_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """`agctl auth`: plan first, and write ONLY when `--apply` is passed.

    There is no `reseed` subcommand — `auth` is a TOP-LEVEL verb and
    `--from-account`/`--to-account` are its options. The former wording here
    appended `reseed` to the verb until 2026-12-18, and a reader who copied it
    got exit 2 from a verb that exists: AGC-68's own defect class, in prose its
    example-parsing witness cannot see.

    Dry-run is the default because the write replaces a live credential: the script's own
    contract is `[--dry-run]`, and inverting that default would make an accidental flag
    omission overwrite a working login. Nothing is written without `--apply`, and the
    report never carries a token value.
    """

    from . import accounts as accounts_registry
    from . import reseed as reseed_reader

    resolved = ag_config.load()
    source = _registry("accounts.toml", args.registry, resolved)
    registry = accounts_registry.load(source.path)
    planned = reseed_reader.plan(
        registry, from_label=args.from_account, to_label=args.to_account
    )
    applied = False
    wrote = None
    if args.apply and planned.writes:
        wrote = reseed_reader.apply(planned)
        applied = True
    if runtime.json_mode:
        runtime.output.primary(
            reseed_reader.payload(planned, applied=applied, wrote=wrote)
        )
    else:
        runtime.output.primary(
            reseed_reader.describe(planned)
            + (" " + f"WROTE {wrote}" if wrote is not None else "")
        )
    return 0 if planned.writes else 2


def _run_mode_view(args: argparse.Namespace, runtime: CliRuntime, verb: str | None) -> int:
    """Shared body of `run` and `review`: decide the mode, report it, write nothing.

    The record stays the launcher's (`<runs-dir>/<name>.mode`); this verb only READS it and
    reports the decision, which is the half AGC-8(b) says was missing. A decision that wrote
    a record would be a second writer of the launcher's contract.
    """

    from . import runmode as runmode_reader

    # `run`/`review` read the controller's own runs directory: the mode record lives there,
    # so it is not a registry a caller points at (`--runs-dir` exists for a test or an
    # alternate controller home, not for a per-invocation choice of where to look).
    resolved = ag_config.load()
    runs_dir = Path(args.runs_dir).expanduser() if args.runs_dir else resolved.runs_dirs[0]
    decision = runmode_reader.decide(
        runs_dir=runs_dir,
        run_name=args.name,
        verb=verb,
        requested=args.mode,
    )
    runtime.output.primary(
        runmode_reader.payload(decision) if runtime.json_mode else runmode_reader.render(decision)
    )
    return 0


def run_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """`agctl run`: selects IMPLEMENTER mode, and refuses a conflicting `--mode`."""

    return _run_mode_view(args, runtime, "run")


def review_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """`agctl review`: selects REVIEW mode. It cannot select implementer argv (AGC-8b)."""

    return _run_mode_view(args, runtime, "review")


def restart_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """`agctl restart-due`: is a limit-driven self-restart due, and onto what? (AGC-20 want 1)

    Decides and reports; launches NOTHING. Exit codes name the decision so a detached helper
    can branch without parsing prose:

        0  a restart is DUE onto a named route
        1  not yet (a healthy window, or no usable measurement -- the common case)
        4  due but REFUSED: no eligible route would take it
    """

    from . import restart as restart_policy

    policy = restart_policy.Policy(
        at_or_above=args.at_or_above,
        clear_at_or_below=args.clear_at_or_below,
        max_age_seconds=args.max_age_seconds,
    )
    allowance = restart_policy.Allowance(
        account=args.account,
        klass=args.klass,
        used_percent=args.used_percent,
        observed_at=None if args.observed_at is None else args.observed_at,
        detail=args.detail,
    )
    # A candidate is `route,eligible` or `route,no,reason`. Refusing a malformed entry by name
    # beats guessing: an entry whose eligibility cannot be read must not default to eligible,
    # because "eligible" is the value that FIRES a restart.
    candidates = []
    for entry in args.candidate or ():
        fields = [field.strip() for field in entry.split(",")]
        if len(fields) < 2 or fields[1] not in ("eligible", "no"):
            runtime.output.primary(
                f"restart-due: --candidate {entry!r} is not 'route,eligible' or 'route,no,reason'"
            )
            return 2
        candidates.append(
            restart_policy.Candidate(
                route=fields[0],
                eligible=fields[1] == "eligible",
                reason=fields[2] if len(fields) > 2 else "",
            )
        )
    candidates = tuple(candidates)
    decision = restart_policy.decide(
        allowance=allowance, candidates=candidates, policy=policy, now=time.time()
    )
    runtime.output.primary(
        restart_policy.payload(decision) if runtime.json_mode else restart_policy.render(decision)
    )
    if decision.outcome == restart_policy.RESTART:
        return 0
    if decision.outcome == restart_policy.REFUSE:
        return 4
    return 1


def preflight_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """`agctl preflight`: effort legality from a harness probe, availability never claimed.

    Exit codes name the three LEGALITY outcomes only; availability is not an outcome this
    verb can report, and there is no code for it:

        0  legal
        2  illegal (the harness named a set that excludes this effort, or refused the model)
        1  undecided (the probe was unreachable or unreadable -- NOT "unsupported")
    """

    from . import launch as launch_reader
    from . import pi_rpc as rpc

    agent_dir = args.agent_dir
    if not agent_dir:
        # A default is a convenience, but a probed path must be a real one: an empty
        # default here would make every call `unreachable` for the wrong reason.
        return _preflight_requires_agent_dir(runtime)
    result = rpc.introspect(
        args.provider, args.model, agent_dir=agent_dir, env=os.environ
    )
    verdict = launch_reader.assess(
        provider=args.provider,
        model=args.model,
        effort=args.effort,
        probe_state=result.state,
        probe_levels=result.levels,
        probe_detail=result.detail,
        agent_dir=result.agent_dir,
    )
    runtime.output.primary(
        launch_reader.payload(verdict) if runtime.json_mode else launch_reader.render(verdict)
    )
    if verdict.legality == launch_reader.LEGAL:
        return 0
    if verdict.legality == launch_reader.ILLEGAL:
        return 2
    return 1


def _preflight_requires_agent_dir(runtime: CliRuntime) -> int:
    runtime.output.primary(
        "preflight: --agent-dir is required; the probe reads a pi agent directory and there "
        "is no default that would be correct for every account (an empty default would report "
        "`unreachable` for the wrong reason)"
    )
    return 1


def resume_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """`agctl resume`: decide a cached resume's outcome BEFORE anything launches (AGC-6).

    The harness answer is a CLOSED word, never free text, because the one answer this verb
    must never invent is "unavailable": an invented cache miss licenses exactly the cold
    start the design forbids. Exit codes separate the outcomes, so a shell caller does not
    have to parse prose:

        0  the resume proceeds (cached, or the explicitly permitted cold start)
        2  refused without an error: `--cold-resume-allowed`/`--cold-prompt` missing
        3  ERROR: the attempt was indeterminate or the answer was unreadable
    """

    from . import resume as resume_reader

    # No answer is `UNASKED`, not `INDETERMINATE`: the outcome is the same (we could not
    # establish the cache) but the FACT differs, and a reason naming a timeout would send
    # a caller hunting a network that was never involved.
    answer = args.cached_answer if args.cached_answer else resume_reader.UNASKED

    source = resume_reader.Source(
        run_id=args.resume,
        harness=args.harness,
        provider=args.provider,
        account=args.account,
        model=args.model,
        effort=args.effort,
        session_ref=args.session_ref,
    )
    attempt = resume_reader.Attempt(
        prompt=args.prompt,
        cold_resume_allowed=args.cold_resume_allowed,
        cold_prompt=args.cold_prompt,
        replacement_harness=args.replace_harness,
        replacement_provider=args.replace_provider,
        replacement_account=args.replace_account,
        replacement_model=args.replace_model,
        replacement_effort=args.replace_effort,
    )
    decision = resume_reader.decide(source=source, attempt=attempt, harness_answer=answer)
    runtime.output.primary(
        resume_reader.payload(decision) if runtime.json_mode else resume_reader.render(decision)
    )
    if decision.outcome == resume_reader.PROCEED_CACHED or decision.outcome == resume_reader.PROCEED_COLD:
        return 0
    if decision.outcome == resume_reader.ERROR:
        return 3
    return 2


def pi_check_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    """The `pi check` handler: one closed readiness status per Pi account (AGC-8).

    Read-only in the sense that matters: `pi auth check` resolves (and may refresh) a
    credential, launches nothing, and spends no inference. The probe is the correct one —
    `PI_CODING_AGENT_DIR`, never `HOME`.
    """

    from . import accounts as accounts_registry
    from . import pi as pi_reader

    resolved = ag_config.load(env) if config is None else config
    environment = os.environ if env is None else env
    source = _registry("accounts.toml", args.registry, resolved, environment)
    registry = accounts_registry.load(source.path)
    if args.account is None:
        rows = pi_reader.all_accounts(registry, env=environment)
    else:
        rows = [pi_reader.check(registry.by_label(args.account), env=environment)]
    runtime.output.primary(pi_reader.payload(rows) if runtime.json_mode else pi_reader.render(rows))
    return 0


def accounts_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    """The `accounts` handler: AGC-11's ONE registry, with each credential's readiness.

    Credential readiness is reported HERE and not in `limits`, because it is a fact about
    this host's files rather than about the provider's remaining allowance (records §12.2
    keeps the two apart deliberately).
    """

    resolved = ag_config.load(env) if config is None else config
    environment = os.environ if env is None else env
    source = _registry("accounts.toml", args.registry, resolved, environment)
    payload = _select(
        accounts_payload(source.path, environment), "accounts", "account", args.account
    )
    runtime.output.primary(payload if runtime.json_mode else render_accounts(payload))
    return 0


def limits_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    """The `limits` handler: live windows where a channel exists, UNKNOWN where it does not.

    No generation and no retry: each Codex home is asked once, and an account with no live
    reader is reported `unknown` rather than probed (records §13.1/§12.2).
    """

    from . import accounts as accounts_registry
    from . import limits as limits_reader
    from . import limits_shell

    resolved = ag_config.load(env) if config is None else config
    environment = os.environ if env is None else env
    source = _registry("accounts.toml", args.registry, resolved, environment)
    registry = accounts_registry.load(source.path)
    shell_path = getattr(args, "from_shell", None)
    if shell_path is not None:
        # The document join (CTL-238 slice 2): convert an already-collected shell
        # document (ctl-limits.sh --json) and read NO provider channel — the
        # `--from-shell` path never starts an app-server query and never probes.
        joined = limits_shell.join_file(Path(str(shell_path)), registry)
        if runtime.json_mode:
            runtime.output.primary(joined.payload(registry=registry.path))
            return 0
        viewed = limits_reader.LimitsView(
            registry=registry.path,
            observations=list(joined.observations),
            hints=list(joined.hints),
        )
        lines = [limits_reader.render(viewed)]
        lines.extend(f"unmapped {item}" for item in joined.unmapped)
        runtime.output.primary("\n".join(lines))
        return 0
    viewed = limits_reader.view(registry, env=environment)
    rendered = limits_reader.payload(viewed) if runtime.json_mode else limits_reader.render(viewed)
    runtime.output.primary(rendered)
    return 0


def accounts_payload(path: Path, environment: Mapping[str, str]) -> dict[str, Any]:
    """The account view: identity, location, and readiness — never an allowance figure.

    Readiness checks EVERY credential source the account declares, and the two are named
    separately: an `auth_home` holding `auth.json` is a subscription's credential, while a
    `key_var` is a service key. A key account that also has an `auth_home` (Codex reaching
    Open Design, where the home is provider configuration and the key is the credential)
    must therefore be judged on the KEY — checking the home alone would report "ready" for
    an account with no usable key at all.
    """

    from . import accounts as account_registry

    registry = account_registry.load(path)
    return {
        "schema": "agctl-accounts/1",
        "registry": str(registry.path),
        "accounts": [
            {
                # The SELECTOR matches `id`, so the label must be the id too or the two
                # spellings of one account disagree — the drift AGC-11 exists to remove.
                "id": account.label,
                "label": account.label,
                "account": account.id,
                "harness": account.harness,
                "provider": account.provider,
                "auth_home": account.auth_home,
                "key_var": account.key_var,
                "env_file": None if account.env_file is None else str(account.env_file),
                "credential": _credential(account, environment),
            }
            for account in registry.accounts.values()
        ],
    }


def render_accounts(payload: Mapping[str, Any]) -> str:
    """Human rows: one line per account, its sources, and readiness said plainly."""

    if not payload["accounts"]:
        return "no account is declared"
    lines: list[str] = []
    for account in payload["accounts"]:
        sources: list[str] = []
        if account["auth_home"] is not None:
            sources.append(f"auth_home={account['auth_home']}")
        if account["key_var"] is not None:
            key = account["key_var"]
            sources.append(
                f"key_var={key}"
                if account["env_file"] is None
                else f"key_var={key} env_file={account['env_file']}"
            )
        credential = account["credential"]
        readiness = (
            "credential=ready"
            if credential["state"] == "ready"
            else f"credential=not_ready:{credential['reason']}"
        )
        lines.append(
            f"{account['label']} harness={account['harness']} provider={account['provider']} "
            f"{' '.join(sources)} {readiness} allowance=see `agctl limits`"
        )
    return "\n".join(lines)


def providers_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    """The `providers` handler: load the registry, print it. Read-only."""

    resolved = ag_config.load(env) if config is None else config
    environment = os.environ if env is None else env
    source = _registry("providers.toml", args.registry, resolved, environment)
    payload = _select(
        providers_payload(source.path, environment), "providers", "provider", args.provider
    )
    runtime.output.primary(payload if runtime.json_mode else render_providers(payload))
    return 0


def routes_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
) -> int:
    """The `routes` handler: load both registries, print the routes. Read-only."""

    resolved = ag_config.load() if config is None else config
    routes = _registry("routes.toml", args.registry, resolved)
    providers = _registry("providers.toml", None, resolved, partner=routes)
    payload = _select(
        routes_payload(routes.path, providers_path=providers.path), "routes", "route", args.route
    )
    runtime.output.primary(payload if runtime.json_mode else render_routes(payload))
    return 0


def sessions_view(
    args: argparse.Namespace, runtime: CliRuntime, *, env: Mapping[str, str] | None = None
) -> int:
    """The `sessions` handler: read both stores and say how each one resumes (AGC-23).

    Read-only and store-agnostic: it never moves a file. The operator's complaint was
    that a session they wanted to continue could not be FOUND, not that it was lost,
    so the answer is a listing with the mechanism named per row.
    """

    from . import sessions as session_reader

    environment = os.environ if env is None else env
    root = getattr(args, "root", None)
    limit = getattr(args, "limit", None)
    if limit is not None and limit < 0:
        raise CliFailure("--limit must not be negative", exit_code=2)
    # `home` is threaded rather than read straight from `os.environ`, so the verb is
    # testable without mutating the process environment.
    stores = session_reader.discover(
        Path(os.path.expanduser(root)) if root else None,
        home=environment.get("HOME"),
        accounts=bool(getattr(args, "accounts", False)),
    )
    if runtime.json_mode:
        runtime.output.primary(session_reader.payload(stores))
    else:
        runtime.output.primary(session_reader.render(stores, limit=limit))
    return 0


def select_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: Mapping[str, str] | None = None,
    now: float | None = None,
) -> int:
    """The `select` handler: rank a policy's candidates and explain every one (AGC-12).

    Read-only and PROBE-FREE: the allowance classes come from the observations a caller
    supplies (`--limits-json`), never from a query this verb would have to make. A selection
    that probed would spend the window it is selecting against.
    """

    import time

    from . import accounts as account_registry
    from . import providers as provider_registry
    from . import routes as route_registry
    from . import selection as selector

    resolved = ag_config.load(env) if config is None else config
    environment = os.environ if env is None else env
    roles = {policy.role: policy for policy in ag_config.selection_policies(resolved)}
    policy = roles.get(args.role)
    if policy is None:
        declared = ", ".join(sorted(roles)) or "(none)"
        raise ConfigError(
            f"{resolved.toml_path}: no [[selection]] policy declares role {args.role!r}; the "
            f"declared roles are: {declared}"
        )
    routes_source = _registry(
        "routes.toml", args.routes_registry, resolved, environment, option="--routes-registry"
    )
    providers_source = _registry(
        "providers.toml", args.registry, resolved, environment, partner=routes_source
    )
    accounts_source = _registry(
        "accounts.toml",
        args.accounts_registry,
        resolved,
        environment,
        option="--accounts-registry",
    )
    declared = provider_registry.load(providers_source.path)
    dialects = {pid: provider.api_dialect for pid, provider in declared.providers.items()}
    route_regs = route_registry.load(routes_source.path, declared)
    account_regs = account_registry.load(accounts_source.path)
    observations = _observations_from(args.limits_json)
    decision = selector.select(
        route_regs,
        account_regs,
        policy,
        dialects,
        observations=observations,
        environment=environment,
        now=time.time() if now is None else now,
        requested=args.hint,
    )
    runtime.output.primary(
        selector.payload(decision) if runtime.json_mode else selector.render(decision)
    )
    return 0 if decision.selected is not None else 2


def _observations_from(path: Path | None):
    """The observations a caller already collected, or none — this verb never collects them.

    `agctl limits --json` writes the document this reads; a selector that ran the probe
    itself would spend the allowance window it is selecting against. Absent means UNKNOWN,
    which is a labelled, eligible class — not an error and not a zero.
    """

    import json

    from . import limits as limits_reader

    if path is None:
        return []
    try:
        document = json.loads(Path(str(path)).expanduser().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ConfigError(f"--limits-json {path}: cannot be read ({error})") from None
    entries = document.get("observations") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise ConfigError(
            f"--limits-json {path}: the document has no 'observations' list; write it with "
            "`agctl limits --json`"
        )
    observations = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("account"), str):
            raise ConfigError(
                f"--limits-json {path}: an observation must be an object with an 'account' name"
            )
        # An `unknown` observation (used_percent null) carries no window; it stays the
        # labelled UNKNOWN class rather than becoming a 0% figure.
        primary = (
            None
            if not isinstance(entry.get("primary"), dict)
            else _window_from(entry["primary"])
        )
        secondary = (
            None
            if not isinstance(entry.get("secondary"), dict)
            else _window_from(entry["secondary"])
        )
        observations.append(
            limits_reader.Observation(
                account=entry["account"],
                source=str(entry.get("source") or "supplied"),
                observed_at=float(entry.get("observed_at") or 0.0),
                primary=primary,
                secondary=secondary,
                detail=entry.get("detail"),
            )
        )
    return observations


def _window_from(body: Mapping[str, Any]):
    from . import limits as limits_reader

    return limits_reader.Window(
        used_percent=float(body["used_percent"]),
        window_minutes=None
        if body.get("window_minutes") is None
        else float(body["window_minutes"]),
        resets_at=None if body.get("resets_at") is None else float(body["resets_at"]),
    )


def build_cli(cli_identity: CliIdentity | None = None):
    """Build the registry (resolving its identity when omitted)."""

    resolved_identity = cli_identity or identity()
    registry = CliRegistry(
        resolved_identity,
        prog=PROG,
        description="Read controller and estate state, or analyze explicit context inputs. "
        "Read-only EXCEPT `state emit`, `job register|event` and `watch add|remove`, which "
        "append to the caller's own state directory or record (DEC-007); it reaches no host.",
        getting_started=("agctl estate", "agctl estate --json", "agctl context analyze --help"),
        logging_logger=PROG,
        unexpected_exceptions="report",
        expected_exceptions=(ConfigError, OSError, ValueError),
    )
    registry.register(
        VerbSpec(
            "estate",
            description="print one row per package: plan state, worktree branch and head, its runs and its gates, "
            "each field naming its source (read-only)",
            group="EXPLORATION",
            examples=("agctl estate", "agctl estate --json", "agctl estate --header"),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--header",),
                    "print the compact injected estate header instead of the rows: merge candidates, held "
                    "leases, live runs and handover ages, with bucketed ages so an unchanged estate prints "
                    "identical text (hard cap 4096 bytes)",
                    group="OUTPUT CONTROL",
                    parser_kwargs={"action": "store_true"},
                ),
                OptionSpec(
                    ("--digest",),
                    "print the header UNCHANGED plus the batched digest section: the four triggers "
                    "(not-PASS gates, ended runs, stalled/hung runs, unsteerable launches and blocked calls) "
                    "as rows, each naming its evidence file; two calls on an unchanged estate print "
                    "byte-identical text (AGC-52)",
                    group="OUTPUT CONTROL",
                    parser_kwargs={"action": "store_true"},
                ),
            ),
            handler=_estate,
        ),
    )
    for verb, handler, mode_word, summary in (
        (
            "run",
            run_view,
            "implementer",
            "select IMPLEMENTER mode for a run and report the decision BEFORE the launch "
            "(AGC-8b: the choice is a verb, not a forgotten flag); a conflicting `--mode` "
            "is refused, and nothing is written",
        ),
        (
            "review",
            review_view,
            "review",
            "select REVIEW mode for a run and report the decision before the launch; it "
            "CANNOT select implementer argv, and a recorded review can never be replaced "
            "(AGC-8b); nothing is written",
        ),
    ):
        registry.register(
            VerbSpec(
                verb,
                description=summary,
                group="EXPLORATION",
                examples=(
                    f"agctl {verb} --name impl-1",
                    f"agctl {verb} --name impl-1 --json",
                ),
                include_progress=False,
                options=(
                    OptionSpec(
                        ("--name",),
                        "the run name whose recorded mode and session evidence decide this",
                        group="INPUT",
                        metavar="RUN",
                        parser_kwargs={"required": True},
                    ),
                    OptionSpec(
                        ("--runs-dir",),
                        "the runs directory holding `<name>.mode` (default: the resolved "
                        "controller runs directory)",
                        group="INPUT",
                        metavar="PATH",
                    ),
                    OptionSpec(
                        ("--mode",),
                        "the mode the caller asked for; a conflicting request is REFUSED, "
                        "never silently overridden",
                        group="INPUT",
                        metavar="MODE",
                    ),
                ),
                handler=handler,
            )
        )
    registry.register(
        VerbSpec(
            "restart-due",
            description="decide whether a limit-driven self-restart is DUE and onto which route: "
            "an unknown or stale window never fires, and a due restart with no eligible route "
            "REFUSES (AGC-20) — launches nothing",
            group="EXPLORATION",
            examples=(
                "agctl restart-due --account github2 --klass live --used-percent 95 "
                "--observed-at 1765800000 --at-or-above 90 --clear-at-or-below 70 "
                "--max-age-seconds 600 --candidate deepseek-volker,eligible",
            ),
            include_progress=False,
            options=(
                OptionSpec(("--account",), "the account whose window is being judged", group="INPUT",
                           metavar="NAME", parser_kwargs={"required": True}),
                OptionSpec(("--klass",), "the allowance CLASS from the reader: live or unknown",
                           group="INPUT", metavar="CLASS", parser_kwargs={"required": True}),
                OptionSpec(("--used-percent",), "the figure the reader reported; omit for none",
                           group="INPUT", metavar="PCT", parser_kwargs={"type": float}),
                OptionSpec(("--observed-at",), "the epoch the figure was observed at", group="INPUT",
                           metavar="EPOCH", parser_kwargs={"type": float}),
                OptionSpec(("--at-or-above",), "the used percent at which a restart is DUE",
                           group="INPUT", metavar="PCT", parser_kwargs={"type": float, "required": True}),
                OptionSpec(("--clear-at-or-below",), "the used percent below which a fired restart "
                           "clears (hysteresis against flapping)", group="INPUT", metavar="PCT",
                           parser_kwargs={"type": float, "required": True}),
                OptionSpec(("--max-age-seconds",), "how old a figure may be and still decide",
                           group="INPUT", metavar="SECONDS", parser_kwargs={"type": float, "required": True}),
                OptionSpec(("--candidate",), "a candidate as 'route,eligible' or 'route,no,reason' "
                           "(repeatable)", group="INPUT", metavar="SPEC",
                           parser_kwargs={"action": "append"}),
                OptionSpec(("--detail",), "free text about the window, printed in the reason",
                           group="INPUT", metavar="TEXT"),
            ),
            handler=restart_view,
        ),
    )
    registry.register(
        VerbSpec(
            "preflight",
            description="report what a harness probe can and cannot establish: effort LEGALITY "
            "only, never availability, which no preflight can prove (AGC-6) — writes nothing",
            group="EXPLORATION",
            examples=(
                "agctl preflight --provider openai-codex --model gpt-6-luna --effort high",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--provider",), "the provider id the selection names", group="INPUT",
                    metavar="ID", parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--model",), "the model id the selection names", group="INPUT",
                    metavar="ID", parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--effort",), "the effort to check for legality", group="INPUT",
                    metavar="LEVEL", parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--agent-dir",), "the pi agent directory to probe (default: the one the "
                    "provider's account declares)", group="INPUT", metavar="PATH",
                ),
            ),
            handler=preflight_view,
        ),
    )
    registry.register(
        VerbSpec(
            "resume",
            description="decide a cached resume's outcome BEFORE anything launches: strict by "
            "default, a cold start only with --cold-resume-allowed and a separate --cold-prompt, "
            "and an indeterminate answer is an ERROR rather than a cache miss (AGC-6) — writes "
            "nothing",
            group="EXPLORATION",
            examples=(
                "agctl resume --resume impl-1 --prompt continue.md --cached-answer cached",
                "agctl resume --resume impl-1 --prompt continue.md --cached-answer unavailable "
                "--cold-resume-allowed --cold-prompt restart.md",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--resume",),
                    "the source run id this resume continues (REF); it names the run whose "
                    "identity tuple and session are preserved",
                    group="INPUT",
                    metavar="REF",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--prompt",),
                    "the prompt a CACHED resume continues with; it is never reused for a cold "
                    "start, which answers a different question",
                    group="INPUT",
                    metavar="FILE",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--cached-answer",),
                    "the harness's own verdict on the cached session: cached, unavailable, or "
                    "indeterminate. Omitted means nothing answered, which is INDETERMINATE and "
                    "never a cache miss",
                    group="INPUT",
                    metavar="ANSWER",
                ),
                OptionSpec(
                    ("--cold-resume-allowed",),
                    "permit a NEW session when the cached one is authoritatively unavailable; "
                    "absent, an unavailable cache ends the run RESUME-UNAVAILABLE",
                    group="INPUT",
                    parser_kwargs={"action": "store_true"},
                ),
                OptionSpec(
                    ("--cold-prompt",),
                    "the prompt the cold start runs with; required with --cold-resume-allowed, "
                    "because the original --prompt must never be silently reused",
                    group="INPUT",
                    metavar="FILE",
                ),
                OptionSpec(
                    ("--session-ref",),
                    "the harness session reference the source run carries; a REFERENCE only, "
                    "never a token, which stays in the harness's own store",
                    group="INPUT",
                    metavar="REF",
                ),
                # Each tuple field is its OWN option: flags in one OptionSpec are argparse
                # aliases for a single destination, so a combined spec would make
                # `--harness pi --model x` collapse into one value.
                *(
                    OptionSpec(
                        (f"--{field}",),
                        "the source run's identity tuple field, which a cold start retains",
                        group="INPUT",
                        metavar="VALUE",
                    )
                    for field in ("harness", "provider", "account", "model", "effort")
                ),
                *(
                    OptionSpec(
                        (f"--replace-{field}",),
                        "replace this ONE tuple field for the cold start only; absent, the "
                        "source value is retained rather than defaulted",
                        group="INPUT",
                        metavar="VALUE",
                    )
                    for field in ("harness", "provider", "account", "model", "effort")
                ),
            ),
            handler=resume_view,
        ),
    )
    registry.register(
        VerbSpec(
            "auth",
            description="re-seed a pi account's own auth.json from its codex home: plan first, "
            "write only with --apply, and never print a token value (AGC-8) — writes with "
            "--apply only",
            group="EXPLORATION",
            examples=(
                "agctl auth --from-account codex:github2 --to-account pi:github2",
                "agctl auth --from-account codex:github2 --to-account pi:github2 --apply",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--registry",),
                    "the account registry file to load; unnamed, it resolves "
                    "~/.config/agctl/accounts.toml, then $CONTROLLER_HOME/accounts.toml "
                    "(legacy, WARN), then the shipped accounts.defaults.toml (WARN)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--from-account",),
                    "the codex-home account label the tokens are read FROM",
                    group="INPUT",
                    metavar="LABEL",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--to-account",),
                    "the pi account label whose auth.json is written",
                    group="INPUT",
                    metavar="LABEL",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--apply",),
                    "write the reseed; WITHOUT it the plan is printed and nothing is touched",
                    group="OUTPUT CONTROL",
                    parser_kwargs={"action": "store_true"},
                ),
            ),
            handler=auth_reseed_view,
        ),
    )
    registry.register(
        VerbSpec(
            "pi",
            description="Pi readiness (AGC-8): one closed status per account, probed with "
            "PI_CODING_AGENT_DIR (never HOME) so a healthy account cannot read as dead: "
            "ready / invalid / not-configured / not-ready-other / unreachable (read-only)",
            group="EXPLORATION",
            examples=(
                "agctl pi",
                "agctl pi --json",
                "agctl pi --account pi:openai-codex-github2",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--registry",),
                    "the account registry file to load; unnamed, it resolves "
                    "~/.config/agctl/accounts.toml, then $CONTROLLER_HOME/accounts.toml "
                    "(legacy, WARN), then the shipped accounts.defaults.toml (WARN)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--account",),
                    "probe only this label; a non-pi label is refused (exit 2), because pi "
                    "would answer not-configured for an account another harness holds ready",
                    group="OUTPUT CONTROL",
                    metavar="LABEL",
                ),
            ),
            handler=pi_check_view,
        ),
    )
    registry.register(
        VerbSpec(
            "accounts",
            description="print the ONE account registry (AGC-11): each `prefix:account` label, its "
            "harness and provider, where its credential lives, and whether that credential "
            "resolves here — never an allowance figure (read-only)",
            group="EXPLORATION",
            examples=(
                "agctl accounts",
                "agctl accounts --json",
                "agctl accounts --account codex:github2",
                "agctl accounts --registry ~/controller/accounts.toml",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--registry",),
                    "the account registry file to load; unnamed, it resolves "
                    "~/.config/agctl/accounts.toml, then $CONTROLLER_HOME/accounts.toml "
                    "(legacy, WARN), then the shipped accounts.defaults.toml (WARN)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--account",),
                    "print only this label; an undeclared label is refused (exit 2) naming it "
                    "and the declared labels",
                    group="OUTPUT CONTROL",
                    metavar="LABEL",
                ),
            ),
            handler=accounts_view,
        ),
    )
    registry.register(
        VerbSpec(
            "limits",
            description="print allowance observations, each labelled `live` (queried now over the "
            "provider's own non-generating channel) or `unknown` (no reader: never rendered as a "
            "figure); Open Design local blocks are shown separately as ordering hints. No "
            "generation, no probe, no retry (read-only)",
            group="EXPLORATION",
            examples=(
                "agctl limits",
                "agctl limits --json",
                "agctl limits --registry ~/controller/accounts.toml",
                "agctl limits --from-shell /tmp/ctl-limits.json --json",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--registry",),
                    "the account registry file to read; unnamed, it resolves "
                    "~/.config/agctl/accounts.toml, then $CONTROLLER_HOME/accounts.toml "
                    "(legacy, WARN), then the shipped accounts.defaults.toml (WARN)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--from-shell",),
                    "convert an already-collected `ctl-limits.sh --json` document into the "
                    "agctl-limits/1 observations/hints (the document join, CTL-238); reads no "
                    "provider channel and never probes",
                    group="INPUT",
                    metavar="PATH",
                ),
            ),
            handler=limits_view,
        ),
    )
    registry.register(
        VerbSpec(
            "providers",
            description="print the loaded provider registry: each provider's service facts, its "
            "documented default effort (never inherited) and each account's credential readiness, "
            "reported separately from any model availability (read-only)",
            group="EXPLORATION",
            examples=(
                "agctl providers",
                "agctl providers --json",
                "agctl providers --provider opendesign",
                "agctl providers --registry ~/controller/providers.toml",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--registry",),
                    "the provider registry file to load; unnamed, it resolves "
                    "~/.config/agctl/providers.toml, then $CONTROLLER_HOME/providers.toml "
                    "(legacy, WARN), then the shipped providers.defaults.toml (WARN)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--provider",),
                    "print only this provider; an undeclared id is refused (exit 2) naming it",
                    group="OUTPUT CONTROL",
                    metavar="ID",
                ),
            ),
            handler=providers_view,
        ),
    )
    registry.register(
        VerbSpec(
            "select",
            description="rank a [[selection]] policy's candidate routes deterministically and "
            "explain every one — the chosen route, each exclusion, and each allowance class "
            "(AGC-12; read-only and PROBE-FREE)",
            group="EXPLORATION",
            examples=(
                "agctl select --role impl",
                "agctl select --role impl --hint impl-github2-luna",
                "agctl select --role impl --limits-json /tmp/limits.json --json",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--role",),
                    "the [[selection]] policy role to resolve",
                    group="INPUT",
                    metavar="ROLE",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--registry",),
                    "the provider registry; unnamed, it resolves "
                    "~/.config/agctl/providers.toml, then $CONTROLLER_HOME/providers.toml "
                    "(legacy, WARN), then the shipped providers.defaults.toml (WARN)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--routes-registry",),
                    "the route registry; unnamed, it resolves "
                    "~/.config/agctl/routes.toml, then $CONTROLLER_HOME/routes.toml "
                    "(legacy, WARN), then the shipped routes.defaults.toml (WARN)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--accounts-registry",),
                    "the account registry; unnamed, it resolves "
                    "~/.config/agctl/accounts.toml, then $CONTROLLER_HOME/accounts.toml "
                    "(legacy, WARN), then the shipped accounts.defaults.toml (WARN)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--hint",),
                    "the controller's route hint: honoured as given, never overridden",
                    group="INPUT",
                    metavar="ROUTE",
                ),
                OptionSpec(
                    ("--limits-json",),
                    "a document written by `agctl limits --json`; absent means UNKNOWN, and "
                    "this verb never probes",
                    group="INPUT",
                    metavar="PATH",
                ),
            ),
            handler=select_view,
        ),
    )
    registry.register(
        VerbSpec(
            "routes",
            description="print the loaded route registry, each route's effort marked as its own "
            "stated choice and never as an inherited default (read-only)",
            group="EXPLORATION",
            examples=(
                "agctl routes",
                "agctl routes --json",
                "agctl routes --route impl-github2-luna",
                "agctl routes --registry ~/controller/routes.toml",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--registry",),
                    "the route registry file to load; unnamed, it resolves "
                    "~/.config/agctl/routes.toml, then $CONTROLLER_HOME/routes.toml "
                    "(legacy, WARN), then the shipped routes.defaults.toml "
                    "routes.defaults.toml (WARN). An EXPLICIT path takes its providers.toml from "
                    "that file's own directory.",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--route",),
                    "print only this route; an undeclared id is refused (exit 2) naming it",
                    group="OUTPUT CONTROL",
                    metavar="ID",
                ),
            ),
            handler=routes_view,
        ),
    )
    registry.register(
        VerbSpec(
            "sessions",
            description="list the controller's pi sessions in BOTH stores -- the flat directory "
            "the kit writes and the per-project directory the harness's /resume lists -- with the "
            "resume mechanism each one actually needs (AGC-23; read-only)",
            group="EXPLORATION",
            examples=(
                "agctl sessions",
                "agctl sessions --json",
                "agctl sessions --limit 20",
                "agctl sessions --root ~/.pi/agent/sessions",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--root",),
                    "the session root to read (default: ~/.pi/agent/sessions)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--limit",),
                    "show only the N newest sessions per store; the count of the rest is still printed",
                    group="OUTPUT CONTROL",
                    metavar="N",
                    parser_kwargs={"type": int},
                ),
                OptionSpec(
                    ("--accounts",),
                    "also list the pi transcript stores the account registry's auth_home directories "
                    "declare (probed by layout, read-only)",
                    group="INPUT",
                    parser_kwargs={"action": "store_true"},
                ),
            ),
            handler=sessions_view,
        ),
    )
    from .context.verbs import build_context_cli

    registry.register(
        VerbSpec(
            "context",
            description="analyze context cost and successor advice from explicit inputs (read-only)",
            delegate=build_context_cli(resolved_identity),
        )
    )
    from .jobs_cli import build_job_cli

    registry.register(
        VerbSpec(
            "job",
            description="register background jobs and stream their events across sessions (mutating)",
            delegate=build_job_cli(resolved_identity),
        )
    )
    from .controller_config_cli import build_config_cli

    registry.register(
        VerbSpec(
            "config",
            description="read-only view of controller configuration (live since 2026-12-29): effective snapshot "
            "with source per key, legacy host-file import preview, typed projections",
            delegate=build_config_cli(resolved_identity),
        )
    )
    from .handle_cli import build_handle_cli

    registry.register(
        VerbSpec(
            "handle",
            description="place a steerable agent as a durable handle: list, start (one selection "
            "rule), steer with a delivery receipt, state, stop (AGC-84)",
            delegate=build_handle_cli(resolved_identity),
        )
    )
    from .watch_cli import build_watch_cli

    registry.register(
        VerbSpec(
            "watch",
            description="declare what this session watches, in one keyed record, for the batched digest "
            "(add/remove write the caller's own record; list is read-only)",
            delegate=build_watch_cli(resolved_identity),
        )
    )
    from .status_cli import build_status_cli

    registry.register(
        VerbSpec(
            "status",
            description="live read-only availability: each route's configured tuple beside the "
            "effort set the harness itself reports (AGC-6)",
            delegate=build_status_cli(
                resolved_identity, {"providers": status_providers_view}
            ),
        )
    )
    # AGC-25's EMITTER. The vocabulary in `state.py` answers "is compaction cheap
    # here" and "is this waiting on a human", but only if a session SAYS it, and
    # nothing did. `emit` is the one writing verb in this tool — `state show` is
    # read-only, and every other verb still is. See DEC-007.
    from .state_cli import build_state_cli

    registry.register(
        VerbSpec(
            "state",
            description="record or read a session's own state word: `emit` appends one closed-vocabulary "
            "claim (the tool's only write), `show` reads it back (DEC-007)",
            delegate=build_state_cli(resolved_identity),
        )
    )
    # The packaged agent skills (`agctl skills install|check|list|uninstall`).
    # agctl owns the CONTROLLER doctrine — the handover skill is a controller's
    # instrument, not a generic tool skill — so it ships here as package data and
    # the library's stamped installer keeps a host's copy current or says it is
    # not (cmru/ciu/pwmcp ship theirs the same way; `scripts/controller/
    # skills-sync.sh` is only for hand-written skills whose tool has no verb, and
    # controller-handover is no longer one of those).
    from cli_extended import register_skills_verbs

    register_skills_verbs(registry, package="agctl")
    return registry.build()


def main(argv: list[str] | None = None) -> int:
    try:
        app = build_cli()
    except VersionLookupError as error:
        print(f"[ERROR] {PROG}: {error}", file=sys.stderr)
        return 2
    return app.run(argv=argv)


if __name__ == "__main__":
    raise SystemExit(main())
