#!/usr/bin/env python3
"""CIU v2 engine — S8.3 integration pipeline.

This module is the cutover (packet P9): it wires the already-landed v2
building blocks into the 17-step pipeline mandated by SPEC §S8.3.

Step → module map (S8.3):
   1 load env ............ workspace_env.bootstrap_workspace_env (S2)
   2 render global chain . config_model.render_global_chain (S3.3)
   3 render stack ........ config_model.render_stack (S3.1/S3.4)
   4 merge ............... config_model.deep_merge (S3.3)
   5 validate ............ config_model.validate_stack_shape + secrets.discover
                           + secrets.find_misplaced + gitignore + fqdn/certs (S11)
   6 reset ............... reset_service (S6.4) — optional
   7 auto-generate ....... auto_generate_values (S3.9)
   8 hostdirs ............ create_hostdirs (S6) + DooD preflight (S1.5)
   9 pre_secrets hooks ... hooks_runner.run_hooks (S9 / S8.3)
  10 secrets ............. materialize.materialize + providers.* (S4)
  11 pre_compose hooks ... hooks_runner.run_hooks
  12 configfiles ......... composefile.render_configfiles (S5)
  13 render compose ...... composefile.guard_config + render_compose (S4.21)
  14 leak scan ........... composefile.leak_scan + validate_consumption (S4.20/S4.22)
  15 overlay ............. composefile.generate_overlay (S4.17/S8.1)
  16 compose up .......... composefile.compose_* + procutil.run_cmd (S8.1)
  17 post_compose hooks .. hooks_runner.run_hooks

Most v1 logic (template rendering, secret resolution, hook loading, vault I/O,
flatten/env-build, registry auth, cert validation) has been DELETED here and now
lives in the dedicated modules listed above (see SPEC Appendix A / C).

P10 removed the last two transitional shims (``render_global_config_chain`` /
``render_stack_config``): the v2 ``deploy.py`` and tests call
``config_model.render_global_chain`` / ``config_model.render_stack`` directly,
and ``render_utils.py`` is deleted.
"""

from __future__ import annotations

from .cli_utils import CiuArgumentParser, build_up_action_parent

import argparse
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from cli_extended import procio

from . import config_model
from . import composefile
from . import governance
from . import hooks_runner
from . import hosts
from . import image_isolation
from . import mode_record
from . import procutil
from . import selection_record
from . import worktree
from .deploy_pkg import health as _health
from .config_constants import (
    CIU_COMPOSE_OUTPUT,
    CIU_COMPOSE_TEMPLATE,
    GLOBAL_CONFIG_DEFAULTS,
    GLOBAL_CONFIG_RENDERED,
    MACHINE_DIR,
    OVERLAY_NAME,
    RENDERED_SUBDIR,
    SECRETS_SUBDIR,
    SHIPPED_COMPOSE,
    STACK_CONFIG_RENDERED,
)
from .cli_utils import get_cli_version
from .paths import to_physical_path
from .secrets import directives as secret_directives
from .secrets import materialize as secret_materialize
from .secrets.providers import VaultError, VaultKV2, resolve_vault_token, vault_addr_from_config
from .workspace_env import (  # P8 contract — relied on exactly, never edited here.
    REQUIRED_KEYS_CORE,
    WorkspaceEnvError,
    bootstrap_env_init,
    bootstrap_workspace_env,
    enforce_standalone_root,
    ensure_workspace_network,
    refuse_offline_gid,
    generated_facts_path,
    read_generated_facts,
    resolve_env_root,
    validate_required_certs,
    verify_workspace_runtime_network,
)

# Global logger instance (configured after parsing config).
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreparedStack:
    """The rendered inputs shared by ``ciu up`` and stack-scoped one-shots."""

    working_dir: Path
    repo_root: Path
    project: str
    file_args: list[str]
    compose_env: dict[str, str]
    rendered_compose: str
    ownership_path: Path | None
    config: dict[str, Any]
    secret_values: frozenset[str] = field(repr=False, compare=False)


# ===========================================================================
# A. KEPT helpers (ported, mostly unchanged)
# ===========================================================================


def check_runtime_dependencies() -> None:
    """Validate that required runtime dependencies are installed."""
    if os.getenv("SKIP_DEPENDENCY_CHECK") == "1":
        return

    print("[INFO] Validating runtime dependencies...", flush=True)
    missing_deps: list[tuple[str, str, str]] = []
    warnings: list[tuple[str, str, str, str]] = []

    try:
        import tomllib  # noqa: F401
        import pathlib  # noqa: F401
        import subprocess as _sp  # noqa: F401
        import json as _json  # noqa: F401
        import hashlib as _hl  # noqa: F401
    except ImportError as e:
        missing_deps.append(
            ("python-stdlib", f"Python standard library ({e.name})", "Upgrade Python to 3.11+")
        )

    try:
        # timeout 30s (not 5s): on slow/contended storage the docker CLI can be
        # slow to cold-load; a tight timeout produces false "missing dependency"
        # failures. Set SKIP_DEPENDENCY_CHECK=1 to bypass entirely.
        result = procutil.run_cmd(["docker", "--version"], timeout=30, check=False)
        if result.returncode != 0:
            missing_deps.append(("docker", "Docker Engine", "https://docs.docker.com/engine/install/"))
    except (FileNotFoundError, subprocess.TimeoutExpired):
        missing_deps.append(("docker", "Docker Engine", "https://docs.docker.com/engine/install/"))

    try:
        # timeout 30s (not 5s): the compose v2 plugin is a ~60MB binary; on slow
        # storage a cold load under I/O contention can exceed a tight timeout and
        # be misreported as missing. SKIP_DEPENDENCY_CHECK=1 bypasses this.
        result = procutil.run_cmd(["docker", "compose", "version"], timeout=30, check=False)
        if result.returncode != 0:
            missing_deps.append(("docker compose", "Docker Compose v2", "https://docs.docker.com/compose/install/"))
    except (FileNotFoundError, subprocess.TimeoutExpired):
        missing_deps.append(("docker compose", "Docker Compose v2", "https://docs.docker.com/compose/install/"))

    # hvac (Vault client) — OPTIONAL note only. v2 uses urllib, not hvac, so
    # this is informational; the directive names that referenced it are gone.
    try:
        import hvac  # noqa: F401
    except ImportError:
        warnings.append(
            ("hvac", "Vault client library", "pip install hvac",
             "Optional; CIU v2 talks to Vault over urllib and does not require it"),
        )

    try:
        import jinja2  # noqa: F401
    except ImportError:
        missing_deps.append(("jinja2", "Jinja2 template engine", "pip install jinja2"))

    try:
        import tomli_w  # noqa: F401
    except ImportError:
        missing_deps.append(("tomli_w", "TOML writer library", "pip install tomli_w"))

    try:
        import yaml  # noqa: F401
    except ImportError:
        missing_deps.append(("pyyaml", "PyYAML (overlay generation)", "pip install pyyaml"))

    if missing_deps:
        print("[ERROR] Missing required dependencies:", flush=True)
        for cmd, name, install_info in missing_deps:
            print(f"  [X] {name} ({cmd})", flush=True)
            print(f"     Install: {install_info}", flush=True)
        print("\n[ERROR] Cannot continue without required dependencies", flush=True)
        raise DependencyError("missing required runtime dependencies")

    if warnings:
        print("[WARN] Optional dependencies missing:", flush=True)
        for cmd, name, install_cmd, note in warnings:
            print(f"  [!] {name} ({cmd})", flush=True)
            print(f"     Install: {install_cmd}", flush=True)
            print(f"     Note: {note}", flush=True)
        print("", flush=True)


def configure_logging(log_level: str = "INFO") -> None:
    """Configure the logging module with the specified level."""
    level_map = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARNING": logging.WARNING,
        "ERROR": logging.ERROR,
    }
    level = level_map.get(log_level.upper(), logging.INFO)
    logging.basicConfig(level=level, format="[%(levelname)s] %(message)s", force=True)
    logger.setLevel(level)
    logger.info(f"Logging configured: {log_level.upper()}")


def _git_hash_at(repo_root: Path | None) -> str:
    """Return a checkout's short commit id with its dirty marker."""
    try:
        cwd = str(Path(repo_root).resolve()) if repo_root is not None else None
        result = procutil.run_cmd(
            ["git", "rev-parse", "--short=8", "HEAD"], check=True, cwd=cwd
        )
        git_hash = result.stdout.strip()
        result = procutil.run_cmd(
            ["git", "status", "--porcelain"], check=True, cwd=cwd
        )
        is_dirty = len(result.stdout.strip()) > 0
        return f"{git_hash}{'-dirty' if is_dirty else ''}"
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "dev"


def get_git_hash() -> str:
    """Return the current git commit hash (short, 8 chars), with -dirty suffix."""
    return _git_hash_at(None)


IMAGE_REVISION_LABEL = "org.opencontainers.image.revision"


def bake_revision_args() -> list[str]:
    """``docker buildx bake --set`` args stamping the source revision onto every
    baked image.

    WHY: without it, a running container cannot be traced back to the commit it
    was built from, so any live/e2e/integration result is evidence about an
    UNKNOWN artifact — the result reads as a fact about the code when it is
    really a fact about whatever image happened to be deployed. Stamping is the
    cheap half; a deploy- or test-time check comparing this label against the
    commit under test is the half that makes it enforceable (see
    docs/DESIGN-NOTES.md D7, "a provenance precondition").

    ``get_git_hash()`` already appends ``-dirty`` for an unclean tree, and that
    suffix is the load-bearing part: a dirty build must never claim a clean
    commit, or the label becomes a more convincing version of the same lie.

    Returns ``[]`` when the revision is unknown (``"dev"`` — no git, or git
    unavailable), so a non-git checkout bakes exactly as before. Stamping
    ``revision=dev`` would be worse than stamping nothing: it looks like an
    answer.
    """
    rev = get_git_hash()
    if rev == "dev":
        return []
    return ["--set", f"*.labels.{IMAGE_REVISION_LABEL}={rev}"]


def get_timestamp() -> str:
    """Return the current timestamp in ISO 8601 format (UTC)."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def auto_generate_values(config: dict, *, repo_root: Path | None = None) -> dict:
    """S3.9 — compute build metadata and expose UID/GID to templates.

    B7 fix: ``container_gid if container_gid is not None and container_gid != ''
    else docker_gid`` — GID 0 is valid (falsy-safe, never truthiness).
    """
    config.setdefault("auto_generated", {})
    config["auto_generated"]["build_version"] = (
        _git_hash_at(repo_root) if repo_root is not None else get_git_hash()
    )
    config["auto_generated"]["build_time"] = get_timestamp()

    deploy_shared = config.get("deploy", {}).get("env", {}).get("shared", {})
    container_uid = deploy_shared.get("CONTAINER_UID")
    container_gid = deploy_shared.get("CONTAINER_GID")
    docker_gid = deploy_shared.get("DOCKER_GID")

    # B7 / S2.5: 0 is valid; only None / "" mean unset.
    def _unset(v: Any) -> bool:
        return v is None or v == ""

    if _unset(container_uid) or _unset(docker_gid):
        raise ValueError(
            "[ERROR] Missing required deploy.env.shared values for hostdir "
            "ownership. Ensure this checkout's generated records carry "
            "CONTAINER_UID and DOCKER_GID: run `ciu env generate` here. "
            "DOCKER_GID is DERIVED from the Docker endpoint (`DOCKER_HOST` when "
            "it is a unix:// URI, else /var/run/docker.sock, else "
            "/var/run/docker-host.sock; CIU-160) — it is never an exported input, "
            "and a root that only renders declares `[ciu] offline = true`."
        )

    config["auto_generated"]["uid"] = container_uid
    config["auto_generated"]["gid"] = (
        container_gid if (container_gid is not None and container_gid != "") else docker_gid
    )
    config["auto_generated"]["docker_gid"] = docker_gid
    return config


# ===========================================================================
# Exit-code exception taxonomy (S10.3)
#   WorkspaceEnvError / DependencyError / DooDPreflightError → 3
#   ValueError (validation, [S...]) / argparse                → 2
#   SecretLeakError / VaultError / compose / hook failure     → 1
# ===========================================================================


class DependencyError(RuntimeError):
    """Missing runtime dependency (exit 3)."""


class DooDPreflightError(RuntimeError):
    """PHYSICAL_REPO_ROOT not reachable by the docker daemon (S1.5, exit 3)."""


class ComposeError(RuntimeError):
    """docker compose up failed (exit 1)."""


# ===========================================================================
# CLI parsing (S10.1)
# ===========================================================================


def _invocation_path(raw: str) -> Path:
    """A PATH argument that resolves against the INVOCATION's cwd, ONCE (S1.1).

    CIU-228: how a RELATIVE ``--dir`` resolves was undefined. It resolves against
    the cwd — like every other path argument — and it resolves HERE, at parse
    time, so no later reader can measure the same relative spelling against a
    different cwd (``main_execution`` chdirs into the stack, and a re-resolved
    ``--dir`` would name ``<stack>/<stack>``). It is never joined with
    ``--root-folder``: that flag selects the root, it is not a base for the stack
    path.
    """
    return Path(raw).resolve()


def build_argument_parser() -> CiuArgumentParser:
    """Build the parser for the single-stack ``ciu up --dir`` surface."""
    parser = CiuArgumentParser(
        description=f"CIU {get_cli_version()}: TOML-based Docker Compose orchestration",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[build_up_action_parent()],
        epilog="""
Examples:
  # Start service in current directory
  %(prog)s

  # Start service in a specific directory
  %(prog)s -d /srv/postgres

  # Dry run with context printing (debugging)
  %(prog)s --dry-run --print-context

  # Reset service to fresh state, also deleting secret files
  %(prog)s --reset --secrets -y

  # Secret lifecycle
  %(prog)s secrets list -d /srv/postgres
  %(prog)s secrets reset --name redis_password -y
