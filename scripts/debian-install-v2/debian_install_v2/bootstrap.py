from __future__ import annotations

import json
import os
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from cli_extended import (
    CliFailure,
    CliIdentity,
    CliRegistry,
    OptionSpec,
    VerbGroup,
    VerbSpec,
)

from .actions import ActionError, HostActions
from .config import (
    Config, ConfigError, load_config, persisted_config_data, require_notify_credentials, save_config,
)
from .customscript import build_customscript_bundle, describe_fetch_source, validate_repo_commit
from .installer import Installer, InstallerError, _swap_total_clause
from .plan_preview import PlanPreviewError, format_table, resolve_plan
from .notify import NotifyConfigError, validate_host_label, validate_webhook_url
from .state import StateError, StateStore

PROG = "debian-install-v2"
VERSION_FILE = Path(__file__).resolve().parents[1] / "VERSION"
IDENTITY = CliIdentity.resolve(
    name="DEBIAN-INSTALL-V2",
    command=PROG,
    long_name="Debian host installer",
    version_file=VERSION_FILE,
)
# Domain failures that become one `[ERROR]` line. Anything else is an
# unexpected exception: the registry's "report" policy prints it as one
# `[ERROR]` line too, with --traceback for the stack.
DOMAIN_ERRORS = (
    ActionError,
    ConfigError,
    InstallerError,
    OSError,
    StateError,
    json.JSONDecodeError,
)


def _config_options() -> tuple[OptionSpec, ...]:
    return (
        OptionSpec(
            ("--config",),
            "read a validated JSON configuration file (preferred over inline JSON)",
            group="CONFIGURATION",
            metavar="FILE",
            mutually_exclusive_group="configuration-source",
            mutually_exclusive_required=True,
        ),
        OptionSpec(
            ("--config-json",),
            "read a JSON object from this argument; avoid secrets because argv may be visible",
            group="CONFIGURATION",
            metavar="JSON",
            mutually_exclusive_group="configuration-source",
            mutually_exclusive_required=True,
        ),
    )


_NOTIFY_FIELDS = (
    "notify_backend", "mattermost_webhook_url", "notify_host_label",
    "telegram_bot_token", "telegram_chat_id",
)


def _post_config_failure(args: Any, runtime: Any, cause: str) -> None:
    """Best-effort ONE failure post for a configuration that could not be loaded (LT-EARLY).

    No Installer, state or config exists yet, so read only the notify settings
    leniently from the raw JSON, keep them only when they are usable on their
    own (string-typed, valid webhook URL / host label), and post through the
    same Installer._notify path. Never raises; a configuration that carries no
    usable notify settings simply posts nothing.
    """
    try:
        if runtime.dry_run:
            return
        if args.config:
            raw = json.loads(Path(args.config).read_text(encoding="utf-8"))
        else:
            raw = json.loads(args.config_json or "")
        if not isinstance(raw, dict):
            return
        values = {
            name: raw[name] for name in _NOTIFY_FIELDS
            if isinstance(raw.get(name), str) and raw[name]
        }
        if "mattermost_webhook_url" in values:
            try:
                validate_webhook_url(values["mattermost_webhook_url"])
            except NotifyConfigError:
                del values["mattermost_webhook_url"]
        if "notify_host_label" in values:
            try:
                validate_host_label(values["notify_host_label"])
            except NotifyConfigError:
                del values["notify_host_label"]
        if bool(values.get("telegram_bot_token")) != bool(values.get("telegram_chat_id")):
            values.pop("telegram_bot_token", None)
            values.pop("telegram_chat_id", None)
        partial = Config(**values)
        notifier = Installer(partial, HostActions(dry_run=False), inspect_host=False)
        notifier._notify(
            f"<b>Install FAILED</b> during stage1: invalid installation configuration: {cause}",
            event="install FAILED", status="fail",
            excerpt=f"invalid installation configuration: {cause}",
        )
    except Exception:
        return


