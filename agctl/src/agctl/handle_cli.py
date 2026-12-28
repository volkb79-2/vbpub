"""``agctl handle`` — placement handles for running, steerable agents (AGC-84).

`start` builds ONE resolved launch specification through `controller.lifecycle.build_launch_spec`
(which calls `selection.select` internally, so the placed tuple can never drift from `agctl
select`), starts the handle's driver through the `pi` adapter and returns the durable record.
`steer` returns a POSITIVE delivery receipt; a steer that was accepted but whose delivery the
driver's journal never confirmed exits 2 naming the detail rather than reporting success.
`state` queries the handle's live driver and merges the durable record; `stop` asks for the
adapter's exit action and marks the record. `list` is read-only.

The driver path is derived from the repository root (`scripts/controller/pi-rpc-driver.py`)
unless `--driver` names it; nothing here hardcodes a checkout path or a host directory.
"""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

from cli_extended import CliFailure, CliIdentity, CliRegistry, CliRuntime, OptionSpec, VerbSpec

from . import accounts as account_registry
from . import config as ag_config
from . import gitstate
from . import providers as provider_registry
from . import routes as route_registry
from .config import ConfigError
from .controller import handles, lifecycle

PROG = "agctl"
DRIVER_RELATIVE = Path("scripts/controller/pi-rpc-driver.py")


def _refusal(error: Exception) -> CliFailure:
    return CliFailure(str(error), exit_code=2)


def _source(
    name: str,
    declared: str | None,
    config: ag_config.Config,
    env: dict[str, str] | os._Environ,
    *,
    option: str = "--registry",
    partner: ag_config.Source | None = None,
) -> ag_config.Source:
    """Choose one registry file through the ONE resolver (`config.resolve`)."""

    return ag_config.resolve(
        name,
        env=env,
        home=config.home,
        live=config.live_config_dir,
        explicit=declared,
        option=option,
        partner=partner,
    )


def _inputs(
    args: argparse.Namespace, config: ag_config.Config, env: dict[str, str], now: float
) -> lifecycle.Inputs:
    routes_src = _source(
        "routes.toml", args.routes_registry, config, env, option="--routes-registry"
    )
    providers_src = _source(
        "providers.toml", args.registry, config, env, partner=routes_src
    )
    accounts_src = _source(
        "accounts.toml", args.accounts_registry, config, env, option="--accounts-registry"
    )
    providers = provider_registry.load(providers_src.path)
    routes = route_registry.load(routes_src.path, providers)
    accounts = account_registry.load(accounts_src.path)
    from .cli import _observations_from

    return lifecycle.Inputs(
        config=config,
        providers=providers,
        routes=routes,
        accounts=accounts,
        environment=env,
        observations=tuple(_observations_from(args.limits_json)),
        now=now,
    )


def _driver_path(config: ag_config.Config, explicit: str | None) -> str:
    """The rpc driver: the caller's `--driver`, else derived from the repository root."""

    if explicit:
        return explicit
    root, detail = gitstate.discover_root(config.repo, Path.cwd())
    if root is None:
        raise ConfigError(
            f"--driver was not given and no repository root could supply {DRIVER_RELATIVE}: "
            f"{detail}"
        )
    candidate = Path(root) / DRIVER_RELATIVE
    if not candidate.is_file():
        raise ConfigError(
            f"--driver was not given; the repository root {root} has no {DRIVER_RELATIVE}"
        )
    return str(candidate)


def _store(config: ag_config.Config) -> handles.HandleStore:
    return handles.HandleStore(config.home)


def _handle_line(row: dict) -> str:
    if row.get("status") == "unreadable":
        return f"unreadable {row.get('id', '?')} at {row.get('path', '?')}"
    spec = row.get("spec") if isinstance(row.get("spec"), dict) else {}
    return (
        f"{str(row.get('status', '?')):10} {row.get('id', '?')} pid={row.get('pid')} "
        f"harness={spec.get('harness')} route={spec.get('route')} "
        f"model={spec.get('model')} effort={spec.get('effort')}"
    )


def list_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: dict[str, str] | None = None,
) -> int:
    """`list`: the durable handle records, newest update first (read-only)."""

    resolved = ag_config.load(env) if config is None else config
    rows = _store(resolved).list()
    if runtime.json_mode:
        runtime.output.primary({"schema": "agctl-handles/1", "handles": rows})
    elif not rows:
        runtime.output.primary("no handles")
    else:
        runtime.output.primary("\n".join(_handle_line(row) for row in rows))
    return 0


