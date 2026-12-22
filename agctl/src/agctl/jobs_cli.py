"""``agctl job`` verbs over the cross-session registry."""

from __future__ import annotations

import argparse
import json

from cli_extended import CliFailure, CliIdentity, CliRegistry, CliRuntime, OptionSpec, VerbSpec

from . import config as ag_config
from . import jobs

PROG = "agctl"
DEFAULT_WAIT_SECONDS = 600.0


def _home() -> str:
    return str(ag_config.load().home)


def _refusal(error: jobs.JobError) -> CliFailure:
    return CliFailure(str(error), exit_code=2)


def register_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    try:
        record = jobs.register(
            _home(),
            args.id,
            owner=args.owner,
            watches=args.watches,
            run=args.run,
            pane=args.pane,
            pid=args.pid,
            source=args.source,
            note=args.note,
        )
    except jobs.JobError as error:
        raise _refusal(error) from error
    rendered = record if runtime.json_mode else f"registered job {record['id']}"
    runtime.output.primary(rendered)
    return 0


def event_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    try:
        record = jobs.emit(
            _home(),
            args.id,
            args.state,
            exit_code=args.exit_code,
            note=args.note,
            output=args.output,
        )
    except jobs.JobError as error:
        raise _refusal(error) from error
    rendered = record if runtime.json_mode else f"job {record['id']} is {record['state']}"
    runtime.output.primary(rendered)
    return 0


def list_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    records = jobs.list_jobs(_home())
    payload = {"schema": "agctl-jobs/1", "jobs": records}
    if runtime.json_mode:
        runtime.output.primary(payload)
    elif not records:
        runtime.output.primary("no registered jobs")
    else:
        runtime.output.primary(
            "\n".join(
                f"{row.get('state', '?'):10} {row.get('id', '?')}"
                + (f"  owner={row['owner']}" if row.get("owner") else "")
                + (f"  watches={row['watches']}" if row.get("watches") else "")
                + (f"  run={row['run']}" if row.get("run") else "")
                for row in records
            )
        )
    return 0


def subscribe_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    home = _home()
    try:
        if args.follow:
            found, terminal = jobs.follow(
                home,
                args.id,
                wait_seconds=args.wait,
                notify=args.on_complete,
                after=args.after,
            )
        else:
            found = jobs.read_events(home, args.id)
            terminal = bool(found and found[-1].get("state") in jobs.TERMINAL)
    except jobs.JobError as error:
        raise _refusal(error) from error
    if runtime.json_mode:
        runtime.output.primary({"schema": "agctl-job-events/1", "events": found, "terminal": terminal})
    else:
        for event in found:
            runtime.output.primary(json.dumps(event, sort_keys=True))
    if args.follow and not terminal:
        raise CliFailure(
            f"job {args.id!r} produced no terminal event within {args.wait:g}s",
            exit_code=1,
        )
    return 0


def build_job_cli(parent_identity: CliIdentity):
    """Build the delegated child registry used by ``agctl job``."""

    identity = CliIdentity(
        parent_identity.name,
        parent_identity.version,
        "agent control: job registry",
        PROG,
    )
    registry = CliRegistry(
        identity,
        prog=f"{PROG} job",
        description=(
            "Register background jobs and stream their events; the registry is a "
            "directory under $CONTROLLER_HOME, shared by every session."
        ),
        logging_logger=PROG,
        unexpected_exceptions="report",
        expected_exceptions=(jobs.JobError,),
    )
    registry.register(
        VerbSpec(
            "register",
            description="register one background job (unique id; refuses a duplicate)",
            group="MUTATION",
            examples=(
                "agctl job register --id nightly --owner vbpub-main-controller"
                " --watches 'gate-run-nightly'",
            ),
            include_progress=False,
            options=(
                OptionSpec(("--id",), "unique job id (plain name, not a path)", group="INPUT",
                           metavar="ID", parser_kwargs={"required": True}),
                OptionSpec(("--owner",), "session, pane or controller that started it", group="INPUT",
                           metavar="WHO", parser_kwargs={"required": True}),
                OptionSpec(("--watches",), "what this monitor waits on, in words", group="INPUT",
                           metavar="TEXT"),
                OptionSpec(("--run",), "controller run name this job belongs to",
                           group="INPUT", metavar="NAME"),
                OptionSpec(("--pane",), "tmux pane or session that started it",
                           group="INPUT", metavar="PANE"),
                OptionSpec(("--pid",), "process id of the job", group="INPUT",
                           metavar="PID", parser_kwargs={"type": int}),
                OptionSpec(("--source",), "command or launcher that owns the job",
                           group="INPUT", metavar="TEXT"),
                OptionSpec(("--note",), "free-form note stored with the record",
                           group="INPUT", metavar="TEXT"),
            ),
            handler=register_view,
        )
    )
    registry.register(
        VerbSpec(
            "event",
            description="append a state-change event to a registered job",
            group="MUTATION",
            examples=(
                "agctl job event --id nightly --state started",
                "agctl job event --id nightly --state completed --exit-code 0",
            ),
            include_progress=False,
            options=(
                OptionSpec(("--id",), "registered job id", group="INPUT", metavar="ID",
                           parser_kwargs={"required": True}),
                OptionSpec(("--state",), "one of: " + ", ".join(jobs.STATES),
                           group="INPUT", metavar="STATE", parser_kwargs={"required": True}),
                OptionSpec(("--exit-code",), "child exit status recorded with the event",
                           group="INPUT", metavar="N", parser_kwargs={"type": int}),
                OptionSpec(("--output",), "matched output line or digest", group="INPUT", metavar="TEXT"),
                OptionSpec(("--note",), "free-form note", group="INPUT", metavar="TEXT"),
            ),
            handler=event_view,
        )
    )
    registry.register(
        VerbSpec(
            "list",
            description="list registered jobs, newest update first (read-only)",
            group="EXPLORATION",
            examples=("agctl job list", "agctl job list --json"),
            include_progress=False,
            options=(),
            handler=list_view,
        )
    )
    registry.register(
        VerbSpec(
            "subscribe",
            description="print a job's events as NDJSON; --follow waits for a terminal event",
            group="EXPLORATION",
            examples=(
                "agctl job subscribe --id nightly",
                "agctl job subscribe --id nightly --follow --wait 60",
                "agctl job subscribe --id nightly --follow --wait 120 --after 7",
            ),
            include_progress=False,
            options=(
                OptionSpec(("--id",), "registered job id", group="INPUT", metavar="ID",
                           parser_kwargs={"required": True}),
                OptionSpec(("--follow",), "keep reading until a terminal event or --wait elapses",
                           group="OUTPUT", parser_kwargs={"action": "store_true"}),
                OptionSpec(("--after",), "return only events after this seq (your own cursor)",
                           group="OUTPUT", metavar="SEQ", parser_kwargs={"type": int}),
                OptionSpec(("--wait",), "seconds --follow may wait", group="OUTPUT",
                           metavar="SECONDS", parser_kwargs={"type": float, "default": DEFAULT_WAIT_SECONDS}),
                OptionSpec(("--on-complete",), "run this shell command with the terminal event JSON on stdin",
                           group="OUTPUT", metavar="COMMAND"),
            ),
            handler=subscribe_view,
        )
    )
    return registry.build()