def _load_config(args: Any, runtime: Any, *, report_failure: bool = False) -> Config:
    config_path = args.config
    config_json = args.config_json
    if not config_path and not config_json:
        raise CliFailure(
            "this verb requires --config FILE or --config-json JSON",
            exit_code=2,
            show_help=True,
        )
    try:
        config = load_config(config_path, config_json)
        require_notify_credentials(config)
    except ConfigError as exc:
        if report_failure:
            _post_config_failure(args, runtime, str(exc))
        raise CliFailure(f"invalid installation configuration: {exc}", exit_code=2) from exc
    if config.telegram_bot_token:
        runtime.output.secrets = (*runtime.output.secrets, config.telegram_bot_token)
    if config.mattermost_webhook_url:
        runtime.output.secrets = (*runtime.output.secrets, config.mattermost_webhook_url)
    return config


def _stage2_config(state_dir: str) -> Config:
    """Load and validate the persisted stage-two config, not a partial dict."""
    manifest = StateStore(state_dir).load()
    saved = manifest.get("config")
    if not isinstance(saved, dict):
        raise StateError("state manifest does not contain a configuration object")
    # Credentials are delivered separately through systemd credentials or the
    # root-only credentials directory. Older v2 manifests persisted only the
    # Telegram chat id, so discard both halves before strict config validation.
    config_data = persisted_config_data(saved)
    try:
        config = load_config(raw_json=json.dumps(config_data))
    except ConfigError as exc:
        raise StateError(f"saved installation configuration is invalid: {exc}") from exc
    if config.state_dir != state_dir:
        raise StateError(
            "VBPUB_STATE_DIR does not match state_dir in the saved configuration"
        )
    return config


def _make_installer(
    args: Any, runtime: Any, *, inspect_host: bool = True
) -> Installer:
    config = _load_config(args, runtime)
    return Installer(
        config,
        HostActions(dry_run=runtime.dry_run),
        inspect_host=inspect_host,
    )


def _make_resume_installer(runtime: Any) -> Installer:
    state_dir = os.environ.get("VBPUB_STATE_DIR", "")
    if not state_dir.startswith("/"):
        raise CliFailure(
            "VBPUB_STATE_DIR must be set to an absolute path for resume",
            exit_code=2,
            show_help=True,
        )
    try:
        config = _stage2_config(state_dir)
    except StateError as exc:
        raise CliFailure(str(exc), exit_code=2) from exc
    installer = Installer(
        config,
        HostActions(dry_run=runtime.dry_run),
        inspect_host=False,
    )
    installer._inspect_on_resume = True
    return installer


def _render_status(status: dict[str, Any]) -> str:
    lines = [
        f"status: {status.get('status', 'unknown')}",
        f"phase: {status.get('phase', 'unknown')}",
        f"run_id: {status.get('run_id', 'unknown')}",
        f"started_at: {status.get('started_at', 'unknown')}",
        f"dry_run: {'yes' if status.get('dry_run') else 'no'}",
        f"planned_actions: {status.get('planned_action_count', 0)}",
    ]
    last_error = status.get("last_error")
    if last_error:
        lines.append(f"last_error: {last_error}")
    steps = status.get("steps")
    if isinstance(steps, dict) and steps:
        lines.append("steps:")
        for name, value in sorted(steps.items()):
            if isinstance(value, dict):
                detail = value.get("detail", "")
                tail = f" — {detail}" if detail else ""
                lines.append(f"  {name}: {value.get('status', 'unknown')}{tail}")
            else:
                lines.append(f"  {name}: {value}")
    logs = status.get("logs")
    if isinstance(logs, list) and logs:
        lines.append("recent_logs:")
        lines.extend(f"  {path}" for path in logs)
    return "\n".join(lines)


