"""``agctl config`` — the read-only view of controller configuration (live since 2026-12-29).

`show` renders the effective snapshot (each key with its layer, source and controlling
derivation); `import-preview` validates a legacy `.env.controller.local` read-only and
classifies every key; `projection` emits the typed projection for a consumer (NUL-delimited
scalars for temporary Bash consumers, schema-versioned JSON for Node). None of these
writes anything, and none changes a launcher.
"""

from __future__ import annotations

import argparse
import json

from cli_extended import CliFailure, CliIdentity, CliRegistry, CliRuntime, OptionSpec, VerbGroup, VerbSpec

from . import config as ag_config
from . import controller_config as cc
from .config import ConfigError

PROG = "agctl"


def _refusal(error: ConfigError) -> CliFailure:
    return CliFailure(str(error), exit_code=2)


def _overrides(args: argparse.Namespace) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for item in getattr(args, "set", None) or ():
        if "=" not in item:
            raise CliFailure(f"--set must be KEY=VALUE, found {item!r}", exit_code=2)
        key, _, value = item.partition("=")
        overrides[key] = value
    return overrides


def show_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    try:
        snap = cc.snapshot(cli=_overrides(args))
    except ConfigError as error:
        raise _refusal(error) from error
    runtime.output.primary(cc.json_projection(snap) if runtime.json_mode else cc.render_snapshot(snap))
    return 0


def import_preview_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    try:
        preview = cc.import_preview()
    except ConfigError as error:
        raise _refusal(error) from error
    runtime.output.primary(preview if runtime.json_mode else cc.render_preview(preview))
    return 0


def projection_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    try:
        snap = cc.snapshot(cli=_overrides(args))
    except ConfigError as error:
        raise _refusal(error) from error
    fmt = args.format
    if fmt == "json":
        if runtime.json_mode:
            raise CliFailure("--format json is already JSON; drop --json", exit_code=2)
        # `runtime.output.primary` writes to the runtime's own stdout (the one a caller or a
        # test hands in); writing `sys.stdout` directly would bypass the CLI's stream contract.
        runtime.output.primary_json(cc.json_projection(snap))
        return 0
    try:
        payload = cc.null_projection(snap)
    except ConfigError as error:
        raise _refusal(error) from error
    if runtime.json_mode:
        raise CliFailure("--format nul is a binary projection; it cannot combine with --json", exit_code=2)
    # The NUL projection is binary: write through the runtime's stdout buffer, the same
    # stream `primary` uses, so a redirected/test stream sees the exact bytes.
    stream = runtime.output.stdout
    buffer = getattr(stream, "buffer", None)
    if buffer is not None:
        buffer.write(payload)
        buffer.flush()
    else:  # a text-only stream (a test's StringIO): decode for inspection
        stream.write(payload.decode("utf-8"))
        stream.flush()
    return 0


def build_config_cli(parent_identity: CliIdentity):
    identity = CliIdentity(
        parent_identity.name,
        parent_identity.version,
        "agent control: controller configuration",
        PROG,
    )
    registry = CliRegistry(
        identity,
        prog=f"{PROG} config",
        description=(
            "Read-only view of controller configuration (live since 2026-12-29): effective snapshot with "
            "source per key, legacy host-file import preview, typed projections."
        ),
        logging_logger=PROG,
        unexpected_exceptions="report",
        expected_exceptions=(ConfigError,),
    )
    registry.register(
        VerbSpec(
            "show",
            description="print the effective controller configuration: each key with its layer, "
            "source path or env var, and controlling derivation (read-only)",
            group=VerbGroup.EXPLORATION.value,
            examples=(
                "agctl config show",
                "agctl config show --json",
                "agctl config show --set transport.pi_transport=print",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--set",),
                    "a selected CLI override KEY=VALUE (schema key; repeatable; wins over env)",
                    group="INPUT",
                    metavar="KEY=VALUE",
                    parser_kwargs={"action": "append"},
                ),
            ),
            handler=show_view,
        )
    )
    registry.register(
        VerbSpec(
            "import-preview",
            description="read-only validation and import preview of the legacy .env.controller.local: "
            "classify every key as setting / owned derivation / external, flag values needing "
            "human resolution, redact credential-shaped values",
            group=VerbGroup.EXPLORATION.value,
            examples=("agctl config import-preview", "agctl config import-preview --json"),
            include_progress=False,
            handler=import_preview_view,
        )
    )
    registry.register(
        VerbSpec(
            "projection",
            description="emit the typed projection of the effective snapshot for a consumer: "
            "NUL-delimited ENV=value scalars for Bash, schema-versioned JSON for Node",
            group=VerbGroup.EXPLORATION.value,
            examples=(
                "agctl config projection --format nul",
                "agctl config projection --format json",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--format",),
                    "nul (NUL-delimited ENV=value scalars) or json (agctl-controller-config/1)",
                    group="OUTPUT CONTROL",
                    metavar="FORMAT",
                    parser_kwargs={"choices": ("nul", "json"), "required": True},
                ),
                OptionSpec(
                    ("--set",),
                    "a selected CLI override KEY=VALUE (repeatable)",
                    group="INPUT",
                    metavar="KEY=VALUE",
                    parser_kwargs={"action": "append"},
                ),
            ),
            handler=projection_view,
        )
    )
    return registry.build()
