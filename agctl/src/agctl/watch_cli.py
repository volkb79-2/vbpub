"""``agctl watch`` verbs over the session-subscription registry.

``add`` and ``remove`` rewrite the CALLER's own session record and nothing else (DEC-007's
rule for the tool's writing verbs); ``list`` is read-only. The collector that reads this
registry (the estate digest and the PostToolUse hook) is a reader and never writes here.
"""

from __future__ import annotations

import argparse

from cli_extended import CliFailure, CliIdentity, CliRegistry, CliRuntime, OptionSpec, VerbSpec

from . import config as ag_config
from . import watch

PROG = "agctl"


def _home() -> str:
    return str(ag_config.load().home)


def _refusal(error: watch.WatchError) -> CliFailure:
    return CliFailure(str(error), exit_code=2)


def _session(args: argparse.Namespace) -> str:
    if args.session:
        try:
            return watch.validate_session(str(args.session))
        except watch.WatchError as error:
            raise _refusal(error) from error
    try:
        return watch.default_session()
    except watch.WatchError as error:
        raise _refusal(error) from error


def add_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    try:
        record = watch.add(
            _home(),
            session=_session(args),
            kind=args.kind,
            selector=args.selector,
            batch_seconds=args.batch_seconds,
        )
    except watch.WatchError as error:
        raise _refusal(error) from error
    if runtime.json_mode:
        runtime.output.primary(record)
    else:
        runtime.output.primary(
            f"watching {watch.subscription_id(args.kind.strip(), args.selector.strip())} "
            f"for session {record['session']}"
        )
    return 0


def _batch(entry: dict) -> str:
    seconds = entry.get("batch_seconds")
    return "policy" if seconds is None else f"{seconds}s"


def list_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    records = watch.list_watches(_home())
    if args.session:
        records = [record for record in records if record.get("session") == args.session]
    payload = {"schema": "agctl-watches/1", "sessions": records}
    if runtime.json_mode:
        runtime.output.primary(payload)
        return 0
    lines: list[str] = []
    for record in records:
        if record.get("state") == "unreadable":
            lines.append(f"unreadable {record.get('session', '?')} at {record.get('path', '?')}")
            continue
        for entry in record.get("subscriptions", ()):
            lines.append(
                f"{record.get('session', '?')} {entry.get('id', '?')} batch={_batch(entry)}"
            )
    runtime.output.primary("\n".join(lines) if lines else "no watch subscriptions")
    return 0


def remove_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    session = _session(args)
    try:
        record = watch.remove(_home(), session=session, subscription=args.id)
    except watch.WatchError as error:
        raise _refusal(error) from error
    if runtime.json_mode:
        runtime.output.primary(record)
    else:
        runtime.output.primary(f"removed {args.id.strip()} from session {session}")
    return 0


def build_watch_cli(parent_identity: CliIdentity):
    """Build the delegated child registry used by ``agctl watch``."""

    identity = CliIdentity(
        parent_identity.name,
        parent_identity.version,
        "agent control: session watch subscriptions",
        PROG,
    )
    registry = CliRegistry(
        identity,
        prog=f"{PROG} watch",
        description=(
            "Declare what this SESSION watches (gate, run, lease, launch) in one record under "
            "$CONTROLLER_HOME, so a batched digest can report it after the session is compacted. "
            "add/remove rewrite the caller's own record; list is read-only."
        ),
        logging_logger=PROG,
        unexpected_exceptions="report",
        expected_exceptions=(watch.WatchError,),
    )
    registry.register(
        VerbSpec(
            "add",
            description="add or update one subscription for this session (merges; never replaces the others)",
            group="MUTATION",
            examples=(
                "agctl watch add --kind gate --selector agctl-tests",
                "agctl watch add --kind run --selector agc52-monitor --batch-seconds 240",
            ),
            include_progress=False,
            options=(
                OptionSpec(("--kind",), "one of: " + ", ".join(watch.KINDS), group="INPUT",
                           metavar="KIND", parser_kwargs={"required": True}),
                OptionSpec(("--selector",), "the gate/run/lease/launch text this watch names",
                           group="INPUT", metavar="TEXT", parser_kwargs={"required": True}),
                OptionSpec(("--batch-seconds",), "override the bucket's quiet period; omit for the "
                           "configured policy value", group="INPUT", metavar="N",
                           parser_kwargs={"type": int}),
                OptionSpec(("--session",), "the session id to key the record (default: "
                           "CTL_SESSION_ID, then CLAUDE_CODE_SESSION_ID)", group="INPUT",
                           metavar="ID"),
            ),
            handler=add_view,
        )
    )
    registry.register(
        VerbSpec(
            "list",
            description="print one line per subscription, every session's (read-only)",
            group="EXPLORATION",
            examples=("agctl watch list", "agctl watch list --session abc123 --json"),
            include_progress=False,
            options=(
                OptionSpec(("--session",), "print only this session's subscriptions",
                           group="OUTPUT CONTROL", metavar="ID"),
            ),
            handler=list_view,
        )
    )
    registry.register(
        VerbSpec(
            "remove",
            description="remove one subscription by its id (kind:selector); an unknown id is refused",
            group="MUTATION",
            examples=("agctl watch remove --id gate:agctl-tests",),
            include_progress=False,
            options=(
                OptionSpec(("--id",), "the subscription id to remove (kind:selector)",
                           group="INPUT", metavar="ID", parser_kwargs={"required": True}),
                OptionSpec(("--session",), "the session id whose record to edit (default: "
                           "CTL_SESSION_ID, then CLAUDE_CODE_SESSION_ID)", group="INPUT",
                           metavar="ID"),
            ),
            handler=remove_view,
        )
    )
    return registry.build()