def _render_plan(plan: dict[str, Any]) -> str:
    if "release" not in plan:
        return "\n".join((
            f"Disk size: {plan['disk_size_gib']:.2f} GiB; root starts at sector "
            f"{plan['root_start_sector']} ({plan['root_start_gib']:.2f} GiB)",
            f"Swap policy: {plan['swap_policy']}" + (
                f" ({plan['swap_total_gib']} GiB)" if plan["swap_policy"] == "on" else ""
            ),
            "Resolved plan table (GiB):",
            format_table(plan["plan_table"]),
            "Assumptions:",
            *(f"  - {item}" for item in plan["assumptions"]),
        ))
    lines = [
        f"Release: {plan['release']}",
        f"Root device: {plan['root_device']}"
        + (" (btrfs)" if plan.get("root_fs") == "btrfs" else ""),
        f"New root size: {plan['new_root_size_sectors']} sectors",
        f"Root-shrink safety: {plan['root_shrink_check']}",
        "Swap partitions:",
    ]
    base_lines = list(lines)
    if plan.get("root_fs") == "btrfs":
        subvolumes = plan.get("data_subvolumes") or []
        lines = [
            f"Root filesystem: btrfs ({len(subvolumes)} configured data subvolume(s))",
            *(
                f"  {volume['name']} -> {volume['mount']}"
                f" (nocow={'yes' if volume['nocow'] else 'no'})"
                for volume in subvolumes
            ),
            *base_lines,
        ]
    else:
        lines = base_lines
    if plan["swap_policy"] == "on":
        achieved = _swap_total_clause(plan["swap_total_gb"], plan.get("swap_achieved_mib"))
        lines.insert(
            3,
            "Swap capacity: "
            f"{plan['swap_total_gb']} GiB target; "
            f"{plan['swap_retained_before_root_gb']:.2f} GiB retained before root; "
            f"{plan['swap_after_root_gb']:.2f} GiB planned after root"
            + (f"; {achieved}" if achieved else ""),
        )
    for swap in plan["swap_partitions"]:
        lines.append(
            f"  {swap['device']}: start={swap['start']}, sectors={swap['sectors']}"
        )
    if "sfdisk_plan" in plan:
        lines.extend(("Resolved plan table (GiB):", format_table(plan["plan_table"]),
                      "Partition-table plan:", plan["sfdisk_plan"].rstrip()))
    return "\n".join(lines)


def _planned_actions(actions: HostActions) -> list[dict[str, Any]]:
    return [asdict(action) for action in actions.planned]


def _install_intro(plan: dict[str, Any]) -> str:
    if plan.get("root_fs") == "btrfs":
        return (
            "This fresh install owns the disk plan on the btrfs root: it grows the "
            "root partition and filesystem, lays out the configured swap partitions "
            "and data area, and creates the configured data subvolumes.\n"
            + _render_plan(plan)
        )
    return (
        "This fresh install will modify the root disk and create the configured "
        "swap layout.\n"
        + _render_plan(plan)
    )


def _wizard(args: Any, runtime: Any) -> int:
    from .wizard import run_configuration_wizard

    return run_configuration_wizard(
        output_path=args.output,
        from_config=args.from_config,
        runtime=runtime,
        save=save_config,
    )


def _build_iso(args: Any, runtime: Any) -> int:
    from .iso_builder import run_build_iso_wizard

    return run_build_iso_wizard(output_path=args.output, runtime=runtime)


def _install(args: Any, runtime: Any) -> int:
    config = _load_config(args, runtime, report_failure=True)
    installer = Installer(config, HostActions(dry_run=runtime.dry_run), inspect_host=False)
    actions = installer.actions
    # LT-EARLY: everything after config parsing runs under the installer's
    # failure handling (failed state.json, controller key, ONE post), not
    # just stage one. Host inspection and the plan preview used to sit
    # outside it, so an invalid-but-parseable config died silently.
    with installer.failure_guard("stage1"):
        # A completed-install refusal must preserve every marker. For a genuine
        # fresh attempt, clear stale stage-one evidence before inspection or
        # plan resolution can fail.
        installer.prepare_fresh_install()
        installer.inspect()
        plan = installer.show_plan()
    if not actions.dry_run:
        runtime.output.emit(
            "info",
            _install_intro(plan),
            force=True,
        )
        if not runtime.confirm("Start this Debian host installation?"):
            return 0

    installer.install()
    if actions.dry_run:
        runtime.output.primary_json({"result": "planned", "actions": _planned_actions(actions)})
    else:
        runtime.output.info("Stage-one installation completed; stage two is scheduled as configured.")
    return 0


def _resume(args: Any, runtime: Any) -> int:
    installer = _make_resume_installer(runtime)
    if getattr(installer, "stage2_complete", False):
        runtime.output.info(
            "Stage two already complete; nothing to do."
        )
        return 0
    if not installer.actions.dry_run and not runtime.confirm(
        "Resume stage two and apply the remaining host changes?"
    ):
        return 0
    installer.resume()
    if installer.actions.dry_run:
        runtime.output.primary_json(
            {"result": "planned", "actions": _planned_actions(installer.actions)}
        )
    else:
        runtime.output.info("Stage-two installation completed.")
    return 0