""",
    )

    parser.add_argument("-d", "--dir", type=_invocation_path, default=Path.cwd(), metavar="PATH",
                        help="Working directory containing service files (default: current directory)")
    parser.add_argument("-f", "--file", type=str, default=CIU_COMPOSE_TEMPLATE, metavar="NAME",
                        help=f"Compose template name (default: {CIU_COMPOSE_TEMPLATE})")
    parser.add_argument("--mode", type=str, default=None, metavar="NAME",
                        help="Render the named mode this root declares in "
                             "[deploy.modes.<name>] (CIU-249): its override "
                             "template(s) merge over the base render as real "
                             "Compose overlays. No flag renders the root's "
                             "declared [deploy] default_mode")
    parser.add_argument("--dry-run", action="store_true",
                        help="Run everything except docker compose up (S8.3)")
    parser.add_argument("--print-context", action="store_true",
                        help="Print merged configuration as JSON with secrets redacted (S4.23)")
    parser.add_argument("--render-toml", action="store_true",
                        help="Render ciu.toml from templates and stop (S8.3 step 3)")
    parser.add_argument("--root-folder", dest="define_root", type=Path, default=None, metavar="PATH",
                        help="Override repository root directory (no parent walking)")
    parser.add_argument("--skip-hostdir-check", action="store_true",
                        help="Skip hostdir creation/validation (cleanup mode)")
    parser.add_argument("--skip-hooks", action="store_true",
                        help="Skip pre_secrets/pre_compose/post_compose hooks (cleanup mode)")
    parser.add_argument("--skip-secrets", action="store_true",
                        help="Skip secret materialization and overlay generation (cleanup mode)")

    network_group = parser.add_mutually_exclusive_group()
    network_group.add_argument("--auto-connect-network", dest="auto_connect_network",
                               action="store_true", default=None,
                               help="Auto-connect devcontainer to DOCKER_NETWORK_INTERNAL (override config)")
    network_group.add_argument("--no-auto-connect-network", dest="auto_connect_network",
                               action="store_false", default=None,
                               help="Disable devcontainer network auto-connect (override config)")

    parser.add_argument("--generate-env", action="store_true",
                        help="Generate ciu.env with autodetected values (S2.8 bootstrap)")
    parser.add_argument("--online", action="store_true",
                        help="Derive a real Docker identity even though this root "
                             "declares `[ciu] offline = true` (CIU-248 host lane)")
    parser.add_argument("--version", action="version", version=f"ciu {get_cli_version()}")
    parser.add_argument("--update-cert-permission", action="store_true",
                        help="Update Let's Encrypt cert permissions (requires root)")
    parser.add_argument("-y", "--yes", action="store_true",
                        help="Non-interactive mode (auto-confirm all prompts)")
    parser.add_argument("--reset", action="store_true",
                        help="Clean service to fresh state (containers, volumes, rendered configs)")
    parser.add_argument("--secrets", action="store_true",
                        help="With --reset: also delete the stack's secret store files (S4.25)")
    parser.add_argument("--shipped", action="store_true",
                        help=f"Run a maintainer's pre-shipped {SHIPPED_COMPOSE} through CIU "
                             f"(env+network+DooD preflight, no secrets/overlay; S8.5). "
                             f"Override the file with -f.")

    return parser


def parse_arguments(argv: Optional[list] = None) -> argparse.Namespace:
    """Parse command-line arguments for ``ciu`` (the non-subcommand surface)."""
    return build_argument_parser().parse_args(argv)


def _build_secrets_subparser() -> argparse.ArgumentParser:
    """Argparse for the ``ciu secrets list|reset`` subcommand (S4.25)."""
    parser = CiuArgumentParser(prog="ciu secrets",
                                     description="CIU secret lifecycle commands (S4.25)")
    parser.add_argument("action", choices=["list", "reset"], help="list or reset secret store files")
    parser.add_argument("-d", "--dir", type=_invocation_path, default=Path.cwd(), metavar="PATH",
                        help="Stack directory (default: current directory)")
    parser.add_argument("--root-folder", dest="define_root", type=Path, default=None, metavar="PATH",
                        help="Override repository root directory")
    parser.add_argument("--name", type=str, default=None, metavar="NAME",
                        help="Limit the action to a single secret name (reset only)")
    parser.add_argument("-y", "--yes", action="store_true",
                        help="Skip the reset confirmation prompt")
    return parser


# ===========================================================================
# C. HOSTDIRS v2 (S6)
# ===========================================================================


def _hostdir_needs_privileged_ownership(uid: int, gid: int) -> bool:
    """Would applying ``uid:gid`` to a hostdir THIS run creates need S6.5?

    CIU-227 derives the answer from the process identity it actually has: a
    non-root process can only chown a directory it created to its OWN uid and to
    a group it belongs to, so any other target makes the direct
    ``os.chown`` raise ``PermissionError`` and the helper container follow. Root
    never needs the helper. This is a derivation, never a default: the point is
    that the helper's own preconditions can be checked BEFORE the first hostdir
    exists, instead of discovering them after one has been created.
    """
    if os.geteuid() == 0:
        return False
    return uid != os.geteuid() or gid not in {os.getegid(), *os.getgroups()}


def privileged_fs_op(physical_path: Path, op: str, *args: str) -> None:
    """Run a chown/chmod inside a one-shot ``alpine`` helper container (S6.5).

    The daemon has root even when the operator does not, so a PermissionError
    on a direct os.chown/os.chmod is recovered by mounting the physical path
    into alpine and running the same operation there. Module-level so tests can
    monkeypatch it.

    *op* is ``"chown"`` or ``"chmod"``; *args* are the tool arguments preceding
    the mounted ``/t`` target (e.g. ``"0:994"`` or ``"775"``).
    """
    parent = _root_helper_cgroup_parent()
    procutil.docker(
        [
            "run", "--rm", "--cgroup-parent", parent,
            "-v", f"{physical_path}:/t", "alpine", op, *args, "/t",
        ],
        check=True,
    )


_ROOT_HELPER_SLICE_REMEDY = (
    "name a LOADED systemd slice unit, for example 'dev-interactive.slice'; "
    "find one with `systemctl list-units --type=slice` and export "
    "CGROUP_PARENT_DEV_INTERACTIVE=<that .slice unit name>"
)


def _root_helper_cgroup_parent() -> str:
    """Require the configured interactive tier and prove its slice is loaded.

    CIU-230: there is deliberately NO fallback slice name — a hard-coded (or
    guessed) slice would place the one-shot root helper outside the tier the
    host actually governs, which is exactly the implicit-default class the estate
    forbids, and neither the host nor the stack config identifies the
    *interactive* tier. The refusals therefore carry the remedy: the variable
    name, the expected value shape (a LOADED ``.slice`` unit name) and the
    command that lists candidates.
    """
    parent = os.environ.get("CGROUP_PARENT_DEV_INTERACTIVE")
    if not parent:
        raise RuntimeError(
            "CGROUP_PARENT_DEV_INTERACTIVE is required for the S6.5 root helper: "
            + _ROOT_HELPER_SLICE_REMEDY
        )
    if not parent.endswith(".slice") or "/" in parent or any(c.isspace() for c in parent):
        raise RuntimeError(
            f"CGROUP_PARENT_DEV_INTERACTIVE is not a slice unit name: {parent!r}; "
            + _ROOT_HELPER_SLICE_REMEDY
        )
    loaded, note = governance.check_slice_unit(parent)
    if loaded is None and governance.slice_probe_unavailable():
        # CIU-181 (CIU-164): ONLY an environmental inconclusive probe (no systemctl,
        # systemd not PID 1 as in a devcontainer) degrades as its own note says:
        # warn, skip the slice check, still run the helper. A "not loaded" result
        # AND a probe that failed on a real systemd host (timeout, OSError) refuse.
        print(
            f"[WARN] S6.5 root helper cgroup parent {parent!r} not verified: {note}",
            file=sys.stderr, flush=True,
        )
    elif loaded is not True:
        raise RuntimeError(
            f"S6.5 root helper cgroup parent {parent!r} is not verified loaded: "
            f"{note}; " + _ROOT_HELPER_SLICE_REMEDY
        )
    return parent


def _docker_version_tuple(value: str) -> tuple[int, int, int] | None:
    match = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$", value.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.groups())


def _require_bind_recursive_support() -> None:
    """Require a Docker CLI and Engine that support non-recursive bind mounts."""
    try:
        result = procutil.docker(
            ["version", "--format", "{{.Client.Version}}|{{.Server.Version}}"],
            check=False,
        )
    except Exception as exc:
        raise RuntimeError(
            f"could not determine Docker CLI and Engine versions: {exc}"
        ) from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "no version output").strip()
        raise RuntimeError(
            f"could not determine Docker CLI and Engine versions: {detail}"
        )
    versions = result.stdout.strip().split("|")
    if len(versions) != 2:
        raise RuntimeError(
            f"could not determine Docker CLI and Engine versions: {result.stdout!r}"
        )
    for label, value in zip(("CLI", "Engine"), versions, strict=True):
        parsed = _docker_version_tuple(value)
        if parsed is None:
            raise RuntimeError(
                f"could not determine Docker {label} version from {value!r}"
            )
        if parsed < (25, 0, 0):
            raise RuntimeError(
                f"Docker {label} version {value} is too old for safe worktree retry; "
                "Docker CLI and Engine 25.0.0 or newer are required"
            )


def _privileged_rmtree_script() -> str:
    """Return the helper guard; kept in one string so tests exercise the same shell."""
    return (
        "set -eu; target=$1; expected_target=$2; expected_parent=$3; mountinfo=$4; "
        "if [ ! -r \"$mountinfo\" ]; then "
        "echo \"refusing unreadable mountinfo: $mountinfo\" >&2; exit 45; fi; "
        "mount_below=$(awk '$5 ~ /^\\/t\\// { print $5; exit }' \"$mountinfo\") "
        "|| { echo \"could not inspect mountinfo: $mountinfo\" >&2; exit 45; }; "
        "if [ -n \"$mount_below\" ]; then "
        "echo \"refusing nested mount below /t: $mount_below\" >&2; exit 44; fi; "
        "if [ ! -e \"$target\" ] && [ ! -L \"$target\" ]; then "
        "echo \"refusing absent bind target: $target\" >&2; exit 42; fi; "
        "if [ \"$(stat -c '%d:%i' /t)\" != \"$expected_parent\" ] || "
        "[ \"$(stat -c '%d:%i' \"$target\")\" != \"$expected_target\" ]; then "
        "echo \"S6.5 target or parent identity mismatch\" >&2; exit 43; fi; "
        "exec rm -rf -- \"$target\""
    )


def _identity_text(identity: tuple[int, int], label: str) -> str:
    if (
        not isinstance(identity, tuple)
        or len(identity) != 2
        or any(not isinstance(value, int) or value < 0 for value in identity)
    ):
        raise RuntimeError(f"S6.5 root helper requires a valid {label} device:inode")
    return f"{identity[0]}:{identity[1]}"


def privileged_rmtree(
    physical_path: Path,
    *,
    target_identity: tuple[int, int],
    parent_identity: tuple[int, int],
) -> None:
    """Remove a directory tree (including itself) via a root helper container (S6.5).

    The deletion mirror of :func:`privileged_fs_op`. ``--reset`` (S6.4) must wipe
    hostdirs that hold image-UID-owned data — postgres uid 999, pgAdmin 5050 and
    friends provisioned per S6.7 Pattern (a) — but the unprivileged operator
    cannot recurse the ``0700`` subtrees those entrypoints create, so a host-side
    ``shutil.rmtree`` dies on ``Permission denied``. The daemon is root, so we
    mount the target's PARENT and ``rm -rf`` the named child: the directory and
    all of its contents go regardless of owner. Module-level so tests can
    monkeypatch it.
    """
    if not physical_path.is_absolute() or physical_path.name in {"", ".", ".."}:
        raise RuntimeError(
            f"S6.5 root helper requires one absolute child path, got {physical_path}"
        )
    parent_path = physical_path.parent
    # Docker's legacy -v syntax silently creates a missing bind source as an
    # empty directory. `--mount` fails if the daemon-side parent is absent;
    # the in-container existence guard then refuses a missing leaf as well.
    if "," in str(parent_path):
        raise RuntimeError(
            "S6.5 root helper cannot safely bind a parent path containing ','"
        )
    target_identity_text = _identity_text(target_identity, "target")
    parent_identity_text = _identity_text(parent_identity, "parent")
    parent = _root_helper_cgroup_parent()
    _require_bind_recursive_support()
    leaf = f"/t/{physical_path.name}"
    try:
        procutil.docker(
            [
                "run", "--rm", "--cgroup-parent", parent,
                "--mount", (
                    f"type=bind,src={parent_path},dst=/t,bind-recursive=disabled"
                ),
                "alpine", "sh", "-c", _privileged_rmtree_script(), "ciu-rmtree",
                leaf, target_identity_text, parent_identity_text,
                "/proc/self/mountinfo",
            ],
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        if exc.returncode == 43:
            detail = (exc.stderr or exc.output or "").strip()
            raise RuntimeError(
                "S6.5 helper refused because the target or parent identity changed "
                f"(exit 43){': ' + detail if detail else ''}"
            ) from exc
        if exc.returncode == 44:
            detail = (exc.stderr or exc.output or "").strip()
            raise RuntimeError(
                "S6.5 helper refused a nested mount below the checkout target "
                f"(exit 44){': ' + detail if detail else ''}"
            ) from exc
        if exc.returncode == 42:
            detail = (exc.stderr or exc.output or "").strip()
            raise RuntimeError(
                "S6.5 helper refused because the bind target is absent "
                f"(exit 42){': ' + detail if detail else ''}"
            ) from exc
        if exc.returncode == 45:
            detail = (exc.stderr or exc.output or "").strip()
            raise RuntimeError(
                "S6.5 helper refused because mount information could not be read "
                f"(exit 45){': ' + detail if detail else ''}"
            ) from exc
        raise


def _tree_owned_by_caller(root: Path) -> bool:
    """True when *root* and every entry below it is owned by the calling uid."""
    uid = os.getuid()
    try:
        if root.lstat().st_uid != uid:
            return False
        for current, dirs, files in os.walk(root, followlinks=False):
            for name in (*dirs, *files):
                if os.lstat(os.path.join(current, name)).st_uid != uid:
                    return False
    except OSError:
        return False
    return True


def _make_tree_writable(root: Path) -> None:
    """Add owner rwx to directories and owner w to files below *root* (CIU-181).

    Read-only (0444/0555) entries otherwise block ``rmtree``. Only entries the
    caller owns are touched; symlinks are never followed (a symlinked *root* is
    left alone), regular files with other hard links are skipped because the
    inode is shared with paths outside the tree, and the root itself is repaired
    first so a 0500/0000 root can be listed.
    """
    uid = os.getuid()
    try:
        root_info = os.lstat(root)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(root_info.st_mode) or not stat.S_ISDIR(root_info.st_mode):
        return
    if root_info.st_uid == uid and root_info.st_mode & 0o700 != 0o700:
        os.chmod(root, root_info.st_mode | 0o700)
    for current, dirs, files in os.walk(root, followlinks=False):
        for name in (*dirs, *files):
            path = os.path.join(current, name)
            try:
                info = os.lstat(path)
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(info.st_mode) or info.st_uid != uid:
                continue
            if not stat.S_ISDIR(info.st_mode) and info.st_nlink > 1:
                continue
            extra = 0o700 if stat.S_ISDIR(info.st_mode) else 0o200
            if info.st_mode & extra != extra:
                os.chmod(path, info.st_mode | extra)


def _rmtree_with_fallback(vol_dir: Path, *, repo_root: Optional[Path]) -> None:
    """Remove *vol_dir*, routing through the S6.5 root helper whenever DooD applies (CIU-9).

    Resolve the physical path (S1.4) FIRST. In a DooD context
    (``to_physical_path(vol_dir) != vol_dir`` — S1.4/S1.9) the operator's local
    filesystem view of ``vol_dir`` is not necessarily the same directory the
    Docker daemon actually bind-mounted; a local ``shutil.rmtree`` success on
    the logical path proves nothing about the physical path's state (it can
    silently no-op the removal the daemon-visible volume needed). So in DooD,
    removal ALWAYS goes through :func:`privileged_rmtree` against the physical
    path, unconditionally — the local attempt is skipped entirely, not just
    used as an optimistic first try.

    On a native host (S1.9, logical == physical) a local ``shutil.rmtree``
    accurately reflects daemon-visible state, so it is used directly; a
    ``PermissionError`` there (image-UID-owned data — postgres 999, pgAdmin
    5050, S6.7 Pattern (a)) still falls back to the same root helper. A
    partial rmtree (some entries removed before hitting an image-owned
    ``0700`` subdir) is fine — the helper's ``rm -rf`` cleans whatever
    remains.
    """
    try:
        target_info = vol_dir.lstat()
        parent_info = vol_dir.parent.stat()
    except OSError as exc:
        raise RuntimeError(
            f"cannot verify S6.5 target identity for {vol_dir}: {exc}"
        ) from exc
    identities = {
        "target_identity": (target_info.st_dev, target_info.st_ino),
        "parent_identity": (parent_info.st_dev, parent_info.st_ino),
    }
    try:
        physical = to_physical_path(vol_dir, repo_root=repo_root)
    except ValueError:
        # No DooD context resolvable (REPO_ROOT/PHYSICAL_REPO_ROOT unset) —
        # treat as native host: logical is all we have.
        physical = vol_dir

    if physical != vol_dir:
        # DooD: the daemon's view differs from ours. Route through the root
        # helper unconditionally (S6.5) — never attempt the local rmtree.
        print(
            f"[INFO]     DooD context ({vol_dir} -> {physical}); "
            "removing via root helper container (S6.5)",
            flush=True,
        )
        privileged_rmtree(physical, **identities)
        return

    # Native host (S1.9): logical == physical, so a local rmtree is trustworthy.
    if _tree_owned_by_caller(vol_dir):
        _make_tree_writable(vol_dir)
    try:
        shutil.rmtree(vol_dir)
        return
    except PermissionError:
        pass
    print(
        f"[INFO]     Operator lacks privilege over {vol_dir}; "
        "removing via root helper container (S6.5)",
        flush=True,
    )
    privileged_rmtree(physical, **identities)


def _require_no_compose_project_containers(
    project: str, down_stderr: str | None, stack_dir: Path,
) -> None:
    """Refuse host-data cleanup unless Docker proves the exact project is empty.

    ``docker compose down`` can fail while one of its containers is still
    using a host-mounted ``vol-*`` directory. A failed teardown is safe to
    continue past only when a separate, exact project-label query succeeds and
    returns no containers. Inspection errors and any remaining container keep
    the host directories and rendered configuration in place for recovery.
    """
    preserved = (
        f"Preserving host volume directories and rendered configuration under {stack_dir}."
    )
    command = [
        "docker", "ps", "-a", "--no-trunc",
        "--filter", f"label=com.docker.compose.project={project}",
        "--format", "{{.ID}}",
    ]
    try:
        result = procutil.run_cmd(command, check=False)
    except OSError as exc:
        raise RuntimeError(
            f"[CIU-137] docker compose down failed for project {project!r} "
            f"({down_stderr or 'no diagnostic'}); cannot inspect whether its "
            f"containers remain ({exc}). {preserved}"
        ) from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "no diagnostic").strip()
        raise RuntimeError(
            f"[CIU-137] docker compose down failed for project {project!r} "
            f"({down_stderr or 'no diagnostic'}); exact-project container "
            f"inspection also failed (exit {result.returncode}: {detail}). "
            f"{preserved}"
        )
    container_ids = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
    if container_ids:
        raise RuntimeError(
            f"[CIU-137] docker compose down failed for project {project!r} "
            f"({down_stderr or 'no diagnostic'}); containers remain: "
            f"{', '.join(container_ids)}. {preserved}"
        )
    print(
        f"[INFO]   No containers remain for compose project {project!r}; "
        "continuing reset.",
        flush=True,
    )


def _chown_with_fallback(
    path: Path, uid: int, gid: int, *, physical_path: Path, chown_fn: Optional[Callable]
) -> None:
    """os.chown; on PermissionError fall back to the helper container (S6.5)."""
    if chown_fn is not None:
        chown_fn(path, uid, gid)
        return
    try:
        os.chown(path, uid, gid)
    except PermissionError:
        privileged_fs_op(physical_path, "chown", f"{uid}:{gid}")


def _chmod_with_fallback(path: Path, mode: int, *, physical_path: Path) -> None:
    """os.chmod; on PermissionError fall back to the helper container (S6.5).

    Unlike :func:`_chown_with_fallback`, chmod has no test-seam override: mode is
    always applied via ``os.chmod`` (which succeeds on real test temp dirs) and
    only escalates to the privileged helper on a genuine PermissionError.
    """
    try:
        os.chmod(path, mode)
    except PermissionError:
        privileged_fs_op(physical_path, "chmod", format(mode, "o"))


def create_hostdirs(
    config: dict,
    stack_dir: Path,
    *,
    repo_root: Path,
    physical_root: Optional[Path] = None,
    chown_fn: Optional[Callable] = None,
    plan_only: bool = False,
) -> dict:
    """Create & own hostdirs per S6; rewrite each value to its absolute physical path.

    Walks every ``[<root>...hostdir]`` table (S6.1). Each value is either a
    string ("" → auto ``<stack>/vol-<service.name>-<purpose>``; non-empty path
    used as given, absolute allowed) or an inline table
    ``{path?, uid?, gid?, mode?, seed?}`` overriding the S6.3 defaults per dir.

    After creation the value is rewritten to the **absolute physical path**
    (S6.2) so templates emit it directly. Directories are created mode 0775,
    owner ``CONTAINER_UID:DOCKER_GID`` (S6.3; falsy-safe ints — 0 valid).
    Pre-existing dirs with compatible ownership pass; incompatible aborts
    listing the observed owner/group/mode. Ownership ops degrade to a one-shot
    helper container on PermissionError (S6.5). ``seed`` copies a tree on FIRST
    creation only (S6.6).

    *chown_fn* (test seam) replaces the direct+fallback ownership applier; when
    given it is called as ``chown_fn(path, uid, gid)`` and may raise to simulate
    failures.

    *plan_only* (CIU-227) resolves and validates every declaration — the S6.1
    shape rules, the S6.3 non-directory and incompatible-ownership refusals, the
    S6.6 seed presence, the helper's own preconditions — and rewrites each value
    to its absolute physical path (S6.2), creating, seeding and chowning NOTHING.
    ``--dry-run`` uses it: a dry run reports what a real run would refuse without
    leaving a hostdir the NEXT run would trip over. Both modes evaluate the S6.5
    preconditions before the first directory exists (CIU-227/CIU-230).
    """
    stack_dir = Path(stack_dir).resolve()
    repo_root = Path(repo_root)

    deploy_shared = config.get("deploy", {}).get("env", {}).get("shared", {})
    auto = config.get("auto_generated", {})

    def _int_or_none(*candidates: Any) -> Optional[int]:
        for c in candidates:
            if c is None or c == "":
                continue
            try:
                return int(c)
            except (TypeError, ValueError):
                continue
        return None

    default_uid = _int_or_none(deploy_shared.get("CONTAINER_UID"), auto.get("uid"))
    default_gid = _int_or_none(deploy_shared.get("DOCKER_GID"), auto.get("docker_gid"))

    if default_uid is None or default_gid is None:
        raise ValueError(
            "CONTAINER_UID/DOCKER_GID not found in config - the generated "
            "records of this checkout are not loaded; run `ciu env generate` "
            "here first (DOCKER_GID is derived from the Docker endpoint, "
            "CIU-160, never an exported input)"
        )

    print(f"[INFO] Scanning for volume directories (UID:{default_uid}, GID:{default_gid})...", flush=True)
    created_count = 0
    # CIU-227: the S6.5 helper's own preconditions are collected while walking
    # and resolved BEFORE the first directory exists, so a refusal leaves the
    # filesystem untouched.
    helper_parent: Optional[str] = None
    helper_needed = False

    def _to_physical(p: Path) -> Path:
        return to_physical_path(p, repo_root=repo_root, physical_root=physical_root)

    def _apply_ownership(path: Path, uid: int, gid: int, mode: int) -> None:
        physical = _to_physical(path)
        if chown_fn is not None:
            chown_fn(path, uid, gid)
        else:
            _chown_with_fallback(path, uid, gid, physical_path=physical, chown_fn=None)
        _chmod_with_fallback(path, mode, physical_path=physical)

    def _require_helper_preconditions(uid: int, gid: int) -> None:
        """Resolve the S6.5 cgroup parent BEFORE any directory is created.

        CIU-227: today's order created the directory, then let
        ``privileged_fs_op`` discover that ``CGROUP_PARENT_DEV_INTERACTIVE`` was
        missing and refuse — leaving behind the very hostdir the next run trips
        ``[S6.3] Existing hostdir has incompatible ownership`` over. Only a target
        ownership this process cannot apply itself needs the helper; a
        ``chown_fn`` seam stands in for the ownership applier and cannot escalate
        to the helper, so it needs no parent. ``plan_only`` evaluates the same
        need, so a dry run reports the same refusal a real run would.
        """
        nonlocal helper_parent, helper_needed
        if chown_fn is not None:
            return
        if not _hostdir_needs_privileged_ownership(uid, gid):
            return
        helper_needed = True
        if helper_parent is None:
            helper_parent = _root_helper_cgroup_parent()

    def _seed_source(seed_rel: str) -> Path:
        """The S6.6 seed source, or a refusal naming it (shared by both modes)."""
        src = (stack_dir / seed_rel).resolve()
        if not src.exists():
            raise ValueError(
                f"[S6.6] hostdir seed directory not found: {src} "
                f"(relative to stack dir {stack_dir})"
            )
        return src

    def _seed(path: Path, src: Path, uid: int, gid: int, mode: int) -> None:
        shutil.copytree(src, path, dirs_exist_ok=True)
        _apply_ownership(path, uid, gid, mode)

    def _create_dir(path: Path, uid: int, gid: int, mode: int, seed_rel: Optional[str]) -> None:
        nonlocal created_count
        existed = path.exists()
        if existed and not path.is_dir():
            raise ValueError(f"[S6.3] Path exists and is not a directory: {path}")

        if existed:
            st = path.stat()
            cur_mode = stat.S_IMODE(st.st_mode)
            compatible = (st.st_uid == uid and st.st_gid == gid) or (
                st.st_gid == gid and (cur_mode & 0o020)
            )
            if compatible:
                print(
                    f"[INFO]   Exists with compatible ownership: {path} "
                    f"(owner={st.st_uid}, group={st.st_gid}, mode={oct(cur_mode)})",
                    flush=True,
                )
                return
            raise ValueError(
                f"[S6.3] Existing hostdir has incompatible ownership/permissions: {path} "
                f"(observed owner={st.st_uid}, group={st.st_gid}, mode={oct(cur_mode)}; "
                f"expected owner {uid}, group {gid}). Fix ownership or remove the directory."
            )

        _require_helper_preconditions(uid, gid)
        # S6.6: a missing seed is refused BEFORE the directory exists in both
        # modes, so it never leaves an unchowned runner-owned directory (CIU-227).
        seed_src = _seed_source(seed_rel) if seed_rel else None
        if plan_only:
            print(f"[INFO]   Would create: {path} ({uid}:{gid}, {oct(mode)})", flush=True)
            created_count += 1
            return
        path.mkdir(mode=mode, parents=True, exist_ok=True)
        if seed_src is not None:
            _seed(path, seed_src, uid, gid, mode)
        _apply_ownership(path, uid, gid, mode)
        print(f"[INFO]   Created: {path} ({uid}:{gid}, {oct(mode)})", flush=True)
        created_count += 1

    def _resolve_entry(purpose: str, value: Any, service_name: Optional[str]) -> tuple[Path, int, int, int, Optional[str]]:
        uid, gid, mode, seed_rel = default_uid, default_gid, 0o775, None
        if isinstance(value, dict):
            raw_path = value.get("path", "")
            o_uid = _int_or_none(value.get("uid"))
            o_gid = _int_or_none(value.get("gid"))
            if o_uid is not None:
                uid = o_uid
            if o_gid is not None:
                gid = o_gid
            if value.get("mode"):
                mode = int(str(value["mode"]), 8)
            seed_rel = value.get("seed") or None
        else:
            raw_path = value

        if not raw_path:
            # `_scan_section` rejects this combination before reaching the
            # resolver; the service name is therefore present for auto paths.
            path = stack_dir / f"vol-{service_name}-{purpose}"
        else:
            path = Path(raw_path)
            if not path.is_absolute():
                path = stack_dir / path
        return path.resolve(), uid, gid, mode, seed_rel

    def _scan_section(section: dict) -> None:
        hostdir = section.get("hostdir")
        if isinstance(hostdir, dict):
            service_name = section.get("name")
            if not service_name and any(
                (isinstance(v, str) and not v) or (isinstance(v, dict) and not v.get("path"))
                for v in hostdir.values()
            ):
                raise ValueError(
                    "[ERROR] hostdir section found without service name. "
                    "Add 'name' to the parent section so CIU can generate hostdir paths."
                )
            for purpose, value in hostdir.items():
                if not isinstance(value, (str, dict)):
                    raise ValueError(
                        f"[S6.1] hostdir '{purpose}' must be a path string or inline table, "
                        f"got {type(value).__name__}"
                    )
                path, uid, gid, mode, seed_rel = _resolve_entry(purpose, value, service_name)
                _create_dir(path, uid, gid, mode, seed_rel)
                # S6.2: rewrite to absolute physical path string for templates.
                hostdir[purpose] = str(_to_physical(path))

        for value in section.values():
            if isinstance(value, dict):
                _scan_section(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        _scan_section(item)

    _scan_section(config)

    if plan_only:
        print(
            f"[INFO] Would create {created_count} volume directories (S6.5 root "
            f"helper {'REQUIRED' if helper_needed else 'not needed'}); "
            "--dry-run creates none",
            flush=True,
        )
        return config
    if created_count:
        print(f"[INFO] Created {created_count} volume directories", flush=True)
    else:
        print("[INFO] No volume directories to create", flush=True)
    return config


# ===========================================================================
# D. RESET v2 (S6.4 / S4.25)
# ===========================================================================


def reset_label_prefix(config: dict) -> Optional[str]:
    """The container label prefix reset's orphan sweep filters on (CIU-200).

    ``deploy.labels.prefix`` when set; otherwise ``deploy.project_name``, the
    prefix the scaffolded stack template stamps (``<project_name>.component``)
    and the value the scaffolded ``[deploy.labels]`` table is documented to
    mirror. A root that omits the optional table (tls-edge, pwmcp, topos,
    nyxloom) therefore resets instead of failing after clean already removed
    its containers.
    """
    deployment = config.get("deploy", {})
    explicit = (deployment.get("labels") or {}).get("prefix")
    return explicit or deployment.get("project_name") or None


def reset_refusal(config: dict) -> Optional[str]:
    """Why :func:`reset_service` would refuse *config*, or ``None`` (CIU-200).

    The ONE place reset's config preconditions live, so ``ciu clean`` (and its
    ``--dry-run`` plan) can evaluate them for every selected stack BEFORE any
    container is removed — a refusal discovered mid-clean is not atomic.
    """
    if not config.get("deploy", {}).get("project_name"):
        return "deploy.project_name is required for reset"
    if not reset_label_prefix(config):
        return "deploy.labels.prefix is required for reset"
    return None


def reset_compose_project(
    config: dict, stack_dir: Path, repo_root: Optional[Path],
) -> str:
    """The compose project ``reset_service`` runs ``down`` under (S8.7 / CIU-46)."""
    try:
        return compose_project_name(config, stack_dir)
    except ValueError:
        if repo_root is None:
            raise ValueError(
                "[S8.7] deploy.project_name/environment_tag not set and no "
                "repo_root was provided to derive the workspace-identity "
                "compose project; set both tags or pass repo_root."
            )
        return identity_compose_project_name(Path(repo_root), stack_dir)


def guard_clean_stack(config: dict, stack_dir: Path, *, repo_root: Path) -> None:
    """Run the clean one-shot guard for one stack exactly as ``reset_service`` will.

    ``ciu clean`` calls this for every selected stack BEFORE it removes
    anything, so a refusal leaves the checkout untouched; ``reset_service``
    keeps its own call as the second line of defence.
    """
    stack = Path(stack_dir).resolve()
    guard_clean_one_shots(
        reset_compose_project(config, stack, repo_root),
        repo_root=Path(repo_root), stack_dir=stack,
    )


def _labels_prove_ownership(
    labels: dict,
    expected_ownership: Optional[Mapping[str, str]],
    repo_root: Path,
) -> bool:
    """CIU-141 / CIU-193 — do the DOCKER LABELS prove this is *repo_root*'s?

    ONE ownership rule for every destructive pass (`clean`'s one-shot guard and
    the mode-transition sweep below):

    * when this checkout stamps ownership labels (a managed worktree instance,
      S16.9 / CIU-252), every stamped pair must match exactly;
    * when it stamps none (a primary checkout is deliberately unlabelled), the
      Compose ``project.working_dir`` label is the exact-root evidence — it is
      the value CIU passes as ``--project-directory``, so it names THIS
      checkout and never a sibling's.

    Either way the answer comes from evidence. "I could not tell" is never
    folded into "mine".
    """
    if expected_ownership is not None:
        return all(
            labels.get(key) == value for key, value in expected_ownership.items()
        )
    return labels.get("com.docker.compose.project.working_dir") == str(repo_root)


def _inspect_exact_container(
    container_id: str, *, tag: str, what: str, phase: str,
) -> tuple[dict, dict]:
    """Inspect ONE container by its exact full ID; return ``(container, labels)``.

    Every way the evidence can be missing or inconsistent refuses (the CIU-141
    discipline): an inspect failure, a non-JSON answer, a document that is not
    exactly one container, an answer for a different ID, or no label map at all.
    The messages carry *tag*/*what*/*phase* so both callers keep their own
    wording while sharing the ONE rule.
    """
    inspected = procutil.run_cmd(
        ["docker", "inspect", "--type", "container", container_id],
        check=False, capture=True,
    )
    if inspected.returncode != 0:
        raise ComposeError(
            f"[{tag}] {what} {container_id} changed during {phase}"
        )
    try:
        document = json.loads(inspected.stdout or "")
    except (json.JSONDecodeError, TypeError) as exc:
        raise ComposeError(
            f"[{tag}] Docker returned invalid inspect data for {what} {container_id}"
        ) from exc
    if not isinstance(document, list) or len(document) != 1 or not isinstance(document[0], dict):
        raise ComposeError(
            f"[{tag}] Docker did not identify exact {what} {container_id}"
        )
    container = document[0]
    if container.get("Id") != container_id:
        raise ComposeError(f"[{tag}] Docker inspect changed {what} ID {container_id}")
    config = container.get("Config") or {}
    labels = config.get("Labels") if isinstance(config, dict) else None
    if not isinstance(labels, dict):
        raise ComposeError(
            f"[{tag}] {what} {container_id} has no provable ownership labels"
        )
    return container, labels


def guard_clean_one_shots(
    project: str, *, repo_root: Path, stack_dir: Path,
) -> None:
    """Refuse clean when Compose would remove another checkout's CIU run."""
    root = Path(repo_root).resolve()
    stack = Path(stack_dir).resolve()
    try:
        stack_rel = stack.relative_to(root).as_posix()
    except ValueError as exc:
        raise ComposeError(
            f"[CIU-141] cannot prove clean stack {stack} belongs to CIU root {root}"
        ) from exc
    try:
        expected_ownership = workspace_ownership_labels(root)
    except (OSError, ValueError, worktree.WorktreeError) as exc:
        raise ComposeError(
            f"[CIU-141] cannot prove this checkout's ownership before clean: {exc}"
        ) from exc

    query = [
        "docker", "ps", "-a", "--no-trunc",
        "--filter", f"label=com.docker.compose.project={project}",
        "--filter", "label=com.docker.compose.oneoff=True",
        "--filter", "label=ciu.run=1",
        "--format", "{{.ID}}",
    ]
    # Preserve FileNotFoundError for reset_service's established CIU-137
    # reporting and artifact-preservation contract. Other Docker errors still
    # fail closed below.
    listed = procutil.run_cmd(query, check=False, capture=True)
    if listed.returncode != 0:
        raise ComposeError("[CIU-141] Docker failed while guarding clean one-shots")
    container_ids = [
        line.strip() for line in (listed.stdout or "").splitlines() if line.strip()
    ]
    if any(not re.fullmatch(r"[0-9a-f]{64}", container_id) for container_id in container_ids):
        raise ComposeError("[CIU-141] Docker did not return full IDs while guarding clean")

    for container_id in sorted(set(container_ids)):
        container, labels = _inspect_exact_container(
            container_id, tag="CIU-141", what="one-shot",
            phase="clean ownership inspection",
        )
        if (
            labels.get("com.docker.compose.project") != project
            or labels.get("com.docker.compose.oneoff") != "True"
            or labels.get("ciu.run") != "1"
        ):
            raise ComposeError(
                f"[CIU-141] one-shot {container_id} changed its clean ownership labels"
            )
        owns_root = _labels_prove_ownership(labels, expected_ownership, root)
        owns_stack = labels.get("ciu.run.stack") == stack_rel
        if not owns_root or not owns_stack:
            name = str(container.get("Name", "")).lstrip("/")
            raise ComposeError(
                f"[CIU-141] refusing clean: Compose project {project!r} contains CIU "
                f"one-shot {container_id} ({name}) from another checkout or stack; "
                "let its owner remove it, then retry clean"
            )