def start_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: dict[str, str] | None = None,
    now: float | None = None,
    spawn=None,
) -> int:
    """`start`: build the spec (ONE selection rule), start the driver, write the handle."""

    resolved = ag_config.load(env) if config is None else config
    environment = dict(os.environ) if env is None else env
    try:
        inputs = _inputs(
            args, resolved, environment, time.time() if now is None else now
        )
        state_root = args.state_root
        if not state_root and resolved.state_dirs:
            state_root = str(resolved.state_dirs[0])
        spec = lifecycle.build_launch_spec(
            lifecycle.LaunchRequest(
                operation="start",
                topic=args.topic,
                role=args.role,
                session_kind=args.session_kind,
                route=args.route,
                hint=args.hint,
                policy_role=args.policy_role,
                state_root=state_root,
                conversation=args.conversation,
                pane=args.pane,
            ),
            inputs,
        )
        handle_id = args.id or handles.basename_for_spec(spec)
        runs_dir = args.runs_dir or str(resolved.runs_dirs[0])
        record = handles.start(
            _store(resolved),
            handle_id,
            spec,
            prompt=args.prompt,
            runs_dir=runs_dir,
            driver=_driver_path(resolved, args.driver),
            pi_bin=args.pi_bin,
            python=args.python,
            pane=args.pane,
            conversation=args.conversation,
            session_dir=args.session_dir,
            env=environment,
            spawn=spawn if spawn is not None else handles._spawn_detached,
        )
    except (ConfigError, handles.HandleError) as error:
        raise _refusal(error) from error
    if runtime.json_mode:
        runtime.output.primary(record)
    else:
        text = (
            f"started handle {record['id']} pid={record['pid']} harness={spec.harness} "
            f"route={spec.route} model={spec.model} effort={spec.effort}"
        )
        if spec.substitution:
            text += f" (substitution: {spec.substitution})"
        runtime.output.primary(text)
    return 0


def steer_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: dict[str, str] | None = None,
    run_driver=None,
) -> int:
    """`steer`: send a note; exit 2 unless the journal confirms delivery."""

    resolved = ag_config.load(env) if config is None else config
    try:
        receipt = handles.steer(
            _store(resolved),
            args.id,
            args.text,
            sender=args.sender,
            wait=args.wait,
            confirm_delivery=not args.no_confirm,
            run_driver=run_driver if run_driver is not None else handles._run_driver,
        )
    except (ConfigError, handles.HandleError) as error:
        raise _refusal(error) from error
    if runtime.json_mode:
        runtime.output.primary(receipt)
    else:
        runtime.output.primary(
            f"steer {receipt['handle']}: command={receipt['command_id']} "
            f"accepted={receipt['accepted']} delivered={receipt['delivered']} "
            f"status={receipt['status']} detail={receipt['detail']}"
        )
    if not receipt["delivered"]:
        reason = receipt["detail"] or receipt["status"] or "no delivery receipt"
        raise CliFailure(
            f"steer {receipt['handle']!r} was not delivered: {reason}", exit_code=2
        )
    return 0


def state_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: dict[str, str] | None = None,
    run_driver=None,
) -> int:
    """`state`: the durable record beside the live driver's state."""

    resolved = ag_config.load(env) if config is None else config
    try:
        snapshot = handles.state(
            _store(resolved),
            args.id,
            sender=args.sender,
            wait=args.wait,
            run_driver=run_driver if run_driver is not None else handles._run_driver,
        )
    except (ConfigError, handles.HandleError) as error:
        raise _refusal(error) from error
    if runtime.json_mode:
        runtime.output.primary(snapshot)
    else:
        live = snapshot["live"]
        record = snapshot["record"]
        runtime.output.primary(
            f"handle {snapshot['handle']}: record={record.get('status')} "
            f"live={live.get('status')} ok={live.get('ok')} detail={live.get('detail')}"
        )
    return 0