def _status(args: Any, runtime: Any) -> int:
    status = _make_installer(args, runtime, inspect_host=False).status()
    if runtime.json_mode:
        runtime.output.primary(status)
    else:
        runtime.output.primary(_render_status(status))
    return 0


def _verify(args: Any, runtime: Any) -> int:
    _make_installer(args, runtime, inspect_host=False).verify()
    runtime.output.info("Disk transaction and post-install health checks passed.")
    return 0


def _disable_stage2(args: Any, runtime: Any) -> int:
    installer = _make_installer(args, runtime, inspect_host=False)
    if not installer.actions.dry_run and not runtime.confirm(
        "Disable the automatic stage-two service and mark it complete?"
    ):
        return 0
    installer.disable_stage2()
    if installer.actions.dry_run:
        runtime.output.primary_json(
            {"result": "planned", "actions": _planned_actions(installer.actions)}
        )
    else:
        runtime.output.info("Stage-two service disabled and completion marker recorded.")
    return 0


def _plan(args: Any, runtime: Any) -> int:
    if args.disk_size:
        installer = _make_installer(args, runtime, inspect_host=False)
        try:
            preview = resolve_plan(
                installer.config,
                disk_size=args.disk_size,
                ram_gib=args.ram_gib,
                root_start_sector=args.root_start_sector,
                root_number=args.root_number,
                root_current_size_gib=args.root_current_size_gib,
            )
        except PlanPreviewError as exc:
            raise CliFailure(str(exc), exit_code=2) from exc
        if runtime.json_mode:
            runtime.output.primary(preview)
        else:
            runtime.output.primary(_render_plan(preview))
        return 0
    installer = _make_installer(args, runtime)
    try:
        plan = installer.show_plan()
    except InstallerError as exc:
        if "btrfs_plan_requires_real_geometry" in str(exc):
            # The refusal IS the answer: a btrfs root plan is built from the
            # live partition table, and no fallback table may be invented for
            # it (that was the B1 defect this refusal replaced). Reporting it
            # as "the config is invalid" would be a wrong repair instruction.
            raise CliFailure(
                f"{exc}\nRun `plan` against the host itself (without --dry-run or "
                "--disk-size) to read the resolved btrfs table.",
                exit_code=2,
            ) from exc
        try:
            disk_sectors, root_start, root_current = installer._disk_facts()
            preview = resolve_plan(
                installer.config,
                disk_size=f"{Decimal(disk_sectors * 512) / Decimal(1024 ** 3)}GiB",
                ram_bytes=installer._memory_total_bytes(),
                root_start_sector=root_start,
                root_number=installer.root_number,
                root_current_size_sectors=root_current,
            )
            detail = "Resolved disk table (GiB):\n" + format_table(preview["plan_table"])
        except PlanPreviewError as preview_error:
            detail = str(preview_error)
        except Exception as preview_error:
            detail = f"Resolved plan table unavailable: {preview_error}"
        raise CliFailure(f"{exc}\n{detail}", exit_code=2) from exc
    if runtime.json_mode:
        runtime.output.primary(plan)
    else:
        runtime.output.primary(_render_plan(plan))
    return 0


def _build_customscript(args: Any, runtime: Any) -> int:
    config = _load_config(args, runtime)
    try:
        bundle = build_customscript_bundle(
            config,
            repo_url=args.repo_url,
            repo_branch=args.repo_branch,
            bootstrap_url=args.bootstrap_url,
            controller_ssh_placeholder=args.controller_ssh_placeholder,
            repo_commit=args.repo_commit,
        )
    except (ValueError, ConfigError) as exc:
        raise CliFailure(str(exc), exit_code=2, show_help=True) from exc
    # Recipe hazard: say which branch/commit the host will run (the default is
    # `main`, which silently ran old code on a feature-branch test).
    info_lines, warning_lines = describe_fetch_source(
        args.repo_url, args.repo_branch, checkout_dir=str(Path(__file__).resolve().parent),
        repo_commit=validate_repo_commit(args.repo_commit),
    )
    for line in info_lines:
        runtime.output.info(line)
    for line in warning_lines:
        runtime.output.warn(line)
    if (config.telegram_bot_token or config.mattermost_webhook_url) and not runtime.debug_raw:
        raise CliFailure(
            "the generated bundle contains a notification secret (Telegram bot token or "
            "Mattermost webhook URL) and must not be redacted",
            exit_code=2,
            hint=(
                "write it to a protected file with umask 077, or explicitly use "
                "--debug-raw and protect stdout yourself"
            ),
        )
    runtime.output.primary_json(bundle)
    return 0