def reconcile_mode_residue(
    *,
    project: str,
    repo_root: Path,
    stack_dir: Path,
    selected_services: Iterable[str],
) -> list[str]:
    """CIU-249 carve (c-ii) — remove containers a mode transition no longer selects.

    ``docker compose up -d`` reconciles only the services the NEW render
    selects. A service only the PREVIOUS mode declared is left exactly as it
    was: an exited one-shot init keeps pinning the project's named volumes
    (CIU-3), and a long-running service of the mode being left keeps running
    beside the new one. There is no ``--remove-orphans`` on the up path (only
    ``clean`` has it), and adding it unconditionally would remove ANOTHER
    checkout's containers whenever checkouts share deploy tags — the exact case
    CIU-141's refusal exists for.

    So the transition removes the residue itself, keyed on Docker's own labels:

    * only containers of THIS stack's compose *project* (so a sibling stack of
      the same checkout is never touched);
    * only compose-created services (``oneoff=False``): a ``ciu run`` one-shot
      carries ``oneoff=True`` and belongs to the run that owns it (CIU-141);
    * only services the new render no longer DECLARES (a declared but
      profile-inactive service is still selected, so it is left alone);
    * only containers whose labels prove they are THIS checkout's
      (:func:`_labels_prove_ownership`, the CIU-141 / CIU-193 rule). A candidate
      that fails the proof is reported and left RUNNING, never removed and
      never fatal: checkouts sharing deploy tags (CIU-104) legitimately see a
      sibling's containers in this project, so refusing the ``up`` over one
      would be a superset refusal blocking the ordinary state it was written
      for.

    Everything INDETERMINATE refuses (``ComposeError``): an unreadable listing,
    a partial ID, an inspect that does not identify exactly the listed
    container, or a removal that fails. A transition that cannot prove what it
    left behind must not report that it reconciled.

    Returns the removed containers' names, in listing order. ``up --dry-run``
    never reaches this: it starts nothing, so it transitions nothing.
    """
    root = Path(repo_root).resolve()
    stack = Path(stack_dir).resolve()
    try:
        stack.relative_to(root)
    except ValueError as exc:
        raise ComposeError(
            f"[CIU-249] cannot prove transition stack {stack} belongs to CIU root {root}"
        ) from exc
    try:
        expected_ownership = workspace_ownership_labels(root)
    except (OSError, ValueError, worktree.WorktreeError) as exc:
        raise ComposeError(
            "[CIU-249] cannot prove this checkout's ownership before a mode "
            f"transition: {exc}"
        ) from exc

    query = [
        "docker", "ps", "-a", "--no-trunc",
        "--filter", f"label=com.docker.compose.project={project}",
        "--format", "{{.ID}}",
    ]
    listed = procutil.run_cmd(query, check=False, capture=True)
    if listed.returncode != 0:
        raise ComposeError(
            "[CIU-249] cannot list this stack's containers for a mode transition: "
            f"{(listed.stderr or '').strip()}"
        )
    container_ids = [
        line.strip() for line in (listed.stdout or "").splitlines() if line.strip()
    ]
    if any(not re.fullmatch(r"[0-9a-f]{64}", container_id) for container_id in container_ids):
        raise ComposeError(
            "[CIU-249] Docker did not return full IDs while listing a mode transition"
        )

    selected = set(selected_services)
    removed: list[str] = []
    for container_id in sorted(set(container_ids)):
        container, labels = _inspect_exact_container(
            container_id, tag="CIU-249", what="container",
            phase="mode-transition ownership inspection",
        )
        if labels.get("com.docker.compose.project") != project:
            raise ComposeError(
                f"[CIU-249] container {container_id} left Compose project "
                f"{project!r} during a mode transition"
            )
        if labels.get("com.docker.compose.oneoff") == "True":
            continue
        service = labels.get("com.docker.compose.service")
        if not service or service in selected:
            continue
        name = str(container.get("Name") or "").lstrip("/") or container_id
        if not _labels_prove_ownership(labels, expected_ownership, root):
            print(
                f"[WARNING] [CIU-249] not removing {name} (service '{service}'): its "
                "Docker labels do not prove it belongs to this checkout (CIU-193); "
                "another checkout sharing these deploy tags owns it, so its owner "
                "removes it",
                flush=True,
            )
            continue
        removed_result = procutil.run_cmd(
            ["docker", "rm", "-f", container_id], check=False, capture=True,
        )
        if removed_result.returncode != 0:
            raise ComposeError(
                f"[CIU-249] cannot remove {name}, which the mode being entered no "
                f"longer selects: {(removed_result.stderr or '').strip()}"
            )
        removed.append(name)
    return removed


