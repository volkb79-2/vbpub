#!/usr/bin/env python3
"""``ctl pick`` — the ONE deterministic, probe-free route picker (CTL-238).

WHY THIS EXISTS. The selector already exists (`agctl select`, `selection.py`, the
`[[selection]]` policies in `agctl.toml` / the shipped `selection.defaults.toml`) and the
allowance readers exist (`agctl limits` for the live Codex RPC, `agctl limits --from-shell`
for the `ctl-limits.sh --json` document). Nothing joined them to a launch: `ctl start`,
`ctl job` and `ctl review` shipped static `.env.controller` defaults, so the operator had
to pass `--account opendesign:github2` by hand after the default account hit a 402.

WHAT IT DOES. For one placement role it:

1. **Collects observations without generating** (never `--probe`, never a model call):
   * ``AGCTL_LIMITS_JSON`` — a pre-collected document (the test seam; when set it IS the
     observation set, no RPC and no shell reader run). Either an ``agctl-limits/1``
     document (``observations``) or a ``ctl-limits.sh --json`` document (``routes``, joined
     through ``limits_shell``);
   * otherwise the live ``agctl limits`` read (the Codex app-server
     ``account/rateLimits/read`` read-only RPC, the one non-generating channel) MERGED with
     the document produced by ``ctl-limits.sh --json`` (read-only; it never probes without
     ``--probe``), the shell document adding any account label the RPC did not cover;
   * Open Design local block/window state is read as HINTS by the readers, never as a
     percentage. Hints are NOT yet used by the selector ranking (documented limit).

2. **Asks the selector** (`selection.select`) for the policy-ranked route inside the
   suitability class: effort floor, credential ready, capability check, and the earliest
   usable reset (a reset in the past is usable NOW; an exhausted window with a near reset
   is NOT a winner). An ``unknown`` allowance stays eligible and LABELLED.

3. **Honours and explains overrides.** An explicit ``--route``/``--hint`` is the route the
   selector honours. ``--account``/``--model``/``--effort``/``--harness`` are explicit
   overrides: honoured as given and stated in ``reason`` — never silently substituted.
   An unknown account label is labelled (not refused) so a launcher can still act on it.

4. **Prints the chosen tuple** as one JSON object (``--json``) or a receipt line
   (``receipt: pick role=... route=... account=... model=... effort=... source=... reason=...``)
   plus the candidate table. It never starts a pane, writes nothing, launches nothing.

EXIT CODES
    0  a choice was made (the tuple on stdout)
    2  usage, an unreadable/invalid injected limits document, or NO eligible route and no
       override — the caller falls back to its static default (the picker is optional)

The picker reads the worktree's own ``agctl`` sources (``<repo>/agctl/src``) by default,
never a venv-installed copy: the launcher runs the code that lives beside it.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]

# The env seam a test sets so no RPC or shell reader ever runs in a fixture.
LIMITS_JSON_ENV = "AGCTL_LIMITS_JSON"
# The shell reader this picker calls for the read-only route document. A seam.
LIMITS_SHELL_ENV = "CTL_PICK_LIMITS_SHELL"
# A bounded wait on the read-only shell reader; it has its own 3 s inner timeout.
SHELL_READER_TIMEOUT_SECONDS = 15


class Refusal(ValueError):
    """A refused pick; the launcher falls back to its static default on exit 2."""


def _agctl_path() -> Path:
    """`agctl/src` from this worktree: the launcher must run the code beside it."""

    return REPO_ROOT / "agctl" / "src"


def _ensure_agctl() -> None:
    """This worktree's `agctl/src` and the vendored cli-extended package on sys.path."""

    for path in (_agctl_path(), REPO_ROOT / "libraries" / "cli-extended" / "src"):
        source = str(path)
        if source not in sys.path:
            sys.path.insert(0, source)


def _env() -> Mapping[str, str]:
    return os.environ


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _window_from_document(body: Any):
    from agctl import limits as limits_reader

    if not isinstance(body, dict) or _number(body.get("used_percent")) is None:
        return None
    minutes = _number(body.get("window_minutes"))
    reset = _number(body.get("resets_at"))
    return limits_reader.Window(
        used_percent=_number(body["used_percent"]),
        window_minutes=minutes,
        resets_at=reset,
    )