def build_cli():
    registry = CliRegistry(
        IDENTITY,
        prog=f"{PROG}.py",
        description=(
            "Prepare settings, review the host plan, run or monitor the two-stage "
            "Debian installer, build its provider-neutral cloud-init bundle, or "
            "create a private NoCloud seed ISO for hypervisor VMs."
        ),
        getting_started=(
            f"{PROG}.py wizard --output install.json",
            f"{PROG}.py plan --config install.json",
            f"{PROG}.py install --config install.json",
        ),
        logging_logger="debian_install_v2",
        expected_exceptions=DOMAIN_ERRORS,
        unexpected_exceptions="report",
    )

    configuration = _config_options()
    registry.register(
        VerbSpec(
            name="wizard",
            description="guide an operator through install settings and securely write JSON; requires Questionary from requirements-wizard.txt",
            summary_description="interactively create validated installation settings",
            group=VerbGroup.MODIFICATION.value,
            examples=(
                f"{PROG}.py wizard --output install.json",
                f"{PROG}.py wizard --output install.json --from-config previous.json",
            ),
            mutating=True,
            interactive=True,
            include_json=False,
            include_progress=False,
            options=(
                OptionSpec(
                    ("--output",),
                    "destination for the mode-0600 validated configuration",
                    group="CONFIGURATION",
                    metavar="FILE",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--from-config",),
                    "validated configuration to use as the starting point",
                    group="CONFIGURATION",
                    metavar="FILE",
                ),
            ),
            handler=_wizard,
        )
    )
    registry.register(
        VerbSpec(
            name="build-iso",
            description=(
                "interactively build a private NoCloud seed ISO containing a "
                "moving-channel installer bootstrap, persistent SSH key list, "
                "and per-host settings"
            ),
            summary_description="build a private cloud-init seed ISO for an unattended VM install",
            group=VerbGroup.MODIFICATION.value,
            examples=(f"{PROG}.py build-iso --output ./debian-vbpub.iso",),
            mutating=True,
            interactive=True,
            include_json=False,
            include_progress=False,
            options=(
                OptionSpec(
                    ("--output",),
                    "destination for the private mode-0600 NoCloud ISO",
                    group="OUTPUT",
                    metavar="FILE",
                    parser_kwargs={"required": True},
                ),
            ),
            handler=_build_iso,
        )
    )
    registry.register(
        VerbSpec(
            name="install",
            description=(
                "run stage one of a fresh Debian host installation: partition and "
                "configure the host, then schedule the reboot that starts stage two"
            ),
            summary_description="run stage one of a fresh Debian host installation",
            group=VerbGroup.MODIFICATION.value,
            examples=(
                f"{PROG}.py install --config install.json --dry-run",
                f"{PROG}.py install --config install.json --yes",
            ),
            mutating=True,
            dry_run=True,
            expensive=True,
            include_json=False,
            include_progress=False,
            options=configuration,
            handler=_install,
        )
    )
    registry.register(
        VerbSpec(
            name="resume",
            description="continue stage two after reboot from state under VBPUB_STATE_DIR (normally systemd-invoked)",
            group=VerbGroup.MODIFICATION.value,
            examples=(
                f"{PROG}.py resume --dry-run",
                f"{PROG}.py resume --yes",
            ),
            mutating=True,
            dry_run=True,
            expensive=True,
            include_json=False,
            include_progress=False,
            handler=_resume,
        )
    )
    registry.register(
        VerbSpec(
            name="status",
            description=(
                "show persisted installation status, recorded steps, and paths to "
                "recent logs"
            ),
            summary_description="show installation status",
            group=VerbGroup.EXPLORATION.value,
            examples=(
                f"{PROG}.py status --config install.json",
                f"{PROG}.py status --config install.json --json",
            ),
            include_json=True,
            include_progress=False,
            options=configuration,
            handler=_status,
        )
    )
    registry.register(
        VerbSpec(
            name="verify",
            description="run live checks for the saved disk transaction and post-install health gates; does not write state",
            group=VerbGroup.EXPLORATION.value,
            examples=(f"{PROG}.py verify --config install.json",),
            include_json=False,
            include_progress=False,
            options=configuration,
            handler=_verify,
        )
    )
    registry.register(
        VerbSpec(
            name="plan",
            description="show the target disk plan, or resolve one offline with --disk-size",
            group=VerbGroup.EXPLORATION.value,
            examples=(
                f"{PROG}.py plan --config install.json",
                f"{PROG}.py plan --config install.json --json",
                f"{PROG}.py plan --config install.json --disk-size 512GiB --ram-gib 16",
            ),
            include_json=True,
            include_progress=False,
            options=(
                *configuration,
                OptionSpec(
                    ("--disk-size",), "resolve a host-independent plan for a stated disk size",
                    group="OFFLINE PLAN", metavar="SIZE",
                ),
                OptionSpec(
                    ("--ram-gib",), "guest RAM in GiB when swap_disk_total_gb is automatic",
                    group="OFFLINE PLAN", metavar="GIB", parser_kwargs={"type": int},
                ),
                OptionSpec(
                    ("--root-start-sector",), "root partition start sector (offline plans default to 2048)",
                    group="OFFLINE PLAN", metavar="SECTOR", parser_kwargs={"type": int, "default": 2048},
                ),
                OptionSpec(
                    ("--root-number",), "root partition number (offline plans default to 1)",
                    group="OFFLINE PLAN", metavar="NUMBER", parser_kwargs={"type": int, "default": 1},
                ),
                OptionSpec(
                    ("--root-current-size-gib",), "current root size when partitioning.root is keep",
                    group="OFFLINE PLAN", metavar="GIB", parser_kwargs={"type": int},
                ),
            ),
            handler=_plan,
        )
    )
    registry.register(
        VerbSpec(
            name="disable-stage2",
            description="disable the automatic stage-two service and mark it complete",
            group=VerbGroup.MAINTENANCE.value,
            examples=(
                f"{PROG}.py disable-stage2 --config install.json",
                f"{PROG}.py disable-stage2 --config install.json --yes",
            ),
            mutating=True,
            dry_run=True,
            include_json=False,
            include_progress=False,
            options=configuration,
            handler=_disable_stage2,
        )
    )
    registry.register(
        VerbSpec(
            name="build-customscript",
            description="render validated settings and a provider-neutral cloud-init bootstrap command as JSON",
            group=VerbGroup.EXPLORATION.value,
            examples=(
                f"{PROG}.py build-customscript --config install.json --controller-ssh-placeholder",
                f"umask 077 && {PROG}.py build-customscript --config install.json --debug-raw > bundle.json",
            ),
            include_json=False,
            include_progress=False,
            options=(
                *configuration,
                OptionSpec(
                    ("--repo-url",),
                    "repository containing bootstrap-remote.py",
                    group="BOOTSTRAP SOURCE",
                    metavar="URL",
                    parser_kwargs={"default": "https://github.com/volkb79-2/vbpub"},
                ),
                OptionSpec(
                    ("--repo-branch",),
                    "branch fetched by bootstrap-remote.py",
                    group="BOOTSTRAP SOURCE",
                    metavar="BRANCH",
                    parser_kwargs={"default": "main"},
                ),
                OptionSpec(
                    ("--repo-commit",),
                    "full commit SHA the host must run instead of the moving branch head",
                    group="BOOTSTRAP SOURCE",
                    metavar="SHA",
                ),
                OptionSpec(
                    ("--bootstrap-url",),
                    "explicit bootstrap-remote.py URL (required for a custom repository)",
                    group="BOOTSTRAP SOURCE",
                    metavar="URL",
                ),
                OptionSpec(
                    ("--controller-ssh-placeholder",),
                    "emit {{CONTROLLER_SSH_PUBKEY}} for a provider to replace at install time",
                    group="SSH KEY INTEGRATION",
                    parser_kwargs={"action": "store_true"},
                ),
            ),
            handler=_build_customscript,
        )
    )
    return registry.build()


def main(argv: list[str] | None = None) -> int:
    return build_cli().run(argv=argv)


if __name__ == "__main__":
    raise SystemExit(main())