def reset_service(
    config: dict,
    stack_dir: Path,
    *,
    compose_file: str = CIU_COMPOSE_TEMPLATE,
    remove_secrets: bool = False,
    assume_yes: bool = False,
    specs: Optional[list] = None,
    repo_root: Optional[Path] = None,
) -> None:
    """Reset one stack to a fresh state (S6.4); raises RuntimeError on hard failure.

    Steps:
      1. ``docker compose down -v`` (with the overlay ``-f`` when it exists),
         scoped by ``-p`` AND ``--project-directory`` (CIU-71) so a relative
         path in an overlay resolves the same way ``up`` resolved it.
      2. Remove ``<stack>/vol-*`` directories — resolved against the STACK DIR,
         never the process cwd (B14 / S6.4).
      3. Remove rendered ``ciu.compose.yml`` + ``ciu.toml`` + ``.ciu/rendered/``
         + the overlay + the CIU-249 mode record (a reset uninstalls the stack).
      4. Orphan cleanup via the anchored label filter
         ``<prefix>.component=<service>`` (docker ps label equality, S6.4).

    *repo_root* is optional at the type level (kept for the ValueError below
    to name it explicitly) but effectively REQUIRED at runtime: every real
    caller (``main_execution``'s reset step, ``deploy.py``'s reset path)
    already resolves and passes it, and step 1's ``--project-directory``
    raises loudly rather than silently omitting the flag when it is absent.

    Secret store files are KEPT unless *remove_secrets* (S4.25), in which case
    materialize.reset_secrets semantics apply (rm the stack/project store files).
    """
    stack_dir = Path(stack_dir).resolve()
    refusal = reset_refusal(config)
    if refusal:
        raise ValueError(refusal)
    project_name = config["deploy"]["project_name"]
    label_prefix = reset_label_prefix(config)

    service_name = stack_dir.name
    print(f"[INFO] Resetting service: {service_name} (project: {project_name})", flush=True)

    overlay_path = stack_dir / MACHINE_DIR / OVERLAY_NAME
    ownership_path = stack_dir / MACHINE_DIR / OWNERSHIP_OVERLAY_NAME
    gitdir_path = stack_dir / MACHINE_DIR / GITDIR_OVERLAY_NAME

    # Step 1: docker compose down -v --remove-orphans (with overlay args when
    # present). --remove-orphans tears down one-shot init/sidecar containers
    # declared in the project but absent from the current compose selection;
    # without it an exited *-init sidecar lingers and pins the project's named
    # volumes through teardown (CIU-3, S6.4).
    print("[INFO]   Step 1/4: Stopping containers and removing volumes...", flush=True)
    # S8.7: down under the scoped project (matches what `up` created). CIU-46
    # cutover: when the config lacks the naming pair, derive the
    # workspace-identity project from THIS checkout's ciu.env — the same name
    # a config-less `up` passed. There is no -p-less compose invocation left
    # in CIU; the withdrawn basename fallback could never be enumerated by
    # clean and collided across checkouts.
    # S8.7 / CIU-46 cutover: ONE compose project name drives the down `-p`
    # AND step 4's orphan-sweep scope — they can never disagree.
    compose_project = reset_compose_project(config, stack_dir, repo_root)
    # CIU-71: --project-directory is required unconditionally, independent of
    # which branch above resolved compose_project — down's relative paths
    # (e.g. a build.context restated by an overlay) must resolve against the
    # same repo root `up` used, not this compose file's own directory.
    if repo_root is None:
        raise ValueError(
            "[CIU-71] repo_root is required to invoke docker compose with "
            "--project-directory (a stack's relative paths, build.context "
            "included, must resolve against the repo root, not this compose "
            "file's own directory); pass repo_root."
        )
    down_cmd = [
        "docker", "compose", "-p", compose_project,
        "--project-directory", str(Path(repo_root).resolve()),
        "-f", str(stack_dir / CIU_COMPOSE_OUTPUT),
    ]
    if overlay_path.exists():
        down_cmd += ["-f", str(overlay_path)]
    # S16.9: the same file set `up` composed with, so `down` addresses exactly
    # the project `up` created (a fragment silently dropped here would leave
    # compose reasoning about a different merged model than the one running).
    if ownership_path.exists():
        down_cmd += ["-f", str(ownership_path)]
    # CIU-215: the git common-dir fragment is the last `-f` of `up`.
    if _regular_file(gitdir_path):
        down_cmd += ["-f", str(gitdir_path)]
    down_cmd += ["down", "-v", "--remove-orphans"]
    try:
        guard_clean_one_shots(
            compose_project, repo_root=Path(repo_root), stack_dir=stack_dir,
        )
        result = procutil.run_cmd(down_cmd, check=False)
        if result.returncode != 0:
            print(f"[WARN]   docker compose down failed: {result.stderr}", flush=True)
            _require_no_compose_project_containers(compose_project, result.stderr, stack_dir)
        else:
            print("[INFO]   Containers stopped, volumes removed", flush=True)
    except FileNotFoundError as e:
        raise RuntimeError(
            f"[CIU-137] docker not available for reset: {e}. "
            f"Host volume directories and rendered configuration under "
            f"{stack_dir} were preserved."
        ) from e

    # Step 2: remove vol-* dirs of THIS stack dir (B14). Fixed-UID images write
    # data owned by the image UID (postgres 999, pgAdmin 5050 — S6.7 Pattern (a)),
    # which the unprivileged operator cannot rmtree; on PermissionError we degrade
    # to the S6.5 root helper container so the wipe completes instead of aborting.
    print("[INFO]   Step 2/4: Removing host-mounted volume directories...", flush=True)
    stack_real = stack_dir.resolve()
    volume_dirs: list[tuple[Path, Path]] = []
    for vol_dir in stack_dir.glob("vol-*"):
        if vol_dir.is_symlink():
            raise RuntimeError(
                f"[CIU-137] refusing to follow symlinked volume path {vol_dir}; "
                "the link and its target are preserved."
            )
        if not vol_dir.is_dir():
            continue
        try:
            resolved = vol_dir.resolve(strict=True)
            resolved.relative_to(stack_real)
        except (OSError, ValueError) as exc:
            raise RuntimeError(
                f"[CIU-137] refusing to remove volume path {vol_dir}: its resolved "
                f"location is unavailable or outside stack directory {stack_real} "
                f"({exc}). The path is preserved."
            ) from exc
        volume_dirs.append((vol_dir, resolved))

    removed = 0
    for vol_dir, resolved in volume_dirs:
        _rmtree_with_fallback(resolved, repo_root=repo_root)
        print(f"[INFO]     Removed: {vol_dir}", flush=True)
        removed += 1
    print(f"[INFO]   Removed {removed} volume directories" if removed else "[INFO]   No volume directories to remove", flush=True)

    # Step 3: remove rendered outputs + overlay + rendered configfiles.
    print("[INFO]   Step 3/4: Removing generated configuration files...", flush=True)
    targets = [
        stack_dir / CIU_COMPOSE_OUTPUT,
        stack_dir / STACK_CONFIG_RENDERED,
        overlay_path,
        ownership_path,
        # CIU-249 carve (b): a reset wipes the volumes and the rendered
        # configuration the mode record describes, so the record goes with them.
        # Keeping it would refuse a legitimate re-install of a stack that no
        # longer exists (a reset IS the operator's "install me again" verb).
        mode_record.record_path(stack_dir),
    ]
    removed = 0
    for f in targets:
        if f.exists():
            f.unlink()
            print(f"[INFO]     Removed: {f}", flush=True)
            removed += 1
    # CIU-215: the fragment and `.ciu/gitdir/`, with the lstat discipline (a
    # runner-planted symlink refuses instead of being followed).
    for gone in remove_gitdir_artifacts(stack_dir):
        print(f"[INFO]     Removed: {gone}", flush=True)
        removed += 1
    rendered_dir = stack_dir / MACHINE_DIR / RENDERED_SUBDIR
    if rendered_dir.exists():
        shutil.rmtree(rendered_dir)
        print(f"[INFO]     Removed: {rendered_dir}", flush=True)
        removed += 1
    print(f"[INFO]   Removed {removed} configuration artifacts" if removed else "[INFO]   No configuration files to remove", flush=True)

    # Optional: remove secret store files (S4.25).
    if remove_secrets:
        print("[INFO]   Removing secret store files (--secrets)...", flush=True)
        if specs is not None and repo_root is not None:
            deleted = secret_materialize.reset_secrets(stack_dir, Path(repo_root), specs)
            for d in deleted:
                print(f"[INFO]     Removed secret store: {d}", flush=True)
        # Fallback for callers without specs: drop the per-stack secrets dir.
        stack_secrets = stack_dir / MACHINE_DIR / SECRETS_SUBDIR
        if stack_secrets.exists():
            shutil.rmtree(stack_secrets)
            print(f"[INFO]     Removed secret store dir: {stack_secrets}", flush=True)

    # Step 4: orphan cleanup with anchored label equality filter (S6.4).
    #
    # CIU-19: the component filter alone is NOT instance-scoped. A second
    # checkout of the same repo (a worktree instance, S16) labels its containers
    # with the SAME `<prefix>.component=<service>` — only the compose project
    # name carries the instance id. Filtering on the component alone therefore
    # matched every instance on the host, so `ciu clean` in one instance deleted
    # the same-named service out of ALL of them. Observed live: cleaning a
    # worktree instance removed the PRIMARY instance's db-init container.
    #
    # Both filters are ANDed by docker, and `compose_project_name` is the same
    # value used for `down -p` a few lines above — so this scopes the sweep to
    # exactly the containers this reset already owns.
    print("[INFO]   Step 4/4: Cleaning orphaned containers...", flush=True)
    label_filter = f"label={label_prefix}.component={service_name}"
    # Always scoped to the SAME compose project the down above used (CIU-19's
    # lesson: a component-only sweep reaches into every instance on the host).
    extra_filters = [
        "--filter", f"label=com.docker.compose.project={compose_project}",
    ]
    try:
        result = procutil.run_cmd(
            ["docker", "ps", "-a", "--filter", label_filter, *extra_filters,
             "--format", "{{.Names}}"],
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            names = [n.strip() for n in result.stdout.strip().splitlines() if n.strip()]
            # `stdout.strip()` is truthy above, so its non-blank splitlines
            # necessarily yield at least one name.
            print(f"[INFO]     Found {len(names)} orphaned containers", flush=True)
            for name in names:
                rm = procutil.run_cmd(["docker", "rm", "-f", name], check=False)
                if rm.returncode == 0:
                    print(f"[INFO]       Removed: {name}", flush=True)
                else:
                    print(f"[WARN]       Failed to remove {name}: {rm.stderr}", flush=True)
        else:
            print("[INFO]   No orphaned containers found", flush=True)
    except FileNotFoundError as e:
        print(f"[WARN] Failed to clean orphaned containers (docker unavailable): {e}", flush=True)

    print(f"[INFO] Reset complete for service: {service_name}", flush=True)


# ===========================================================================
# DooD preflight (S1.5)
# ===========================================================================


def _dood_preflight(physical_stack_dir: Path) -> None:
    """Probe that the daemon can reach the physical stack dir (S1.5).

    Only runs when PHYSICAL_REPO_ROOT != REPO_ROOT. Skippable via
    ``CIU_SKIP_DOOD_PREFLIGHT=1`` for tests.
    """
    if os.environ.get("CIU_SKIP_DOOD_PREFLIGHT") == "1":
        return
    repo_root = os.environ.get("REPO_ROOT")
    physical_root = os.environ.get("PHYSICAL_REPO_ROOT")
    if not repo_root or not physical_root:
        return
    if Path(repo_root).resolve() == Path(physical_root).resolve():
        return
    print("[INFO] DooD preflight: probing daemon reachability of physical repo root...", flush=True)
    try:
        result = procutil.docker(
            ["run", "--rm", "-v", f"{physical_stack_dir}:/probe", "alpine", "test", "-e", "/probe"],
            check=False,
        )
    except FileNotFoundError as e:
        raise DooDPreflightError(f"docker not available for DooD preflight: {e}") from e
    if result.returncode != 0:
        raise DooDPreflightError(
            "[S1.5] the docker daemon cannot reach PHYSICAL_REPO_ROOT "
            f"({physical_root}); the probe of {physical_stack_dir} failed. "
            "Named-volume workspaces (where the project lives in a docker volume, "
            "not a host bind) are unsupported: bind-mount the workspace from the "
            "host, or run CIU where PHYSICAL_REPO_ROOT == REPO_ROOT."
        )


# ===========================================================================
# Compose execution (S8.1) — live streaming through cli-extended's bounded procio
# ===========================================================================

COMPOSE_UP_NO_PROGRESS_SECONDS = 1800
COMPOSE_UP_DRAIN_SECONDS = 2.0


def compose_project_name(config: dict, stack_dir: Path) -> str:
    """Instance-scoped compose project: ``{project}-{env_tag}-{stack}`` (S8.7).

    Without an explicit ``-p``, docker compose derives the project from the
    stack directory BASENAME — identical for every checkout/worktree of the
    repo, so a second instance's ``compose up`` ADOPTS the first instance's
    containers (same project + service, changed container_name) and removes
    them. Scoping the project with the same ``deploy.project_name`` /
    ``deploy.environment_tag`` pair that already scopes container names
    (S7.7/S7.8) makes compose reconciliation per-instance.
    """
    deploy_cfg = config.get("deploy", {})
    project = deploy_cfg.get("project_name")
    env_tag = deploy_cfg.get("environment_tag")
    if not project or not env_tag:
        raise ValueError(
            "[S8.7] deploy.project_name and deploy.environment_tag are required "
            "to derive the compose project name"
        )
    return f"{project}-{env_tag}-{Path(stack_dir).name}"


def identity_compose_project_name(
    repo_root: Path, stack_dir: Path, *, allow_identity_repair: bool = True,
) -> str:
    """Workspace-identity compose project for config-less deployments (CIU-46).

    ``{repo_name}-{instance_id}-{stack_basename}``, derived from THIS
    workspace's own ``[ciu.instance.generated]`` facts file read by EXACT
    path (CIU-75: the sole instance-fact source — never the legacy ``ciu.env``
    export, and never the ambient process environment, which a shell that
    sourced another checkout's record would contaminate). Unique per workspace
    AND per stack, so config-less shipped stacks can neither collide across
    checkouts (the withdrawn basename "legacy" fallback's hazard) nor escape
    clean's S6.4a enumeration: up and clean call this same function, so they
    name a project identically by construction.

    Raises ValueError naming the generated facts file when the facts are
    missing or lack the identity keys — a deployment that cannot be NAMED must
    not start, and a teardown that cannot be named must refuse rather than skip
    (defaults-are-hazards: no invented basename stands in for identity).
    The composed name is normalized exactly like docker compose's own
    project-name rule (lowercase, ``[a-z0-9_-]`` only) and must still start
    with an alphanumeric, else ValueError.
    """
    facts_path = generated_facts_path(repo_root)
    values = read_generated_facts(
        Path(repo_root), allow_repair=allow_identity_repair
    )
    repo_name = values.get("repo_name", "")
    instance_id = values.get("instance_id", "")
    if not repo_name or not instance_id:
        raise ValueError(
            "[S8.7] {root} declares no repo_name/instance_id — run `ciu env "
            "generate` first; the workspace-identity compose project is "
            "derived from them".format(root=facts_path)
        )
    name = re.sub(
        r"[^a-z0-9_-]",
        "",
        f"{repo_name}-{instance_id}-{Path(stack_dir).name}".lower(),
    )
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
        raise ValueError(
            f"[S8.7] workspace-identity compose project normalizes to "
            f"{name!r}, which docker compose would refuse; rename the stack "
            "directory or set deploy.project_name/environment_tag."
        )
    basename = Path(stack_dir).name
    if basename != re.sub(r"[^a-z0-9_-]", "", basename.lower()):
        # Round-trip guard (adversarial review): sibling stacks 'Vault' and
        # 'vault' (or 'my.repo' and 'myrepo') would normalize onto the SAME
        # project within one workspace — the second up silently adopts the
        # first one's containers. Refuse instead of colliding.
        raise ValueError(
            f"[S8.7] config-less compose naming requires the stack directory "
            f"name to be already normalized ({basename!r} normalizes to "
            f"{re.sub(r'[^a-z0-9_-]', '', basename.lower())!r}); rename the "
            "directory or set deploy.project_name/environment_tag."
        )
    return name


def legacy_project_containers(stack_dir: Path, expected_project: str) -> list[str]:
    """Containers of THIS instance still under the legacy compose project (S8.7).

    Legacy = the pre-S8.7 default project (the stack dir basename). Returns
    the names of containers that carry the legacy project label AND belong to
    this instance (name starts with ``{project}-{env_tag}-``) — exactly the
    set that would collide on ``container_name`` under the scoped project.
    Containers of OTHER instances under the legacy label are left alone.
    """
    legacy_project = Path(stack_dir).name
    if legacy_project == expected_project:
        return []
    # expected_project = f"{project}-{env_tag}-{stack}"; the instance's
    # container-name prefix is f"{project}-{env_tag}-" (S7.7/S7.8).
    name_prefix = expected_project[: -len(Path(stack_dir).name)]
    result = procutil.run_cmd(
        [
            "docker", "ps", "-a",
            "--filter", f"label=com.docker.compose.project={legacy_project}",
            "--format", "{{.Names}}",
        ],
        check=False,
    )
    if result.returncode != 0:
        return []
    return [
        n.strip()
        for n in result.stdout.splitlines()
        if n.strip() and n.strip().startswith(name_prefix)
    ]


def guard_legacy_compose_project(stack_dir: Path, expected_project: str) -> None:
    """Fail (or migrate, with CIU_ADOPT_LEGACY_PROJECT=1) on legacy containers (S8.7).

    The first scoped-project ``up`` on a stack deployed by a pre-S8.7 CIU
    would hit ``container_name`` conflicts mid-deploy. Detect the legacy
    containers up front: with ``CIU_ADOPT_LEGACY_PROJECT=1`` remove them
    (bind-mounted state survives container removal; compose recreates them
    under the scoped project), otherwise abort with the one-time migration
    instructions.
    """
    legacy = legacy_project_containers(stack_dir, expected_project)
    if not legacy:
        return
    if os.environ.get("CIU_ADOPT_LEGACY_PROJECT") == "1":
        print(
            f"[S8.7] CIU_ADOPT_LEGACY_PROJECT=1 — removing {len(legacy)} legacy-project "
            f"container(s) before scoped-project up: {', '.join(legacy)}",
            flush=True,
        )
        procutil.run_cmd(["docker", "rm", "-f", *legacy], check=False)
        return
    raise ComposeError(
        f"[S8.7] {len(legacy)} container(s) of this instance still belong to the "
        f"legacy compose project '{Path(stack_dir).name}': {', '.join(legacy)}. "
        f"One-time migration: re-run with CIU_ADOPT_LEGACY_PROJECT=1 (removes and "
        f"recreates them under project '{expected_project}'; bind-mounted state "
        f"survives), or run 'ciu clean' for this stack first."
    )


def execute_docker_compose_with_logs(
    file_args: list[str], *, cwd: Path, env: Optional[dict] = None,
    project: str, repo_root: Path,
) -> dict:
    """Run ``docker compose -p <project> --project-directory <repo_root>
    <file_args> up -d`` with live streaming.

    *project* (S8.7) is REQUIRED and passed as ``-p`` so compose
    reconciliation is always instance-scoped and always enumerable by clean
    (CIU-46 cutover): CIU never runs compose without an explicit project —
    the withdrawn optional-None form let docker derive the cwd basename,
    which collided across checkouts and escaped every teardown pass.

    *repo_root* (CIU-71) is REQUIRED and passed as ``--project-directory`` so
    a stack's ``build.context``/``dockerfile`` resolve against the REPO
    ROOT — a deliberate EXCEPTION to how CIU resolves its other relative
    paths (hostdirs, ``ASK_FILE`` secret sources, configfile schema/template
    paths all resolve stack-dir-relative, never repo-root-relative), made
    because a Dockerfile ``COPY`` of a repo-shared asset needs the repo
    root, not the compose file's own directory (docker compose's default
    absent this flag). Without it, a stack whose Dockerfile ``COPY``s a
    repo-root-relative path fails at build time with a path-not-found error
    the operator has no reason to associate with CIU's invocation.

    Returns ``{'status': 'success'|'error'|'interrupted', 'message', 'stdout'}``.
    """
    result = {"status": "success", "message": "", "stdout": ""}
    cmd = [
        "docker", "compose", "-p", project,
        "--project-directory", str(Path(repo_root).resolve()),
        *file_args, "up", "-d",
    ]

    # Native and shipped startup share this process boundary. Recheck managed
    # network ownership immediately before Compose resolves the configured
    # network name; a separate Docker actor can still race after this check.
    try:
        verify_workspace_runtime_network(Path(repo_root))
    except WorkspaceEnvError as exc:
        result["status"] = "error"
        result["message"] = str(exc)
        print(f"[ERROR] {result['message']}", flush=True)
        return result

    print("[INFO] Executing docker compose up...", flush=True)

    try:
        lines: list[str] = []

        def collect(line: str) -> None:
            print(f"  [COMPOSE] {line.rstrip()}", flush=True)
            lines.append(line)

        streamed = procio.run_streaming(
            cmd,
            cwd=str(cwd),
            env=env,
            on_line=collect,
            drain_seconds=COMPOSE_UP_DRAIN_SECONDS,
            no_progress_seconds=COMPOSE_UP_NO_PROGRESS_SECONDS,
        )
        result["stdout"] = "".join(lines)
        if streamed.warning is not None:
            print(f"[WARN] {streamed.warning}", flush=True)
        if streamed.watchdog is not None:
            result["status"] = "error"
            result["message"] = streamed.watchdog.render(
                "COMPOSE_UP_NO_PROGRESS_SECONDS"
            )
            print(f"[ERROR] {result['message']}", flush=True)
            for tree_line in streamed.watchdog.tree_lines:
                print(f"  {tree_line}", flush=True)
            return result
        if streamed.returncode != 0:
            result["status"] = "error"
            result["message"] = (
                f"Docker compose failed with exit code {streamed.returncode}"
            )
            print(
                f"[ERROR] Docker compose execution failed (exit {streamed.returncode})",
                flush=True,
            )
            return result
        print("[SUCCESS] Docker compose up completed", flush=True)
    except KeyboardInterrupt:
        print("\n[WARN] User interrupted docker compose execution", flush=True)
        result["status"] = "interrupted"
        result["message"] = "User interrupted execution"
    except FileNotFoundError as e:
        result["status"] = "error"
        result["message"] = f"docker not available: {e}"
        print(f"[ERROR] {result['message']}", flush=True)
    return result


def _build_image_revisions(compose_yaml_text: str) -> dict[str, str]:
    """S17.4/CIU-21 — per-service baked ``image.revision`` label, by service.

    Read once per render/up pass from the rendered compose's own ``image:``
    keys (never from :func:`get_git_hash` — that is the HOST tree's CURRENT
    view, not the RUNNING image's baked truth, and comparing one against the
    other is a check that can never fail) and passed to
    :func:`composefile.generate_overlay` as plain data, so composefile.py
    never needs a docker import (S8.1's docker-free invariant for that
    module). A service with no baked label, or a ``build:`` service with no
    ``image:`` baked yet, is OMITTED rather than given a placeholder — reads
    :func:`deploy._image_revision_label` (never reimplements its label
    lookup), which already returns "" for both an absent label and an image
    that does not exist yet (this overlay is generated at Step 15, before
    Step 16's ``docker compose up`` — on a plain ``ciu up`` with no prior
    ``bake`` the image may legitimately not exist yet).
    """
    import yaml as _yaml

    from . import deploy as deploy_mod

    doc = _yaml.safe_load(compose_yaml_text) or {}
    services = doc.get("services") if isinstance(doc, dict) else None
    if not isinstance(services, dict):
        return {}

    revisions: dict[str, str] = {}
    for name, block in services.items():
        image = (block or {}).get("image") if isinstance(block, dict) else None
        if not image:
            continue
        revision = deploy_mod._image_revision_label(image)
        if revision:
            revisions[str(name)] = revision
    return revisions


# ---------------------------------------------------------------------------
# S16.9 (CIU-25 substrate) — ownership labels + instance lease on `ciu up`
# ---------------------------------------------------------------------------

# A SECOND, separately named compose fragment rather than more keys inside
# ciu.compose.overlay.yml. The overlay is composefile.py's artifact and is
# omitted entirely when a stack has no secrets/configfiles/governance/image
# revisions to wire (composefile.generate_overlay returns None) — ownership
# labels must be stamped on EVERY managed instance's resources, including the
# plainest possible stack, so they cannot ride on a file that may not exist.
# Keeping them separate also keeps the attribution honest in `docker inspect`:
# one file, one purpose.
OWNERSHIP_OVERLAY_NAME = "ciu.compose.ownership.yml"

# The label pair a future `ciu worktree reap` (CIU-25 / ciu-P27) reads to
# attribute a container, volume or network to a checkout. Closed vocabulary.
OWNERSHIP_LABEL_INSTANCE = "ciu.instance"
OWNERSHIP_LABEL_REPO_ROOT = "ciu.repo-root"


def _record_describes_root(record_path: Path, root: Path) -> bool:
    """True when *record_path*'s S16 record names *root* as its OWN CIU root.

    A record found ABOVE this process's CIU root is accepted only when it
    PROVES the root belongs to it: the record's own ``git_worktree_path`` +
    ``ciu_root_offset`` is exactly how CIU derives a family's CIU roots
    (:func:`worktree.primary_ciu_root`), so a record of some OTHER checkout
    (a nested repository inside a managed worktree, say) cannot be mistaken
    for this one. An unreadable or malformed candidate is skipped for the same
    reason: it cannot prove anything, and a label is worse than no label.
    """
    try:
        record = worktree.read_instance_record(record_path)
        claimed = (record.git_worktree_path / record.ciu_root_offset).resolve()
    except (OSError, worktree.WorktreeError):
        return False
    return claimed == Path(root).resolve()


def _instance_record_root(repo_root: Path) -> tuple[Path, Path] | None:
    """The S16 instance record that describes this root, with its location.

    ONE root-INDEPENDENT rule (SPEC S16.9), used instead of "./record at this
    exact path" — that lookup missed every project whose CIU root sits BELOW
    its Git top-level, where the record legitimately lives (CIU-252).

    1. this root itself — the explicit ``--root-folder`` when one was given,
       else the root :func:`workspace_env.resolve_env_root` selected;
    2. else a walk UP to the nearest ancestor CIU root (one carrying
       ``ciu.global.defaults.toml.j2``) that ALSO carries the record;
    3. else the record's OWN location, at the nearest ancestor that carries a
       record describing this root with no CIU root marker beside it.

    A root with no record anywhere above it is a PRIMARY or unmanaged
    checkout and gets ``None`` — the same answer as before, unchanged.
    Nothing here needs Git: a standalone non-Git root (CIU-163/CIU-222)
    carries its record at its own root and is found by rule 1.
    """
    root = Path(repo_root).resolve()
    own_record = root / worktree.WORKTREE_INSTANCE_RECORD
    if own_record.is_file():
        return root, own_record

    marker_root: tuple[Path, Path] | None = None
    record_root: tuple[Path, Path] | None = None
    for ancestor in root.parents:
        record = ancestor / worktree.WORKTREE_INSTANCE_RECORD
        if not record.is_file() or not _record_describes_root(record, root):
            continue
        if record_root is None:
            record_root = (ancestor, record)
        if marker_root is None and (ancestor / GLOBAL_CONFIG_DEFAULTS).exists():
            marker_root = (ancestor, record)
    return marker_root or record_root


def workspace_ownership_labels(repo_root: Path) -> dict[str, str] | None:
    """The S16.9 ownership label pair for THIS checkout, or ``None``.

    ``None`` — meaning "stamp nothing, behave exactly as before" — for any
    checkout that is not a MANAGED worktree instance, i.e. that has no
    ``ciu.worktree-instance.json`` describing it (see
    :func:`_instance_record_root` for the one root-independent lookup). A
    PRIMARY checkout's resources are deliberately left unlabeled by this
    package: labels are the input to a future destructive verb, and widening
    what that verb can see to include the primary workspace is a decision that
    needs its own package, not a side effect of this one.

    The label VALUES are read from THIS workspace's OWN
    ``ciu.instance.generated.toml`` at *repo_root* by EXACT PATH (CIU-75) —
    never from the legacy ``ciu.env`` export, and never from the ambient
    process environment, which a shell that sourced a sibling checkout's
    ciu.env carries (the CIU-41 species of contamination). *repo_root* is the
    CIU root (where ``ciu env generate`` wrote those facts, and where
    ``deploy._clean_owner`` reads them back), NOT the record's location: the
    two differ whenever the record sits above a deep CIU root, and reading
    the facts anywhere else would attribute one instance's containers to
    another checkout's root.
    """
    if _instance_record_root(repo_root) is None:
        return None
    facts_path = generated_facts_path(repo_root)
    values = read_generated_facts(repo_root)
    instance_id = values.get("instance_id", "")
    physical_root = values.get("physical_repo_root", "")
    if not instance_id or not physical_root:
        raise ValueError(
            f"[S16.9] {facts_path} lacks instance_id/physical_repo_root — "
            "this managed worktree instance cannot label the resources it "
            "creates. Run `ciu env generate` in this checkout."
        )
    return {
        OWNERSHIP_LABEL_INSTANCE: instance_id,
        OWNERSHIP_LABEL_REPO_ROOT: physical_root,
    }


def scope_worktree_compose_images(
    repo_root: Path, rendered_compose: str, *,
    primary_image_references: set[str] | Callable[[], set[str]] | None = None,
    check_primary_image_map: bool = False,
    declared_images: frozenset[str] = frozenset(),
) -> str:
    """Apply CIU-117's linked-worktree image tags to rendered Compose text.

    *declared_images* (CIU-173, ``[ciu.worktree] project_images``) names images the
    project builds although no rendered service carries ``build:``; they are scoped
    like build-declared ones, and a stack that uses one needs the checkout identity.
    """
    if not image_isolation.compose_may_require_image_scoping(rendered_compose) and not (
        declared_images
        and image_isolation.compose_uses_images(rendered_compose, declared_images)
    ):
        return rendered_compose
    suffix = worktree.resolve_worktree_image_tag_suffix(repo_root)
    scoped = (
        image_isolation.scope_compose_images(rendered_compose, suffix, declared_images)
        if declared_images else image_isolation.scope_compose_images(rendered_compose, suffix)
    )
    if suffix is not None and check_primary_image_map:
        candidates = image_isolation.project_built_image_references(scoped)
        if candidates:
            if primary_image_references is None:
                primary_image_references = lambda: _primary_image_references(repo_root)
            if callable(primary_image_references):
                primary_image_references = primary_image_references()
            image_isolation.check_primary_image_collisions(
                candidates, primary_image_references
            )
    if scoped != rendered_compose:
        # STDERR: `ciu resolve --json` / `ciu check --json` reach this function
        # and stdout must carry only their JSON document (S18, S13.4a; CIU-144).
        print(
            f"[CIU-117] project-built images use worktree tag suffix {suffix!r}",
            file=sys.stderr,
            flush=True,
        )
    return scoped


def _primary_image_references(repo_root: Path) -> set[str]:
    """Read the primary Compose image map through deploy's in-memory resolver."""
    from .deploy import resolve_primary_image_references

    return resolve_primary_image_references(repo_root)


def guard_container_name_owners(
    rendered_compose: str, *, expected_project: str, repo_root: Path,
    file_args: list[str], cwd: Path, env: dict[str, str],
) -> None:
    """Refuse an explicit container name owned by another/unknown checkout.

    Docker Compose's exact working-directory, project, and service labels are
    the evidence. A daemon query failure or absent ownership labels is
    indeterminate and refuses; it is never interpreted as an empty daemon.
    """
    try:
        declared_in_source = image_isolation.explicit_container_services(
            rendered_compose
        )
        may_import_services = image_isolation.compose_may_import_service_definitions(
            rendered_compose
        )
    except image_isolation.ContainerOwnershipError as exc:
        raise ComposeError(f"[CIU-104] {exc}") from exc
    if not declared_in_source and not may_import_services:
        return

    config_argv = [
        "docker", "compose", "-p", expected_project,
        "--project-directory", str(Path(repo_root).resolve()),
        *file_args, "config", "--format", "json",
    ]
    try:
        resolved_config = procutil.run_cmd(
            config_argv, check=False, env=env, cwd=str(cwd)
        )
    except OSError as exc:
        raise ComposeError(
            f"[CIU-104] could not resolve Compose container names: {exc}"
        ) from exc
    if resolved_config.returncode != 0:
        detail = (
            resolved_config.stderr.strip()
            or resolved_config.stdout.strip()
            or "unknown Compose error"
        )
        raise ComposeError(
            f"[CIU-104] could not resolve Compose container names: {detail}"
        )
    try:
        declared = image_isolation.explicit_container_services(
            resolved_config.stdout
        )
    except image_isolation.ContainerOwnershipError as exc:
        raise ComposeError(
            f"[CIU-104] could not inspect resolved Compose container names: {exc}"
        ) from exc
    if not declared:
        return

    current_roots = {str(Path(repo_root).resolve())}
    try:
        current_labels = workspace_ownership_labels(repo_root)
    except (OSError, ValueError, worktree.WorktreeError) as exc:
        raise ComposeError(
            f"[CIU-104] cannot prove this checkout's container ownership identity: {exc}"
        ) from exc
    if current_labels is not None:
        current_roots.add(current_labels[OWNERSHIP_LABEL_REPO_ROOT])

    try:
        listing = procutil.run_cmd(
            ["docker", "ps", "-a", "--no-trunc", "--format", "{{.ID}} {{.Names}}"],
            check=False,
        )
    except OSError as exc:
        raise ComposeError(f"[CIU-104] could not query Docker container names: {exc}") from exc
    if listing.returncode != 0:
        detail = listing.stderr.strip() or listing.stdout.strip() or "unknown Docker error"
        raise ComposeError(
            f"[CIU-104] could not verify explicit container-name ownership: {detail}"
        )
    try:
        existing = image_isolation.docker_exact_container_ids(
            listing.stdout, set(declared)
        )
    except image_isolation.ContainerOwnershipError as exc:
        raise ComposeError(f"[CIU-104] could not verify container ownership: {exc}") from exc

    for name, service in sorted(declared.items()):
        container_id = existing.get(name)
        if container_id is None:
            continue
        try:
            inspected = procutil.run_cmd(
                ["docker", "inspect", container_id], check=False
            )
            if inspected.returncode != 0:
                detail = inspected.stderr.strip() or "container changed during inspection"
                raise image_isolation.ContainerOwnershipError(detail)
            actual_name, labels = image_isolation.inspect_labels(
                inspected.stdout, container_id
            )
            if actual_name != name:
                raise image_isolation.ContainerOwnershipError(
                    f"Docker returned {actual_name!r} while checking {name!r}"
                )
            same, owner = image_isolation.same_compose_owner(
                labels,
                current_roots=current_roots,
                project=expected_project,
                service=service,
            )
        except (OSError, image_isolation.ContainerOwnershipError) as exc:
            raise ComposeError(
                f"[CIU-104] refusing to recreate container {name!r}: CIU could not "
                f"prove who owns the existing container ({exc}). Resolve the name "
                "or restore its Docker Compose ownership labels, then retry."
            ) from exc
        if not same:
            owner_text = owner or "unknown checkout (ownership labels absent)"
            raise ComposeError(
                f"[CIU-104] refusing to recreate container {name!r}: it belongs to "
                f"checkout {owner_text!r}, project "
                f"{labels.get('com.docker.compose.project')!r}, service "
                f"{labels.get('com.docker.compose.service')!r}; this checkout is "
                f"{str(Path(repo_root).resolve())!r}, project {expected_project!r}, "
                f"service {service!r}. Give worktrees distinct explicit container "
                "names. If this template derives the name from "
                "deploy.environment_tag, set that value to \"$INSTANCE_ID\"."
            )


def _labelable_top_level(doc: dict, key: str) -> list[str]:
    """Top-level ``volumes:``/``networks:`` entries compose actually CREATES.

    An ``external: true`` entry is declared, not created — it exists before
    this project and outlives it, so `ciu up` has nothing to claim there and
    compose rejects extra keys on it anyway. The workspace network is exactly
    such an entry (S2.6): it is created by ``ciu env generate``, not by up.
    """
    block = doc.get(key)
    if not isinstance(block, dict):
        return []
    names = []
    for name, body in block.items():
        if isinstance(body, dict) and body.get("external"):
            continue
        names.append(str(name))
    return names


def _compose_merge_parts(
    compose_yaml_text: str,
    merged_compose_texts: Iterable[str] = (),
    *,
    strict: bool,
) -> list[dict]:
    """The compose DOCUMENTS one stack's render consists of, base render first.

    The ONE place the engine turns compose text into documents: the ownership
    fragment (S16.9 / CIU-252) and a mode transition's selection (CIU-256)
    must never disagree about what this stack's render declares.

    *strict=False* (the ownership fragment): a document that is not a Compose
    mapping contributes nothing and is skipped (the pre-CIU-256 behaviour), and
    an unparseable one still raises — labelling never repairs a render, and
    compose refuses such a file at the `up`. A BASE render that is not a
    mapping yields no parts at all, so nothing is ever labelled from an overlay
    alone.

    *strict=True* (a mode transition): every such document is INDETERMINATE
    and raises. Skipping one would only SHRINK the selection, and a short
    selection removes containers compose has just created (CIU-256).
    """
    import yaml as _yaml

    parts: list[dict] = []
    texts = (compose_yaml_text, *tuple(merged_compose_texts))
    for index, text in enumerate(texts):
        which = "the base render" if index == 0 else f"merged compose document #{index}"
        try:
            document = _yaml.safe_load(text) or {}
        except _yaml.YAMLError as exc:
            if not strict:
                raise
            raise ComposeError(
                f"[CIU-256] cannot parse {which} of this stack's render: {exc}"
            ) from exc
        if not isinstance(document, dict):
            if not strict:
                if index == 0:
                    return []
                continue
            raise ComposeError(
                f"[CIU-256] {which} is not a Compose mapping "
                f"({type(document).__name__}), so the services compose will "
                "create cannot be read from it"
            )
        parts.append(document)
    return parts


def _compose_service_names(parts: Iterable[dict], *, strict: bool) -> set[str]:
    """The union of the ``services`` blocks of these compose documents.

    *strict* refuses a ``services`` block that is not a mapping instead of
    skipping it (CIU-256: see :func:`_compose_merge_parts`).
    """
    names: set[str] = set()
    for part in parts:
        block = part.get("services")
        if block is None:
            continue
        if not isinstance(block, dict):
            if not strict:
                continue
            raise ComposeError(
                "[CIU-256] a compose document's `services` is not a mapping "
                f"({type(block).__name__}), so the services compose will create "
                "cannot be read from it"
            )
        names.update(str(name) for name in block)
    return names


def rendered_service_names(
    compose_yaml_text: str,
    *,
    merged_compose_texts: Iterable[str] = (),
) -> set[str]:
    """The compose SERVICE names this stack's render selects (CIU-256).

    ``compose up -d`` reconciles exactly the services of the documents it is
    given: the base render (as CIU-117 scoping and the mode overlays leave it)
    plus every mode overlay merged as an extra ``-f``. Nothing in the CIU model
    can answer instead: a CIU stack declares services as PHASE entries
    (``[deploy.phases.<n>] services``), and the merged configuration carries no
    top-level ``services`` key, so ``merged.get("services")`` is ALWAYS
    ``None``. An always-empty selection is what the residue sweep reads as
    "the new render selects nothing", and it then removes EVERY container of
    the project — including the ones compose just created (the ciu 7.30.0
    regression CIU-256).

    Everything INDETERMINATE refuses (``ComposeError``): an unparseable
    document, a document that is not a compose mapping, a ``services`` block
    that is not a mapping, and an EMPTY selection. An empty set is the one
    answer that makes the sweep remove everything, so it is never a fallback
    on failure: a render declaring no service is a state to report (the
    refusal names `ciu down`/`ciu clean` as the explicit uninstall), not one to
    transition through.

    Returns the union across the base render and every merged overlay, which is
    the same document set :func:`write_ownership_overlay` labels.
    """
    names = _compose_service_names(
        _compose_merge_parts(compose_yaml_text, merged_compose_texts, strict=True),
        strict=True,
    )
    if not names:
        raise ComposeError(
            "[CIU-256] the new render declares no compose service, so a mode "
            "transition cannot tell residue from the whole stack; refusing the "
            "transition instead of reading it as 'nothing is selected' (which "
            "removes every container of this project). `ciu down` or "
            "`ciu clean` uninstalls a stack explicitly."
        )
    return names


def write_ownership_overlay(
    stack_dir: Path,
    compose_yaml_text: str,
    labels: dict[str, str],
    *,
    merged_compose_texts: Iterable[str] = (),
) -> Path | None:
    """Write the S16.9 ownership fragment for one stack; ``None`` if nothing
    to label.

    Emitted on the ENGINE side and merged by compose as an extra ``-f``, so
    composefile.py's overlay generation is untouched. Labels use the LIST
    form (``- k=v``) the shipped compose templates already use, so the base
    file and this fragment are the same shape for compose's merge.

    *merged_compose_texts* are the compose documents merged AFTER the base
    render — a mode's own rendered overlays (CIU-249). CIU-252 measured the
    consequence of labelling the base only: a mode's own service carries no
    ``ciu.instance`` label, so ``_owner_verdict`` refuses it as unlabelled and
    `ciu down` cannot stop a container `ciu up --mode` started moments
    earlier. The fragment therefore covers the MERGED service set (and the
    merged top-level volumes/networks), not just the base one. Compose's own
    merge order keeps this fragment last, so these labels still win over any
    label a mode template carries itself.

    The document set comes from :func:`_compose_merge_parts`, the SAME helper a
    mode transition reads its services from (CIU-256), so the services Compose
    creates, the services this fragment labels and the services a transition
    keeps are one set.
    """
    import yaml as _yaml

    parts = _compose_merge_parts(compose_yaml_text, merged_compose_texts, strict=False)
    if not parts:
        return None
    entries = [f"{key}={value}" for key, value in sorted(labels.items())]
    services = _compose_service_names(parts, strict=False)
    volumes: set[str] = set()
    networks: set[str] = set()
    for part in parts:
        volumes.update(_labelable_top_level(part, "volumes"))
        networks.update(_labelable_top_level(part, "networks"))
    fragment: dict[str, Any] = {}
    if services:
        fragment["services"] = {
            name: {"labels": list(entries)} for name in sorted(services)
        }
    for key, names in (("volumes", volumes), ("networks", networks)):
        if names:
            fragment[key] = {name: {"labels": list(entries)} for name in sorted(names)}
    if not fragment:
        return None

    path = Path(stack_dir) / MACHINE_DIR / OWNERSHIP_OVERLAY_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    text = _yaml.safe_dump(fragment, sort_keys=False, default_flow_style=False)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)
    return path