def _observations_from_agctl_document(document: Mapping[str, Any]) -> list[Any]:
    from agctl import limits as limits_reader

    entries = document.get("observations")
    if not isinstance(entries, list):
        raise Refusal(f"{LIMITS_JSON_ENV}: the document has no 'observations' or 'routes' list")
    observations = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("account"), str):
            raise Refusal(
                f"{LIMITS_JSON_ENV}: an observation must be an object with an 'account' name"
            )
        observations.append(
            limits_reader.Observation(
                account=entry["account"],
                source=str(entry.get("source") or "supplied"),
                observed_at=float(entry.get("observed_at") or 0.0),
                primary=_window_from_document(entry.get("primary")),
                secondary=_window_from_document(entry.get("secondary")),
                detail=entry.get("detail"),
            )
        )
    return observations


def _injected_observations(registry, document: Mapping[str, Any]) -> list[Any]:
    """The injected document, whichever shape it has (agctl-limits/1 or shell routes)."""

    from agctl import limits_shell

    if "routes" in document:
        joined = limits_shell.from_shell(document, registry)
        return list(joined.observations)
    return _observations_from_agctl_document(document)


def _shell_reader_document() -> dict[str, Any] | None:
    """Run the read-only `ctl-limits.sh --json`; it never probes without ``--probe``."""

    reader = _env().get(LIMITS_SHELL_ENV) or str(SCRIPT_DIR / "ctl-limits.sh")
    if not Path(reader).is_file():
        return None
    try:
        completed = subprocess.run(
            [reader, "--json"],
            capture_output=True,
            text=True,
            timeout=SHELL_READER_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0 or not completed.stdout.strip():
        return None
    try:
        document = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return None
    return document if isinstance(document, dict) else None


def _load_observations(registry, args: argparse.Namespace) -> list[Any]:
    """Collect observations: injected document, else live limits + shell join; NEVER probe."""

    from agctl import limits as limits_reader
    from agctl import limits_shell

    injected = _env().get(LIMITS_JSON_ENV)
    if injected:
        try:
            document = json.loads(injected)
        except json.JSONDecodeError as error:
            raise Refusal(f"{LIMITS_JSON_ENV}: cannot be parsed ({error})") from None
        if not isinstance(document, dict):
            raise Refusal(f"{LIMITS_JSON_ENV}: the document must be a JSON object")
        return _injected_observations(registry, document)

    observations: list[Any] = []
    # 1. The live Codex app-server read (non-generating RPC, read-only).
    try:
        viewed = limits_reader.view(registry, env=_env())
        observations.extend(viewed.observations)
    except Exception:  # noqa: BLE001 - a reader failure is "unknown", never a refusal
        pass
    # 2. The shell document adds any account label the live read did not cover.
    document = _shell_reader_document()
    if document is not None:
        try:
            joined = limits_shell.from_shell(document, registry)
        except Exception:  # noqa: BLE001 - a malformed convenience document is ignored
            joined = None
        if joined is not None:
            seen = {observation.account for observation in observations}
            observations.extend(
                observation for observation in joined.observations
                if observation.account not in seen
            )
    return observations


def _candidate_rows(decision) -> list[dict[str, Any]]:
    rows = []
    for candidate in sorted(decision.candidates, key=lambda item: item.route.id):
        rows.append(
            {
                "route": candidate.route.id,
                "account": candidate.account,
                "eligible": candidate.eligible,
                "allowance_class": candidate.allowance_class,
                "usable_reset_seconds": candidate.elapsed_reset,
                "credential": candidate.credential_state,
                "exclusions": list(candidate.exclusions),
            }
        )
    return rows


def _reason_for_override(args: argparse.Namespace, decision) -> str | None:
    """An explanation naming every explicit override, so a launch never silently corrects."""

    parts: list[str] = []
    if args.route:
        parts.append(f"explicit --route {args.route} pins the route")
    elif args.hint:
        parts.append(f"hint {args.hint} honoured")
    if args.account:
        parts.append(f"explicit --account {args.account}")
    if args.model:
        parts.append(f"explicit --model {args.model}")
    if args.effort:
        parts.append(f"explicit --effort {args.effort}")
    if args.harness:
        parts.append(f"explicit --harness {args.harness}")
    if decision.source == "hint" and decision.reason:
        parts.append(decision.reason)
    return "; ".join(parts) if parts else None


def _source(args: argparse.Namespace, decision) -> str:
    if args.route or args.account or args.model or args.effort or args.harness:
        return "override"
    if args.hint or decision.source == "hint":
        return "hint"
    return decision.source


def _role_from_env() -> str:
    """The role the caller's AGENT_ROLE names, or `controller` when none is set.

    A cross-harness role selector (AGC-10) names where a launch sits in the placement roles;
    `reviewer`/`review` maps to `reviewer`, an unknown role is refused (never guessed), and an
    unset role is a controller launch by default.
    """

    from agctl.controller import lifecycle

    raw = (_env().get("AGENT_ROLE") or "").strip()
    if not raw:
        return "controller"
    mapped = {"review": "reviewer"}.get(raw, raw)
    if mapped not in lifecycle.ROLES:
        raise Refusal(
            f"AGENT_ROLE {raw!r} is not a placement role; the roles are: "
            f"{', '.join(lifecycle.ROLES)}"
        )
    return mapped


def pick_view(args: argparse.Namespace) -> int:
    _ensure_agctl()
    from agctl import accounts as accounts_registry
    from agctl import cli as agcli
    from agctl import config as ag_config
    from agctl import providers as provider_registry
    from agctl import routes as route_registry
    from agctl import selection as selector
    from agctl.controller import lifecycle

    environment = _env()
    config = ag_config.load(environment)
    roles = {policy.role: policy for policy in ag_config.selection_policies(config)}
    role = args.role if args.role else _role_from_env()
    if role not in lifecycle.ROLES:
        raise Refusal(
            f"role {role!r} is not a placement role; the roles are: {', '.join(lifecycle.ROLES)}"
        )
    policy = roles.get(role)
    if policy is None:
        declared = ", ".join(sorted(roles)) or "(none)"
        raise Refusal(
            f"{config.toml_path}: no [[selection]] policy declares role {role!r}; "
            f"the declared roles are: {declared}"
        )

    routes_source = agcli._registry("routes.toml", None, config, environment)
    providers_source = agcli._registry(
        "providers.toml", None, config, environment, partner=routes_source
    )
    accounts_source = agcli._registry("accounts.toml", None, config, environment)
    declared = provider_registry.load(providers_source.path)
    dialects = {pid: p.api_dialect for pid, p in declared.providers.items()}
    route_regs = route_registry.load(routes_source.path, declared)
    account_regs = accounts_registry.load(accounts_source.path)

    observations = _load_observations(account_regs, args)

    requested = args.route or args.hint or None
    decision = selector.select(
        route_regs,
        account_regs,
        policy,
        dialects,
        observations=observations,
        environment=environment,
        now=time.time() if args.now is None else args.now,
        requested=requested,
    )
    if decision.selected is None:
        raise Refusal(f"no route can be selected for role {role!r}: {decision.reason}")

    route = route_regs.routes[decision.selected]
    if args.harness:
        if args.harness not in route.harnesses:
            raise Refusal(
                f"route {route.id!r} declares harnesses {', '.join(route.harnesses)}; "
                f"it does not admit --harness {args.harness!r}"
            )
        harness = args.harness
    else:
        harness = next(
            (name for name in lifecycle.HARNESS_PREFERENCE if name in route.harnesses),
            route.harnesses[0],
        )
    family = "codex" if route.provider == "openai-codex" else route.provider
    account = args.account or f"{family}:{route.account}"
    model = args.model or route.model
    effort = args.effort or route.effort
    source = _source(args, decision)
    reason = _reason_for_override(args, decision)

    result = {
        "role": role,
        "route": route.id,
        "harness": harness,
        "provider": route.provider,
        "account": account,
        "model": model,
        "effort": effort,
        "source": source,
        "reason": reason,
        "candidates": _candidate_rows(decision),
    }
    if args.json:
        print(json.dumps(result, sort_keys=True))
        return 0
    print(
        f"receipt: pick role={role} route={route.id} account={account} model={model} "
        f"effort={effort} source={source} reason={reason or 'none'}"
    )
    print(f"harness={harness} provider={route.provider}")
    for row in result["candidates"]:
        fate = "eligible" if row["eligible"] else "excluded"
        suffix = "" if row["eligible"] else " " + "; ".join(row["exclusions"])
        print(
            f"  {fate} {row['route']} account={row['account']} "
            f"allowance={row['allowance_class']} credential={row['credential']}{suffix}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ctl pick", description=__doc__.splitlines()[0])
    parser.add_argument(
        "--role", help="placement role (default: AGENT_ROLE when set, else controller)"
    )
    parser.add_argument("--account", help="explicit account label override")
    parser.add_argument("--model", help="explicit model override")
    parser.add_argument("--effort", help="explicit effort/thinking override")
    parser.add_argument("--hint", help="route hint: honoured, explained")
    parser.add_argument("--harness", help="explicit harness override")
    parser.add_argument("--route", help="explicit route pin override")
    parser.add_argument("--json", action="store_true", help="JSON object output")
    parser.add_argument("--now", type=float, help="clock override (epoch seconds)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return pick_view(args)
    except Refusal as error:
        print(f"ctl pick: {error}", file=sys.stderr)
        return 2
    except SystemExit as error:
        return error.code if isinstance(error.code, int) else 2
    except Exception as error:  # noqa: BLE001 - a picker failure must not break a launch
        print(f"ctl pick: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