def stop_view(
    args: argparse.Namespace,
    runtime: CliRuntime,
    *,
    config: ag_config.Config | None = None,
    env: dict[str, str] | None = None,
    run_driver=None,
) -> int:
    """`stop`: send the adapter's exit action and mark the record; a lost driver exits 2."""

    resolved = ag_config.load(env) if config is None else config
    try:
        record = handles.exit_handle(
            _store(resolved),
            args.id,
            sender=args.sender,
            wait=args.wait,
            run_driver=run_driver if run_driver is not None else handles._run_driver,
        )
    except (ConfigError, handles.HandleError) as error:
        raise _refusal(error) from error
    if runtime.json_mode:
        runtime.output.primary(record)
    else:
        runtime.output.primary(f"handle {record['id']} is {record['status']}")
    if record["status"] != "exited":
        raise CliFailure(
            f"handle {record['id']!r} is {record['status']}: the driver did not accept the "
            "exit action",
            exit_code=2,
        )
    return 0


def _registry_options() -> tuple[OptionSpec, ...]:
    return (
        OptionSpec(
            ("--registry",),
            "the provider registry; unnamed, it resolves ~/.config/agctl/providers.toml, then "
            "$CONTROLLER_HOME/providers.toml (legacy, WARN), then the shipped default (WARN)",
            group="INPUT",
            metavar="PATH",
        ),
        OptionSpec(
            ("--routes-registry",),
            "the route registry; unnamed, it resolves ~/.config/agctl/routes.toml, then "
            "$CONTROLLER_HOME/routes.toml (legacy, WARN), then the shipped default (WARN)",
            group="INPUT",
            metavar="PATH",
        ),
        OptionSpec(
            ("--accounts-registry",),
            "the account registry; unnamed, it resolves ~/.config/agctl/accounts.toml, then "
            "$CONTROLLER_HOME/accounts.toml (legacy, WARN), then the shipped default (WARN)",
            group="INPUT",
            metavar="PATH",
        ),
        OptionSpec(
            ("--limits-json",),
            "a document written by `agctl limits --json`; absent means UNKNOWN, and this verb "
            "never probes",
            group="INPUT",
            metavar="PATH",
        ),
    )