# ---------------------------------------------------------------------------
# CIU-215 — opt-in git common-dir mount for services of a LINKED worktree
# ---------------------------------------------------------------------------

# The third engine-side fragment (after the ownership fragment). One file, one
# purpose; written only for a stack that declares `[<root>.linked_worktree]`
# AND only in a linked worktree, so a primary checkout renders unchanged.
GITDIR_OVERLAY_NAME = "ciu.compose.gitdir.yml"
GITDIR_STATE_SUBDIR = "gitdir"
_GITDIR_HOOKS_EMPTY = "hooks-empty"
_STALE_COPY_RE = re.compile(r"[0-9]+\.config")


def _split_short_volume(entry: str) -> list[str]:
    """Split a short-form volume on ``:`` outside balanced ``${...}`` spans.

    ``${PHYSICAL_REPO_ROOT:?msg}/../.git:/x/.git`` holds a colon inside the
    expansion that is not a field separator.
    """
    fields: list[str] = []
    current: list[str] = []
    depth = 0
    index = 0
    while index < len(entry):
        char = entry[index]
        if char == "$" and entry[index + 1:index + 2] == "{":
            depth += 1
            current.append("${")
            index += 2
            continue
        if char == "}" and depth:
            depth -= 1
        if char == ":" and not depth:
            fields.append("".join(current))
            current = []
        else:
            current.append(char)
        index += 1
    fields.append("".join(current))
    return fields


def _service_raw_targets(service: object) -> list[str]:
    """Every target string a rendered service declares (long and short form),
    unnormalized and including unresolved ``${...}`` expressions."""
    volumes = service.get("volumes") if isinstance(service, dict) else None
    targets: list[str] = []
    for entry in volumes if isinstance(volumes, list) else []:
        if isinstance(entry, dict):
            target = entry.get("target")
        elif isinstance(entry, str):
            fields = _split_short_volume(entry)
            target = fields[1] if len(fields) > 1 else fields[0]
        else:
            continue
        if isinstance(target, str):
            targets.append(target)
    return targets


def _service_volume_targets(service: object) -> list[str]:
    """Absolute container paths a rendered service already mounts."""
    return [
        os.path.normpath(target) for target in _service_raw_targets(service)
        if target.startswith("/")
    ]


def _covers_checkout(target: str, top: str, repo_root: str) -> bool:
    """A mount at (or above) the checkout path covers it; with a CIU root below
    the git top, a mount of a descendant of the top does too."""
    return _target_covers(target, top) or (
        repo_root != top and target.startswith(top + "/")
    )


def _target_covers(existing: str, common: str) -> bool:
    """True when *existing* equals the common dir or is an ancestor of it."""
    return existing == common or existing == "/" or common.startswith(existing + "/")


def _compose_escape(path: object) -> str:
    # Compose interpolates `$` in every string of a fragment; `$$` is a literal.
    return str(path).replace("$", "$$")


def _gitdir_bind(source: Path, target: Path, read_only: bool) -> dict[str, Any]:
    # create_host_path false: Docker must never invent an empty dir (CIU-14).
    # A source outside the resolved primary root passes through the namespace
    # translation unchanged and then fails loudly at compose time because of it.
    return {
        "type": "bind", "source": _compose_escape(source),
        "target": _compose_escape(target),
        "read_only": read_only, "bind": {"create_host_path": False},
    }


def _regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except OSError:
        return False


def _real_dir(path: Path) -> bool:
    """``lstat`` says *path* is a directory (a symlink to one is not)."""
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def _owned_real_dir(path: Path, create: bool) -> bool:
    """CIU-215 (F1): ``path`` is a real directory owned by this user.

    The `.ciu` state lives inside the checkout the runner mounts read-write, so
    the runner may replace it by a symlink or a foreign directory. ``lstat``
    only, never a followed path; an anomaly refuses. Absent: created when
    *create*, else ``False``.
    """
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        if not create:
            return False
        os.mkdir(path, 0o755)
        return True
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError(
            f"[CIU-215] {path} must be a real directory owned by the current "
            "user (it is a symlink, a file or foreign-owned); the checkout is "
            "mounted read-write into the runner, so CIU will not write through it"
        )
    return True


def _gitdir_state_dir(stack_dir: Path, create: bool) -> Path | None:
    """The validated ``.ciu/gitdir`` of a stack (or ``None`` when absent)."""
    machine = Path(stack_dir) / MACHINE_DIR
    _owned_real_dir(machine, create)  # validates (and, if asked, creates) `.ciu`
    state = machine / GITDIR_STATE_SUBDIR
    return state if _owned_real_dir(state, create) else None


