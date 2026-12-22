"""Read-only ``agctl context`` verbs over caller-named JSON inputs.

This module adapts the context library to agctl's existing cli-extended
registry. The handlers read only the supplied scenario, event and advice files;
optional role facts come from agctl's already-declared ``agctl.toml``. They do
not locate a session, inspect a checkout, write state or call a provider.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping

from cli_extended import CliFailure, CliIdentity, CliRegistry, CliRuntime, OptionSpec, VerbSpec

from .. import config as ag_config
from ..config import Config, ConfigError

PROG = "agctl"


def _read_json(path: str | Path) -> Any:
    with Path(path).expanduser().open(encoding="utf-8") as source:
        return json.load(source)


def load_scenarios(path: str | Path) -> list[Any]:
    """Load one strict scenario or a nonempty ``{"scenarios": [...]}`` batch."""

    from .model import scenario_from_dict

    data = _read_json(path)
    if isinstance(data, dict) and "scenarios" in data:
        if set(data) != {"scenarios"} or not isinstance(data["scenarios"], list) or not data["scenarios"]:
            raise ValueError("batch must be an object with a nonempty scenarios array")
        return [scenario_from_dict(row) for row in data["scenarios"]]
    return [scenario_from_dict(data)]


def render_analysis(payload: Mapping[str, Any]) -> str:
    """Render the same cost and feasibility facts as the analysis JSON."""

    lines: list[str] = []
    for result in payload["results"]:
        optimum = result["recurring_optimum"]
        orientation = result["orientation"]
        lines.extend(
            [
                result["scenario"]["name"],
                f"  ready context: {orientation['ready_context']:,} tokens; "
                f"orientation: ${orientation['cost_usd']:.6f}",
                f"  recurring interval: {optimum['interval']}; "
                f"threshold: {optimum['threshold_tokens']}; "
                f"action: {result['threshold_policy_action']}",
                "  average cost per productive request: "
                f"${optimum['cost_per_productive_request_usd']:.6f}",
                "  first strictly profitable one-reset request: "
                f"{result['first_strictly_profitable_request']}",
            ]
        )
        for name, forecast in result["forecasts"].items():
            if forecast["feasible"]:
                lines.append(
                    f"  {name}: ${forecast['cost_usd']:.6f}; {forecast['resets']} resets"
                )
            else:
                lines.append(f"  {name}: infeasible ({forecast['reason']})")
        for row in result.get("sweep", []):
            if "cost_per_productive_request_usd" in row:
                lines.append(
                    f"  interval={row['interval']}: "
                    f"${row['cost_per_productive_request_usd']:.6f}/request"
                )
            else:
                lines.append(f"  interval={row['interval']}: infeasible ({row['reason']})")
    return "\n".join(lines)


def analyze_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """Analyze scenario JSON supplied on ``--scenario``."""

    from .model import analyze, cycle

    try:
        results = []
        for scenario in load_scenarios(args.scenario):
            result = analyze(scenario)
            if args.interval:
                result["sweep"] = []
                for interval in args.interval:
                    if interval < 1:
                        raise ValueError("--interval must be positive")
                    try:
                        row = cycle(scenario, interval)
                    except ValueError as error:
                        row = {"interval": interval, "reason": str(error)}
                    result["sweep"].append(row)
            results.append(result)
    except (OSError, TypeError, ValueError) as error:
        raise CliFailure(str(error), exit_code=2) from error
    payload = {"schema": "compaction-batch/1", "results": results}
    runtime.output.primary(payload if runtime.json_mode else render_analysis(payload))
    return 0


def _advice_inputs(
    args: argparse.Namespace,
    *,
    config: Config | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], Config, ag_config.RoleProfile | None]:
    raw = _read_json(args.config)
    if not isinstance(raw, dict):
        raise ValueError("advice config must be an object")
    resolved = ag_config.load(env) if config is None else config
    values: dict[str, Any] = resolved.context.as_dict()
    values.update(raw)
    profile = None
    if args.profile is not None:
        profile = next((row for row in resolved.role_profiles if row.id == args.profile), None)
        if profile is None:
            raise ConfigError(
                f"{resolved.toml_path}: [[role_profile]].id does not declare profile {args.profile!r}"
            )
        profile_values = profile.advice_values()
        for key, value in profile_values.items():
            if key == "pricing" and isinstance(values.get(key), dict):
                merged_pricing = dict(value)
                merged_pricing.update(values[key])
                values[key] = merged_pricing
            else:
                values.setdefault(key, value)
    return values, resolved, profile


def _start_point(value: str | None) -> int | str | None:
    """Read ``--start-point`` as a 1-based line number when it is DECIMAL digits.

    ``str.isdigit`` is the wrong predicate: it is True for characters ``int`` cannot read,
    so a caller who passes a superscript (``'²'``) or another Unicode digit reached a bare
    ``int()`` ValueError, surfaced as ``invalid literal for int() with base 10`` instead of
    this option's own message (AGC-58 item 8). ``isdecimal`` is exactly "int() will accept it".
    """

    if value is None:
        return None
    return int(value) if value.isdecimal() else value


def advise_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: Config | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    """Advise from normalized events or one named Pi or Claude transcript."""

    from .live import Observer, advise, read_events
    from .claude_session import read_claude_session_events
    from .pi_session import read_pi_session_events

    try:
        if args.start_point is not None and args.claude_session is None:
            raise ValueError("--start-point requires --claude-session")
        advice_config, resolved, profile = _advice_inputs(args, config=config, env=env)
        if args.claude_session is not None:
            if args.role is None:
                raise ValueError(f"{args.claude_session}: --role is required with --claude-session")
            events = read_claude_session_events(
                args.claude_session,
                args.role,
                args.session,
                start_point=_start_point(args.start_point),
            )
            observer = Observer()
            try:
                for event in events:
                    observer.ingest(event)
            except ValueError as error:
                # A real transcript begins mid-life with a warm cached prefix;
                # the cold-successor invariant is about a segment, not the file.
                if args.start_point is not None or "cold-successor invariant" not in str(error):
                    raise
                raise ValueError(
                    f"{args.claude_session}: {error}: pass --start-point LINE|UUID to observe "
                    "only a post-orientation segment (boundary semantics are the caller's)"
                ) from error
            session_id = events[0]["session_id"]
            input_path = args.claude_session
        elif args.pi_session is not None:
            if args.role is None:
                raise ValueError(f"{args.pi_session}: --role is required with --pi-session")
            events = read_pi_session_events(args.pi_session, args.role)
            observer = Observer()
            for event in events:
                observer.ingest(event)
            session_id = events[0]["session_id"]
            input_path = args.pi_session
            if args.session is not None and args.session != session_id:
                raise ValueError(
                    f"{input_path}: session id is {session_id!r}, not {args.session!r}"
                )
        else:
            if args.role is not None:
                raise ValueError("--role requires --pi-session or --claude-session")
            if args.session is None:
                raise ValueError("--session is required with --events")
            observer = read_events(args.events)
            session_id = args.session
            input_path = args.events
        if profile is not None:
            session = observer.sessions.get(session_id)
            if session is None:
                raise ValueError(f"unknown session {session_id!r} in {input_path}")
            if (session.role, session.model) != (profile.role, profile.model):
                raise ConfigError(
                    f"{resolved.toml_path}: [[role_profile]] {profile.id!r} names "
                    f"{profile.role}/{profile.model}, but input names {session.role}/{session.model}"
                )
        report = advise(observer, session_id, advice_config)
    except (OSError, TypeError, ValueError) as error:
        raise CliFailure(str(error), exit_code=2) from error
    if profile is not None:
        report["profile"] = {
            "id": profile.id,
            "role": profile.role,
            "model": profile.model,
            "effort": profile.effort,
        }
    runtime.output.primary(
        report if runtime.json_mode else json.dumps(report, indent=2, allow_nan=False)
    )
    return 0


def lifetime_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """Group events into per-chain resume-to-yield lifetimes (decision §4g)."""

    from .claude_session import read_claude_session_events
    from .lifetime import group_lifetimes, load_events, render_lifetimes
    from .pi_session import read_pi_session_events

    source = args.claude_session or args.pi_session or args.events
    try:
        if args.claude_session is not None:
            if args.role is None:
                raise ValueError(f"{args.claude_session}: --role is required with --claude-session")
            events = read_claude_session_events(args.claude_session, args.role)
        elif args.pi_session is not None:
            if args.role is None:
                raise ValueError(f"{args.pi_session}: --role is required with --pi-session")
            events = read_pi_session_events(args.pi_session, args.role)
        else:
            events = load_events(args.events)
        try:
            report = group_lifetimes(events)
        except ValueError as error:
            # The grouping refusal names a session and seq; the FILE is this
            # verb's own input, so it is named here rather than assumed.
            raise ValueError(f"{source}: {error}") from error
    except (OSError, TypeError, ValueError) as error:
        raise CliFailure(str(error), exit_code=2) from error
    runtime.output.primary(report if runtime.json_mode else render_lifetimes(report))
    return 0


def hint_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """Report the declared compaction hint for one explicit role profile."""

    from .. import config as ag_config

    try:
        resolved = ag_config.load()
    except ConfigError:
        raise
    profile = next((row for row in resolved.role_profiles if row.id == args.profile), None)
    if profile is None:
        raise CliFailure(
            f"{resolved.toml_path}: [[role_profile]].id does not declare profile {args.profile!r}",
            exit_code=2,
        )
    if profile.compact_hint_percent is None:
        raise CliFailure(
            f"{resolved.toml_path}: [[role_profile]] {profile.id!r} declares no "
            "compact_hint_percent; hint from an explicit profile, never a default",
            exit_code=2,
        )
    percent = profile.compact_hint_percent
    tokens = round(profile.context_window * percent / 100)
    payload = {
        "schema": "context-hint/1",
        "profile": profile.id,
        "role": profile.role,
        "model": profile.model,
        "effort": profile.effort,
        "percent": percent,
        "tokens": tokens,
        "context_window": profile.context_window,
        "source": "role_profile",
        "why": (
            f"[[role_profile]] {profile.id!r} declares compact_hint_percent={percent}; "
            f"{tokens} tokens of its {profile.context_window}-token window "
            f"(output reserve {profile.output_reserve})"
        ),
    }
    if args.env:
        rendered: object = f"AGCTL_CTX_COMPACT_HINT={percent}"
        payload["env"] = rendered
    if runtime.json_mode:
        runtime.output.primary(payload)
    elif args.env:
        runtime.output.primary(rendered)
    else:
        runtime.output.primary(
            f"compact hint {percent}% = {tokens} of {profile.context_window} tokens "
            f"(profile {profile.id}; source role_profile)"
        )
    return 0


def replay_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    """Replay explicitly configured semantic work units."""

    from .boundary import replay

    try:
        report = replay(_read_json(args.config))
    except (OSError, TypeError, ValueError) as error:
        raise CliFailure(str(error), exit_code=2) from error
    if runtime.json_mode:
        rendered: Any = report
    else:
        lines = []
        for name, result in report["policies"].items():
            if result["feasible"]:
                lines.append(f"{name}: ${result['cost_usd']:.6f}; {result['resets']} resets")
            else:
                lines.append(f"{name}: infeasible ({result['reason']})")
        rendered = "\n".join(lines)
    runtime.output.primary(rendered)
    return 0


def build_context_cli(parent_identity: CliIdentity):
    """Build the delegated child registry used by ``agctl context``."""

    identity = CliIdentity(
        parent_identity.name,
        parent_identity.version,
        "agent control: context economics",
        PROG,
    )
    registry = CliRegistry(
        identity,
        prog=f"{PROG} context",
        description="Analyze explicit context economics inputs. Read-only; no live session is discovered.",
        logging_logger=PROG,
        unexpected_exceptions="report",
        expected_exceptions=(ConfigError, OSError, ValueError),
    )
    registry.register(
        VerbSpec(
            "analyze",
            description="analyze one or more explicit cost scenarios (read-only)",
            group="EXPLORATION",
            examples=("agctl context analyze --scenario examples/context/scenarios.json --json",),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--scenario",),
                    "scenario JSON file or a batch with a scenarios array",
                    group="INPUT",
                    metavar="FILE",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--interval",),
                    "also evaluate this productive request interval; repeatable",
                    group="SIMULATION",
                    metavar="N",
                    parser_kwargs={"type": int, "action": "append"},
                ),
            ),
            handler=analyze_view,
        )
    )
    registry.register(
        VerbSpec(
            "advise",
            description="report advisory successor economics from named events or Pi/Claude sessions (read-only)",
            group="EXPLORATION",
            examples=(
                "agctl context advise --config examples/context/advice.json "
                "--events examples/context/events.jsonl --session impl-live --json",
                "agctl context advise --config examples/context/advice.json "
                "--pi-session /path/to/session.jsonl --role implementer --json",
                "agctl context advise --config examples/context/advice.json "
                "--claude-session /path/to/session.jsonl --role controller "
                "--start-point LINE|UUID --json",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--config",),
                    "JSON advice inputs",
                    group="INPUT",
                    metavar="FILE",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--events",),
                    "normalized session event JSONL",
                    group="INPUT",
                    metavar="FILE",
                    mutually_exclusive_group="session_input",
                    mutually_exclusive_required=True,
                ),
                OptionSpec(
                    ("--pi-session",),
                    "Pi version 3 session JSONL (supply --role)",
                    group="INPUT",
                    metavar="FILE",
                    mutually_exclusive_group="session_input",
                    mutually_exclusive_required=True,
                ),
                OptionSpec(
                    ("--claude-session",),
                    "Claude Code JSONL transcript (supply --role)",
                    group="INPUT",
                    metavar="FILE",
                    mutually_exclusive_group="session_input",
                    mutually_exclusive_required=True,
                ),
                OptionSpec(
                    ("--role",),
                    "required role for --pi-session or --claude-session; never inferred from prompts",
                    group="INPUT",
                    metavar="ROLE",
                ),
                OptionSpec(
                    ("--start-point",),
                    "Claude session start point: a 1-based transcript line number or an entry "
                    "uuid; observes only the segment from there (boundary semantics stay the "
                    "caller's, and a whole transcript is warm and is refused)",
                    group="INPUT",
                    metavar="LINE|UUID",
                ),
                OptionSpec(
                    ("--session",),
                    "session id in events; optional with transcript input (must match its session id)",
                    group="INPUT",
                    metavar="ID",
                ),
                OptionSpec(
                    ("--profile",),
                    "role/model/effort pricing and headroom profile from agctl.toml",
                    group="INPUT",
                    metavar="ID",
                ),
            ),
            handler=advise_view,
        )
    )
    registry.register(
        VerbSpec(
            "hint",
            description="report the declared compaction hint of one role profile (read-only)",
            group="EXPLORATION",
            examples=(
                "agctl context hint --profile impl-deepseek --json",
                "agctl context hint --profile impl-deepseek --env",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--profile",),
                    "role/model/effort profile whose compact_hint_percent is reported",
                    group="INPUT",
                    metavar="ID",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--env",),
                    "print AGCTL_CTX_COMPACT_HINT=<percent> for eval in a launcher",
                    group="OUTPUT",
                    parser_kwargs={"action": "store_true"},
                ),
            ),
            handler=hint_view,
        )
    )
    registry.register(
        VerbSpec(
            "lifetime",
            description="group events into resume-to-yield lifetimes, one per session chain (read-only)",
            group="EXPLORATION",
            examples=(
                "agctl context lifetime --events examples/context/events.jsonl --json",
                "agctl context lifetime --pi-session /path/to/session.jsonl --role implementer --json",
                "agctl context lifetime --claude-session /path/to/session.jsonl --role controller --json",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--events",),
                    "normalized session event JSONL (each event states its is_sidechain)",
                    group="INPUT",
                    metavar="FILE",
                    mutually_exclusive_group="lifetime_input",
                    mutually_exclusive_required=True,
                ),
                OptionSpec(
                    ("--pi-session",),
                    "Pi version 3 session JSONL (supply --role)",
                    group="INPUT",
                    metavar="FILE",
                    mutually_exclusive_group="lifetime_input",
                    mutually_exclusive_required=True,
                ),
                OptionSpec(
                    ("--claude-session",),
                    "Claude Code JSONL transcript (supply --role)",
                    group="INPUT",
                    metavar="FILE",
                    mutually_exclusive_group="lifetime_input",
                    mutually_exclusive_required=True,
                ),
                OptionSpec(
                    ("--role",),
                    "required role for --pi-session or --claude-session; never inferred from prompts",
                    group="INPUT",
                    metavar="ROLE",
                ),
            ),
            handler=lifetime_view,
        )
    )
    registry.register(
        VerbSpec(
            "replay",
            description="compare boundary-only policies on explicit productive work (read-only)",
            group="EXPLORATION",
            examples=("agctl context replay --config examples/context/replay.json --json",),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--config",),
                    "semantic-boundary replay JSON",
                    group="INPUT",
                    metavar="FILE",
                    parser_kwargs={"required": True},
                ),
            ),
            handler=replay_view,
        )
    )
    return registry.build()