def build_handle_cli(parent_identity: CliIdentity):
    """Build the delegated child registry used by ``agctl handle``."""

    identity = CliIdentity(
        parent_identity.name,
        parent_identity.version,
        "agent control: placement handles",
        PROG,
    )
    registry = CliRegistry(
        identity,
        prog=f"{PROG} handle",
        description=(
            "Place a steerable agent through the ONE selection rule (build_launch_spec calls "
            "selection.select), keep a durable handle record, steer it with a positive "
            "delivery receipt, read its live state and stop it."
        ),
        logging_logger=PROG,
        unexpected_exceptions="report",
        expected_exceptions=(ConfigError, handles.HandleError),
    )
    registry.register(
        VerbSpec(
            "list",
            description="list durable handle records, newest update first (read-only)",
            group="EXPLORATION",
            examples=("agctl handle list", "agctl handle list --json"),
            include_progress=False,
            options=(),
            handler=list_view,
        )
    )
    registry.register(
        VerbSpec(
            "start",
            description="resolve a launch spec and place it: start the handle's driver, write "
            "the durable handle record and print it (mutating)",
            group="MUTATION",
            examples=(
                "agctl handle start --topic demo --role implementer --prompt 'carry on'",
                "agctl handle start --topic review --role reviewer --route review-sol "
                "--prompt 'review the change' --json",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--topic",),
                    "the controller topic this placed agent belongs to",
                    group="INPUT",
                    metavar="NAME",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--role",),
                    "operational role: " + ", ".join(lifecycle.ROLES),
                    group="INPUT",
                    metavar="ROLE",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--session-kind",),
                    "session kind: " + ", ".join(lifecycle.SESSION_KINDS),
                    group="INPUT",
                    metavar="KIND",
                    parser_kwargs={"choices": lifecycle.SESSION_KINDS, "default": "spawned"},
                ),
                OptionSpec(
                    ("--route",),
                    "a NAMED route: honoured when it can be served, refused naming the obstacle "
                    "otherwise; never silently substituted",
                    group="INPUT",
                    metavar="ROUTE",
                ),
                OptionSpec(
                    ("--hint",),
                    "a HINTED route: a substitution is allowed and reported with its reason",
                    group="INPUT",
                    metavar="ROUTE",
                ),
                OptionSpec(
                    ("--policy-role",),
                    "the [[selection]] policy role to resolve (default: the placement role)",
                    group="INPUT",
                    metavar="ROLE",
                ),
                OptionSpec(
                    ("--state-root",),
                    "the state root recorded on the handle (default: the resolved state dir)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--conversation",),
                    "an existing harness conversation id to bind the handle to",
                    group="INPUT",
                    metavar="ID",
                ),
                OptionSpec(
                    ("--pane",),
                    "a tmux pane target carried on the handle record",
                    group="INPUT",
                    metavar="PANE",
                ),
                OptionSpec(
                    ("--id",),
                    "the handle id (default: derived from the topic and operation)",
                    group="INPUT",
                    metavar="ID",
                ),
                OptionSpec(
                    ("--prompt",),
                    "the initial prompt handed to the driver",
                    group="INPUT",
                    metavar="TEXT",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--driver",),
                    "the rpc driver (default: scripts/controller/pi-rpc-driver.py under the "
                    "repository root)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--runs-dir",),
                    "the runs directory for this handle's driver (default: the first configured "
                    "runs dir)",
                    group="INPUT",
                    metavar="PATH",
                ),
                OptionSpec(
                    ("--pi-bin",),
                    "the pi executable handed to the adapter (default: pi)",
                    group="INPUT",
                    metavar="PATH",
                    parser_kwargs={"default": "pi"},
                ),
                OptionSpec(
                    ("--python",),
                    "the interpreter that runs the driver (default: python3)",
                    group="INPUT",
                    metavar="PATH",
                    parser_kwargs={"default": handles.DEFAULT_PYTHON},
                ),
                OptionSpec(
                    ("--session-dir",),
                    "the pi session directory to pass through to the child",
                    group="INPUT",
                    metavar="PATH",
                ),
                *_registry_options(),
            ),
            handler=start_view,
        )
    )
    registry.register(
        VerbSpec(
            "steer",
            description="steer a running handle and report a positive delivery receipt; exits 2 "
            "unless the driver's journal confirms delivery (mutating)",
            group="MUTATION",
            examples=(
                "agctl handle steer --id demo-start --text 'keep going with the review'",
                "agctl handle steer --id demo-start --text 'status?' --wait 60",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--id",),
                    "the handle id",
                    group="INPUT",
                    metavar="ID",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--text",),
                    "the note text to send",
                    group="INPUT",
                    metavar="TEXT",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--sender",),
                    "the sender name recorded on the driver command",
                    group="INPUT",
                    metavar="NAME",
                    parser_kwargs={"default": handles.DEFAULT_SENDER},
                ),
                OptionSpec(
                    ("--wait",),
                    "seconds to wait for the driver result and delivery confirmation",
                    group="OUTPUT",
                    metavar="SECONDS",
                    parser_kwargs={"type": int, "default": 30},
                ),
                OptionSpec(
                    ("--no-confirm",),
                    "do not wait for the journal's delivered line (report acceptance only)",
                    group="OUTPUT",
                    parser_kwargs={"action": "store_true"},
                ),
            ),
            handler=steer_view,
        )
    )
    registry.register(
        VerbSpec(
            "state",
            description="print the durable handle record beside the live state its driver reports "
            "(read-only)",
            group="EXPLORATION",
            examples=(
                "agctl handle state --id demo-start",
                "agctl handle state --id demo-start --json",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--id",),
                    "the handle id",
                    group="INPUT",
                    metavar="ID",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--sender",),
                    "the sender name recorded on the driver command",
                    group="INPUT",
                    metavar="NAME",
                    parser_kwargs={"default": handles.DEFAULT_SENDER},
                ),
                OptionSpec(
                    ("--wait",),
                    "seconds to wait for the driver's state answer",
                    group="OUTPUT",
                    metavar="SECONDS",
                    parser_kwargs={"type": int, "default": 15},
                ),
            ),
            handler=state_view,
        )
    )
    registry.register(
        VerbSpec(
            "stop",
            description="stop a handle through the adapter's exit action and mark the record "
            "exited (mutating)",
            group="MUTATION",
            examples=("agctl handle stop --id demo-start",),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--id",),
                    "the handle id",
                    group="INPUT",
                    metavar="ID",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--sender",),
                    "the sender name recorded on the driver command",
                    group="INPUT",
                    metavar="NAME",
                    parser_kwargs={"default": handles.DEFAULT_SENDER},
                ),
                OptionSpec(
                    ("--wait",),
                    "seconds to wait for the driver's exit answer",
                    group="OUTPUT",
                    metavar="SECONDS",
                    parser_kwargs={"type": int, "default": 30},
                ),
            ),
            handler=stop_view,
        )
    )
    return registry.build()