def _write_private_file(path: Path, text: str, mode: int) -> None:
    """Atomically replace *path* by a new file; never follows a planted link."""
    try:
        # A runner may turn the destination into a directory; replace it, but
        # never follow a symlink (lstat says directory only for a real one).
        if stat.S_ISDIR(os.lstat(path).st_mode):
            shutil.rmtree(path)
    except FileNotFoundError:
        pass
    tmp_path = path.with_name(path.name + ".tmp")
    try:
        os.unlink(tmp_path)
    except FileNotFoundError:
        pass
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    fd = os.open(tmp_path, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
        os.fchmod(handle.fileno(), mode)
    os.replace(tmp_path, path)


def _replace_empty_dir(path: Path) -> None:
    """Make *path* a fresh empty directory without following a planted link."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISDIR(info.st_mode):
            shutil.rmtree(path)
        else:
            os.unlink(path)
    os.mkdir(path, 0o755)


def remove_gitdir_artifacts(stack_dir: Path) -> list[Path]:
    """Delete the gitdir fragment and ``.ciu/gitdir/`` with the same discipline.

    Returns what was removed. A `.ciu` or `.ciu/gitdir` that is not a real
    directory owned by this user refuses.
    """
    removed: list[Path] = []
    machine = Path(stack_dir) / MACHINE_DIR
    if not _owned_real_dir(machine, False):
        return removed
    fragment = machine / GITDIR_OVERLAY_NAME
    try:
        fragment_info = os.lstat(fragment)
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISDIR(fragment_info.st_mode):
            raise ValueError(f"[CIU-215] {fragment} must not be a directory")
        os.unlink(fragment)
        removed.append(fragment)
    state = _gitdir_state_dir(stack_dir, False)
    if state is not None:
        shutil.rmtree(state)
        removed.append(state)
    return removed


def _gitdir_mount_specs(
    mount: "worktree.GitMountPlan", mode: str, state_dir: Path
) -> list[tuple[Path, Path, bool]]:
    """``(physical source, container target, read_only)`` for the common dir.

    Run-Gate's RG-NARROW/RG-86 layout (see the design note's table): ``ro`` is
    the flat read-only mount; ``rw`` keeps `worktrees/` read-only with the
    checkout's own admin dir writable on top, an empty read-only `hooks/`,
    read-only `info/` and pointer files. The config files get sanitized
    copies in both modes. Local checks run on LOGICAL paths only; every bind
    source is translated into the daemon namespace and never stat-ed.
    """
    from .gitconfig_sanitize import (
        MAX_GIT_OVERLAYS, GitConfigError, require_regular_config,
        sanitized_git_config_text, scan_modules,
    )

    common, admin = mount.common, mount.admin
    read_only = mode == "ro"
    # Phase 1, read-only and fail-closed: every config candidate and the
    # `modules` tree are checked with lstat BEFORE anything is written. In `rw`
    # the runner can write the common dir, so a symlink at any of these names is
    # hostile or broken; skipping it would leave the unsanitized original
    # mounted, so it refuses (N1).
    try:
        if not require_regular_config(common / "config"):
            raise ValueError(
                f"[CIU-215] git config {common / 'config'} is missing; cannot "
                "build the credential-free overlay"
            )
        targets = [common / "config"] + [
            path for path in (common / "config.worktree", admin / "config.worktree")
            if require_regular_config(path)
        ]
        module_dirs, module_configs = scan_modules(common / "modules")
        siblings = [
            path for path in sorted((common / "worktrees").glob("*/config.worktree"))
            if path not in targets and require_regular_config(path)
        ]
    except GitConfigError as exc:
        raise ValueError(str(exc)) from exc
    extra = module_configs + siblings
    if len(extra) > MAX_GIT_OVERLAYS:
        raise ValueError(
            f"[CIU-215] {common} holds {len(extra)} submodule/sibling git config "
            f"files; more than {MAX_GIT_OVERLAYS} cannot be sanitized safely"
        )
    specs: list[tuple[Path, Path, bool]] = [(mount.physical(common), common, read_only)]
    # The checkout's gitfile sits under the checkout mount (which the runner
    # mounts read-write), not under the common dir, so it needs its own
    # read-only bind in BOTH modes: otherwise the runner could repoint host
    # git at a gitdir it controls (hooks, config run on the host).
    if not _regular_file(mount.gitfile):
        raise ValueError(
            f"[CIU-215] the git worktree pointer is not a regular file: {mount.gitfile}"
        )
    specs.append((mount.physical(mount.gitfile), mount.gitfile, True))
    if not read_only:
        # The own admin dir lives under `worktrees/`, which therefore exists.
        worktrees = common / "worktrees"
        specs.append((mount.physical(worktrees), worktrees, True))
        specs.append((mount.physical(admin), admin, False))
        for name in ("hooks", "info"):
            if not _real_dir(common / name):
                raise ValueError(
                    f"[CIU-215] the shared git {name} directory is missing or "
                    f"unsafe: {common / name}"
                )
        empty_hooks = state_dir / _GITDIR_HOOKS_EMPTY
        _replace_empty_dir(empty_hooks)
        specs.append((mount.physical(empty_hooks), common / "hooks", True))
        specs.append((mount.physical(common / "info"), common / "info", True))
        # Submodule git dirs under `modules/**` carry their own hooks and info;
        # they get the same overlays (same enumeration as the module configs).
        if len(module_dirs) > MAX_GIT_OVERLAYS:
            raise ValueError(
                f"[CIU-215] {common} holds {len(module_dirs)} submodule git "
                f"directories; more than {MAX_GIT_OVERLAYS} cannot be protected safely"
            )
        for module in module_dirs:
            for name in ("hooks", "info"):
                inner = module / name
                try:
                    inner_mode = os.lstat(inner).st_mode
                except FileNotFoundError:
                    # Accepted limit: a submodule git dir without `hooks/`
                    # stays runner-creatable (nothing to overlay).
                    continue
                if not stat.S_ISDIR(inner_mode):
                    raise ValueError(
                        f"[CIU-215] the submodule git {name} directory is unsafe: {inner}"
                    )
                source = empty_hooks if name == "hooks" else inner
                specs.append((mount.physical(source), inner, True))
        for pointer in (admin / "gitdir", admin / "commondir"):
            if not _regular_file(pointer):
                raise ValueError(
                    f"[CIU-215] the git worktree pointer is not a regular file: {pointer}"
                )
            specs.append((mount.physical(pointer), pointer, True))

    kept: set[str] = set()
    for index, target in enumerate(targets + extra):
        name = f"{index}.config"
        kept.add(name)
        try:
            require_regular_config(target)  # re-lstat right before the read
            text = sanitized_git_config_text(target)
        except GitConfigError as exc:
            raise ValueError(str(exc)) from exc
        copy_path = state_dir / name
        # 0644: the runner's user must be able to read the credential-free copy.
        _write_private_file(copy_path, text, 0o644)
        specs.append((mount.physical(copy_path), target, True))
    with os.scandir(state_dir) as entries:
        for entry in list(entries):
            if (
                _STALE_COPY_RE.fullmatch(entry.name)
                and entry.name not in kept
                and entry.is_file(follow_symlinks=False)
            ):
                os.unlink(entry.path)
    return specs


def write_gitdir_overlay(
    stack_dir: Path,
    compose_yaml_text: str,
    table: "config_model.LinkedWorktreeConfig",
    mount: "worktree.GitMountPlan",
) -> Path | None:
    """Write the CIU-215 git common-dir fragment; ``None`` if nothing to mount.

    A sibling of :func:`write_ownership_overlay`. Selected services are the
    ``services`` list (an unknown name refuses) or every service. A service
    that already mounts the common dir or an ancestor of it keeps its own
    mount: it is skipped with one INFO line.
    """
    import yaml as _yaml

    doc = _yaml.safe_load(compose_yaml_text) or {}
    services = doc.get("services") if isinstance(doc, dict) else None
    if not isinstance(services, dict) or not services:
        remove_gitdir_artifacts(stack_dir)
        return None
    names = [str(name) for name in services]
    if table.services is not None:
        unknown = [name for name in table.services if name not in names]
        if unknown:
            raise ValueError(
                f"[CIU-215] linked_worktree.services names {', '.join(map(repr, unknown))}, "
                f"which is not a service of this stack (services: {', '.join(names)})"
            )
        names = [name for name in names if name in table.services]

    common = os.path.normpath(mount.common)
    selected: list[str] = []
    own_targets: dict[str, list[str]] = {}
    for name in names:
        own_targets[name] = _service_volume_targets(services[name])
        covering = [
            target for target in own_targets[name]
            if _target_covers(target, common)
        ]
        if covering:
            print(
                f"[INFO] [CIU-215] service '{name}' already mounts {covering[0]}, "
                f"which covers the git common dir {common}; its own mount is kept",
                flush=True,
            )
        else:
            selected.append(name)
    if not selected:
        remove_gitdir_artifacts(stack_dir)
        return None

    top = os.path.normpath(mount.top)
    repo_root = os.path.normpath(mount.repo_root)
    unknown_target = any(
        "$" in target for name in selected for target in _service_raw_targets(services[name])
    )
    if not unknown_target and not any(
        _covers_checkout(target, top, repo_root)
        for name in selected for target in own_targets[name]
    ):
        logger.warning(
            "[CIU-215] no selected service mounts the checkout at its own path %s; "
            "the read-only gitfile bind then protects only that path, so a "
            "service that mounts the checkout elsewhere (for example /app) can "
            "still rewrite its .git file there",
            top,
        )

    state_dir = _gitdir_state_dir(stack_dir, True)
    specs = _gitdir_mount_specs(mount, table.git_common_dir, state_dir)
    gitfile = os.path.normpath(mount.gitfile)
    # A service that already binds the gitfile itself keeps its own bind
    # (the project's mount wins); an ancestor mount does not count.
    fragment = {
        "services": {
            name: {"volumes": [
                _gitdir_bind(*spec) for spec in specs
                if not (str(spec[1]) == gitfile and gitfile in own_targets[name])
            ]}
            for name in selected
        }
    }
    path = Path(stack_dir) / MACHINE_DIR / GITDIR_OVERLAY_NAME
    text = _yaml.safe_dump(fragment, sort_keys=False, default_flow_style=False)
    _write_private_file(path, text, 0o644)
    return path


def acquire_instance_lease(repo_root: Path) -> Any:
    """S16.9 — acquire/renew this instance's ``held`` lease before `up` runs.

    Two independent gates, both of which must pass, and either of which alone
    means "do nothing at all":

    1. ``[ciu.worktree].lease_ttl_hours`` is configured (no default — see
       :func:`worktree.resolve_lease_ttl_hours`);
    2. this checkout is a MANAGED worktree instance (it has a lifecycle
       record). A PRIMARY/unmanaged checkout never acquires a lease.

    Deliberately BEFORE the compose invocation, not after it: a run that
    crashes halfway has still created containers, and the ownership claim
    over them must already be on disk. Claiming slightly too early is
    recoverable (`ciu clean` clears it); claiming too late is the orphaned-
    resource hole CIU-25 exists to close.
    """
    ttl_hours = worktree.resolve_worktree_lease_ttl(repo_root)
    if ttl_hours is None:
        return None
    return worktree.acquire_own_lease(repo_root, ttl_hours=ttl_hours)


# ===========================================================================
# E. PIPELINE — main_execution (S8.3)
# ===========================================================================


def main_execution(
    working_dir: Path,
    compose_file: str = CIU_COMPOSE_TEMPLATE,
    mode_name: Optional[str] = None,
    dry_run: bool = False,
    reset: bool = False,
    yes: bool = False,
    print_context: bool = False,
    render_toml: bool = False,
    define_root: Optional[Path] = None,
    skip_hostdir_check: bool = False,
    skip_hooks: bool = False,
    skip_secrets: bool = False,
    remove_secrets: bool = False,
    generate_env: bool = False,
    update_cert_permission: bool = False,
    auto_connect_network: Optional[bool] = None,
    compose_profiles: Optional[list[str]] = None,
    ciu_context: Optional[dict] = None,
    primary_image_references: set[str] | Callable[[], set[str]] | None = None,
    derive_ciu_context: bool = False,
    _prepare_only: bool = False,
    topology_overrides: Optional[dict] = None,
) -> dict:
    """Run the S8.3 pipeline for one stack. Returns a result dict with 'status'.

    *topology_overrides* (CIU-208 / S7.4): the active profiles' accumulated
    ``topology_overrides`` (``Profile.topology_overrides``), deep-merged over
    ``topology`` of the global chain this call renders, before the selection
    record check and the stack render. Only the overridden keys change, so
    layers below the repo root keep every other value. ``None`` (every caller
    that is not profile-mode ``ciu up``) leaves the chain untouched.

    *mode_name* (CIU-249 carve (a)): the ``--mode`` the invocation named. ``None``
    means "no flag": the root's declared ``[deploy] default_mode`` applies, and
    a root that declares neither renders no mode at all (byte-identical to
    before CIU-249). Resolution happens right after the global render — before
    the selection record, the workspace network and every Docker mutation — so
    an unknown mode is a config refusal (exit 2) that names the modes the
    consumer declared. The resolved mode's ``env_overrides`` are applied to the
    process environment for this call and restored in the ``finally`` below;
    its override templates are rendered into ``.ciu/rendered/`` and merged
    after the base render as real Compose overlays; its ``name``/``repeat``
    reach templates as ``ciu.mode``.

    *compose_profiles* (P10 / S7.4): compose profile names joined into the
    compose process env's ``COMPOSE_PROFILES`` (step 16, via
    composefile.compose_process_env). The deploy orchestrator passes
    ``service.profiles + profile.compose_profiles`` here so the right compose
    services are activated; ``None`` means no profiles (single-stack ``ciu``).

    *ciu_context* (S3.12 / CIU-44): the deployment-selection facts
    (``selected_profiles`` / ``deployed_stacks``, see
    ``profiles.render_ciu_context``) exposed to templates as ``ciu.*`` and to
    hooks on the HookContext. ``None`` omits them — template references fail
    loudly rather than seeing an empty selection.

    *derive_ciu_context* (CIU-205, the single-stack ``ciu up --dir`` path):
    with no *ciu_context*, build it after the environment bootstrap from this
    checkout's default selection, resolved exactly as a plain ``ciu up``
    resolves it (``deploy.resolve_profiles``: ``[ciu.instance]
    service_profiles``, then ``CIU_SERVICES_PROFILE``, else the default
    profile), with ``deployed_stacks`` = this one stack.

    Whenever selection facts exist, the opt-in selection record (CIU-205,
    ``[ciu.selection_record]``) is enforced after the global render: a
    conflicting selection refuses (ValueError, exit 2), and a deploying run
    (not dry-run/render/print/prepare-only) records the first selection.
    """
    working_dir = Path(working_dir).resolve()
    result: dict = {"status": "success", "dry_run": dry_run}

    print("[INFO] Checking runtime dependencies...", flush=True)
    check_runtime_dependencies()

    original_cwd = Path.cwd()
    # CIU-249: what a resolved mode's env_overrides displaced, restored in the
    # `finally` above. Declared before the try so the finally can always read it.
    mode_env_saved: dict[str, Optional[str]] = {}
    try:
        os.chdir(working_dir)

        # ---- Step 1: load env (S2) ----
        print("[STEP 1/17] Loading workspace environment...", flush=True)
        try:
            bootstrap_workspace_env(
                start_dir=working_dir,
                define_root=define_root,
                defaults_filename=GLOBAL_CONFIG_DEFAULTS,
                generate_env=generate_env,
                update_cert_permission=update_cert_permission,
                required_keys=REQUIRED_KEYS_CORE,
                allow_identity_repair=(
                    not dry_run and not print_context and not render_toml
                ),
                offline=dry_run,
            )
        except WorkspaceEnvError:
            raise  # exit 3 via main()

        # CIU-248: an offline root's identity carries the placeholder Docker
        # group id. Renders, print-context and dry runs never consume it; every
        # verb that would create hostdirs, materialize secrets or start a
        # container refuses here, BEFORE any of that work begins.
        if not (dry_run or render_toml or print_context):
            refuse_offline_gid()

        # S1.2 — enforce from working_dir (the invocation / --dir target), the same
        # source deploy.py's render path now uses via the shared helper.
        enforce_standalone_root(working_dir)

        # The selected root comes from the nearest committed marker (or the
        # explicit override). REPO_ROOT is seeded as an output for child
        # processes after this decision and cannot redirect it.
        repo_root = resolve_env_root(working_dir, define_root, GLOBAL_CONFIG_DEFAULTS)
        os.environ["REPO_ROOT"] = str(repo_root)

        if ciu_context is None and derive_ciu_context:
            # CIU-221: the `--dir` path resolves the checkout's default
            # selection ONCE, exactly as profile mode does, and carries the
            # profile's accumulated topology_overrides into the render below.
            # An explicit `topology_overrides` argument (profile mode,
            # CIU-208) is the resolved profile's own answer and is never
            # overridden by this derivation.
            ciu_context, derived_topology = single_stack_selection(
                repo_root, working_dir,
            )
            if topology_overrides is None and derived_topology:
                topology_overrides = derived_topology

        # ---- Step 2: render global chain (S3.3) ----
        print("[STEP 2/17] Rendering global configuration...", flush=True)
        global_config = (
            config_model.render_global_chain(
                working_dir, repo_root, ciu_context=ciu_context
            )
            if ciu_context is not None
            else config_model.render_global_chain(working_dir, repo_root)
        )
        if topology_overrides:
            global_config["topology"] = config_model.deep_merge(
                global_config.get("topology", {}), topology_overrides
            )

        log_level = global_config.get("deploy", {}).get("log_level", "INFO")
        configure_logging(log_level)

        # ---- CIU-249 carve (a): resolve the named operational mode (S7.4-sibling) ----
        # A mode is WHICH FILES GET RENDERED. Resolution is here, BEFORE the
        # selection record, `ensure_workspace_network` and every Docker
        # mutation: an unknown mode must refuse (exit 2) naming the declared
        # modes, never start a stack and fail later.
        mode = config_model.resolve_mode(global_config, mode_name)
        if mode is not None:
            # ---- CIU-249 carve (b): a completed one-time mode is not repeated ----
            # The conjunction of the consumer's CURRENT declaration
            # (``repeat = "refuse"``) and THIS stack's own completion fact
            # (`ciu.mode_record`), so a mode declared ``allow`` is never refused
            # and a mode that never SUCCEEDED here is never refused. Render-only
            # paths are exempt: `--render-toml`/`--print-context` run no install
            # and exist to INSPECT a stack, including one already installed.
            # Every other path refuses — `--dry-run` included — because the
            # command itself is the repeat, even when it would mutate nothing.
            if not (render_toml or print_context):
                refusal = mode_record.repeat_refusal(
                    working_dir, mode.name, mode.repeat,
                )
                if refusal is not None:
                    raise ValueError(refusal)
            print(
                f"[INFO] [CIU-249] mode '{mode.name}' "
                f"({len(mode.compose_templates)} override template(s), "
                f"repeat={mode.repeat})",
                flush=True,
            )
            mode_env_saved.update(_apply_mode_env(mode.env_overrides))
            # `ciu.mode` is a defined fact for the rest of this invocation, so
            # the stack render and every compose/configfile render can branch
            # on it (StrictUndefined still catches a typo'd key).
            ciu_context = dict(ciu_context or {})
            ciu_context["mode"] = mode.render_context()
        else:
            # ---- CIU-249 carve (b): a bare `up` REPORTS the last completed mode ----
            # It does not SELECT it. Reselecting a completed ``repeat = "refuse"``
            # mode would silently re-run the one-time install the refusal above
            # forbids, and reselecting any other recorded mode would make a bare
            # `up` depend on remote state instead of the consumer's config; the
            # declared ``[deploy] default_mode`` stays the one deterministic
            # answer. The record is still read, because knowing what the stack
            # last completed is the operator's context for the next mode.
            last = _last_completed_mode(working_dir)
            if last is not None:
                print(
                    f"[INFO] [CIU-249] this stack's last COMPLETED mode was "
                    f"'{last['mode']}' (at {last['at']}); a bare `ciu up` renders "
                    "the declared default mode (or no mode), never a recorded one",
                    flush=True,
                )

        # CIU-205: the opt-in selection record, before any Docker mutation.
        if ciu_context is not None and not render_toml and not print_context:
            selection_record.enforce(
                repo_root, global_config, list(ciu_context.get("selected_profiles") or ()),
                write=not dry_run and not _prepare_only,
            )

        auto_connect_setting = global_config.get("ciu", {}).get("auto_connect_network", True)
        if auto_connect_network is not None:
            auto_connect_setting = auto_connect_network

        # ---- Step 3: render stack (S3.1/S3.4) ----
        print("[STEP 3/17] Rendering stack configuration...", flush=True)
        stack_config = (
            config_model.render_stack(
                working_dir,
                global_config,
                preserve_state=True,
                ciu_context=ciu_context,
            )
            if ciu_context is not None
            else config_model.render_stack(working_dir, global_config, preserve_state=True)
        )

        if render_toml:
            print("[SUCCESS] Rendered CIU TOML files (ciu.global.toml, ciu.toml)", flush=True)
            return result

        ensure_workspace_network(
            auto_connect=auto_connect_setting,
            verify_managed_instance=True,
            # CIU-162: a dry run REPORTS the create/attach it would perform and
            # performs neither. `_prepare_only` (CIU-141) is a real start's
            # preparation, not a dry run, so it still creates the network.
            plan_only=dry_run and not _prepare_only,
        )

        # ---- Step 4: merge (S3.3) ----
        print("[STEP 4/17] Merging configurations...", flush=True)
        merged = config_model.deep_merge(global_config, stack_config)

        # ---- Step 5: validate (S11) ----
        print("[STEP 5/17] Validating merged configuration (S11)...", flush=True)
        root_key = config_model.validate_stack_shape(stack_config)
        config_model.validate_stack_provisioning(stack_config, source=str(working_dir))
        # CIU-215: an invalid opt-in table refuses on every checkout, before
        # any hook or compose work, not only where the mount would be written.
        linked_worktree = config_model.validate_linked_worktree_table(
            merged.get(root_key, {})
        )
        # CIU-226: the defaults-side hook-name lockdown (S9.1a) is
        # SHAPE-validated here, beside CIU-215's table and for the same reason —
        # a malformed declaration must refuse on every checkout rather than sit
        # there looking live while the merge silently ignores it. Whether a
        # required hook is still DECLARED after the merge is a merged-config
        # fact, enforced by `ciu check`'s `hooks-required` stage (which every
        # `ciu up` runs as its static preflight, CIU-64), not by shape.
        config_model.validate_required_hooks(merged.get(root_key, {}))
        # QOL-11: declared layouts/exec-targets/vendor_images are GLOBAL-scope
        # keys under [deploy]/[ciu] — validate against global_config (never
        # stack_config/merged), so a malformed declaration is caught on every
        # single-stack run, not only when this run's own --layout/exec/
        # provenance feature is invoked.
        try:
            config_model.validate_declared_features(global_config, hosts.load_hosts(repo_root))
        except worktree.WorktreeError as exc:
            # exec-target shape (S16.7) raises WorktreeError, not ValueError;
            # it is an S11 validation-shape failure like its Step-5 siblings
            # (validate_stack_shape/validate_stack_provisioning) — S10.3 exit 2.
            raise ValueError(str(exc)) from exc
        specs = secret_directives.discover(root_key, merged)

        misplaced = secret_directives.find_misplaced(merged, stack_root_key=root_key)
        if misplaced:
            paths = ", ".join(p for p, _ in misplaced)
            raise ValueError(
                f"[S4.5/S4.1] secret directive(s) or secrets table(s) found outside the "
                f"'{root_key}.secrets' scope at: {paths}. Move them under the stack root key's "
                "secrets table, or remove them."
            )

        _check_gitignore(working_dir)

        ciu_cfg = merged.get("ciu", {})
        # S2.3: require_fqdn defaults FALSE (v1 defaulted True — fixed).
        if ciu_cfg.get("require_fqdn", False) and not os.environ.get("PUBLIC_FQDN"):
            raise ValueError("[S2.3] ciu.require_fqdn is true but PUBLIC_FQDN is empty.")
        if ciu_cfg.get("require_certs", False):
            validate_required_certs()  # S2.4 — validates PUBLIC_TLS_* as given

        stack_toml_path = working_dir / STACK_CONFIG_RENDERED

        # ---- Step 6: optional reset ----
        if reset:
            print("[STEP 6/17] Resetting service...", flush=True)
            reset_service(
                merged, working_dir,
                compose_file=compose_file,
                remove_secrets=remove_secrets,
                assume_yes=yes,
                specs=specs,
                repo_root=repo_root,
            )
            print("[SUCCESS] Service reset complete", flush=True)

        # ---- Step 7: auto-generate (S3.9) ----
        print("[STEP 7/17] Auto-generating values (UID, GID, BUILD_VERSION)...", flush=True)
        merged = auto_generate_values(merged)

        # ---- Step 8: hostdirs (S6) + DooD preflight (S1.5) ----
        if skip_hostdir_check:
            print("[STEP 8/17] --skip-hostdir-check: skipping hostdir creation/validation", flush=True)
        else:
            print("[STEP 8/17] Creating volume directories...", flush=True)
            # CIU-227: `--dry-run` creates NO hostdir at all (it resolves, checks
            # and reports only). `_prepare_only` (CIU-141) is not a dry run in
            # that sense — it renders a stack for a real start and still creates
            # its declared hostdirs.
            create_hostdirs(
                merged, working_dir, repo_root=repo_root,
                plan_only=dry_run and not _prepare_only,
            )

        # DooD preflight once before the first daemon bind use (S1.5).
        _dood_preflight(to_physical_path(working_dir, repo_root=repo_root))

        # Secret store-file map for hook contexts (S9.3).
        def _secret_file(name: str) -> Path:
            for s in specs:
                if s.name == name:
                    if s.kind == "ASK_FILE":
                        p = Path(s.locator)
                        return p if p.is_absolute() else working_dir / p
                    if s.kind == "GEN_LOCAL":
                        return secret_materialize.project_store(repo_root) / s.locator
                    return secret_materialize.stack_store(working_dir) / s.name
            # CIU-102: a hook-persisted secret (S9.4a) has no directive, so it
            # is found through the stack's provenance sidecar. A name never
            # persisted still raises.
            if name in secret_materialize.read_hook_manifest(working_dir):
                return secret_materialize.hook_secret_store(working_dir, name)
            raise KeyError(name)

        # S3.12 / CIU-44: identity + selection facts on the hook context, so
        # ciu-conforming hooks read them from ctx instead of re-parsing the
        # identity record or trusting ambient environment state.
        #
        # CIU-62: this is the REAL-RUN twin of deploy.py's `_workspace_identity`
        # (the `ciu check` preflight builds the same two HookContext fields),
        # and it carried the identical gap. The read fails three unrelated ways
        # — `OSError` (the read), `UnicodeDecodeError` (a non-UTF-8 byte) and a
        # malformed table — and before CIU-62 a non-UTF-8 record escaped here
        # and crashed `ciu up` at STEP 12 with a raw traceback. CIU-75 moved
        # the SOURCE to the `[ciu.instance.generated]` table (its own file
        # since ciu-P47) and the
        # reader now normalizes all three to `WorkspaceEnvError`, so one name
        # covers what three used to. The degradation it falls back to is
        # deliberately unchanged: `{}`, so `ctx.instance_id` / `ctx.network`
        # are None exactly as during a run outside a provisioned workspace.
        # Both preflight and real run must answer this question the same way,
        # or a hook's `validate_config` would see an identity its own `run()`
        # will not.
        _facts_path = generated_facts_path(repo_root)
        _hook_identity: dict = {}
        _hook_identity_unreadable = False
        try:
            _hook_identity = read_generated_facts(repo_root)
        except WorkspaceEnvError as _identity_exc:
            # CIU-62 review ruling — the twin of deploy._workspace_identity's
            # own warning, and it must stay a PAIR with it. The `{}`
            # degradation is deliberate (preflight and real run must answer
            # the identity question identically), but silence made it
            # indistinguishable from a genuinely unmanaged workspace: a hook
            # reading `ctx.instance_id is None` had no way to tell "genuinely
            # unmanaged" from "corrupt, swallowed". CIU-80: both sites now
            # additionally set `ctx.identity_unreadable = True` here, so a hook
            # can branch on the distinction itself, not just read a log line.
            # CIU-75 note: CIU-80's own version of this guard was
            # `if _env_path.is_file()`, which called a DIRECTORY where the
            # record belongs "absent" and so left the flag False on a path that
            # plainly exists and cannot be read. The reader draws the line now
            # — it returns `{}` only for a genuinely absent overlay or one with
            # no generated table, and raises for every present-but-unreadable
            # form — so the flag is true exactly when CIU-80 says it should be.
            print(
                f"[WARN] [S3.12] could not read workspace identity from "
                f"{_facts_path}: {_identity_exc}. Hook context identity "
                "(instance_id, network) will be None for this run — repair "
                "with `ciu env generate`",
                flush=True,
            )
            _hook_identity = {}
            _hook_identity_unreadable = True

        ctx = hooks_runner.HookContext(
            point="", stack_dir=working_dir, repo_root=repo_root, secret_file=_secret_file,
            selected_profiles=(
                tuple(ciu_context.get("selected_profiles") or [])
                if ciu_context else None
            ),
            deployed_stacks=(
                tuple(ciu_context.get("deployed_stacks") or [])
                if ciu_context else None
            ),
            # CIU-75's renamed fact keys + CIU-80's flag. Its twin is
            # deploy._check_hooks_for_stack's HookContext; the two must stay
            # identical in BOTH halves (S3.12/CIU-44 pairing).
            instance_id=_hook_identity.get("instance_id"),
            network=_hook_identity.get("network"),
            identity_unreadable=_hook_identity_unreadable,
        )

        # S9.3 / CIU-4: readiness helpers on the hook context so service-touching
        # hooks don't race `docker compose up -d`. wait_healthy resolves a service
        # name to its project-scoped container and polls Docker health; wait_tcp is
        # a dependency-free port probe for images that expose no healthcheck.
        _deploy_cfg = merged.get("deploy", {})
        _project = _deploy_cfg.get("project_name")
        _env_tag = _deploy_cfg.get("environment_tag")

        def _container_status(service: str) -> str:
            cname = (
                f"{_project}-{_env_tag}-{service}"
                if _project and _env_tag
                else service
            )
            try:
                res = procutil.docker(
                    ["inspect", "--format", "{{json .State}}", cname], check=False
                )
            except FileNotFoundError:
                return "not-found"
            if res.returncode != 0 or not (res.stdout or "").strip():
                return "not-found"
            try:
                state = json.loads(res.stdout)
            except (ValueError, TypeError):
                return "not-found"
            return _health.classify(state)

        def _wait_healthy(
            service: str, *, timeout_s: float = 120.0, interval_s: float = 2.0
        ) -> bool:
            return _health.wait_healthy(
                lambda: _container_status(service),
                timeout_s=timeout_s,
                interval_s=interval_s,
            )

        def _wait_tcp(
            host: str, port: int, *, timeout_s: float = 30.0, interval_s: float = 0.5
        ) -> bool:
            return _health.wait_tcp(
                host, port, timeout_s=timeout_s, interval_s=interval_s
            )

        ctx.wait_healthy = _wait_healthy
        ctx.wait_tcp = _wait_tcp

        def _hooks_for(point: str) -> list:
            return list(merged.get(root_key, {}).get("hooks", {}).get(point, []))

        # S9.4a — every name this stack declares via an S4.1 directive. A
        # `persist:'secret'` return colliding with one of these is refused
        # (S4.6's uniqueness rule, now spanning both channels that can produce
        # a store file). Computed from the SAME `specs` Step 5 discovered, so
        # the two channels can never disagree about what is declared.
        declared_secret_names = frozenset(spec.name for spec in specs)

        # ---- Step 9: pre_secrets hooks (S9) ----
        if skip_hooks:
            print("[STEP 9/17] --skip-hooks: skipping pre_secrets hooks", flush=True)
        else:
            pre_secrets = _hooks_for("pre_secrets")
            if pre_secrets:
                print(f"[STEP 9/17] Running {len(pre_secrets)} pre_secrets hook(s)...", flush=True)
                ctx.point = "pre_secrets"
                hooks_runner.run_hooks(
                    pre_secrets, "pre_secrets", merged, ctx, stack_toml_path,
                    declared_secret_names=declared_secret_names,
                )

        # ---- Step 10: secrets (S4) ----
        materialized: dict = {}
        if skip_secrets:
            print("[STEP 10/17] --skip-secrets: skipping materialization and overlay", flush=True)
        else:
            print("[STEP 10/17] Resolving and materializing secrets...", flush=True)
            vault = None
            if any(s.kind in ("ASK_VAULT", "GEN_TO_VAULT") for s in specs):
                addr = vault_addr_from_config(merged)
                token = resolve_vault_token(merged, repo_root)
                if token is None:
                    raise VaultError(
                        "[S4.16] vault-backed secrets are declared but no Vault token "
                        "resolved (VAULT_TOKEN env, vault.token_file, or the vault "
                        "stack's hook-persisted 'root_token' secret store file, "
                        "S9.4a). Aborting before any container starts."
                    )
                vault = VaultKV2(addr, token)
            materialized = secret_materialize.materialize(
                specs, stack_dir=working_dir, repo_root=repo_root, vault=vault, assume_yes=yes,
            )
            for spec in specs:
                if spec.expose_env:
                    print(
                        f"[NOTICE] secret '{spec.name}' is exposed into the compose env as "
                        f"${{{spec.expose_env}}} (S4.19 — discouraged escape hatch)",
                        flush=True,
                    )

        # ---- Step 11: pre_compose hooks (S9) ----
        if skip_hooks:
            print("[STEP 11/17] --skip-hooks: skipping pre_compose hooks", flush=True)
        else:
            pre_compose = _hooks_for("pre_compose")
            if pre_compose:
                print(f"[STEP 11/17] Running {len(pre_compose)} pre_compose hook(s)...", flush=True)
                ctx.point = "pre_compose"
                hooks_runner.run_hooks(
                    pre_compose, "pre_compose", merged, ctx, stack_toml_path,
                    declared_secret_names=declared_secret_names,
                )

        # ---- Step 12: configfiles (S5) ----
        print("[STEP 12/17] Rendering configfiles...", flush=True)

        def _secret_value(name: str) -> str:
            if name in materialized:
                value = materialized[name].value
                if value is None:
                    raise ValueError(
                        f"[S5.4] secret '{name}' is ASK_FILE; its content is referenced in "
                        "place and can never be embedded in a configfile template."
                    )
                return value
            raise ValueError(
                f"[S5.4] configfile requested secret('{name}') but it is not materialized "
                "(declare it in a secrets table, and do not run with --skip-secrets)."
            )

        configfile_mounts = (
            composefile.render_configfiles(
                working_dir, root_key, merged, _secret_value, ciu_context=ciu_context
            )
            if ciu_context is not None
            else composefile.render_configfiles(
                working_dir, root_key, merged, _secret_value
            )
        )

        # ---- Step 13: render compose template (S4.21) ----
        print("[STEP 13/17] Rendering compose template...", flush=True)
        guarded = composefile.guard_config(merged, specs)

        if print_context:
            print("\n[CONTEXT] Merged configuration (secrets redacted, S4.23):", flush=True)
            print(json.dumps(composefile.redact_config(merged, specs), indent=2, default=str), flush=True)

        compose_template = working_dir / compose_file
        if compose_template.suffix == ".j2":
            if ciu_context is not None:
                rendered_compose = composefile.render_compose(
                    compose_template, guarded, ciu_context=ciu_context
                )
            else:
                rendered_compose = composefile.render_compose(compose_template, guarded)
            output_path = working_dir / CIU_COMPOSE_OUTPUT
        else:
            rendered_compose = compose_template.read_text(encoding="utf-8")

        # CIU-117: use the current linked checkout's identity at the final
        # Compose boundary, after templates and environment values resolve.
        # Vendor references have no matching build declaration and stay as-is.
        rendered_compose = scope_worktree_compose_images(
            repo_root,
            rendered_compose,
            primary_image_references=primary_image_references,
            check_primary_image_map=not dry_run,
            **worktree.image_scope_kwargs(merged),
        )
        if compose_template.suffix == ".j2":
            # S8.4: atomic write via tmp sibling + os.replace (no partial write).
            tmp_path = output_path.with_suffix(".yml.tmp")
            tmp_path.write_text(rendered_compose, encoding="utf-8")
            os.replace(tmp_path, output_path)

        # ---- Step 13b: render the resolved mode's override templates (CIU-249) ----
        # Each declared template is resolved in THIS stack's own directory, so a
        # mode is per-stack opt-in: a stack that does not carry one keeps its
        # base render and says so (never a silent no-op). The rendered artifact
        # lives in .ciu/rendered/, which `reset_service` already tears down.
        mode_file_args: list[str] = []
        mode_overlay_texts: list[str] = []
        for template_name in (mode.compose_templates if mode is not None else ()):
            mode_source = working_dir / template_name
            if not mode_source.is_file():
                print(
                    f"[INFO] [CIU-249] mode '{mode.name}': {template_name} is not "
                    "present in this stack; its base render is used unchanged",
                    flush=True,
                )
                continue
            if mode_source.suffix == ".j2":
                # A resolved mode ALWAYS carries ciu facts (its own resolution
                # built the `mode` entry above), so the render context is
                # never None here — unlike the base render, which may run
                # outside a deployment render.
                mode_text = composefile.render_compose(
                    mode_source, guarded, ciu_context=ciu_context
                )
            else:
                # A plain (non-Jinja) compose fragment is already static; it is
                # still published under .ciu/rendered so ONE teardown covers it.
                mode_text = mode_source.read_text(encoding="utf-8")
            # S4.22: the mode overlay is compose text this stack will run, so
            # it gets the same secret leak scan the base render gets.
            composefile.leak_scan(mode_text, materialized)
            mode_overlay_texts.append(mode_text)
            mode_file_args.append(
                composefile.write_rendered_mode_overlay(
                    working_dir, template_name, mode_text
                )
            )
            print(
                f"[INFO] [CIU-249] mode '{mode.name}': merged {template_name}",
                flush=True,
            )
        result["mode"] = mode.name if mode is not None else None
        result["mode_file_args"] = list(mode_file_args)

        # ---- Step 14: leak scan (S4.22) + consumption (S4.20) ----
        print("[STEP 14/17] Scanning rendered compose for leaks...", flush=True)
        composefile.leak_scan(rendered_compose, materialized)
        declared_names = {s.name for s in specs}
        hook_consumed = {
            spec.name for spec in specs
            if getattr(spec, "consumed_by", None) == "hook"
        }
        unconsumed = composefile.validate_consumption(
            rendered_compose,
            declared_names,
            configfile_mounts=configfile_mounts,
            hook_consumed=hook_consumed,
        )
        for name in unconsumed:
            print(f"[WARN] declared secret '{name}' is consumed by no channel (S4.20)", flush=True)

        # ---- Step 15: overlay (S4.17/S8.1/S15/S17.4) ----
        print("[STEP 15/17] Generating overlay...", flush=True)
        governance_config = governance.resolve_stack_governance(
            merged.get(root_key, {}).get("governance"), global_config
        )
        image_revisions = _build_image_revisions(rendered_compose)
        overlay_path = composefile.generate_overlay(
            working_dir, materialized, configfile_mounts,
            repo_root=repo_root, physical_root=None,
            compose_yaml_text=rendered_compose,
            governance=governance_config,
            image_revisions=image_revisions,
        )
        # S4.22 completeness: scan the overlay for secret leaks too.
        if overlay_path is not None and overlay_path.exists():
            composefile.leak_scan(overlay_path.read_text(encoding="utf-8"), materialized)

        # S16.9 (CIU-25 substrate): ownership labels for a MANAGED worktree
        # instance only. Written next to the overlay, merged as a separate
        # `-f` below, and removed by reset_service alongside every other
        # generated artifact.
        ownership_labels = workspace_ownership_labels(repo_root)
        ownership_path = (
            write_ownership_overlay(
                working_dir, rendered_compose, ownership_labels,
                merged_compose_texts=mode_overlay_texts,
            )
            if ownership_labels is not None
            else None
        )
        if ownership_path is not None:
            print(
                f"[INFO] [S16.9] ownership labels: "
                f"{OWNERSHIP_LABEL_INSTANCE}={ownership_labels[OWNERSHIP_LABEL_INSTANCE]}",
                flush=True,
            )
            composefile.leak_scan(
                ownership_path.read_text(encoding="utf-8"), materialized
            )

        # CIU-215: the opt-in git common-dir mount, in a LINKED worktree only.
        # A primary checkout (or a stack without the table) writes nothing and
        # its file arguments are unchanged.
        gitdir_path = None
        try:
            # F4: with the table present, "git cannot answer" refuses; only a
            # clean "not linked" is silent.
            if linked_worktree is not None:
                worktree.require_git_answers(repo_root)
                if worktree.is_linked_git_worktree(repo_root):
                    gitdir_path = write_gitdir_overlay(
                        working_dir, rendered_compose, linked_worktree,
                        worktree.git_common_dir_mount(repo_root),
                    )
        except worktree.WorktreeError as exc:
            raise ValueError(str(exc)) from exc
        if gitdir_path is None and os.path.lexists(
            working_dir / MACHINE_DIR / GITDIR_OVERLAY_NAME
        ):
            # F5: a fragment left by an earlier run (table removed, or nothing
            # left to mount) must never be referenced by a later `down -f`.
            remove_gitdir_artifacts(working_dir)
        if gitdir_path is not None:
            print(
                f"[INFO] [CIU-215] git common dir mounted "
                f"({linked_worktree.git_common_dir}) via {MACHINE_DIR}/{GITDIR_OVERLAY_NAME}",
                flush=True,
            )
            composefile.leak_scan(gitdir_path.read_text(encoding="utf-8"), materialized)

        # `up --dry-run` evaluates none of the compose inputs (it never did:
        # compose_project_name raises without deploy.project_name/
        # environment_tag). Only a real start or a prepare-only render needs them.
        if _prepare_only or not dry_run:
            compose_env = composefile.compose_process_env(
                specs, materialized, compose_profiles=compose_profiles
            )
            file_args = composefile.compose_file_args(
                working_dir, overlay_path, mode_overlays=mode_file_args
            )
            if ownership_path is not None:
                file_args += ["-f", f"{MACHINE_DIR}/{OWNERSHIP_OVERLAY_NAME}"]
            if gitdir_path is not None:
                file_args += ["-f", f"{MACHINE_DIR}/{GITDIR_OVERLAY_NAME}"]
            project = compose_project_name(global_config, working_dir)

        # ---- Step 16: compose up (S8.1) ----
        if _prepare_only:
            print("[STEP 16/17] Preparing rendered service; skipping compose up", flush=True)
            prepared = PreparedStack(
                working_dir=working_dir,
                repo_root=repo_root,
                project=project,
                file_args=file_args,
                compose_env=compose_env,
                rendered_compose=rendered_compose,
                ownership_path=ownership_path,
                config=composefile.redact_config(merged, specs),
                secret_values=frozenset(
                    str(value)
                    for secret in materialized.values()
                    if (value := getattr(secret, "value", None)) not in (None, "")
                ),
            )
            result["prepared_stack"] = prepared
            result["config"] = prepared.config
            return result
        if dry_run:
            print("[STEP 16/17] --dry-run: skipping docker compose up", flush=True)
        else:
            print("[STEP 16/17] Starting stack (docker compose up -d)...", flush=True)
            guard_container_name_owners(
                rendered_compose,
                expected_project=project,
                repo_root=repo_root,
                file_args=file_args,
                cwd=working_dir,
                env=compose_env,
            )
            guard_legacy_compose_project(working_dir, project)
            # S16.9: claim ownership BEFORE anything is created (see
            # acquire_instance_lease). A no-op unless lease_ttl_hours is
            # configured AND this checkout is a managed instance.
            acquire_instance_lease(repo_root)
            # S16.3/CIU-24 — resolve the primary-worktree policy only for an
            # actual Compose start.  Dry-run and render-only paths must remain
            # Docker/worktree-family-free: a tester container can deliberately
            # mount only the current linked worktree, not every sibling named
            # by git's host-visible worktree registry.
            worktree_cap = worktree.resolve_worktree_cap(repo_root)
            # S16.3/CIU-24 — the family-wide budget slot wraps ONLY the real
            # Compose start: candidate identity is resolved and the lock is
            # held/released entirely inside this context manager. P02's
            # post-up shared-infra join (below) deliberately stays OUTSIDE
            # it — it starts no new instance, so serializing it under the
            # capacity lock would only add unrelated contention.
            try:
                with worktree.worktree_budget_slot(
                    repo_root, worktree_cap,
                    os.environ["DOCKER_NETWORK_INTERNAL"],
                    working_dir.relative_to(repo_root),
                ):
                    docker_result = execute_docker_compose_with_logs(
                        file_args, cwd=working_dir, env=compose_env, project=project,
                        repo_root=repo_root,
                    )
            except worktree.WorktreeError as exc:
                raise ComposeError(str(exc)) from exc
            if docker_result["status"] == "error":
                raise ComposeError(docker_result["message"])
            if docker_result["status"] == "interrupted":
                result["status"] = "interrupted"
                result["message"] = "User aborted deployment"
            result["stdout"] = docker_result.get("stdout", "")

            # ---- S16.1/CIU-22: join declared shared-infra services ----
            # Only after Compose reports SUCCESS (never on "interrupted"); the
            # intent lives in THIS worktree's already-loaded environment.
            # Parsing AND joining both go through the SAME WorktreeError ->
            # ComposeError translation: a partial/malformed stored intent is
            # exactly as much "this stack's up failed" as a bad join, and
            # must fail only this stack (deploy._run_stack's `except
            # engine.ComposeError`), never escape and crash the whole run.
            if docker_result["status"] == "success":
                # ---- CIU-249 carve (c-ii): a mode CHANGE owns its residue ----
                # `up -d` reconciles only the services the NEW render selects, so
                # the previous mode's one-shot init (CIU-3) and any long-running
                # service the new render no longer declares survive it. The
                # sweep below removes them — within this checkout's ownership
                # only (CIU-141/CIU-193 semantics) and never a `ciu run` one-shot.
                # ONLY a change sweeps: re-running the SAME mode is the ordinary
                # idempotent reconcile `up` already does, and the operator's rule
                # is that a mode change never needs a teardown. A stack with no
                # record (deployed before carve (b)) counts as a change, so the
                # residue it may already carry is cleared once.
                if mode is not None:
                    previous = _last_completed_mode(working_dir)
                    if previous is None or previous["mode"] != mode.name:
                        # CIU-256: the selection is read off the COMPOSE
                        # documents this invocation is about to hand to compose
                        # (`rendered_compose` plus every rendered mode overlay —
                        # the exact `-f` set below), never off the CIU config
                        # model: services are PHASE entries there, so
                        # `merged.get("services")` is always empty, and an
                        # empty selection removed every container of the
                        # project (the ciu 7.30.0 regression). The helper
                        # refuses an indeterminate or empty selection, so a
                        # sweep always either knows what the new render selects
                        # or stops the transition.
                        selected_services = rendered_service_names(
                            rendered_compose,
                            merged_compose_texts=mode_overlay_texts,
                        )
                        removed = reconcile_mode_residue(
                            project=project,
                            repo_root=repo_root,
                            stack_dir=working_dir,
                            selected_services=selected_services,
                        )
                        if removed:
                            print(
                                f"[INFO] [CIU-249] mode transition to '{mode.name}': "
                                f"removed {len(removed)} container(s) the new render "
                                f"no longer selects: {', '.join(removed)}",
                                flush=True,
                            )
                    # Carve (b): the completion fact, written only now — after
                    # Compose reported SUCCESS and the transition reconciled — so
                    # "completed" never describes a run that failed or half
                    # transitioned. A corrupt existing record WARNS rather than
                    # failing an `up` whose containers are already running, and
                    # is left in place so the next `repeat = "refuse"` attempt
                    # still refuses loudly.
                    try:
                        mode_record.record_success(
                            working_dir, mode=mode.name, repeat=mode.repeat,
                        )
                    except ValueError as exc:
                        print(f"[WARNING] {exc}", flush=True)
                try:
                    shared_infra_intent = worktree.parse_shared_infra_config(global_config)
                    if shared_infra_intent is not None:
                        print("[STEP 16/17] Joining declared shared-infra services...", flush=True)
                        worktree.connect_shared_infra_after_up(
                            repo_root, project, shared_infra_intent
                        )
                except worktree.WorktreeError as exc:
                    raise ComposeError(str(exc)) from exc

        # ---- Step 17: post_compose hooks (S9) ----
        if skip_hooks:
            print("[STEP 17/17] --skip-hooks: skipping post_compose hooks", flush=True)
        elif result["status"] == "success":
            post_compose = _hooks_for("post_compose")
            if post_compose:
                print(f"[STEP 17/17] Running {len(post_compose)} post_compose hook(s)...", flush=True)
                ctx.point = "post_compose"
                hooks_runner.run_hooks(
                    post_compose, "post_compose", merged, ctx, stack_toml_path,
                    declared_secret_names=declared_secret_names,
                    dry_run=dry_run,
                )

        result["config"] = composefile.redact_config(merged, specs)
        return result
    finally:
        # S8.4 / B10: always restore cwd on every path, and (CIU-249) the
        # process environment a mode's declared env_overrides temporarily set.
        os.chdir(original_cwd)
        _restore_mode_env(mode_env_saved)


def single_stack_selection(repo_root: Path, stack_dir: Path) -> tuple[dict, dict]:
    """The S3.12 facts AND the profile's ``topology_overrides`` for ``--dir``.

    ``selected_profiles`` comes from the same default resolution as a plain
    ``ciu up`` (``deploy.resolve_profiles`` with no CLI names, which honours
    ``[ciu.instance] service_profiles``); ``deployed_stacks`` is exactly this
    stack, repo-relative, as for ``ciu dev``.

    The second element is the resolved profile's ACCUMULATED
    ``topology_overrides`` (S7.4). CIU-221: ``ciu up --dir`` renders the stack
    from the global chain on disk, so without it the two paths DISAGREE for
    the same selection. It is returned, never applied here: the caller
    deep-merges it over the chain THAT render produced, exactly as
    profile-mode ``ciu up`` does (CIU-208 / ``main_execution(topology_overrides
    =...)``), so a nested chain layer the profile does not override keeps its
    value. ``--dir`` still applies no profile ``env_overrides`` or
    ``compose_profiles`` — that is a separate, deliberately open decision
    (CIU-221).
    """
    from . import deploy
    from .deploy_pkg import profiles as profiles_pkg

    root = Path(repo_root).resolve()
    stack = Path(stack_dir).resolve()
    global_config = deploy.load_global_config(root, write_rendered=False)
    profile = deploy.resolve_profiles(global_config, None)
    relative = stack.relative_to(root).as_posix()
    return (
        profiles_pkg.render_ciu_context(profile, [{"path": relative}]),
        dict(profile.topology_overrides),
    )


def single_stack_ciu_context(repo_root: Path, stack_dir: Path) -> dict:
    """The S3.12 ``ciu.*`` facts alone, for a single-stack ``ciu up --dir``.

    A thin wrapper over :func:`single_stack_selection` for callers that need
    only the template/hook facts. The engine's ``--dir`` path uses the
    two-value form so it can carry the profile's ``topology_overrides`` too
    (CIU-221).
    """
    return single_stack_selection(repo_root, stack_dir)[0]


def prepare_stack(
    working_dir: Path,
    *,
    compose_file: str = CIU_COMPOSE_TEMPLATE,
    mode_name: Optional[str] = None,
    define_root: Optional[Path] = None,
    skip_hostdir_check: bool = False,
    skip_hooks: bool = False,
    compose_profiles: Optional[list[str]] = None,
    ciu_context: Optional[dict] = None,
    primary_image_references: set[str] | Callable[[], set[str]] | None = None,
) -> PreparedStack:
    """Render a stack exactly as ``ciu up`` does, without starting Compose.

    Preparation still performs the normal environment, secret, hook, configfile,
    leak-scan, overlay, and ownership-label work. It deliberately skips the
    optional reset and both Compose lifecycle hooks because no stack is started.
    """
    result = main_execution(
        working_dir=working_dir,
        compose_file=compose_file,
        mode_name=mode_name,
        define_root=define_root,
        skip_hostdir_check=skip_hostdir_check,
        skip_hooks=skip_hooks,
        compose_profiles=compose_profiles,
        ciu_context=ciu_context,
        primary_image_references=primary_image_references,
        _prepare_only=True,
    )
    prepared = result.get("prepared_stack")
    if not isinstance(prepared, PreparedStack):
        raise ComposeError("[S8.3] stack preparation completed without rendered Compose inputs")
    return prepared


def _refuse_shipped_linked_worktree(working_dir: Path, global_config: dict) -> None:
    """CIU-215: a shipped stack has no rendered template to mount into, so a
    `linked_worktree` table next to it must refuse, never be silently ignored.

    A shipped stack needs no stack config, so the config is rendered only when
    one of its files names the table at all.
    """
    for name in (config_model.STACK_CONFIG_DEFAULTS, config_model.STACK_CONFIG_OVERRIDES):
        path = working_dir / name
        if path.is_file() and "linked_worktree" in path.read_text(encoding="utf-8"):
            break
    else:
        return
    stack_config = config_model.render_stack(
        working_dir, global_config, preserve_state=False, write_rendered=False
    )
    roots = [value for key, value in stack_config.items() if key != "state"]
    if any(isinstance(root, dict) and "linked_worktree" in root for root in roots):
        raise ValueError(
            "[CIU-215] [<stack>.linked_worktree] cannot apply to a --shipped stack: "
            "CIU renders no compose template for it, so the git common-dir mount "
            "has nothing to attach to. Remove the table or run the stack without --shipped."
        )


def run_shipped(
    working_dir: Path,
    *,
    compose_file: str = SHIPPED_COMPOSE,
    dry_run: bool = False,
    define_root: Optional[Path] = None,
    generate_env: bool = False,
    update_cert_permission: bool = False,
    auto_connect_network: Optional[bool] = None,
    compose_profiles: Optional[list[str]] = None,
    primary_image_references: set[str] | Callable[[], set[str]] | None = None,
) -> dict:
    """Run a maintainer's pre-shipped compose file *through* CIU (S8.5).

    The ``--shipped`` passthrough: it does NOT require a CIU stack config
    (``ciu.defaults.toml.j2``) and performs none of the secret / overlay /
    configfile steps. It still adds the value a plain ``docker compose up``
    cannot: loads ``ciu.env`` (machine identity, S2), renders the global chain
    for the ``auto_connect_network`` setting, ensures/attaches the workspace
    network (S2.8), runs the DooD reachability preflight (S1.5), then runs
    ``docker compose -f <compose_file> up -d`` (default ``docker-compose.yml``)
    with the same cwd/project convention as the native path.

    CIU never writes *compose_file* — it is the maintainer's committed file.
    """
    working_dir = Path(working_dir).resolve()
    result: dict = {"status": "success", "dry_run": dry_run, "shipped": True}

    print("[INFO] Checking runtime dependencies...", flush=True)
    check_runtime_dependencies()

    original_cwd = Path.cwd()
    try:
        os.chdir(working_dir)

        # ---- Load env (S2) — same bootstrap as the native path's step 1 ----
        print("[SHIPPED 1/4] Loading workspace environment...", flush=True)
        bootstrap_workspace_env(
            start_dir=working_dir,
            define_root=define_root,
            defaults_filename=GLOBAL_CONFIG_DEFAULTS,
            generate_env=generate_env,
            update_cert_permission=update_cert_permission,
            required_keys=REQUIRED_KEYS_CORE,
            allow_identity_repair=not dry_run,
            offline=dry_run,
        )
        if not dry_run:
            refuse_offline_gid()

        repo_root = resolve_env_root(working_dir, define_root, GLOBAL_CONFIG_DEFAULTS)
        os.environ["REPO_ROOT"] = str(repo_root)

        # ---- Global chain only (no stack config in shipped mode) ----
        print("[SHIPPED 2/4] Rendering global configuration...", flush=True)
        global_config = config_model.render_global_chain(working_dir, repo_root)
        configure_logging(global_config.get("deploy", {}).get("log_level", "INFO"))
        auto_connect_setting = global_config.get("ciu", {}).get("auto_connect_network", True)
        if auto_connect_network is not None:
            auto_connect_setting = auto_connect_network
        ensure_workspace_network(
            auto_connect=auto_connect_setting,
            verify_managed_instance=True,
            plan_only=dry_run,   # CIU-162: a `--shipped` dry run reports only
        )

        # ---- DooD preflight (S1.5) before the first daemon bind use ----
        _dood_preflight(to_physical_path(working_dir, repo_root=repo_root))

        _refuse_shipped_linked_worktree(working_dir, global_config)

        compose_path = working_dir / compose_file
        if not compose_path.is_file():
            raise FileNotFoundError(
                f"[--shipped] no pre-shipped compose file at {compose_path}. "
                f"Ship a '{compose_file}' next to the stack, or pass -f <name>."
            )
        shipped_compose = compose_path.read_text(encoding="utf-8")
        scoped_shipped_compose = scope_worktree_compose_images(
            repo_root,
            shipped_compose,
            primary_image_references=primary_image_references,
            check_primary_image_map=not dry_run,
            **worktree.image_scope_kwargs(global_config),
        )
        try:
            shipped_image_override = image_isolation.compose_image_override(
                shipped_compose, scoped_shipped_compose
            )
        except image_isolation.ImageIsolationError as exc:
            raise ComposeError(f"[CIU-117] {exc}") from exc

        # ---- Compose up (S8.5) — no overlay, no expose_env secrets ----
        compose_env = composefile.compose_process_env(
            [], {}, compose_profiles=compose_profiles
        )
        if dry_run:
            print("[SHIPPED 3/4] --dry-run: skipping docker compose up", flush=True)
            print(f"[SHIPPED 4/4] would run: docker compose --project-directory {repo_root} -f {compose_file} up -d", flush=True)
            return result

        print(f"[SHIPPED 3/4] Starting shipped stack (docker compose -f {compose_file} up -d)...", flush=True)
        try:
            shipped_project: Optional[str] = compose_project_name(global_config, working_dir)
        except ValueError:
            # CIU-46 cutover: there is NO basename fallback. A config-less
            # shipped stack names its compose project from THIS workspace's
            # own ciu.env identity — unique per workspace AND per stack, and
            # the exact name clean's S6.4a enumeration derives from the same
            # record. (The withdrawn legacy fallback let docker derive the
            # cwd basename: identical for every checkout of the repo, so it
            # both collided across instances and escaped every teardown pass.)
            shipped_project = identity_compose_project_name(repo_root, working_dir)
            print(
                "[INFO] [S8.7] deploy.project_name/environment_tag not set — "
                f"shipped stack uses the workspace-identity compose project "
                f"'{shipped_project}'",
                flush=True,
            )
        # CIU-46 cutover: shipped_project is ALWAYS a known name now (the
        # S8.7 scoped project or the computed identity project) — the guard
        # runs unconditionally.
        guard_container_name_owners(
            scoped_shipped_compose,
            expected_project=shipped_project,
            repo_root=repo_root,
            file_args=["-f", compose_file],
            cwd=working_dir,
            env=compose_env,
        )
        guard_legacy_compose_project(working_dir, shipped_project)
        # Same S16.3 boundary as the native path: only a genuine Compose start
        # reads the primary-worktree policy.  ``--dry-run`` returned above.
        worktree_cap = worktree.resolve_worktree_cap(repo_root)
        # S16.9 — same claim-before-creation rule as the native path. A shipped
        # stack's containers are exactly as orphanable as a rendered one's, and
        # the lease is a pure record write with no generated artifact, so there
        # is no reason for the two paths to differ here. (The OWNERSHIP LABELS
        # deliberately do NOT follow: they are a generated compose fragment,
        # and `clean` skips `reset_service` for a shipped stack — see S16.9's
        # "Still open".)
        acquire_instance_lease(repo_root)
        image_compose_path: Path | None = None
        active_file_args = ["-f", compose_file]
        # S16.3/CIU-24 — same budget-slot wiring as main_execution's native
        # path (see the comment there): wraps ONLY the real Compose start.
        try:
            if shipped_image_override is not None:
                temp_dir = working_dir / MACHINE_DIR
                temp_dir.mkdir(exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    prefix="ciu-compose-worktree-images-",
                    suffix=".yml",
                    dir=temp_dir,
                    delete=False,
                ) as image_compose_file:
                    image_compose_path = Path(image_compose_file.name)
                    image_compose_file.write(shipped_image_override)
                active_file_args += [
                    "-f", image_compose_path.relative_to(working_dir).as_posix()
                ]
            with worktree.worktree_budget_slot(
                repo_root, worktree_cap,
                os.environ["DOCKER_NETWORK_INTERNAL"],
                working_dir.relative_to(repo_root),
            ):
                docker_result = execute_docker_compose_with_logs(
                    active_file_args, cwd=working_dir, env=compose_env,
                    project=shipped_project, repo_root=repo_root,
                )
        except worktree.WorktreeError as exc:
            raise ComposeError(str(exc)) from exc
        finally:
            if image_compose_path is not None:
                image_compose_path.unlink(missing_ok=True)
        if docker_result["status"] == "error":
            raise ComposeError(docker_result["message"])
        if docker_result["status"] == "interrupted":
            result["status"] = "interrupted"
            result["message"] = "User aborted shipped deployment"
        result["stdout"] = docker_result.get("stdout", "")

        # ---- S16.1/CIU-22: join declared shared-infra services ----
        # Parsing AND joining both go through the SAME WorktreeError ->
        # ComposeError translation -- see the identical comment in
        # main_execution for why an untranslated WorktreeError here would
        # crash the whole `ciu deploy` run instead of failing one stack.
        if docker_result["status"] == "success":
            try:
                shared_infra_intent = worktree.parse_shared_infra_config(global_config)
                if shared_infra_intent is not None:
                    # CIU-46: shipped_project is ALWAYS a known name now (the
                    # S8.7 scoped project, or the workspace-identity project) —
                    # the former "cannot derive the project to scope the join"
                    # refusal is unreachable and withdrawn. The join's label
                    # filters scope to exactly what up named, legacy case
                    # included; an empty normalized basename already refused
                    # earlier, so there is no unscoped case left.
                    print("[SHIPPED 3/4] Joining declared shared-infra services...", flush=True)
                    worktree.connect_shared_infra_after_up(
                        repo_root, shipped_project, shared_infra_intent
                    )
            except worktree.WorktreeError as exc:
                raise ComposeError(str(exc)) from exc

        print("[SHIPPED 4/4] Done.", flush=True)
        return result
    finally:
        os.chdir(original_cwd)


_CIU_IGNORE_LINES = frozenset({
    ".ciu", ".ciu/", "/.ciu", "/.ciu/", "**/.ciu", "**/.ciu/", ".ciu/*", "**/.ciu/*",
})


def _gitignore_text_ignores(stack_dir: Path, bundle_root: Optional[Path] = None) -> bool:
    """True when the ``.gitignore`` files of the bundle ignore ``<stack_dir>/.ciu``.

    A push-deployed bundle (S14.2) carries the project's ``.gitignore`` files but
    its git metadata is excluded or foreign, so ``git check-ignore`` cannot answer
    there. The shipped text is the same declaration the control host's check
    passed on (CIU-169). Only files from *bundle_root* down to *stack_dir* count
    (an unrelated ``/.gitignore`` or ``/opt/ciu/.gitignore`` above the bundle never
    satisfies the secrets guard; without a root only the stack's own file counts),
    applied in order with last-match-wins like git, so a later ``!.ciu`` negation
    un-ignores. A rooted pattern (``/.ciu``) only counts in the stack's own file.
    """
    stack = stack_dir.resolve()
    root = bundle_root.resolve() if bundle_root is not None else stack
    chain = [stack]
    # CIU-195: ``root in stack.parents`` already implies ``root != stack`` (a path is never
    # its own parent), so the former extra ``root != stack`` conjunct was dead (R2 survivor).
    if root in stack.parents:
        chain = [stack, *(p for p in stack.parents if root in (p, *p.parents))]
    ignored = False
    for directory in reversed(chain):
        candidate = directory / ".gitignore"
        if not candidate.is_file():
            continue
        try:
            lines = candidate.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for raw in lines:
            line = raw.strip()
            negated = line.startswith("!")
            pattern = line[1:] if negated else line
            if pattern not in _CIU_IGNORE_LINES:
                continue
            if pattern.startswith("/") and directory != stack:
                continue
            ignored = not negated
    return ignored


def _check_gitignore(stack_dir: Path) -> None:
    """S1.7 — abort when ``<stack>/.ciu`` is not gitignored inside a git work tree.

    Skips silently when not inside a git repo. We probe a representative path
    UNDER ``.ciu`` (``.ciu/secrets``) because ``git check-ignore`` on a
    not-yet-existing ``.ciu`` with the canonical directory pattern ``**/.ciu/``
    reports "not ignored" until the directory exists; the under-path query is
    stable for both ``**/.ciu/`` and ``.ciu/`` patterns (creates no files).

    git check-ignore returncode semantics (preserved exactly):
      0  — path IS ignored
      1  — path is NOT ignored
      128 — not inside a git repository
    """
    try:
        inside = procutil.run_cmd(
            ["git", "rev-parse", "--is-inside-work-tree"],
            check=False,
        )
    except FileNotFoundError:
        return  # git not installed — skip
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return  # not a git work tree — skip silently

    ciu_dir = stack_dir / MACHINE_DIR
    probe = ciu_dir / SECRETS_SUBDIR
    # rc=0 → ignored, rc=1 → not ignored, rc=128 → no repo (treat as not ignored)
    ignored = procutil.run_cmd(["git", "check-ignore", "-q", str(probe)], check=False)
    if ignored.returncode == 0:
        return
    # Fall back to the literal `.ciu` path (covers the case where it already
    # exists as a directory and the pattern matches it directly).
    ignored_dir = procutil.run_cmd(["git", "check-ignore", "-q", str(ciu_dir)], check=False)
    if ignored_dir.returncode == 0:
        return
    env_root = os.environ.get("REPO_ROOT")
    if _gitignore_text_ignores(stack_dir, Path(env_root) if env_root else None):
        return  # a pushed bundle ships the .gitignore text but not always a usable repo (CIU-169)
    raise ValueError(
        f"[S1.7] {ciu_dir} is not gitignored. CIU machine-owned artifacts must be "
        "ignored. Add `**/.ciu/` to your .gitignore and retry."
    )


# ===========================================================================
# F. secrets subcommand (S4.25)
# ===========================================================================


def secrets_command(args: argparse.Namespace) -> int:
    """Implement ``ciu secrets list|reset`` (S4.25).

    Loads env + renders/merges configs enough to discover specs (pipeline steps
    1–5), then calls materialize.list_secrets / reset_secrets. Never prints
    secret values.
    """
    working_dir = Path(args.dir).resolve()
    check_runtime_dependencies()

    original_cwd = Path.cwd()
    try:
        os.chdir(working_dir)
        bootstrap_workspace_env(
            start_dir=working_dir,
            define_root=args.define_root,
            defaults_filename=GLOBAL_CONFIG_DEFAULTS,
            generate_env=False,
            update_cert_permission=False,
            required_keys=REQUIRED_KEYS_CORE,
        )
        repo_root = resolve_env_root(working_dir, args.define_root, GLOBAL_CONFIG_DEFAULTS)

        global_config = config_model.render_global_chain(working_dir, repo_root)
        stack_config = config_model.render_stack(working_dir, global_config, preserve_state=True)
        merged = config_model.deep_merge(global_config, stack_config)
        root_key = config_model.validate_stack_shape(stack_config)
        specs = secret_directives.discover(root_key, merged)
    finally:
        os.chdir(original_cwd)

    # S9.4a — a hook-persisted secret has no directive to discover, so it is
    # enumerated from the stack's own provenance sidecar and appended to the
    # directive rows. Without this it would be INVISIBLE to `ciu secrets list`
    # while sitting in the very same store dir, and `ciu secrets reset` would
    # skip exactly the values that have no other way of being reached.
    hook_rows = secret_materialize.hook_secret_rows(
        working_dir, (s.name for s in specs)
    )

    if args.action == "list":
        rows = secret_materialize.list_secrets(specs, working_dir, repo_root)
        _print_secret_table(rows + hook_rows)
        return 0

    # reset
    selected = [args.name] if args.name else None
    if selected:
        known = {s.name for s in specs} | {row["name"] for row in hook_rows}
        if args.name not in known:
            print(f"[ERROR] no such secret '{args.name}' in this stack", flush=True)
            return 2
    if not args.yes:
        scope = f"secret '{args.name}'" if args.name else "ALL secret store files"
        reply = input(f"Delete {scope} for {working_dir.name}? [y/N] ").strip().lower()
        if reply not in ("y", "yes"):
            print("[INFO] Aborted.", flush=True)
            return 0
    deleted = secret_materialize.reset_secrets(working_dir, repo_root, specs, names=selected)
    deleted += secret_materialize.reset_hook_secrets(working_dir, names=selected)
    if deleted:
        for d in deleted:
            print(f"[INFO] Removed: {d}", flush=True)
        print(f"[SUCCESS] Removed {len(deleted)} secret store file(s)", flush=True)
    else:
        print("[INFO] No secret store files to remove", flush=True)
    return 0


def _print_secret_table(rows: list[dict]) -> None:
    """Print a secrets table WITHOUT values (S4.25)."""
    if not rows:
        print("[INFO] No secrets declared in this stack.", flush=True)
        return
    headers = ("NAME", "KIND", "LOCATOR", "STORE", "EXISTS")
    widths = [len(h) for h in headers]
    table = []
    for r in rows:
        row = (
            r["name"], r["kind"], str(r.get("locator") or "-"),
            r["store"], "yes" if r["exists"] else "no",
        )
        table.append(row)
        widths = [max(w, len(c)) for w, c in zip(widths, row)]
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)
    print(fmt.format(*headers), flush=True)
    for row in table:
        print(fmt.format(*row), flush=True)


# ===========================================================================
# main() — argv dispatch + exit-code mapper (S10.3)
# ===========================================================================


def _exit_code_for(exc: BaseException) -> int:
    """Map an exception to the S10.3 exit code."""
    if isinstance(exc, (WorkspaceEnvError, DependencyError, DooDPreflightError)):
        return 3
    if isinstance(exc, ValueError):
        return 2  # validation / [S...] config errors
    if isinstance(exc, hooks_runner.HookExecutionError):
        return 1  # runtime: hook body raised
    # SecretLeakError, VaultError, ComposeError, anything else.
    return 1


def _last_completed_mode(stack_dir: Path) -> Optional[dict]:
    """CIU-249 carve (b) — this stack's last completed mode, tolerantly read.

    ``None`` when no mode ever completed here. A record that exists and cannot
    be read WARNS and is treated as absent: this is the REPORTING/SWEEPING read,
    and neither may turn an ``up`` whose containers are already running into a
    config failure. The strict read stays where it belongs —
    :func:`ciu.mode_record.repeat_refusal` — because a one-time install
    protected by an unreadable record must refuse, never proceed.
    """
    try:
        return mode_record.last_mode(stack_dir)
    except ValueError as exc:
        print(f"[WARNING] {exc}", flush=True)
        return None


def _apply_mode_env(env_overrides: Mapping[str, str]) -> dict[str, Optional[str]]:
    """CIU-249 — set a mode's ``env_overrides`` for this call; return undos.

    The same save/restore discipline S7.4 profile overrides use (the engine
    reads ``os.environ`` for the compose process env and for ``$VAR`` expansion
    in every template), with no permanent mutation (S8.4).
    """
    saved: dict[str, Optional[str]] = {}
    for key, value in env_overrides.items():
        saved[key] = os.environ.get(key)
        os.environ[key] = value
    return saved


def _restore_mode_env(saved: Mapping[str, Optional[str]]) -> None:
    """CIU-249 — undo :func:`_apply_mode_env` exactly (absent stays absent)."""
    for key, previous in saved.items():
        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous


def main(argv: Optional[list] = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)

    # Subcommand dispatch: `ciu secrets ...` — detect before the main parser.
    if raw and raw[0] == "secrets":
        sub = _build_secrets_subparser().parse_args(raw[1:])
        try:
            return secrets_command(sub)
        except SystemExit:
            raise
        except BaseException as exc:  # noqa: BLE001
            print(f"[ERROR] {exc}", flush=True)
            return _exit_code_for(exc)

    args = parse_arguments(raw)


    # CIU-249: a shipped stack renders NO ciu template, so there is no file
    # set for a mode to select. Refuse the combination rather than accept a
    # flag that would do nothing (a masked default, not a safety net).
    if args.shipped and getattr(args, "mode", None):
        print(
            "[ERROR] [CIU-249] --mode has no meaning with --shipped: a shipped "
            "stack renders no CIU template, so there is no file set to select",
            file=sys.stderr, flush=True,
        )
        return 2

    # --generate-env fast path (S2.8 single bootstrap entry point).
    generate_env_only = (
        args.generate_env
        and not args.dry_run
        and not args.reset
        and not args.print_context
        and not args.render_toml
        and not args.update_cert_permission
        and not args.skip_hostdir_check
        and not args.skip_hooks
        and not args.skip_secrets
        and not args.shipped
    )
    if generate_env_only:
        try:
            print("[INFO] Checking runtime dependencies...", flush=True)
            check_runtime_dependencies()
            env_root = resolve_env_root(
                start_dir=args.dir, define_root=args.define_root, defaults_filename=GLOBAL_CONFIG_DEFAULTS,
            )
            # CIU-248: `--dry-run` must create nothing (the network create and
            # TLS probe are Docker effects), and `--online` is the explicit
            # host-lane escape for a root that declares `[ciu] offline = true`.
            env_path = bootstrap_env_init(  # S2.8 single bootstrap
                env_root, offline=args.dry_run, online=args.online,
            )
            print(f"[SUCCESS] Generated {env_path}", flush=True)
            return 0
        except SystemExit:
            raise
        except BaseException as exc:  # noqa: BLE001
            print(f"[ERROR] {exc}", flush=True)
            return _exit_code_for(exc)

    if args.shipped:
        # Default to the pre-shipped compose name unless the user overrode -f.
        shipped_file = SHIPPED_COMPOSE if args.file == CIU_COMPOSE_TEMPLATE else args.file
        try:
            result = run_shipped(
                working_dir=args.dir,
                compose_file=shipped_file,
                dry_run=args.dry_run,
                define_root=args.define_root,
                generate_env=args.generate_env,
                update_cert_permission=args.update_cert_permission,
                auto_connect_network=args.auto_connect_network,
            )
        except SystemExit:
            raise
        except BaseException as exc:  # noqa: BLE001
            print(f"[ERROR] {exc}", flush=True)
            return _exit_code_for(exc)
        status = result.get("status")
        rc = 0 if status == "success" else 1
        if _should_run_single_stack_healthcheck(args, result):
            try:
                config = config_model.render_global_chain(
                    args.dir.resolve(),
                    resolve_env_root(args.dir, args.define_root, GLOBAL_CONFIG_DEFAULTS),
                    write_rendered=False,
                )
                return _run_single_stack_healthcheck(
                    args.dir, args.define_root, config, shipped=True,
                )
            except SystemExit:
                raise
            except BaseException as exc:  # noqa: BLE001
                print(f"[ERROR] {exc}", flush=True)
                return _exit_code_for(exc)
        return rc

    try:
        result = main_execution(
            working_dir=args.dir,
            compose_file=args.file,
            mode_name=getattr(args, "mode", None),
            dry_run=args.dry_run,
            reset=args.reset,
            yes=args.yes,
            print_context=args.print_context,
            render_toml=args.render_toml,
            define_root=args.define_root,
            skip_hostdir_check=args.skip_hostdir_check,
            skip_hooks=args.skip_hooks,
            skip_secrets=args.skip_secrets,
            remove_secrets=args.secrets,
            generate_env=args.generate_env,
            update_cert_permission=args.update_cert_permission,
            auto_connect_network=args.auto_connect_network,
            derive_ciu_context=True,
        )
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001
        print(f"[ERROR] {exc}", flush=True)
        return _exit_code_for(exc)

    status = result.get("status")
    if status == "success":
        if _should_run_single_stack_healthcheck(args, result):
            try:
                return _run_single_stack_healthcheck(
                    args.dir, args.define_root, result.get("config", {}),
                )
            except SystemExit:
                raise
            except BaseException as exc:  # noqa: BLE001
                print(f"[ERROR] {exc}", flush=True)
                return _exit_code_for(exc)
        return 0
    if status == "interrupted":
        return 1
    return 1


def _should_run_single_stack_healthcheck(
    args: argparse.Namespace, result: dict,
) -> bool:
    """Only gate a stack that this invocation actually started."""
    return bool(
        args.healthcheck
        and not args.dry_run
        and not args.render_toml
        and not args.print_context
        and result.get("status") == "success"
    )


def _run_single_stack_healthcheck(
    stack_dir: Path,
    define_root: Path | None,
    config: dict,
    *,
    shipped: bool = False,
) -> int:
    """Apply the deploy module's S7.7 gate to this one stack only."""
    from . import deploy
    from .deploy_pkg.profiles import Profile

    stack_dir = Path(stack_dir).resolve()
    repo_root = resolve_env_root(stack_dir, define_root, GLOBAL_CONFIG_DEFAULTS)
    selection = [{
        "phase_num": 1,
        "phase_key": "single-stack",
        "path": str(stack_dir),
        "name": stack_dir.name,
        "service": {
            "path": str(stack_dir),
            "name": stack_dir.name,
            "enabled": True,
            "health": True,
            "shipped": shipped,
        },
    }]
    return deploy.action_healthcheck(
        repo_root, Profile(config=config), selection,
    )


if __name__ == "__main__":
    raise SystemExit(main())
