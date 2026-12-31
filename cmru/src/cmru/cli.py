#!/usr/bin/env python3
"""Unified release orchestration for vbpub projects."""
from __future__ import annotations

import contextlib
import fnmatch
import json
import logging
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Callable, Iterator, List, Mapping, NoReturn, Optional, Sequence
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import tomllib

from cmru.runner import StepConfig, execute_step, parse_step as _runner_parse_step
from cmru import record_step
from cmru import transaction
from cmru import rollout
from cmru import exit_codes
from cmru.build_images import BUILD_IMAGE_ENV_NAMES
from cmru.git_auth import GitHubGitAuth, run_local_git, run_remote_git
from cmru.config import (
    _RESERVED_CMRU_INTERNAL_ENV,
    GH_PACKAGES_HINT,
    ResolvesLazyTokens,
    is_reserved_internal_env,
    load_forge_config,
    lazy_replace,
    raw_field,
)
from cmru.config import InvocationContext, resolve_invocation_context
from cmru.config_names import ORCHESTRATION_CONFIG_FILENAME, PROJECT_CONFIG_FILENAME
from cmru.credential_handoff import CredentialHandoff
from cmru.cli_support import (
    CMRU_LOGGER,
    TargetSelectionError,
    select_target_names,
    write_config_diagnostic,
)
from cmru.dependencies import build_report, render_text as render_dependency_report
from cmru.errors import (
    CmruError,
    CredentialMissing,
    RefusedBeforeChange,
    StepUnavailable,
    UnsafeRecord,
    UsageRefusal,
)


# The failures a root verb can legitimately hit (bad config, a refused git or
# network operation, a precondition the transaction layer rejects). Verb
# boundaries translate exactly these to a clean ``[ERROR]`` + exit 1; anything
# else is a programming error and must reach the library's unexpected-exception
# handling with its traceback instead of being flattened to ``str(exc)`` (CLI-06).
_DOMAIN_ERRORS = (RuntimeError, OSError, ValueError, subprocess.SubprocessError)

_RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV = "CMRU_INTERNAL_RELEASE_PREFLIGHT_FD"
_ACTIVE_RELEASE_PREFLIGHT_SNAPSHOT: str | None = None


@dataclass(frozen=True)
class Command:
    label: str
    argv: List[str]
    cwd: Path


@dataclass(frozen=True)
class VersionSpec:
    """Per-project versioning rules (S12). Defaults match cmru's historical behaviour."""
    strategy: str = "scm"            # "scm" | "counter" | "file:<PATH>"
    bump: str = "conventional"       # "conventional" | "patch"
    paths: tuple = ()                # extra subtrees to watch for change detection
    base_version: str = "1.0.0"      # counter strategy: <base>-r<N>
    file: str = "VERSION"            # filename for direct file-strategy construction
    exclude_paths: tuple = ()        # subtrees/globs that never count as changes (KI-118)


@dataclass(frozen=True)
class ProjectConfig(ResolvesLazyTokens):
    name: str
    env: Mapping[str, str]
    steps: Mapping[str, List[Command]]
    template_revision: Optional[int] = None
    prefix: Optional[str] = None    # git tag prefix, e.g. "ciu-v"  (S12; required for auto-version)
    scm_dist: Optional[str] = None  # setuptools dist name for SETUPTOOLS_SCM_PRETEND_VERSION_FOR_*
    cwd: Optional[str] = None       # build working dir (relative to repo root); default = name
    version: Optional[VersionSpec] = None
    paths: Optional[List[str]] = None  # change-detection watch paths; default = [cwd]
    # Declared released-output vocabulary. It is descriptive and retention-facing;
    # an artifact name never selects a runner or a publication implementation.
    artifacts: tuple = ()           # e.g. ("wheel",) | ("oci-image",) | ("oci-image", "bundle")
    git_tag: bool = True            # does cmru mint+push <prefix><semver> at HEAD?
    commit_generated: tuple = ()    # project-relative paths cmru commits after build
    # Every managed project gets source-first release history unless it explicitly
    # declines it with ``[project.release] changelog = false``.
    changelog: Optional[str] = "CHANGES.md"
    project_root: Optional[Path] = None  # absolute directory containing this project's cmru.toml
    runner_steps: Mapping[str, StepConfig] = None  # strict project-local runner controls
    build_metadata: Mapping[str, str] = None
    artifact_dirs: tuple[str, ...] = ()  # declared project-relative output directories
    evidence_paths: tuple[str, ...] = ()  # declared project-relative gate evidence paths
    build_step: str = ""                # explicit [project.release].build_step
    record_step: str = ""               # optional [project.release].record_step (rigor C-1)
    token_source: str = "cmru"          # "gh" | "cmru" (KI-94); "gh" reads the token lazily
    github_token: str = field(default="", repr=False, compare=False)  # root credential or explicit project-secret override
    runtime_kind: str = "none"           # declared lifecycle owner: none | ciu
    # First-party artifacts this project's own tests/tooling consume (S15). Empty ⇒
    # no declared tool dependency (today's behaviour, unchanged).
    tool_dependencies: tuple = ()
    # Unpinned first-party providers vendored into the bundle (KI-249).
    vendored: tuple = ()
    github_owner: str = ""
    github_repo: str = ""
    asset_suffix: str = ""
    manifest_name: str = ""
    auto_install: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    remote_rollout: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    # Scope names from the full orchestration registry, retained when a
    # release child loads only selected projects from its candidate tree.
    known_project_names: frozenset[str] = frozenset()
    # Full-estate parsed project facts (name -> ProjectS2Config, at least
    # ``prefix``), retained under the same transaction scoping so a vendored
    # provider outside the selected project set can still be resolved (KI-249).
    known_project_facts: Mapping[str, object] = field(
        default_factory=lambda: MappingProxyType({})
    )


@dataclass(frozen=True)
class CleanupConfig:
    release_tag_prefixes: List[str]
    keep_release_tags: List[str]
    ghcr_packages: List[str]
    ghcr_delete_packages: List[str]
    #: ``[cleanup] max_age_days``: ``--policy`` keeps Releases published within
    #: this many days (None: no age window, every versioned Release is selected).
    max_age_days: Optional[int] = None


@dataclass
class CleanupPlan:
    """Exact cleanup actions collected for display before confirmation."""

    actions: list[tuple[str, Callable[[], None]]] = field(default_factory=list)

    def add(self, description: str, action: Callable[[], None]) -> None:
        self.actions.append((description, action))

    def apply(self) -> None:
        for description, action in self.actions:
            log_info(f"Applying confirmed cleanup action: {description}")
            action()


@dataclass(frozen=True)
class GitHubConfig(ResolvesLazyTokens):
    owner: str
    repo: str
    token: str = field(repr=False, compare=False)
    owner_type: str  # required: "user" | "org"  (V03; replaces the modern-debian-tools probe)
    token_source: str = "cmru"  # "gh" | "cmru" (KI-94)


def _git_auth_for_repository(github: GitHubConfig) -> GitHubGitAuth:
    """Bind CMRU Git transport to the root-resolved repository credential."""
    return GitHubGitAuth(owner=github.owner, repo=github.repo, token=raw_field(github, "token"))


def _require_github_config(github: "GitHubConfig | None", verb: str) -> GitHubConfig:
    """Return ``github`` or fail closed (exit 2) when the config omitted [github].

    E2′: a resolve-only config (no [github]/[targets]) loads, and only
    ``cmru versions`` can act on it. A verb that needs repository facts names
    the missing table instead of crashing on ``None`` or inventing defaults.
    """
    if github is None:
        raise UsageRefusal(
            f"cmru {verb} requires [github] (owner, repo, owner_type, token_source); "
            "this config omits it (a resolve-only config declares only [versions]). "
            "Add [github] and [targets] to the config, or use a config that declares them."
        )
    return github


def _read_origin_tag_refs(
    repo_root: Path, *, git_auth: GitHubGitAuth, context: str,
) -> dict[str, str]:
    result = run_remote_git(
        repo_root, "ls-remote", "--tags", "origin",
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"cannot {context}: " + (result.stderr.strip() or "git ls-remote failed")
        )
    return transaction.parse_ls_remote_refs(
        result.stdout, namespace="refs/tags/", description=context,
    )


@dataclass(frozen=True)
class ReleaseEnvConfig:
    env: Mapping[str, str]
    registry_url: Optional[str]


def log_info(message: str) -> None:
    print(f"[INFO] {message}", flush=True)


def log_warn(message: str) -> None:
    print(f"[WARN] {message}", flush=True)


def log_debug(message: str) -> None:
    """Emit a diagnostic through the shared CMRU logger.

    Unlike ``log_info``, this prints nothing unless the invocation's log level
    asks for debug output (``--debug``/``--log-level debug`` configure the
    logger in the cli-extended runtime), so routine releases stay quiet.
    """
    logging.getLogger(CMRU_LOGGER).debug(message)


def log_error(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr, flush=True)


def _sync_local_main_and_report(
    repo_root: Path, *, git_auth: GitHubGitAuth | None = None,
) -> bool:
    """Attempt caller-main cleanup and expose every false result accurately."""
    result = transaction._sync_local_main_result(repo_root, git_auth=git_auth)
    if result.ok:
        return True
    log_warn(result.reason)
    return False


def _report_successful_release_retention(
    retained: Sequence[Path], *, drain_root: Path | None,
) -> None:
    """Report where successful-release evidence lives before worktree cleanup."""
    if not retained:
        return
    if drain_root is not None:
        for path in retained:
            log_info(f"Drained release output: {path}")
        return
    for path in retained:
        log_info(f"Retained release output: {path}")
    paths = "\n".join(f"  - {path}" for path in retained)
    log_warn(
        "Release evidence was retained only inside the removable caller worktree; "
        "it will be deleted if that worktree is removed:\n"
        f"{paths}\n"
        "Preserve these paths before removing the worktree. For future releases, "
        "the supported durable remedy is `cmru release --drain-root "
        "<absolute-existing-directory-outside-the-caller-worktree>` with the same "
        "release arguments."
    )


def _report_rollout_outcomes(outcomes: Sequence[dict]) -> None:
    for outcome in outcomes:
        if outcome["status"] == "DEGRADED":
            log_warn(f"{outcome['name']}: post-transaction rollout DEGRADED: {outcome['error']}")
        elif outcome["status"] == "already current":
            log_info(f"{outcome['name']}: local installation already current; nothing written")
        else:
            log_info(f"{outcome['name']}: post-transaction rollout verified; evidence: {outcome['evidence']}")


def _apply_output_options(args: object) -> None:
    """Carry explicit console/logging choices into all child step processes."""
    if getattr(args, "show_run_details", False):
        os.environ["CMRU_INTERNAL_SHOW_RUN_DETAILS"] = "1"
    if getattr(args, "log_append", False):
        os.environ["CMRU_INTERNAL_LOG_APPEND"] = "1"


def parse_duration(value: str) -> timedelta:
    value = value.strip().lower().replace(" ", "")
    if not value:
        raise ValueError("Duration value is empty")

    units = {
        "s": 1,
        "sec": 1,
        "secs": 1,
        "second": 1,
        "seconds": 1,
        "m": 60,
        "min": 60,
        "mins": 60,
        "minute": 60,
        "minutes": 60,
        "h": 3600,
        "hr": 3600,
        "hrs": 3600,
        "hour": 3600,
        "hours": 3600,
        "d": 86400,
        "day": 86400,
        "days": 86400,
        "w": 604800,
        "week": 604800,
        "weeks": 604800,
    }

    total_seconds = 0
    idx = 0
    while idx < len(value):
        if not value[idx].isdigit():
            raise ValueError(f"Invalid duration syntax: {value}")
        num_start = idx
        while idx < len(value) and value[idx].isdigit():
            idx += 1
        number = int(value[num_start:idx])
        unit_start = idx
        while idx < len(value) and value[idx].isalpha():
            idx += 1
        unit = value[unit_start:idx]
        if unit not in units:
            raise ValueError(f"Unknown duration unit '{unit}' in {value}")
        total_seconds += number * units[unit]

    if total_seconds <= 0:
        raise ValueError(f"Duration must be positive: {value}")
    return timedelta(seconds=total_seconds)


def http_request(method: str, url: str, token: str) -> tuple[int, str, dict]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    req = Request(url, method=method, headers=headers)
    try:
        with urlopen(req) as response:
            body = response.read().decode("utf-8")
            return response.status, body, dict(response.headers)
    except HTTPError as exc:
        body = exc.read().decode("utf-8") if exc.fp else ""
        return exc.code, body, dict(exc.headers or {})


def load_json(url: str, token: str) -> tuple[list, dict]:
    status, body, headers = http_request("GET", url, token)
    if status >= 400:
        raise RuntimeError(f"GitHub API error {status}: {body}")
    if not body.strip():
        return [], headers
    return json.loads(body), headers


def _build_step_config(step_name: str, commands: List[Command]) -> StepConfig:
    """Convert orchestrator Command objects to a StepConfig for the unified runner.

    Every project subprocess uses a durable detailed log and concise outer
    progress. ``--show-run-details`` disables this policy for an interactive
    diagnosis without changing project configuration.
    """
    return StepConfig(
        name=step_name,
        commands=[
            {"label": cmd.label, "argv": cmd.argv, "cwd": str(cmd.cwd)}
            for cmd in commands
        ],
        bake_set_prefix=None,
        bake_set_vars=[],
        no_cache_env=None,
        clean_dirs=[],
        required_env=[],
        login=None,
        step_env={},
        env_command=None,
        quiet=True,
    )


#: gh/GitHub CLI token variables a project step must never inherit (L3).
_AMBIENT_GH_TOKEN_KEYS = ("GH_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_TOKEN")


def run_project_step(
    project: "ProjectConfig",
    step_name: str,
    repo_root: Path,
    log_dir: Path,
    *,
    protected_env: Optional[Mapping[str, str]] = None,
    project_root_override: Optional[Path] = None,
) -> None:
    """Route a project step through the unified runner contract (S3).

    Every phase is declared in the project's strict ``[steps.<name>]`` contract.
    CMRU never synthesizes an artifact-specific command or silently skips a
    requested phase."""
    # ``cwd`` is derived from the declared project config's location by
    # load_config. Derive the execution root again from the selected repository
    # snapshot so the same contract always targets the child worktree, never the
    # caller checkout.
    project_root = (
        Path(project_root_override).resolve()
        if project_root_override is not None
        else resolve_cwd(repo_root, _project_working_directory(project))
    )
    step = (project.runner_steps or {}).get(step_name)
    if step is None:
        raise StepUnavailable(f"{project.name}: required declared step {step_name!r} is absent")
    # Detailed records are project-local.  A successful release removes the
    # transaction worktree (and therefore these logs) unless the caller elected
    # to retain them after verified completion.
    stable_log_root = project_root / "logs" / "cmru"
    context_keys = (
        "CMRU_WORKSPACE_ID", "CMRU_WORKSPACE_PATH", "CMRU_SOURCE_GIT_ROOT",
        "CMRU_RELEASE_BRANCH", "CMRU_RELEASE_BASE",
    )
    has_transaction_context = transaction.is_transaction_child(repo_root)
    ambient_context = {key: os.environ.get(key) for key in context_keys}
    if not has_transaction_context:
        # A direct caller may have sourced a sibling's shell exports. Those
        # values are not a CMRU context and must not be handed to a project
        # runner as if this invocation owned that workspace.
        for key in context_keys:
            os.environ.pop(key, None)
    try:
        with tempfile.TemporaryDirectory(prefix="cmru-runtime-") as launcher_root:
            launcher_dir = Path(launcher_root)
            launcher = _create_bound_cmru_launcher(launcher_dir)
            internal_env: dict[str, Optional[str]] = {
                transaction.INTERNAL_BIN_ENV: str(launcher),
                # KI-81: the launcher is a shell wrapper, so also name the interpreter it
                # execs. Protected like every CMRU_INTERNAL_* name (refused in project
                # [env]; applied after project/step env), derived from the running
                # process, never configured.
                transaction.INTERNAL_PYTHON_ENV: sys.executable,
                "CMRU_RUNTIME_KIND": getattr(project, "runtime_kind", "none"),
                **{
                    key: os.environ[key]
                    for key in context_keys
                    if os.environ.get(key)
                },
                **dict(protected_env or {}),
            }
            # A release identity is a protected artifact-step input, never an
            # ambient capability. Clear stale shell/project values after
            # project environment commands on every ordinary step; tagged
            # artifact steps receive the exact pair above.
            for key in ("CMRU_RELEASE_COMMIT", "CMRU_RELEASE_TAG"):
                internal_env.setdefault(key, None)
            # Rigor record inputs/outputs (C-1) reach only the record and push steps.
            for key in record_step.RECORD_ENV_KEYS:
                internal_env.setdefault(key, None)
            internal_env.setdefault("CMRU_RELEASE_GATE_COMMIT", None)
            internal_env.setdefault("CMRU_RELEASE_GATE_VERSION", None)
            # CMRU-SKIP-01: the operator's recorded `--skip-gates` reason reaches
            # the publisher only from a transaction child that set it; an ambient
            # shell value outside one is cleared like every protected name.
            from cmru.release_notes import GATES_SKIPPED_ENV
            # ``setdefault``: a caller-supplied protected value (the explicit,
            # evidence-derived ``publish --release-tag`` retry) wins.
            internal_env.setdefault(
                GATES_SKIPPED_ENV,
                (os.environ.get(GATES_SKIPPED_ENV) or None) if has_transaction_context else None,
            )
            # KI-75: where a publisher finds the curated section for the version
            # it releases (or `none` when the project opted out of a changelog).
            # Protected: a project cannot declare or replace it.
            from cmru.release_notes import NOTES_SOURCE_ENV, declaration_for
            internal_env[NOTES_SOURCE_ENV] = declaration_for(
                getattr(project, "changelog", None),
            )
            # Parity with the secret-file era: the resolved token reaches every
            # step.  Under `gh` it is read lazily and best-effort, so a step-running
            # command without a login (`cmru run`) still works; ambient gh/GitHub
            # token variables are always cleared (L3).
            if getattr(project, "token_source", "cmru") == "gh":
                resolved_token = _best_effort_token(lambda: getattr(project, "github_token", ""))
            else:
                resolved_token = (getattr(project, "github_token", None) or "").strip()
            for key in _AMBIENT_GH_TOKEN_KEYS:
                internal_env.setdefault(key, None)
            if resolved_token:
                # This is applied after project/step env and env commands by
                # runner.execute_step. Keep the publisher credential bound to
                # the token that config resolution selected for this project.
                internal_env["GITHUB_PUSH_PAT"] = resolved_token
            execute_step(
                step,
                project_root,
                stable_log_root,
                extra_env=dict(project.env),
                protected_env=internal_env,
                path_prefixes=(launcher_dir,),
                build_metadata=project.build_metadata,
            )
    finally:
        if not has_transaction_context:
            for key, value in ambient_context.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def _create_bound_cmru_launcher(directory: Path) -> Path:
    """Create and verify a `cmru` command bound to this running module/interpreter."""
    from cmru.cli_support import cmru_version

    launcher = directory / "cmru"
    module_root = Path(__file__).resolve().parent.parent
    repo_root = module_root.parent.parent
    import_roots = [module_root]
    # D10: cli-extended is a real wheel dependency now, so a source-tree
    # checkout is never preferred over the installed release. Only the
    # not-yet-published worktree library keeps a checkout import root.
    worktree_root = repo_root / "libraries/worktree/src"
    if worktree_root.is_dir():
        import_roots.append(worktree_root)
    program = _bound_launcher_program(import_roots)
    launcher.write_text(
        "#!/bin/sh\n"
        f"exec {shlex.quote(sys.executable)} -c {shlex.quote(program)} \"$@\"\n",
        encoding="utf-8",
    )
    launcher.chmod(0o700)

    path_value = os.pathsep.join((str(directory), os.environ.get("PATH", "")))
    resolved = shutil.which("cmru", path=path_value)
    if resolved is None or Path(resolved).resolve() != launcher.resolve():
        raise RuntimeError("CMRU runtime binding failed: project PATH does not resolve to this launcher")

    result = subprocess.run(
        [str(launcher), "version"], capture_output=True, text=True, check=False,
        env={**os.environ, "PATH": path_value},
    )
    expected = f"cmru {cmru_version()}"
    if result.returncode != 0 or result.stdout.strip() != expected or result.stderr:
        raise RuntimeError(
            "CMRU runtime binding failed identity verification before project command: "
            f"expected {expected!r}, got stdout={result.stdout.strip()!r}, "
            f"stderr={result.stderr.strip()!r}, exit={result.returncode}; "
            + _bound_launcher_metadata_hint(import_roots)
        )
    return launcher


def _bound_launcher_program(import_roots: Sequence[Path]) -> str:
    """The ``python -c`` program of the bound launcher.

    KI-67: an import root that carries a ``*.egg-info`` (a stale dev build, or a
    legacy editable install) would, placed first on ``sys.path``, win the
    ``importlib.metadata`` lookup over the installed distribution and make the
    identity check refuse every project command. Such a root is APPENDED, so the
    installed metadata resolves first and the identity check judges the installed
    release (a genuinely different copy is still refused, never silently run);
    every other root keeps the first position.
    """
    first = [str(path) for path in import_roots if not any(Path(path).glob("*.egg-info"))]
    last = [str(path) for path in import_roots if any(Path(path).glob("*.egg-info"))]
    return (
        "import sys; "
        f"sys.path[:0] = {first!r}; "
        f"sys.path.extend({last!r}); "
        "from cmru.cli import main; "
        "raise SystemExit(main())"
    )


def _bound_launcher_metadata_hint(import_roots: list[Path]) -> str:
    """Name where the launcher's interpreter resolves cmru's distribution metadata.

    The launcher puts the source roots first on ``sys.path``, so a stale, git-ignored
    ``cmru.egg-info`` under the source root shadows the installed release's metadata.
    The refusal is correct (fail closed) but its cause is otherwise invisible.
    """
    path_setup = _bound_launcher_program(import_roots).split("from cmru.cli", 1)[0]
    probe = (
        path_setup
        + "import importlib.metadata as m; "
        "print(getattr(m.distribution('cmru'), '_path', None))"
    )
    try:
        found = subprocess.run(
            [sys.executable, "-c", probe], capture_output=True, text=True, check=False,
        )
        location = found.stdout.strip() if found.returncode == 0 else ""
    except OSError:
        location = ""
    location = location or "<unresolved>"
    return (
        f"cmru metadata resolved from {location}; a stale egg-info next to the source "
        "(for example cmru/src/cmru.egg-info from an old dev build) shadows the installed "
        "metadata: delete it if that is the location shown"
    )


def resolve_repo_root(config_path: Path, raw_value: str) -> Path:
    repo = Path(raw_value)
    if repo.is_absolute():
        return repo
    return (config_path.parent / repo).resolve()


def resolve_cwd(repo_root: Path, raw_cwd: str) -> Path:
    cwd_path = Path(raw_cwd)
    if cwd_path.is_absolute():
        return cwd_path
    return (repo_root / cwd_path).resolve()


def _project_working_directory(project: "ProjectConfig") -> str:
    """Return the project-relative directory derived from its config path."""
    cwd = project.cwd
    if not cwd:
        raise StepUnavailable(f"{project.name}: derived project working directory is absent")
    return cwd


def parse_commands(config_path: Path, repo_root: Path, step_name: str, raw_commands: list) -> List[Command]:
    if not raw_commands:
        raise ValueError(f"Step '{step_name}' must define at least one command")
    commands: List[Command] = []
    for idx, command in enumerate(raw_commands, start=1):
        if not isinstance(command, dict):
            raise ValueError(f"Step '{step_name}' command {idx} must be a table")
        label = command.get("label")
        argv = command.get("argv")
        cwd = command.get("cwd")
        if not label or not isinstance(label, str):
            raise ValueError(f"Step '{step_name}' command {idx} missing label")
        if not argv or not isinstance(argv, list) or not all(isinstance(item, str) for item in argv):
            raise ValueError(f"Step '{step_name}' command {idx} must define argv list")
        if not cwd or not isinstance(cwd, str):
            raise ValueError(f"Step '{step_name}' command {idx} missing cwd")
        commands.append(Command(label=label, argv=argv, cwd=resolve_cwd(repo_root, cwd)))
    return commands


def _parse_version_spec(raw: object, name: str) -> Optional[VersionSpec]:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"project.{name}.version must be a table")
    strategy = str(raw.get("strategy") or "scm").strip()
    bump = str(raw.get("bump") or "conventional").strip()
    if bump not in ("conventional", "patch"):
        raise ValueError(f"project.{name}.version.bump must be 'conventional' or 'patch'")
    paths = tuple(str(p) for p in (raw.get("paths") or []))
    exclude_paths = tuple(str(p).rstrip("/") for p in (raw.get("exclude_paths") or []))
    base_version = str(raw.get("base_version") or "1.0.0").strip()
    version_file = str(raw.get("file") or "VERSION").strip()
    return VersionSpec(strategy=strategy, bump=bump, paths=paths,
                       exclude_paths=exclude_paths,
                       base_version=base_version, file=version_file)


def _parse_release_policy(
    project: dict, name: str, version_spec: Optional[VersionSpec]
) -> tuple[tuple, bool, tuple]:
    """Resolve (artifacts, git_tag, commit_generated) for a project (S-REL).

    - artifacts: canonical ``[project].artifacts`` list.
    - git_tag: explicit ``[project.release].git_tag``. Artifact kind never
      silently decides publication semantics.
    - commit_generated: ``[project.release].commit_generated`` (project-relative).
    """
    raw = project.get("artifacts")
    if not isinstance(raw, list):
        raise ValueError(f"project.{name}.artifacts must be a list")
    artifacts: list[str] = []
    for item in raw:
        value = str(item).strip()
        if value:
            artifacts.append(value)
    valid_artifacts = {"wheel", "bundle", "tarball", "oci-image"}
    unknown = [a for a in artifacts if a not in valid_artifacts]
    if unknown:
        raise ValueError(
            f"project.{name}: unknown artifact type {unknown}; "
                f"valid: {sorted(valid_artifacts)}"
        )

    strategy = getattr(version_spec, "strategy", "scm") if version_spec else "scm"

    release_cfg = project.get("release") or {}
    if not isinstance(release_cfg, dict):
        raise ValueError(f"project.{name}.release must be a table")
    if not isinstance(release_cfg.get("git_tag"), bool):
        raise ValueError(f"project.{name}.release.git_tag must be explicitly true or false")
    git_tag = release_cfg["git_tag"]
    commit_generated = release_cfg.get("commit_generated") or []
    if not isinstance(commit_generated, list):
        raise ValueError(f"project.{name}.release.commit_generated must be a list")

    if strategy == "none" and git_tag:
        raise ValueError(
            f"project.{name}: version.strategy='none' requires release.git_tag=false"
        )

    return tuple(artifacts), git_tag, tuple(str(p) for p in commit_generated)


def _bare_prefix(prefix: Optional[str]) -> str:
    """`ciu-v` → `ciu` for release-cleanup API calls."""
    prefix = prefix or ""
    return prefix[:-2] if prefix.endswith("-v") else prefix


def _known_project_scope_names(
    configs: Mapping[str, ProjectConfig],
) -> frozenset[str] | None:
    """Return the full scope registry retained on selected project configs."""
    names = frozenset(
        scope_name
        for project in configs.values()
        for scope_name in project.known_project_names
    )
    return names or None


def load_config(
    config_path: Path,
    *,
    validate_dependencies: bool = True,
    secret_file: Path | None = None,
) -> tuple[
    Path,
    dict[str, ProjectConfig],
    list[str],
    list[str],
    list[str],
    str,
    dict[str, list[str]],
    CleanupConfig,
    GitHubConfig | None,
    ReleaseEnvConfig,
]:
    """Map the strict project documents into the execution model.

    ``load_forge_config`` owns schema validation; orchestration loads additionally
    run the dependency preflight before this execution model is returned. This
    function deliberately only maps that validated grammar; it accepts no
    retired central ``[project.<name>]`` shape and no second build-runner document.
    """
    resolved_config_path = config_path.expanduser().resolve()
    if secret_file is None:
        forge = load_forge_config(resolved_config_path)
    else:
        forge = load_forge_config(resolved_config_path, secret_file=secret_file)
    from cmru.version import _project_scope_names

    known_project_names = frozenset(
        alias
        for name, project in forge.projects.items()
        for alias in _project_scope_names(name, project)
    )
    if (
        validate_dependencies
        and resolved_config_path.name == ORCHESTRATION_CONFIG_FILENAME
    ):
        report = build_report(
            repo_root=forge.repo_root,
            project_order=forge.orchestration.project_order,
            declared=forge.orchestration.dependencies,
            projects=forge.projects,
        )
        if report.errors:
            for error in report.errors:
                write_config_diagnostic(f"dependency preflight: {error}")
            raise SystemExit(exit_codes.CONFIG_ERROR)
    orchestration = forge.orchestration
    if orchestration is None:  # defensive: both strict loaders always supply one
        raise ValueError("cmru configuration has no project selection")
    orchestration_root = forge.repo_root
    # A CMRU orchestration root may intentionally sit above the Git family it
    # drives. In a transaction child, keep loading the authoritative central
    # document, but remap each project document into the isolated source
    # worktree before constructing executable commands.
    child_context_valid = False
    if os.environ.get(transaction.CHILD_ENV) == "1":
        child_workspace = os.environ.get("CMRU_WORKSPACE_PATH")
        # The shared validator owns completeness and identity checks. The
        # orchestration root is only a placeholder when workspace is absent;
        # validation refuses incomplete context before comparing the path.
        candidate_root = (
            Path(child_workspace).expanduser().resolve()
            if child_workspace
            else orchestration_root
        )
        child_context_valid = transaction.is_transaction_child(candidate_root)
    if child_context_valid:
        child_workspace = os.environ["CMRU_WORKSPACE_PATH"]
        child_source_root = os.environ["CMRU_SOURCE_GIT_ROOT"]
        execution_root = Path(child_workspace).expanduser().resolve()
        source_git_root = Path(child_source_root).expanduser().resolve()
    else:
        execution_root = orchestration_root
        source_git_root = orchestration_root
    repo_root = execution_root
    transaction_scope = os.environ.get("CMRU_TRANSACTION_PROJECTS")
    if transaction_scope and child_context_valid:
        requested_names = [item for item in transaction_scope.split(",") if item]
        if not requested_names or len(set(requested_names)) != len(requested_names):
            raise ValueError("CMRU_TRANSACTION_PROJECTS must contain unique project names")
        unknown = sorted(set(requested_names) - set(forge.projects))
        if unknown:
            raise ValueError(
                "CMRU_TRANSACTION_PROJECTS names unknown project(s): " + ", ".join(unknown)
            )
        selected_project_names = [
            name for name in orchestration.project_order if name in set(requested_names)
        ]
    else:
        selected_project_names = list(forge.projects)
    known_project_facts: Mapping[str, object] = MappingProxyType(dict(forge.projects))
    projects: dict[str, ProjectConfig] = {}
    for name in selected_project_names:
        parsed = forge.projects[name]
        installer = getattr(parsed, "installer", None)
        source_project_config_path = orchestration.project_configs[name]
        try:
            configured_project_root = source_project_config_path.parent.resolve()
            # The central orchestration file may itself have been loaded from
            # the isolated worktree. In that case its project paths already
            # describe the execution snapshot and must not be joined to that
            # snapshot a second time. Configurations intentionally kept outside
            # the checkout still map from the caller's source Git root.
            try:
                project_rel_to_execution = configured_project_root.relative_to(execution_root)
            except ValueError:
                project_rel_to_execution = configured_project_root.relative_to(source_git_root)
        except ValueError as exc:
            raise ValueError(
                f"{name}: project root {source_project_config_path.parent} is outside "
                f"the selected Git root {source_git_root}"
            ) from exc
        project_config_path = (
            execution_root / project_rel_to_execution / PROJECT_CONFIG_FILENAME
        ).resolve()
        if not project_config_path.is_file():
            raise ValueError(
                f"{name}: transaction project config is missing from the isolated "
                f"worktree: {project_config_path}"
            )
        with project_config_path.open("rb") as handle:
            document = tomllib.load(handle)
        project_raw = document["project"]
        runner_raw = document.get("runner", {})
        steps_raw = document["steps"]
        project_root = project_config_path.parent.resolve()
        try:
            project_rel = project_root.relative_to(execution_root)
        except ValueError as exc:  # should already be prohibited by config validation
            raise ValueError(f"{name}: project root is outside orchestration root") from exc
        cwd = project_rel.as_posix() if project_rel.parts else "."
        version_spec = _parse_version_spec(project_raw["version"], name)
        artifacts, git_tag, commit_generated = _parse_release_policy(
            project_raw, name, version_spec
        )
        commands = {
            step_name: parse_commands(project_config_path, project_root, step_name, step_raw["commands"])
            for step_name, step_raw in steps_raw.items()
        }
        runner_steps = {
            step_name: replace(
                _runner_parse_step(
                    {"runner": runner_raw, "steps": steps_raw},
                    step_name,
                ),
                registries=list(forge.targets.registry) if forge.targets else [],
            )
            for step_name in steps_raw
        }
        extra_paths = list(version_spec.paths) if version_spec else []
        watch_paths = [cwd] + [
            (project_rel / Path(path)).as_posix() if project_rel.parts else path
            for path in extra_paths
        ]
        projects[name] = ProjectConfig(
            name=name, template_revision=parsed.template_revision, env=parsed.env,
            steps=commands, prefix=parsed.prefix, scm_dist=parsed.scm_dist,
            cwd=cwd, version=version_spec, paths=watch_paths,
            artifacts=artifacts, git_tag=git_tag, commit_generated=commit_generated,
            changelog=parsed.changelog, project_root=project_root,
            runner_steps=runner_steps, build_metadata=parsed.build_metadata,
            artifact_dirs=tuple(parsed.artifact_dirs),
            evidence_paths=tuple(parsed.evidence_paths),
            build_step=parsed.build_step,
            record_step=getattr(parsed, "record_step", ""),
            token_source=forge.github.token_source if forge.github is not None else "cmru",
            github_token=(
                forge.project_tokens.get(name, raw_field(forge.github, "token") or "")
                if forge.github is not None else ""
            ),
            tool_dependencies=tuple(parsed.tool_dependencies),
            vendored=tuple(getattr(parsed, "vendored", ())),
            github_owner=forge.github.owner if forge.github is not None else "",
            github_repo=forge.github.repo if forge.github is not None else "",
            asset_suffix=installer.asset_suffix if installer is not None else "",
            manifest_name=(
                installer.manifest_name if installer is not None else ""
            ),
            auto_install=getattr(parsed, "auto_install", {}),
            remote_rollout=getattr(parsed, "remote_rollout", {}),
            runtime_kind=parsed.runtime_kind,
            known_project_names=known_project_names,
            known_project_facts=known_project_facts,
        )

    cleanup_raw = forge.cleanup
    cleanup = CleanupConfig(
        release_tag_prefixes=list(cleanup_raw.release_tag_prefixes) if cleanup_raw else [],
        keep_release_tags=list(cleanup_raw.keep_release_tags) if cleanup_raw else [],
        ghcr_packages=list(cleanup_raw.ghcr_packages) if cleanup_raw else [],
        ghcr_delete_packages=list(cleanup_raw.ghcr_delete_packages) if cleanup_raw else [],
        max_age_days=getattr(cleanup_raw, "max_age_days", None) if cleanup_raw else None,
    )
    github_config = None
    if forge.github is not None:
        github_config = GitHubConfig(
            owner=forge.github.owner, repo=forge.github.repo,
            token=raw_field(forge.github, "token") or "", owner_type=forge.github.owner_type,
            token_source=forge.github.token_source,
        )
    env_config = ReleaseEnvConfig(
        env=forge.env,
        registry_url=(
            forge.targets.registry[0]
            if forge.targets is not None and forge.targets.registry else None
        ),
    )

    return (
        repo_root,
        projects,
        [name for name in orchestration.project_order if name in projects],
        [],  # reserved slot: orchestration.default_projects was never read (CLI-04)
        orchestration.default_steps,
        orchestration.execution_mode,
        {},
        cleanup,
        github_config,
        env_config,
    )


def apply_release_env(github: GitHubConfig | None, env_config: ReleaseEnvConfig) -> None:
    """Apply a project's release environment.

    ``github`` is ``None`` for a resolve-only config (E2′): the reserved-key
    checks and declared ``env_config.env`` still apply; no GITHUB_* repository
    facts are invented or written.
    """
    reserved_credentials = {"GITHUB_PUSH_PAT", "GITHUB_TOKEN", "CMRU_GIT_AUTH_TOKEN"}
    configured_credentials = sorted(reserved_credentials.intersection(env_config.env))
    if configured_credentials:
        raise UsageRefusal(
            "release environment key(s) are reserved for resolved publisher credentials: "
            + ", ".join(configured_credentials)
        )
    configured_internal = sorted(name for name in env_config.env if is_reserved_internal_env(name))
    if configured_internal:
        raise UsageRefusal(
            "release environment key(s) are reserved for CMRU-managed protected context: "
            + ", ".join(configured_internal)
        )
    if github is not None and github.owner:
        os.environ["GITHUB_USERNAME"] = github.owner
    if github is not None and github.repo:
        os.environ["GITHUB_REPO"] = github.repo
    # Clear inherited credentials before applying ordinary declared settings.
    # Config loading has already captured an explicitly supplied environment
    # credential, so this cannot discard a source of truth before resolution.
    os.environ.pop("GITHUB_PUSH_PAT", None)
    os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("CMRU_GIT_AUTH_TOKEN", None)
    for ambient in _AMBIENT_GH_TOKEN_KEYS:  # L3: gh's own variables never reach a step
        os.environ.pop(ambient, None)
    if github is not None:
        os.environ["GITHUB_OWNER_TYPE"] = github.owner_type
    if env_config.registry_url:
        os.environ["REGISTRY"] = env_config.registry_url

    for key, value in env_config.env.items():
        if value is None:
            continue
        # An explicit empty value clears an inherited shell value.  Skipping it
        # would silently turn a declared project environment into ambient
        # fallback state.
        os.environ[key] = str(value)

    # Each project operation receives exactly its already-resolved credential.
    # Apply it after declared values so an environment table cannot replace the
    # selected token. The strict config reader rejects credential keys there too.
    # token_source = "gh": reading the token would run `gh` for every command
    # that merely loads the config (status, run, ...). run_project_step injects
    # it into every step's protected environment instead (same reach as the
    # process-env placement), and children get it over the credential pipe.
    if github is not None and github.token_source != "gh" and github.token:
        os.environ["GITHUB_PUSH_PAT"] = github.token


def github_for_project(github: GitHubConfig, project: ProjectConfig) -> GitHubConfig:
    """Bind the repository credential to one explicitly selected project.

    Metadata is repository-wide.  ``ProjectConfig.github_token`` is already
    resolved from the invocation environment or the strict root-plus-project
    secret overlay, so this function never discovers a credential by fallback.
    """
    return lazy_replace(github, token=raw_field(project, "github_token"))


def apply_project_release_env(
    github: GitHubConfig | None, env_config: ReleaseEnvConfig, project: ProjectConfig,
) -> None:
    # The project document is the authority for project-specific process
    # settings.  An orchestration run supplies an explicit estate policy in
    # ``[orchestration.defaults.env]``; preserve the direct-project shape as a
    # merge so both entry points obey one contract.
    project_env = dict(env_config.env)
    project_env.update(project.env)
    apply_release_env(
        github_for_project(github, project) if github is not None else None,
        replace(env_config, env=project_env),
    )


GH_LOGIN_HINT_TEXT = "run `gh auth login`"


def refuse_secret_file_under_gh(secret_file: Path | None, github: "GitHubConfig") -> None:
    """L1: ``--secret-file`` is meaningless (and misleading) with ``token_source = "gh"``."""
    if secret_file is not None and getattr(github, "token_source", "cmru") == "gh":
        raise UsageRefusal(
            "--secret-file cannot be used with [github] token_source = 'gh': the credential "
            "is the logged-in `gh` user and no secret file is read. Drop --secret-file, or "
            "set token_source = 'cmru' in the [github] table to use a secret file."
        )


def require_project_publish_credentials(
    configs: Mapping[str, ProjectConfig], project_names: List[str],
) -> None:
    missing = [name for name in project_names if not configs[name].github_token.strip()]
    if missing:
        raise CredentialMissing(
            "Publishing requires GITHUB_PUSH_PAT/GITHUB_TOKEN, repository-root "
            "cmru.secret.toml, or an explicit project cmru.secret.toml override "
            "for project(s): " + ", ".join(missing)
        )


def _main_tree_secret_advice(
    config_path: Path, repo_root: Path, configs: Mapping[str, ProjectConfig],
    project_names: Sequence[str],
) -> str:
    """Suggest an explicit main-worktree secret path without reading its contents."""
    if any(getattr(configs.get(name), "token_source", "cmru") == "gh" for name in project_names):
        # token_source = "gh": no secret file is ever read, so a main-worktree file
        # (or --secret-file) is irrelevant; the credential is the gh login.
        return (
            "token_source = 'gh': the credential is the logged-in `gh` user, not a "
            f"cmru.secret.toml; {GH_LOGIN_HINT_TEXT} and check `gh auth status`."
        )
    path_hint: str | None = None
    try:
        families = transaction.project_git_family_groups(
            repo_root, [configs[name] for name in project_names],
        )
        if len(families) == 1:
            source_root = next(iter(families))
            worktrees = transaction._shared_worktree().list_git_worktrees(source_root)
            main_worktrees = [
                item.path for item in worktrees
                if item.branch == "main" and not item.is_prunable and not item.is_bare
            ]
            if len(main_worktrees) == 1:
                current_root = source_root.resolve()
                config_root = config_path.expanduser().resolve().parent
                relative = config_root.relative_to(current_root)
                candidate = main_worktrees[0] / relative / "cmru.secret.toml"
                if candidate.is_file():
                    path_hint = str(candidate.resolve())
    except (OSError, RuntimeError, ValueError, KeyError):
        path_hint = None
    if path_hint:
        return (
            "A root cmru.secret.toml may be in the main worktree. CMRU did not read it. "
            f"If you intend to use that file, rerun the same command with "
            f"`--secret-file {shlex.quote(path_hint)}`."
        )
    return (
        "A main-worktree cmru.secret.toml is not selected or read automatically. "
        "If you intend to use one, locate its path and rerun with `--secret-file PATH`; "
        "or set GITHUB_PUSH_PAT/GITHUB_TOKEN for this invocation."
    )


def _git(repo_root: Path, *args: str) -> str:
    """Run ``git <args>`` under *repo_root* and return stripped stdout.

    An empty stdout is a successful and meaningful result for several Git
    queries (for example a clean ``git diff --name-only``).  Preserve it as an
    empty string rather than conflating it with a failed invocation.
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("git executable is unavailable") from exc
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"git {' '.join(args)} failed ({result.returncode}): {detail}")
    return result.stdout.strip()


def resolve_versions_from_git(
    repo_root: Path,
    projects: Optional[Mapping[str, "ProjectConfig"]] = None,
) -> None:
    """Export reproducible-build + git-derived version env for every project (no clock).

    - ``SOURCE_DATE_EPOCH`` = HEAD commit time → reproducible wheel/image timestamps.
    - ``OCI_REVISION`` / ``OCI_CREATED`` = HEAD sha + RFC3339(commit time) for image labels.
    - ``SETUPTOOLS_SCM_PRETEND_VERSION_FOR_<DIST>`` only when HEAD is exactly on that
      project's ``<prefix>*`` tag and the project has ``scm_dist`` set.

    ``projects``: pass the loaded project config map; projects with both ``prefix`` and
    ``scm_dist`` set get the pretend-version treatment (S12). Without ``projects``,
    only SOURCE_DATE_EPOCH / OCI_* are set.
    """
    epoch = _git(repo_root, "log", "-1", "--format=%ct")
    if epoch:
        os.environ["SOURCE_DATE_EPOCH"] = epoch
        created = datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        os.environ["OCI_CREATED"] = created
    revision = _git(repo_root, "rev-parse", "HEAD")
    if revision:
        os.environ["OCI_REVISION"] = revision

    if not projects:
        return
    for project in projects.values():
        if not project.prefix or not project.scm_dist:
            continue
        prefix_tag = f"{project.prefix}"
        # setuptools-scm normalises every run of "-", "_" and "." in the dist name.
        env_name = "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_" + re.sub(
            r"[-_.]+", "_", project.scm_dist,
        ).upper()
        # git describe --exact-match legitimately exits non-zero (128) whenever HEAD
        # isn't exactly on one of THIS project's tags — the normal case for every
        # scm_dist project except whichever one is currently being tagged/built (with
        # multiple projects releasing one after another in the same worktree, S-CLI.5a,
        # that's most of them most of the time). Not a `_git()` failure to raise on.
        probe = subprocess.run(
            ["git", "-C", str(repo_root), "describe", "--tags", "--exact-match", "--match", f"{prefix_tag}*"],
            capture_output=True, text=True,
        )
        exact = probe.stdout.strip() if probe.returncode == 0 else ""
        if not exact:
            # BG-09: a stale inherited pretend-version would be forwarded into the
            # wheel builder and let an untagged build claim a release version.
            os.environ.pop(env_name, None)
            continue
        semver = exact[len(prefix_tag):]
        os.environ[env_name] = semver
        log_info(f"{project.scm_dist}: HEAD on {exact} → {env_name}={semver}")


def list_releases(owner: str, repo: str, token: str) -> list[dict]:
    releases: list[dict] = []
    page = 1
    while True:
        url = f"https://api.github.com/repos/{owner}/{repo}/releases?per_page=100&page={page}"
        items, _ = load_json(url, token)
        if not items:
            break
        releases.extend(items)
        if len(items) < 100:
            break
        page += 1
    return releases


def delete_release(owner: str, repo: str, token: str, release_id: int, dry_run: bool) -> None:
    if dry_run:
        log_info(f"[DRY RUN] Would delete release {release_id}")
        return
    url = f"https://api.github.com/repos/{owner}/{repo}/releases/{release_id}"
    status, body, _ = http_request("DELETE", url, token)
    if status >= 400:
        raise RuntimeError(f"Failed to delete release {release_id}: {body}")


def _release_asset_inventory(release: dict) -> tuple[tuple[object, ...], ...]:
    """Return stable asset identity fields for a confirmed Release deletion."""
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise RuntimeError("GitHub Release response has no usable asset inventory")
    inventory = []
    for asset in assets:
        if not isinstance(asset, dict):
            raise RuntimeError("GitHub Release response has a malformed asset inventory")
        asset_id = asset.get("id")
        name = asset.get("name")
        size = asset.get("size")
        state = asset.get("state")
        updated_at = asset.get("updated_at")
        digest = asset.get("digest")
        if (
            type(asset_id) is not int or not isinstance(name, str)
            or type(size) is not int or not isinstance(state, str)
            or not isinstance(updated_at, str)
            or (digest is not None and not isinstance(digest, str))
        ):
            raise RuntimeError("GitHub Release response has a malformed asset inventory")
        inventory.append((asset_id, name, size, state, updated_at, digest))
    if len({asset[0] for asset in inventory}) != len(inventory):
        raise RuntimeError("GitHub Release response has duplicate asset IDs")
    return tuple(sorted(inventory, key=lambda asset: asset[0]))


def _delete_release_if_tag_still_matches(
    owner: str,
    repo: str,
    token: str,
    release_id: int,
    expected_tag: str,
    *,
    expected_updated_at: object,
    expected_asset_inventory: tuple[tuple[object, ...], ...],
    eligible: Callable[[dict], bool],
) -> bool:
    """Apply a confirmed Release deletion only while its identity and assets match."""
    matches = [
        release for release in list_releases(owner, repo, token)
        if release.get("id") == release_id
    ]
    if len(matches) != 1:
        log_warn(
            f"Cleanup: confirmed GitHub Release id={release_id} disappeared or became ambiguous; skipping."
        )
        return False
    current_tag = matches[0].get("tag_name") or ""
    if (
        current_tag != expected_tag
        or matches[0].get("updated_at") != expected_updated_at
        or _release_asset_inventory(matches[0]) != expected_asset_inventory
        or not eligible(matches[0])
    ):
        log_warn(
            f"Cleanup: GitHub Release id={release_id} changed or no longer qualifies after preview "
            "(tag, update time, or asset inventory changed); "
            f"expected selected tag {expected_tag!r}, found {current_tag!r}; skipping."
        )
        return False
    delete_release(owner, repo, token, release_id, dry_run=False)
    return True


def delete_unmanaged_release_tag(
    owner: str,
    repo: str,
    token: str,
    tag: str,
    *,
    dry_run: bool,
    plan: CleanupPlan | None = None,
) -> bool:
    """Delete exactly one named old GitHub Release, never its Git tag.

    Normal CMRU cleanup manages versioned Releases and their Git tags together.
    This deliberately narrower operation removes an explicitly named unmanaged
    Release left by a predecessor workflow while preserving its tag. An absent
    target is an idempotent no-op; duplicate records or a malformed record are
    unsafe and fail loudly.
    """
    matches = [release for release in list_releases(owner, repo, token)
               if release.get("tag_name") == tag]
    if not matches:
        log_info(f"Cleanup: unmanaged GitHub Release {tag} is absent; no action.")
        return False
    if len(matches) != 1:
        raise RuntimeError(
            f"Cleanup: expected one GitHub Release for {tag!r}, found {len(matches)}."
        )
    release_id = matches[0].get("id")
    if not isinstance(release_id, int):
        raise RuntimeError(f"Cleanup: GitHub Release {tag!r} has no usable numeric ID.")
    if dry_run:
        expected_updated_at = matches[0].get("updated_at")
        expected_asset_inventory = _release_asset_inventory(matches[0])
        log_info(
            f"[DRY RUN] Would delete unmanaged GitHub Release {tag} "
            f"(id={release_id}); its Git tag is untouched."
        )
        if plan is not None:
            plan.add(
                f"unmanaged GitHub Release {tag} (id={release_id})",
                lambda owner=owner, repo=repo, token=token, release_id=release_id,
                expected_tag=tag, expected_updated_at=expected_updated_at,
                expected_asset_inventory=expected_asset_inventory:
                    _delete_release_if_tag_still_matches(
                        owner, repo, token, release_id, expected_tag,
                        expected_updated_at=expected_updated_at,
                        expected_asset_inventory=expected_asset_inventory,
                        eligible=lambda _release: True,
                    ),
            )
        return True
    log_info(
        f"Cleanup: deleting unmanaged GitHub Release {tag} (id={release_id}); "
        "its Git tag is untouched."
    )
    delete_release(owner, repo, token, release_id, dry_run=False)
    return True


def cleanup_releases(
    owner: str,
    repo: str,
    token: str,
    cutoff: datetime,
    dry_run: bool,
    cleanup: CleanupConfig,
    *,
    plan: CleanupPlan | None = None,
) -> None:
    releases = list_releases(owner, repo, token)
    # Cleanup is destructive. An empty declared selector means "select nothing",
    # never "all releases"; an estate that means all must say "*" explicitly.
    selected_prefixes = tuple(cleanup.release_tag_prefixes)
    selected_keep_tags = frozenset(cleanup.keep_release_tags)
    for release in releases:
        tag = release.get("tag_name") or ""
        published_at = release.get("published_at") or release.get("created_at") or release.get("updated_at")
        if not _release_is_selected_for_age_cleanup(
            release, cutoff=cutoff, prefixes=selected_prefixes,
            keep_tags=selected_keep_tags,
        ):
            continue
        release_id = release.get("id")
        if not release_id:
            continue
        log_info(f"Deleting release tag {tag} (published {published_at})")
        release_id = int(release_id)
        if dry_run and plan is not None:
            expected_updated_at = release.get("updated_at")
            expected_asset_inventory = _release_asset_inventory(release)
            plan.add(
                f"GitHub Release {tag} (id={release_id})",
                lambda owner=owner, repo=repo, token=token, release_id=release_id,
                expected_tag=tag, expected_updated_at=expected_updated_at,
                expected_asset_inventory=expected_asset_inventory:
                    _delete_release_if_tag_still_matches(
                        owner, repo, token, release_id, expected_tag,
                        expected_updated_at=expected_updated_at,
                        expected_asset_inventory=expected_asset_inventory,
                        eligible=lambda current, cutoff=cutoff,
                        prefixes=selected_prefixes, keep_tags=selected_keep_tags:
                            _release_is_selected_for_age_cleanup(
                                current, cutoff=cutoff, prefixes=prefixes,
                                keep_tags=keep_tags,
                            ),
                    ),
            )
        else:
            delete_release(owner, repo, token, release_id, dry_run)


def _release_is_selected_for_age_cleanup(
    release: dict,
    *,
    cutoff: datetime,
    prefixes: Sequence[str],
    keep_tags: frozenset[str],
) -> bool:
    """Re-evaluate the captured release policy against the current Release record."""
    tag = release.get("tag_name") or ""
    if tag in keep_tags:
        return False
    if "*" not in prefixes and not any(tag.startswith(prefix) for prefix in prefixes):
        return False
    published_at = release.get("published_at") or release.get("created_at") or release.get("updated_at")
    if not published_at:
        return False
    published_dt = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    return published_dt < cutoff


def list_package_versions(owner: str, package: str, token: str, owner_type: str) -> list[dict]:
    versions: list[dict] = []
    page = 1
    while True:
        if owner_type == "org":
            url = f"https://api.github.com/orgs/{owner}/packages/container/{package}/versions?per_page=100&page={page}"
        else:
            url = f"https://api.github.com/users/{owner}/packages/container/{package}/versions?per_page=100&page={page}"
        items, _ = load_json(url, token)
        if not items:
            break
        versions.extend(items)
        if len(items) < 100:
            break
        page += 1
    return versions


def get_package_version(
    owner: str, package: str, token: str, version_id: int, owner_type: str,
) -> dict | None:
    """Re-fetch a GHCR version; 404 can mean absent or inaccessible."""
    if owner_type == "org":
        url = f"https://api.github.com/orgs/{owner}/packages/container/{package}/versions/{version_id}"
    else:
        url = f"https://api.github.com/users/{owner}/packages/container/{package}/versions/{version_id}"
    status, body, _ = http_request("GET", url, token)
    if status == 404:
        return None
    if status >= 400:
        raise RuntimeError(f"Failed to recheck {package} version {version_id}: {body}")
    try:
        version = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"GitHub returned invalid JSON while rechecking {package} version {version_id}"
        ) from exc
    if (
        not isinstance(version, dict)
        or type(version.get("id")) is not int
        or version["id"] != version_id
    ):
        raise RuntimeError(
            f"GitHub returned a malformed record while rechecking {package} version {version_id}"
        )
    return version


def _container_version_tags(version: dict) -> tuple[str, ...]:
    metadata = version.get("metadata")
    container = metadata.get("container") if isinstance(metadata, dict) else None
    tags = container.get("tags") if isinstance(container, dict) else None
    if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
        raise RuntimeError("GitHub package version response has no usable container tag inventory")
    return tuple(sorted(tags))


def _package_version_timestamp(version: dict) -> str | None:
    timestamp = version.get("updated_at") or version.get("created_at")
    return timestamp if isinstance(timestamp, str) else None


def _delete_package_version_if_unchanged(
    owner: str,
    package: str,
    token: str,
    version_id: int,
    owner_type: str,
    cutoff: datetime,
    expected_timestamp: str,
    expected_tags: tuple[str, ...],
) -> None:
    current = get_package_version(owner, package, token, version_id, owner_type)
    if current is None:
        log_warn(
            f"Cleanup: GitHub returned 404 for GHCR {package} version {version_id} "
            "after preview; it may be absent or inaccessible, so cleanup cannot be "
            "verified and deletion is skipped."
        )
        return
    current_timestamp = _package_version_timestamp(current)
    if (
        current_timestamp != expected_timestamp
        or _container_version_tags(current) != expected_tags
        or datetime.fromisoformat(current_timestamp.replace("Z", "+00:00")) >= cutoff
    ):
        log_warn(
            f"Cleanup: GHCR {package} version {version_id} changed or no longer qualifies "
            "after preview; skipping."
        )
        return
    delete_package_version(owner, package, token, version_id, owner_type, dry_run=False)


def resolve_ghcr_wildcard_packages(
    owner: str, repo: str | None, token: str, owner_type: str,
    configs: Mapping[str, "ProjectConfig"] | None,
) -> list[str]:
    """Resolve ``ghcr_packages = ["*"]`` to this repository's own packages (KI-117).

    A package qualifies only when (a) at least one configured project of this
    repository publishes an ``oci-image`` artifact and (b) GitHub links the package
    to the configured ``owner/repo``. Packages of other repositories under the same
    account, and packages with no repository link, are never selected. With no
    resolvable project configuration the wildcard is refused.
    """
    publishing = [
        name for name, project in (configs or {}).items()
        if "oci-image" in tuple(getattr(project, "artifacts", ()) or ())
    ]
    if not repo or not publishing:
        raise ValueError(
            'cleanup.ghcr_packages = ["*"] needs a repository with configured projects that '
            "publish an oci-image artifact; none could be resolved (not started inside the "
            "repository, or no such project). Run cmru from the repository, or list the "
            "package names explicitly in cleanup.ghcr_packages. It never expands to every "
            "package of the account."
        )
    want = f"{owner}/{repo}".lower()
    selected: list[str] = []
    for record in _list_container_package_records(owner, token, owner_type):
        name = (record.get("name") or "").strip()
        linked = ((record.get("repository") or {}).get("full_name") or "").lower()
        if name and linked == want:
            selected.append(name)
        elif name and not linked:
            log_warn(
                f"GHCR package {name} has no repository link; the wildcard skips it "
                "(name it explicitly in cleanup.ghcr_packages to include it)."
            )
    return selected


def list_container_packages(owner: str, token: str, owner_type: str) -> list[str]:
    return [
        (item.get("name") or "").strip()
        for item in _list_container_package_records(owner, token, owner_type)
        if (item.get("name") or "").strip()
    ]


def _list_container_package_records(owner: str, token: str, owner_type: str) -> list[dict]:
    packages: list[dict] = []
    page = 1
    while True:
        if owner_type == "org":
            url = (
                f"https://api.github.com/orgs/{owner}/packages"
                f"?package_type=container&per_page=100&page={page}"
            )
        else:
            url = (
                f"https://api.github.com/users/{owner}/packages"
                f"?package_type=container&per_page=100&page={page}"
            )
        items, _ = load_json(url, token)
        if not items:
            break
        for item in items:
            if (item.get("name") or "").strip():
                packages.append(item)
        if len(items) < 100:
            break
        page += 1
    return packages


def get_container_package(
    owner: str, package: str, token: str, owner_type: str,
) -> dict | None:
    """Return a package record; a 404 can mean absent or inaccessible."""
    if owner_type == "org":
        url = f"https://api.github.com/orgs/{owner}/packages/container/{package}"
    else:
        url = f"https://api.github.com/users/{owner}/packages/container/{package}"
    status, body, _ = http_request("GET", url, token)
    if status == 404:
        return None
    if status >= 400:
        raise RuntimeError(f"Failed to inspect GHCR package {package}: {body}")
    try:
        record = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GitHub returned invalid JSON while inspecting GHCR package {package}") from exc
    if (
        not isinstance(record, dict)
        or record.get("package_type") != "container"
        or type(record.get("id")) is not int
        or record["id"] <= 0
        or not isinstance(record.get("name"), str)
        or record["name"].casefold() != package.casefold()
    ):
        raise RuntimeError(f"GitHub returned a malformed record while inspecting GHCR package {package}")
    return record


def _delete_container_package_if_unchanged(
    owner: str,
    package: str,
    token: str,
    owner_type: str,
    expected_id: int,
) -> None:
    """Delete a package only while its previewed identity still exists."""
    current = get_container_package(owner, package, token, owner_type)
    if current is None:
        log_warn(
            f"Cleanup: GitHub returned 404 for GHCR package {package} after preview; "
            "it may be absent or inaccessible, so cleanup cannot be verified and "
            "deletion is skipped."
        )
        return
    if current["id"] != expected_id:
        log_warn(f"Cleanup: GHCR package {package} was replaced after preview; skipping.")
        return
    delete_package(owner, package, token, owner_type, dry_run=False)


def delete_package_version(owner: str, package: str, token: str, version_id: int, owner_type: str, dry_run: bool) -> None:
    if dry_run:
        log_info(f"[DRY RUN] Would delete {package} version {version_id}")
        return
    if owner_type == "org":
        url = f"https://api.github.com/orgs/{owner}/packages/container/{package}/versions/{version_id}"
    else:
        url = f"https://api.github.com/users/{owner}/packages/container/{package}/versions/{version_id}"
    status, body, _ = http_request("DELETE", url, token)
    if status >= 400:
        if status == 400 and "cannot be deleted" in body:
            log_warn(
                "Skipping GHCR cleanup for "
                f"{package} version {version_id}: {body}"
            )
            return
        if status == 403:
            log_warn(
                "Skipping GHCR cleanup for "
                f"{package} version {version_id}: missing package delete scope "
                f"(token_source = 'gh': {GH_PACKAGES_HINT})."
            )
            return
        raise RuntimeError(f"Failed to delete {package} version {version_id}: {body}")


def delete_package(owner: str, package: str, token: str, owner_type: str, dry_run: bool) -> None:
    if dry_run:
        log_info(f"[DRY RUN] Would delete {package} package")
        return
    if owner_type == "org":
        url = f"https://api.github.com/orgs/{owner}/packages/container/{package}"
    else:
        url = f"https://api.github.com/users/{owner}/packages/container/{package}"
    status, body, _ = http_request("DELETE", url, token)
    if status >= 400:
        if status == 403:
            log_warn(
                "Skipping GHCR package delete for "
                f"{package}: missing package delete scope "
                f"(token_source = 'gh': {GH_PACKAGES_HINT})."
            )
            return
        if status == 404:
            log_warn(
                f"Skipping GHCR package delete for {package}: GitHub returned 404; "
                "the package may be absent or inaccessible, so deletion was not confirmed."
            )
            return
        raise RuntimeError(f"Failed to delete {package} package: {body}")


def cleanup_ghcr(
    owner: str, token: str, owner_type: str, cutoff: datetime, dry_run: bool,
    cleanup: CleanupConfig, *, plan: CleanupPlan | None = None,
    repo: str | None = None, configs: Mapping[str, "ProjectConfig"] | None = None,
) -> None:

    # KI-117: the GHCR listing is owner-wide, so "*" never means "every package of
    # the account". It resolves to the packages of THIS repository's configured
    # projects (resolve_ghcr_wildcard_packages) and refuses when that scope is unknown.
    packages = [p for p in cleanup.ghcr_packages if p != "*"]
    if "*" in cleanup.ghcr_packages:
        for package in resolve_ghcr_wildcard_packages(owner, repo, token, owner_type, configs):
            if package not in packages:
                packages.append(package)
    for package in packages:
        if package in cleanup.ghcr_delete_packages:
            preview = get_container_package(owner, package, token, owner_type)
            if preview is None:
                log_warn(
                    f"GitHub returned 404 for GHCR package {package}; it may be absent "
                    "or inaccessible, so package cleanup is skipped."
                )
                continue
            package_id = preview["id"]
            log_info(f"Deleting GHCR package {package} (id={package_id}; explicit cleanup list)")
            if dry_run and plan is not None:
                plan.add(
                    f"GHCR package {package} (id={package_id})",
                    lambda owner=owner, package=package, token=token, owner_type=owner_type,
                    package_id=package_id:
                        _delete_container_package_if_unchanged(
                            owner, package, token, owner_type, package_id,
                        ),
                )
            elif dry_run:
                log_info(f"[DRY RUN] Would delete GHCR package {package} (id={package_id})")
            else:
                _delete_container_package_if_unchanged(
                    owner, package, token, owner_type, package_id,
                )
            continue
        versions = list_package_versions(owner, package, token, owner_type)
        for version in versions:
            version_id = version.get("id")
            updated_at = _package_version_timestamp(version)
            if not version_id or not updated_at:
                continue
            updated_dt = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
            if updated_dt >= cutoff:
                continue
            log_info(f"Deleting GHCR {package} version {version_id} (updated {updated_at})")
            version_id = int(version_id)
            if dry_run and plan is not None:
                expected_tags = _container_version_tags(version)
                plan.add(
                    f"GHCR {package} version {version_id}",
                    lambda owner=owner, package=package, token=token, version_id=version_id,
                    owner_type=owner_type, cutoff=cutoff, updated_at=updated_at,
                    expected_tags=expected_tags:
                        _delete_package_version_if_unchanged(
                            owner, package, token, version_id, owner_type, cutoff,
                            updated_at, expected_tags,
                        ),
                )
            else:
                delete_package_version(owner, package, token, version_id, owner_type, dry_run)


def remove_assets(
    age: str,
    dry_run: bool,
    cleanup: CleanupConfig,
    github: GitHubConfig,
    env_config: ReleaseEnvConfig,
    *,
    plan: CleanupPlan | None = None,
    configs: Mapping[str, "ProjectConfig"] | None = None,
) -> CleanupPlan | None:
    duration = parse_duration(age)
    cutoff = datetime.now(timezone.utc) - duration

    apply_release_env(github, env_config)
    owner = github.owner
    repo = github.repo
    token = github.token
    if not token:
        raise CredentialMissing("github.token is required for cleanup")

    log_info(f"Removing assets older than {age} (cutoff {cutoff.isoformat()})")
    cleanup_releases(owner, repo, token, cutoff, dry_run, cleanup, plan=plan)
    cleanup_ghcr(
        owner, token, github.owner_type, cutoff, dry_run, cleanup, plan=plan,
        repo=repo, configs=configs,
    )
    return plan


def delete_git_tag_remote(
    repo_root: Path, tag: str, dry_run: bool, *,
    git_auth: GitHubGitAuth | None = None,
    expected_present: bool | None = None,
    expected_oid: str | None = None,
) -> None:
    """Delete *tag* on origin; skip gracefully if it does not exist (idempotent)."""
    if dry_run:
        log_info(f"[DRY RUN] Would delete remote tag {tag}")
        return
    if expected_present is False:
        log_info(f"  Remote tag {tag} was absent from the confirmed cleanup preview — skipping")
        return
    if expected_oid is not None and not transaction.COMMIT_ID_RE.fullmatch(expected_oid):
        raise RuntimeError(f"Confirmed remote tag {tag} has an invalid captured object ID")
    remote_oid = list_remote_tag_refs_matching(repo_root, tag, git_auth=git_auth).get(tag)
    if expected_present is True and expected_oid is None:
        raise RuntimeError(f"Confirmed remote tag {tag} has no captured object ID")
    target_oid = expected_oid if expected_oid is not None else remote_oid
    if remote_oid is None:
        log_info(f"  Remote tag {tag} not found — skipping")
        return
    if remote_oid != target_oid:
        log_info(f"  Remote tag {tag} changed after the confirmed cleanup preview — skipping")
        return
    result = run_remote_git(
        repo_root, "push", f"--force-with-lease=refs/tags/{tag}:{target_oid}",
        "origin", f":refs/tags/{tag}", auth=git_auth,
        capture_output=True, text=True, check=False,
    )
    if result.returncode == 0:
        log_info(f"  Deleted remote tag {tag}")
        return
    remaining_oid = list_remote_tag_refs_matching(repo_root, tag, git_auth=git_auth).get(tag)
    if remaining_oid != target_oid:
        log_info(f"  Remote tag {tag} disappeared or changed during deletion — skipping")
        return
    detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
    raise RuntimeError(
        f"Failed to delete remote tag {tag} ({result.returncode}): {detail}"
    )


def _require_local_tag_inspection_support(repo_root: Path) -> None:
    """Refuse before a release cycle when Git cannot distinguish a missing tag."""
    probe = run_local_git(
        repo_root, "show-ref", "--exists", "refs/tags/__cmru_tag_inspection_probe__",
        capture_output=True, text=True, check=False,
    )
    if probe.returncode in (0, 2):
        return
    detail = probe.stderr.strip() or probe.stdout.strip() or "no diagnostic output"
    if probe.returncode == 129:
        raise RuntimeError(
            "local tag inspection requires Git 2.43 or newer: "
            f"`git show-ref --exists` is unsupported ({detail})"
        )
    raise RuntimeError(
        "Failed to verify Git local tag inspection support "
        f"({probe.returncode}): {detail}"
    )


def local_git_tag_exists(repo_root: Path, tag: str, *, action: str = "inspect") -> bool:
    """Check one local tag ref, distinguishing absence from Git failure."""
    return local_git_tag_oid(repo_root, tag, action=action) is not None


def local_git_tag_oid(
    repo_root: Path, tag: str, *, action: str = "inspect",
) -> str | None:
    """Return a local tag's exact ref object ID, or None when the ref is absent."""
    ref = f"refs/tags/{tag}"
    presence = run_local_git(
        repo_root, "show-ref", "--exists", ref,
        capture_output=True, text=True, check=False,
    )
    if presence.returncode == 2:
        return None
    if presence.returncode != 0:
        detail = presence.stderr.strip() or presence.stdout.strip() or "no diagnostic output"
        if presence.returncode == 129:
            raise RuntimeError(
                "local tag inspection requires Git 2.43 or newer: "
                f"`git show-ref --exists` is unsupported ({detail})"
            )
        verb = "inspect" if action == "inspect" else "recheck"
        suffix = "" if action == "inspect" else " after deletion failed"
        raise RuntimeError(
            f"Failed to {verb} local tag {tag}{suffix} "
            f"({presence.returncode}): {detail}"
        )

    result = run_local_git(
        repo_root, "show-ref", "--hash", "--verify", ref,
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
        if action == "inspect":
            context = f"Failed to resolve local tag {tag} after its presence was confirmed"
        else:
            context = (
                f"Failed to recheck local tag {tag} after deletion failed; "
                "its presence had been confirmed"
            )
        raise RuntimeError(
            f"{context} ({result.returncode}): {detail}"
        )
    oid = result.stdout.strip()
    if not transaction.COMMIT_ID_RE.fullmatch(oid):
        raise RuntimeError(f"Git returned an invalid object ID while inspecting local tag {tag}")
    return oid


def delete_git_tag_local(
    repo_root: Path, tag: str, dry_run: bool, *,
    expected_present: bool | None = None,
    expected_oid: str | None = None,
) -> None:
    """Delete *tag* locally; skip gracefully if it does not exist (idempotent)."""
    if dry_run:
        log_info(f"[DRY RUN] Would delete local tag {tag}")
        return
    if expected_present is False:
        log_info(f"  Local tag {tag} was absent from the confirmed cleanup preview — skipping")
        return
    if expected_oid is not None and not transaction.COMMIT_ID_RE.fullmatch(expected_oid):
        raise RuntimeError(f"Confirmed local tag {tag} has an invalid captured object ID")
    local_oid = local_git_tag_oid(repo_root, tag)
    if expected_present is True and expected_oid is None:
        raise RuntimeError(f"Confirmed local tag {tag} has no captured object ID")
    target_oid = expected_oid if expected_oid is not None else local_oid
    if local_oid is None:
        log_info(f"  Local tag {tag} not found — skipping")
        return
    if local_oid != target_oid:
        log_info(f"  Local tag {tag} changed after the confirmed cleanup preview — skipping")
        return
    result = run_local_git(
        repo_root, "update-ref", "-d", f"refs/tags/{tag}", target_oid,
        capture_output=True, text=True, check=False,
    )
    if result.returncode == 0:
        log_info(f"  Deleted local tag {tag}")
        return
    remaining_oid = local_git_tag_oid(repo_root, tag, action="recheck")
    if remaining_oid != target_oid:
        log_info(f"  Local tag {tag} disappeared or changed during deletion — skipping")
        return
    detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
    raise RuntimeError(
        f"Failed to delete local tag {tag} ({result.returncode}): {detail}"
    )


def list_remote_tag_refs_matching(
    repo_root: Path, pattern: str, *, git_auth: GitHubGitAuth | None = None,
) -> dict[str, str]:
    """Map remote tag names to exact ref object IDs for *pattern*."""
    result = run_remote_git(
        repo_root, "ls-remote", "--tags", "origin", f"refs/tags/{pattern}",
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
        raise RuntimeError(
            f"Failed to list remote tags matching {pattern!r} "
            f"({result.returncode}): {detail}"
        )
    tags: dict[str, str] = {}
    peeled_tags: set[str] = set()
    oid_pattern = transaction.COMMIT_ID_RE
    for line_number, line in enumerate(result.stdout.splitlines(), start=1):
        parts = line.split("\t")
        if len(parts) != 2:
            raise RuntimeError(
                f"Malformed remote tag listing for {pattern!r} at line {line_number}: "
                "expected an object ID and one tag ref"
            )
        oid, ref = parts
        if not oid_pattern.fullmatch(oid) or not ref.startswith("refs/tags/"):
            raise RuntimeError(
                f"Malformed remote tag listing for {pattern!r} at line {line_number}: "
                "invalid object ID or tag ref"
            )

        suffix = ref[len("refs/tags/"):]
        is_peeled = suffix.endswith("^{}")
        tag_name = suffix[:-3] if is_peeled else suffix
        if not tag_name or any(char.isspace() for char in tag_name):
            raise RuntimeError(
                f"Malformed remote tag listing for {pattern!r} at line {line_number}: "
                "empty or invalid tag name"
            )
        tag_ref = f"refs/tags/{tag_name}"
        if not fnmatch.fnmatchcase(tag_name, pattern):
            raise RuntimeError(
                f"Malformed remote tag listing for {pattern!r} at line {line_number}: "
                f"tag ref {tag_ref!r} does not match the requested pattern"
            )
        ref_check = run_local_git(
            repo_root, "check-ref-format", tag_ref,
            capture_output=True, text=True, check=False,
        )
        if ref_check.returncode != 0:
            raise RuntimeError(
                f"Malformed remote tag listing for {pattern!r} at line {line_number}: "
                f"invalid Git tag ref {tag_ref!r}"
            )
        if is_peeled:
            # Annotated tags have a second, peeled record. Validate its shape
            # before discarding it; malformed successful output must not
            # silently shrink a destructive cleanup plan.
            if tag_name in peeled_tags:
                raise RuntimeError(
                    f"Malformed remote tag listing for {pattern!r} at line {line_number}: "
                    f"duplicate peeled tag ref {tag_name!r}"
                )
            peeled_tags.add(tag_name)
            continue
        if tag_name in tags:
            raise RuntimeError(
                f"Malformed remote tag listing for {pattern!r} at line {line_number}: "
                f"duplicate tag ref {tag_name!r}"
            )
        tags[tag_name] = oid
    if not peeled_tags.issubset(tags):
        raise RuntimeError(
            f"Malformed remote tag listing for {pattern!r}: peeled refs had no matching tag ref"
        )
    return tags


def list_remote_tags_matching(
    repo_root: Path, pattern: str, *, git_auth: GitHubGitAuth | None = None,
) -> list[str]:
    """List remote tags matching *pattern* (git ls-remote --tags)."""
    return list(list_remote_tag_refs_matching(repo_root, pattern, git_auth=git_auth))


def cleanup_project_releases_and_tags(
    repo_root: Path,
    owner: str,
    repo: str,
    token: str,
    prefix: str,
    keep_tags: list[str],
    dry_run: bool,
    *,
    git_auth: GitHubGitAuth | None = None,
    plan: CleanupPlan | None = None,
    outcomes: dict[str, bool] | None = None,
    max_age_days: int | None = None,
) -> list[str]:
    """Delete all GitHub Releases (and their git tags) for *prefix*-v* except kept ones.

    *keep_tags* is a combined list of ``keep_release_tags`` from config PLUS the
    ``<prefix>-latest`` pointer (never deleted by cleanup).  With *max_age_days*
    (``[cleanup] max_age_days``) a Release published within that many days, or
    whose publication time is unknown, is kept too, together with its tag; without
    it EVERY versioned Release and tag outside the keep list is deleted.  Returns
    a list of tags that were (or would have been) deleted.

    Edge cases:
    - Missing Release for a tag (tag-only) → delete the tag anyway (tag cleanup);
      a tag has no publication time, so ``max_age_days`` cannot protect it.
    - Missing tag for a Release → delete the Release.
    - 404 on delete → log and continue (idempotent).
    """
    all_releases = list_releases(owner, repo, token)
    # Collect all versioned releases for this prefix.
    version_marker = f"{prefix}-v"
    latest_tag = f"{prefix}-latest"
    # Build keep set: always keep -latest + explicit keep_release_tags list, and
    # (with an age policy) every Release still inside the window.
    keep_set = set(keep_tags) | {latest_tag}
    cutoff = _policy_cutoff(max_age_days)
    if cutoff is not None:
        for rel in all_releases:
            tag = rel.get("tag_name") or ""
            if tag.startswith(version_marker) and _release_within_policy_window(rel, cutoff):
                keep_set.add(tag)

    # GitHub Releases to delete.
    to_delete_releases: list[tuple[str, int, dict]] = []  # (tag_name, release_id, preview record)
    for rel in all_releases:
        tag = rel.get("tag_name") or ""
        if not tag.startswith(version_marker) and tag != latest_tag:
            continue
        if tag in keep_set:
            if cutoff is not None and tag not in keep_tags and tag != latest_tag:
                log_info(
                    f"  Keeping Release {tag} (published within max_age_days={max_age_days}, "
                    "or its publication time is unknown)"
                )
            else:
                log_info(f"  Keeping Release {tag} (in keep list)")
            continue
        release_id = rel.get("id")
        if release_id:
            to_delete_releases.append((tag, int(release_id), rel))

    # Remote tags to delete (covers tags without a matching Release).
    remote_versioned_refs = list_remote_tag_refs_matching(
        repo_root, f"{prefix}-v*", git_auth=git_auth,
    )
    remote_versioned = list(remote_versioned_refs)
    to_delete_tags: list[str] = []
    for tag in remote_versioned:
        if tag in keep_set:
            continue
        to_delete_tags.append(tag)

    # Union: anything mentioned in either set.
    all_to_delete_tags = set(t for t, _, _ in to_delete_releases) | set(to_delete_tags)
    deleted: list[str] = []
    release_tags = {tag for tag, _, _ in to_delete_releases}
    cleanup_outcomes = outcomes if outcomes is not None else {}
    release_deletion_results: dict[str, bool] = {}

    for tag, release_id, preview_release in to_delete_releases:
        log_info(f"Cleanup: deleting GitHub Release {tag}")
        if not dry_run:
            delete_release(owner, repo, token, release_id, dry_run=False)
        else:
            log_info(f"[DRY RUN] Would delete GitHub Release {tag} (id={release_id})")
            if plan is not None:
                expected_updated_at = preview_release.get("updated_at")
                expected_asset_inventory = _release_asset_inventory(preview_release)
                plan.add(
                    f"GitHub Release {tag} (id={release_id})",
                    lambda owner=owner, repo=repo, token=token, release_id=release_id,
                    expected_tag=tag, selected_prefix=version_marker,
                    selected_keep_set=frozenset(keep_set),
                    expected_updated_at=expected_updated_at,
                    expected_asset_inventory=expected_asset_inventory,
                    cleanup_outcomes=cleanup_outcomes,
                    release_outcomes=release_deletion_results,
                    cutoff=cutoff:
                        _record_release_cleanup_result(
                            expected_tag,
                            _delete_release_if_tag_still_matches(
                                owner, repo, token, release_id, expected_tag,
                                expected_updated_at=expected_updated_at,
                                expected_asset_inventory=expected_asset_inventory,
                                eligible=lambda current, selected_prefix=selected_prefix,
                                selected_keep_set=selected_keep_set, cutoff=cutoff: (
                                    (current.get("tag_name") or "").startswith(selected_prefix)
                                    and (current.get("tag_name") or "") not in selected_keep_set
                                    and not (
                                        cutoff is not None
                                        and _release_within_policy_window(current, cutoff)
                                    )
                                ),
                            ),
                            cleanup_outcomes=cleanup_outcomes,
                            release_outcomes=release_outcomes,
                        ),
                )
        deleted.append(tag)

    for tag in sorted(all_to_delete_tags):
        log_info(f"Cleanup: deleting git tag {tag}")
        if dry_run and plan is not None:
            remote_oid = remote_versioned_refs.get(tag)
            local_oid = local_git_tag_oid(repo_root, tag)
            remote_present = remote_oid is not None
            local_present = local_oid is not None
            selected_refs = [
                name for name, present in (
                    ("remote", remote_present), ("local", local_present),
                ) if present
            ]
            if selected_refs:
                selected_label = " and ".join(selected_refs)
                plan.add(
                    f"{selected_label} Git tag {tag}",
                    lambda repo_root=repo_root, tag=tag, git_auth=git_auth,
                    remote_present=remote_present, local_present=local_present,
                    remote_oid=remote_oid, local_oid=local_oid,
                    release_tags=release_tags,
                    release_outcomes=release_deletion_results,
                    cleanup_outcomes=cleanup_outcomes,
                    release_tag=tag, owner=owner, repo=repo, token=token:
                        _delete_project_tag_after_release_check(
                            repo_root, owner, repo, token, release_tag,
                            expected_remote_present=remote_present,
                            expected_local_present=local_present,
                            expected_remote_oid=remote_oid,
                            expected_local_oid=local_oid,
                            git_auth=git_auth,
                            release_was_planned=release_tag in release_tags,
                            release_outcomes=release_outcomes,
                            cleanup_outcomes=cleanup_outcomes,
                        ),
                )
                log_info(f"[DRY RUN] Would delete {selected_label} Git tag {tag}")
            else:
                log_info(
                    f"[DRY RUN] No remote or local Git tag {tag} was present; "
                    "a later tag with this name is outside the confirmed cleanup plan"
                )
        else:
            delete_git_tag_remote(repo_root, tag, dry_run, git_auth=git_auth)
            delete_git_tag_local(repo_root, tag, dry_run)
        if tag not in [t for t, _, _ in to_delete_releases]:
            deleted.append(tag)

    return deleted


def _policy_cutoff(max_age_days: int | None) -> datetime | None:
    """The ``[cleanup] max_age_days`` cutoff for ``--policy``, or None (no age window)."""
    if max_age_days is None:
        return None
    if not isinstance(max_age_days, int) or isinstance(max_age_days, bool) or max_age_days <= 0:
        raise ValueError("cleanup.max_age_days must be a positive integer")
    return datetime.now(timezone.utc) - timedelta(days=max_age_days)


def _release_within_policy_window(release: Mapping[str, object], cutoff: datetime) -> bool:
    """True when the Release must be KEPT by the age policy: published at or after
    the cutoff, or with no usable publication time (unknown age is never deleted)."""
    raw = release.get("published_at") or release.get("created_at") or release.get("updated_at")
    if not isinstance(raw, str) or not raw:
        return True
    try:
        published = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return True
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return published >= cutoff


def _delete_project_tag_after_release_check(
    repo_root: Path,
    owner: str,
    repo: str,
    token: str,
    tag: str,
    *,
    expected_remote_present: bool,
    expected_local_present: bool,
    expected_remote_oid: str | None,
    expected_local_oid: str | None,
    git_auth: GitHubGitAuth | None,
    release_was_planned: bool,
    release_outcomes: Mapping[str, bool],
    cleanup_outcomes: dict[str, bool],
) -> None:
    """Delete a confirmed tag only after its associated Release was deleted."""
    release_deleted = release_outcomes.get(tag) if release_was_planned else None
    if release_was_planned and release_deleted is not True:
        log_warn(
            f"Cleanup: GitHub Release {tag} was not deleted after preview; "
            "skipping its Git tag."
        )
        cleanup_outcomes[tag] = False
        return
    current_releases = list_releases(owner, repo, token)
    if any((release.get("tag_name") or "") == tag for release in current_releases):
        log_warn(
            f"Cleanup: GitHub Release {tag} still exists after preview; skipping its Git tag."
        )
        cleanup_outcomes[tag] = False
        return
    # An absent ref is deliberately not rediscovered into this confirmed plan.
    # The helpers preserve refs that appear after preview; the final reads below
    # make the recorded outcome reflect both refs that actually remain.
    delete_git_tag_remote(
        repo_root, tag, False, git_auth=git_auth,
        expected_present=expected_remote_present,
        expected_oid=expected_remote_oid,
    )
    delete_git_tag_local(
        repo_root, tag, False, expected_present=expected_local_present,
        expected_oid=expected_local_oid,
    )
    remaining_remote = list_remote_tag_refs_matching(
        repo_root, tag, git_auth=git_auth,
    ).get(tag)
    remaining_local = local_git_tag_oid(repo_root, tag, action="recheck")
    cleanup_outcomes[tag] = (
        remaining_remote is None and remaining_local is None
    )


def _record_release_cleanup_result(
    tag: str,
    deleted: bool,
    *,
    cleanup_outcomes: dict[str, bool],
    release_outcomes: dict[str, bool],
) -> None:
    release_outcomes[tag] = deleted
    cleanup_outcomes[tag] = deleted


def cleanup_project_step(
    repo_root: Path,
    project: "ProjectConfig",
    version: str,
    dry_run: bool,
    *,
    publisher_token: str | None = None,
) -> bool:
    """Invoke ``[steps.clean]`` for the project if defined, passing ``CMRU_VERSION`` in env.

    Returns True if the step ran (caller may then commit its generated paths).
    """
    if "clean" not in project.steps:
        return False
    if dry_run:
        log_info(f"[DRY RUN] Would run steps.clean for {project.name} with CMRU_VERSION={version}")
        return False
    log_info(f"{project.name}: running steps.clean (CMRU_VERSION={version})")
    log_dir = repo_root / "logs"
    step_env = dict(project.env) if project.env else {}
    step_env["CMRU_VERSION"] = version
    if publisher_token is not None:
        # A captured dry-run plan can execute after later projects and GHCR
        # cleanup have changed the ambient token. The selected project's
        # resolved credential is the authority for this clean step.
        step_env["GITHUB_PUSH_PAT"] = publisher_token
    step = _build_step_config("clean", project.steps["clean"])
    parsed_clean = (project.runner_steps or {}).get("clean")
    if parsed_clean is not None:
        step = replace(
            step,
            no_progress_timeout_seconds=parsed_clean.no_progress_timeout_seconds,
            no_progress_timeout_source=parsed_clean.no_progress_timeout_source,
        )
    from cmru.runner import execute_step
    protected_env: dict[str, Optional[str]] = {
        "CMRU_RELEASE_COMMIT": None,
        "CMRU_RELEASE_TAG": None,
    }
    if publisher_token:
        protected_env["GITHUB_PUSH_PAT"] = publisher_token
    execute_step(
        step, repo_root, log_dir, extra_env=step_env, protected_env=protected_env,
    )
    return True


def _cleanup_worktree_paths(repo_root: Path) -> set[str]:
    """Return dirty tracked and untracked paths without newline ambiguity."""
    result = subprocess.run(
        [
            "git", "-C", str(repo_root), "status", "--porcelain=v1", "-z",
            "--untracked-files=all", "--no-renames",
        ],
        capture_output=True,
        check=True,
    )
    output = result.stdout
    if isinstance(output, str):
        output = os.fsencode(output)
    return {
        os.fsdecode(record[3:])
        for record in output.split(b"\0")
        if record
    }


def cleanup_commit_deletions(
    repo_root: Path,
    project_name: str,
    deleted_tags: list[str],
    dry_run: bool,
    *,
    before_paths: set[str],
) -> None:
    """Commit only paths made dirty by the project's clean step.

    Only commits if there are actually staged changes (no empty commits).
    """
    if dry_run:
        return
    after_paths = _cleanup_worktree_paths(repo_root)
    preexisting_dirty = sorted(after_paths & before_paths)
    if preexisting_dirty:
        log_warn(
            f"{project_name}: paths already dirty before steps.clean are excluded "
            "from the cleanup commit"
        )
    generated_paths = sorted(after_paths - before_paths)
    if not generated_paths:
        log_info(f"{project_name}: no new clean-step paths to commit after cleanup")
        return
    literal_pathspecs = [f":(literal){path}" for path in generated_paths]
    staged = subprocess.run(
        ["git", "-C", str(repo_root), "add", "-A", "--", *literal_pathspecs],
        check=False,
        capture_output=True,
        text=True,
    )
    if staged.returncode:
        detail = staged.stderr.strip() or staged.stdout.strip() or "git add failed"
        raise RuntimeError(
            f"{project_name}: failed to stage cleanup-generated paths "
            f"({staged.returncode}): {detail}"
        )
    cached = _git(
        repo_root, "diff", "--cached", "--name-only", "--", *literal_pathspecs,
    )
    if not cached:
        log_info(f"{project_name}: nothing staged — skipping cleanup commit")
        return
    if deleted_tags:
        tags_summary = ", ".join(deleted_tags[:5])
        if len(deleted_tags) > 5:
            tags_summary += f" (+{len(deleted_tags) - 5} more)"
        subject = f"chore({project_name}): cleanup deleted {tags_summary}"
    else:
        subject = f"chore({project_name}): commit cleanup-generated files"
    rc = run_local_git(
        repo_root, "commit", "--only", "-m", subject, "--", *literal_pathspecs,
    ).returncode
    if rc == 0:
        log_info(f"{project_name}: committed cleanup changes")
    else:
        log_warn(f"{project_name}: cleanup commit failed — check working tree")


def _run_cleanup_step_and_commit(
    repo_root: Path,
    project_name: str,
    project: ProjectConfig,
    version: str,
    deleted_tags: list[str],
    publisher_token: str,
) -> None:
    """Run the confirmed clean step and commit only its newly dirty paths."""
    before_paths = _cleanup_worktree_paths(repo_root)
    step_ran = cleanup_project_step(
        repo_root, project, version, False, publisher_token=publisher_token,
    )
    if step_ran:
        cleanup_commit_deletions(
            repo_root, project_name, deleted_tags, False,
            before_paths=before_paths,
        )


def _run_cleanup_step_after_plan(
    repo_root: Path,
    project_name: str,
    project: ProjectConfig,
    owner: str,
    repo: str,
    token: str,
    bare: str,
    preview_deleted_tags: list[str],
    cleanup_outcomes: Mapping[str, bool],
) -> None:
    """Run clean against the remote state left by the confirmed actions."""
    version = _latest_version_for_prefix(owner, repo, token, bare)
    deleted_tags = [
        tag for tag in preview_deleted_tags if cleanup_outcomes.get(tag) is True
    ]
    _run_cleanup_step_and_commit(
        repo_root, project_name, project, version, deleted_tags, token,
    )


def _latest_version_for_prefix(
    owner: str, repo: str, token: str, bare: str, *, exclude_tags: Sequence[str] = (),
) -> str:
    """Highest-semver surviving ``<bare>-v*`` release version, or ``""`` if none.

    Used to pass ``CMRU_VERSION`` to a project's optional ``[steps.clean]``. Reuses the
    same release listing + semver ordering as ``cmru resolve`` so the value the clean
    step sees matches what consumers resolve as "latest". Drafts/prereleases and the
    thin ``<bare>-latest`` pointer are ignored.
    """
    from cmru.release import _semver_key
    marker = f"{bare}-v"
    excluded = set(exclude_tags)
    versions = [
        (rel.get("tag_name") or "")[len(marker):]
        for rel in list_releases(owner, repo, token)
        if (rel.get("tag_name") or "").startswith(marker)
        and (rel.get("tag_name") or "") not in excluded
        and not rel.get("draft") and not rel.get("prerelease")
    ]
    if not versions:
        return ""
    return max(versions, key=_semver_key)


def run_cleanup_verb(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_order: list[str],
    cleanup: "CleanupConfig",
    github_config: "GitHubConfig",
    env_config: "ReleaseEnvConfig",
    project_filter: Optional[str | list[str]],
    dry_run: bool,
    *,
    plan: CleanupPlan | None = None,
) -> None:
    """Generic ``cmru cleanup``: per project, delete old Releases, prune ghcr, delete
    stale tags, optionally invoke ``[steps.clean]``, and commit the result.

    Keeps ``<prefix>-latest`` and any tag in ``cleanup.keep_release_tags``.
    Everything is idempotent: missing targets are skipped, not errors.
    """
    # Export reproducible-build env (SOURCE_DATE_EPOCH / SETUPTOOLS_SCM_* / OCI_*) so any
    # [steps.clean] that rebuilds an artifact gets the same provenance as a release build.
    # NOTE: the per-project CMRU_VERSION is resolved separately below from the surviving
    # <prefix>-v* releases — this call does NOT set it.
    resolve_versions_from_git(repo_root, configs)

    names = list(project_filter) if isinstance(project_filter, list) else (
        [project_filter] if project_filter else list(project_order)
    )
    missing = [n for n in names if n not in configs]
    if missing:
        raise ValueError(f"Unknown project(s): {', '.join(missing)}")

    keep_tags = list(cleanup.keep_release_tags)

    any_deleted: list[str] = []
    for name in names:
        project = configs[name]
        project_github = github_for_project(github_config, project)
        apply_project_release_env(github_config, env_config, project)
        if not project_github.token:
            raise CredentialMissing(
                f"Cleanup for {name!r} requires GITHUB_PUSH_PAT/GITHUB_TOKEN, "
                "repository-root cmru.secret.toml, or its explicit project override"
            )
        owner = project_github.owner
        repo = project_github.repo
        token = project_github.token
        prefix = project.prefix
        if not prefix:
            log_info(f"{name}: no prefix configured — skipping Release/tag cleanup")
            continue
        # Strip trailing "-v" to get the bare prefix for -latest.
        bare = _bare_prefix(prefix)

        log_info(f"Cleanup: {name} (prefix={prefix})")
        # Say exactly what the policy selects before listing it: without an age
        # window this is every versioned release of the project.
        window = (
            f"Releases published in the last {cleanup.max_age_days} day(s)"
            if cleanup.max_age_days else "no age window: EVERY versioned Release"
        )
        log_info(
            f"  policy: delete {prefix}* Releases and Git tags except {bare}-latest, "
            f"keep_release_tags ({', '.join(keep_tags) if keep_tags else 'none'}) and "
            f"{window}" + (" is deleted" if not cleanup.max_age_days else "")
        )

        # 1. Delete old Releases + their git tags; keep -latest + keep_release_tags
        #    (+ the max_age_days window).
        cleanup_outcomes: dict[str, bool] = {}
        deleted = cleanup_project_releases_and_tags(
            repo_root, owner, repo, token,
            bare, keep_tags, dry_run,
            git_auth=_git_auth_for_repository(github_config),
            plan=plan,
            outcomes=cleanup_outcomes,
            max_age_days=cleanup.max_age_days,
        )
        any_deleted.extend(deleted)

        # 2. Optional per-project clean step (e.g. delete referenced manifests).
        #    CMRU_VERSION = highest-semver surviving <prefix>-v* release (post-cleanup),
        #    or "" when none survive. (In --dry-run nothing was deleted, so this is the
        #    current latest.)
        version = _latest_version_for_prefix(
            owner, repo, token, bare, exclude_tags=deleted,
        )
        clean_planned = dry_run and plan is not None and "clean" in project.steps
        if clean_planned:
            log_info(
                f"[DRY RUN] Would run {name} steps.clean and commit only paths it makes dirty; "
                f"CMRU_VERSION={version} is a preview estimate and will be re-resolved "
                "from Releases remaining after confirmation"
            )
            cleanup_project_step(
                repo_root, project, version, True, publisher_token=token,
            )
            plan.add(
                f"{name} steps.clean with preview CMRU_VERSION={version} (re-resolved from "
                "surviving Releases after confirmation) and its generated paths",
                lambda repo_root=repo_root, name=name, project=project,
                deleted=deleted, publisher_token=token, owner=owner, repo=repo,
                bare=bare, cleanup_outcomes=cleanup_outcomes:
                    _run_cleanup_step_after_plan(
                        repo_root, name, project, owner, repo, publisher_token,
                        bare, deleted, cleanup_outcomes,
                    ),
            )
        elif not dry_run:
            before_paths = _cleanup_worktree_paths(repo_root) if "clean" in project.steps else set()
            step_ran = cleanup_project_step(
                repo_root, project, version, False, publisher_token=token,
            )
            if step_ran:
                cleanup_commit_deletions(
                    repo_root, name, deleted, False,
                    before_paths=before_paths,
                )
        else:
            cleanup_project_step(
                repo_root, project, version, True, publisher_token=token,
            )

    # 4. Prune old ghcr package versions (whole-repo, not per-project).
    # ghcr pruning is age-based; use ``cmru cleanup --remove-assets AGE`` for that path.
    # Here we only prune packages declared in ghcr_delete_packages (explicit wipe list).
    if cleanup.ghcr_delete_packages:
        # GHCR package deletion is repository-wide, so it deliberately uses the
        # repository credential rather than choosing one project's override.
        apply_release_env(github_config, env_config)
        if not github_config.token:
            raise CredentialMissing(
                "Repository-wide GHCR cleanup requires GITHUB_PUSH_PAT/GITHUB_TOKEN "
                "or repository-root cmru.secret.toml"
            )
        if dry_run:
            log_info(
                f"[DRY RUN] Would delete GHCR packages: {', '.join(cleanup.ghcr_delete_packages)}"
            )
            if plan is not None:
                for pkg in cleanup.ghcr_delete_packages:
                    preview = get_container_package(
                        github_config.owner, pkg, github_config.token,
                        github_config.owner_type,
                    )
                    if preview is None:
                        log_warn(
                            f"[DRY RUN] GitHub returned 404 for GHCR package {pkg}; it may "
                            "be absent or inaccessible, so no deletion is planned."
                        )
                        continue
                    package_id = preview["id"]
                    plan.add(
                        f"GHCR package {pkg} (id={package_id})",
                        lambda pkg=pkg, package_id=package_id:
                            _delete_container_package_if_unchanged(
                                github_config.owner, pkg, github_config.token,
                                github_config.owner_type, package_id,
                            ),
                    )
        else:
            for pkg in cleanup.ghcr_delete_packages:
                preview = get_container_package(
                    github_config.owner, pkg, github_config.token,
                    github_config.owner_type,
                )
                if preview is None:
                    log_warn(
                        f"Cleanup: GitHub returned 404 for GHCR package {pkg}; it may be "
                        "absent or inaccessible, so package cleanup is skipped."
                    )
                    continue
                log_info(
                    f"Cleanup: deleting GHCR package {pkg} (id={preview['id']}; "
                    "ghcr_delete_packages list)"
                )
                _delete_container_package_if_unchanged(
                    github_config.owner, pkg, github_config.token,
                    github_config.owner_type, preview["id"],
                )

    if any_deleted:
        label = "Would delete" if dry_run else "Deleted"
        log_info(f"Cleanup complete. {label}: {', '.join(any_deleted)}")
    else:
        log_info("Cleanup complete. Nothing deleted.")


def build_arg_parser():
    """Compatibility accessor for the parser generated from the public grammar."""
    return _build_cli().command_parsers["run"]


def _orchestrate(args=None) -> None:
    if args is None:
        args = build_arg_parser().parse_args()
    _apply_output_options(args)

    config_path = _resolve_config(args.config)

    (
        repo_root,
        configs,
        project_order,
        _default_projects,
        default_steps,
        execution_mode,
        _step_project_order,
        cleanup,
        github_config,
        env_config,
    ) = load_config(config_path)

    selected_names = _select_projects(
        config_path, getattr(args, "target", None), configs, project_order,
    )

    selected = [configs[name] for name in selected_names]

    steps = list(args.step or default_steps)

    # CLI-09: a step no selected project declares is a usage error naming what
    # IS declared, never a RuntimeError traceback halfway through a run.
    for project in selected:
        declared = project.runner_steps or {}
        absent = [step_name for step_name in steps if step_name not in declared]
        if absent:
            _usage_error(
                f"{project.name}: step(s) not declared: {', '.join(absent)}; "
                f"declared steps: {', '.join(sorted(declared)) or '(none)'}"
            )

    if getattr(args, "dry_run", False):
        log_info(
            "[DRY RUN] Run plan: "
            + (", ".join(steps) if steps else "no project steps")
            + f"; projects: {', '.join(selected_names) if selected_names else '(none)'}"
        )
        plan = []
        if execution_mode == "project-first":
            plan = [(project, step_name) for project in selected for step_name in steps]
        else:
            plan = [(project, step_name) for step_name in steps for project in selected]
        from cmru.runner import render_step_plan
        for project, step_name in plan:
            step = project.runner_steps[step_name]  # declared: checked above
            project_root = resolve_cwd(repo_root, _project_working_directory(project))
            for line in render_step_plan(step, project_root):
                log_info(f"[DRY RUN] {project.name}:{step_name}: {line}")
        log_info("[DRY RUN] No project command was started.")
        return

    if not steps:
        log_info("Release manager complete")
        return

    if "push" in steps:
        _require_github_config(github_config, "run")
        require_project_publish_credentials(configs, selected_names)

    log_dir = repo_root / "logs"
    resolve_versions_from_git(repo_root, configs)

    if execution_mode == "project-first":
        for project in selected:
            apply_project_release_env(github_config, env_config, project)
            for step in steps:
                run_project_step(project, step, repo_root, log_dir)
    else:
        for step in steps:
            for project in selected:
                apply_project_release_env(github_config, env_config, project)
                run_project_step(project, step, repo_root, log_dir)

    log_info("Release manager complete")


def _default_config_path() -> Path:
    """Return the nearest discovered project or orchestration config."""
    return resolve_invocation_context().config_path


def _resolve_config(config_opt: Optional[str]) -> Path:
    context = resolve_invocation_context(
        Path(config_opt).expanduser() if config_opt else None,
    )
    return getattr(context, "config_reference_path", None) or context.config_path


def _invocation_context(config_opt: Optional[str]) -> InvocationContext:
    return resolve_invocation_context(
        Path(config_opt).expanduser() if config_opt else None,
    )


def _select_projects(
    config_path: Path, raw_target: Optional[str], configs: Mapping[str, "ProjectConfig"],
    project_order: List[str],
) -> List[str]:
    # An explicit target is already authoritative and does not need a second
    # filesystem discovery pass.  A standalone project config also establishes
    # project context by definition; this keeps child dispatches deterministic
    # when they are given the snapshot's project-local config path.
    context_project: str | None = None
    if raw_target is None:
        if config_path.name == PROJECT_CONFIG_FILENAME and len(configs) == 1:
            context_project = next(iter(configs))
        else:
            context = resolve_invocation_context(config_path)
            context_project = context.project_name
    try:
        return select_target_names(
            raw_target,
            configs,
            project_order,
            context_project=context_project,
        )
    except TargetSelectionError as exc:
        from cmru.cli_support import write_config_diagnostic

        write_config_diagnostic(str(exc))
        raise SystemExit(exit_codes.CONFIG_ERROR)


def _release_resume_target(
    config_path: Path,
    raw_target: str | None,
    recorded_scope: list[str] | None,
    configs: Mapping[str, "ProjectConfig"],
    project_order: List[str],
) -> str:
    """Keep a resumed transaction on its recorded project scope.

    A targetless release normally means every configured project. A retained
    candidate already has a narrower, authoritative scope, so resume derives
    that scope from its sidecar. An explicit target is accepted only when it
    names the same projects. Legacy candidates without scope metadata need an
    explicit target.
    """
    if recorded_scope is None:
        if raw_target is None:
            raise UsageRefusal(
                "retained release has no recorded project scope; inspect the candidate "
                "and pass its explicit project target to `cmru release TARGET --resume`"
            )
        return raw_target
    if (
        not isinstance(recorded_scope, list)
        or not recorded_scope
        or any(not isinstance(name, str) or not name for name in recorded_scope)
        or len(recorded_scope) != len(set(recorded_scope))
    ):
        raise UnsafeRecord("retained release has malformed project-scope metadata")
    unknown = [name for name in recorded_scope if name not in configs]
    if unknown:
        raise UsageRefusal(
            "retained release scope contains project(s) absent from the selected config: "
            + ", ".join(unknown)
        )
    ordered_scope = [name for name in project_order if name in set(recorded_scope)]
    if raw_target is not None:
        requested = _select_projects(config_path, raw_target, configs, project_order)
        if set(requested) != set(ordered_scope):
            raise UsageRefusal(
                "release resume target does not match the retained transaction scope; "
                f"saved scope is {','.join(ordered_scope)!r}, requested scope is "
                f"{','.join(requested)!r}"
            )
    return ",".join(ordered_scope)


def _configure_native_release_logging(repo_root: Path, *, append: bool) -> None:
    """Provide the former wrapper's aggregate log and live tee for release.

    The real CLI uses an OS pipe so child processes inherit the same tee. Tests
    that call ``main(argv=...)`` stay in-process, so the release scope owns the
    tee, restores these descriptors, closes the pipe, and waits for that child.
    """
    global _ACTIVE_NATIVE_RELEASE_LOGGING
    if os.environ.get("CMRU_NATIVE_RELEASE_LOGGING") == "0":
        return
    if _ACTIVE_NATIVE_RELEASE_LOGGING is not None:
        raise RuntimeError("native release logging is already active")
    log_path = _prepare_native_release_log(repo_root, append=append)
    saved_stdout = os.dup(1)
    saved_stderr = os.dup(2)
    tee = None
    try:
        tee = subprocess.Popen(["tee", "-a", str(log_path)], stdin=subprocess.PIPE)
        assert tee.stdin is not None
        os.dup2(tee.stdin.fileno(), 1)
        os.dup2(1, 2)
        tee.stdin.close()
    except BaseException:
        os.dup2(saved_stdout, 1)
        os.dup2(saved_stderr, 2)
        os.close(saved_stdout)
        os.close(saved_stderr)
        if tee is not None:
            if tee.poll() is None:
                tee.kill()
            tee.wait()
        raise
    _ACTIVE_NATIVE_RELEASE_LOGGING = _NativeReleaseLogging(
        process=tee,
        saved_stdout=saved_stdout,
        saved_stderr=saved_stderr,
    )


@dataclass
class _NativeReleaseLogging:
    process: subprocess.Popen
    saved_stdout: int
    saved_stderr: int


_ACTIVE_NATIVE_RELEASE_LOGGING: _NativeReleaseLogging | None = None


@contextmanager
def _native_release_logging_scope() -> Iterator[None]:
    """Own and close any tee started while one release command is running."""
    global _ACTIVE_NATIVE_RELEASE_LOGGING
    previous = _ACTIVE_NATIVE_RELEASE_LOGGING
    try:
        yield
    finally:
        current = _ACTIVE_NATIVE_RELEASE_LOGGING
        if current is not None and current is not previous:
            active_exception = sys.exc_info()[1]
            _ACTIVE_NATIVE_RELEASE_LOGGING = previous
            # TextIOWrapper may be block-buffered when stdout is a pipe. Flush
            # while fd 1/2 still point at tee or buffered release output would
            # land on the restored descriptors after this scope exits.
            flush_error: OSError | ValueError | None = None
            try:
                for stream in (sys.stdout, sys.stderr):
                    try:
                        stream.flush()
                    except (OSError, ValueError) as exc:
                        # A broken pipe or closed stream must not skip the
                        # descriptor restore below, nor mask the in-flight
                        # exception.
                        if flush_error is None:
                            flush_error = exc
            finally:
                os.dup2(current.saved_stdout, 1)
                os.dup2(current.saved_stderr, 2)
                os.close(current.saved_stdout)
                os.close(current.saved_stderr)
            if flush_error is not None and active_exception is not None:
                active_exception.add_note(f"release log flush failed: {flush_error!r}")
            try:
                current.process.wait(timeout=5)
            except subprocess.TimeoutExpired as exc:
                current.process.kill()
                current.process.wait()
                error = RuntimeError(
                    "native release log tee did not exit after stdout and stderr were restored"
                )
                if active_exception is None:
                    raise error from exc
                active_exception.add_note(f"{error}; cleanup timeout: {exc}")
            if flush_error is not None and active_exception is None:
                raise flush_error


def _release_logging_scoped(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with _native_release_logging_scope():
            return function(*args, **kwargs)

    return wrapped


def _prepare_native_release_log(repo_root: Path, *, append: bool) -> Path:
    """Prepare the aggregate log and child-process environment."""
    log_path = Path(
        os.environ.get("CMRU_RELEASE_LOG") or (repo_root / "cmru.release.log")
    ).expanduser().resolve()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if append:
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write("\n---\n")
        os.environ["CMRU_INTERNAL_LOG_APPEND"] = "1"
    else:
        log_path.write_text("", encoding="utf-8")
        os.environ.pop("CMRU_INTERNAL_LOG_APPEND", None)
    os.environ["CMRU_INTERNAL_RUN_LOG"] = str(log_path)
    os.environ["PYTHONUNBUFFERED"] = "1"
    return log_path


def _ordered_configs(
    configs: Mapping[str, "ProjectConfig"],
    project_order: List[str],
) -> "dict[str, ProjectConfig]":
    """Project configs limited to ``project_order`` (the orchestrated set), in order.

    ``status``/``release`` use this so they never auto-tag projects that still own a
    bespoke pipeline (tls-edge, empyrion) and are not yet migrated into the orchestrator.
    """
    return {name: configs[name] for name in project_order if name in configs}


def _push_tags(
    repo_root: Path,
    tags: List[str],
    *,
    git_auth: GitHubGitAuth | None = None,
    workspace: transaction.ReleaseWorkspace | None = None,
) -> None:
    """Push release tags to origin before any external publisher can run."""
    if not tags:
        return
    local_oids: dict[str, str] = {}
    for tag in tags:
        oid = local_git_tag_oid(repo_root, tag)
        if oid is None:
            raise RuntimeError(f"local release tag {tag!r} disappeared before it could be pushed")
        local_oids[tag] = oid
    if workspace is not None:
        transaction.write_release_tag_attempts(
            repo_root, workspace,
            {f"refs/tags/{tag}": oid for tag, oid in local_oids.items()},
        )
    log_info(f"Pushing tags to origin: {', '.join(tags)}")
    rc = run_remote_git(repo_root, "push", "origin", *tags, auth=git_auth).returncode
    if rc != 0:
        try:
            advertised_refs = _read_origin_tag_refs(
                repo_root, git_auth=git_auth,
                context="verify release tags after a failed push",
            )
            origin_refs = {
                tag: _tag_origin_ref_subset(advertised_refs, tag)
                for tag in tags
            }
        except _DOMAIN_ERRORS as exc:
            raise RuntimeError(
                "release tag push failed and CMRU could not determine origin state; "
                "the local tag and candidate were retained for inspection"
            ) from exc
        pushed = {
            tag: origin_refs[tag].get(f"refs/tags/{tag}") == local_oids[tag]
            for tag in tags
        }
        if all(pushed.values()):
            log_warn(
                "git push reported failure, but origin now has every exact release tag; "
                "continuing with the verified candidate"
            )
            return
        conflicting = {
            tag: oid for tag, refs in origin_refs.items()
            if (oid := refs.get(f"refs/tags/{tag}")) is not None
            and oid != local_oids[tag]
        }
        cleanup_errors = []
        confirmed_absent: dict[str, str] = {}
        for tag, refs in origin_refs.items():
            if f"refs/tags/{tag}" in refs:
                continue
            try:
                delete_git_tag_local(
                    repo_root, tag, False, expected_present=True,
                    expected_oid=local_oids[tag],
                )
                remaining_oid = local_git_tag_oid(repo_root, tag, action="recheck")
                if remaining_oid is not None:
                    cleanup_errors.append(
                        f"{tag}: local ref remains at {remaining_oid} after its guarded cleanup"
                    )
                else:
                    confirmed_absent[f"refs/tags/{tag}"] = local_oids[tag]
            except _DOMAIN_ERRORS as exc:
                cleanup_errors.append(f"{tag}: {exc}")
        if confirmed_absent and workspace is not None:
            transaction.write_confirmed_absent_release_tag_attempts(
                repo_root, workspace, confirmed_absent,
            )
        if cleanup_errors:
            raise RuntimeError(
                "release tag push failed; could not remove every origin-absent local tag, "
                "so the candidate was retained for inspection: " + "; ".join(cleanup_errors)
            )
        if any(pushed.values()):
            raise RuntimeError(
                "only some release tags were confirmed on origin after a failed push; "
                "origin-absent local tags were removed and the candidate was retained "
                "for inspection"
            )
        if conflicting:
            names = ", ".join(sorted(conflicting))
            raise RuntimeError(
                "release tag push failed because origin already has conflicting release "
                f"tag(s) at those names ({names}); the local tags and candidate were "
                "retained for inspection"
            )
        raise RuntimeError(
            "could not push release tag(s) to origin; CMRU removed the unpushed local tag(s), "
            "stopped before build or publish, and retained an untagged candidate that can be resumed"
        )


def _release_tag_origin_refs(
    repo_root: Path, tag: str, *, git_auth: GitHubGitAuth | None,
) -> dict[str, str]:
    """Return origin's direct and peeled refs for one release tag."""
    ref = f"refs/tags/{tag}"
    result = run_remote_git(
        repo_root, "ls-remote", "--tags", "origin", ref, ref + "^{}",
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"git ls-remote could not verify {tag!r}: {detail}")
    refs = transaction.parse_ls_remote_refs(
        result.stdout, namespace="refs/tags/", description=f"origin tag lookup for {tag!r}",
    )
    return _tag_origin_ref_subset(refs, tag)


def _tag_origin_ref_subset(refs: Mapping[str, str], tag: str) -> dict[str, str]:
    """Select one exact direct/peeled tag pair from a complete ref advertisement."""
    ref = f"refs/tags/{tag}"
    if ref + "^{}" in refs and ref not in refs:
        raise RuntimeError(
            f"origin advertised a peeled release tag {tag!r} without its direct ref"
        )
    return {
        candidate: refs[candidate]
        for candidate in (ref, ref + "^{}")
        if candidate in refs
    }


def _release_tag_origin_commit(
    repo_root: Path, tag: str, *, git_auth: GitHubGitAuth | None,
) -> str | None:
    """Return origin's peeled release-tag commit, or None if the tag is absent."""
    ref = f"refs/tags/{tag}"
    refs = _release_tag_origin_refs(repo_root, tag, git_auth=git_auth)
    return refs.get(ref + "^{}") or refs.get(ref)


def _release_tag_matches_origin(
    repo_root: Path, tag: str, *, git_auth: GitHubGitAuth | None,
) -> bool:
    """Determine whether origin has this tag name pointing at the local commit."""
    remote_commit = _release_tag_origin_commit(repo_root, tag, git_auth=git_auth)
    if remote_commit is None:
        return False
    local_commit = _git(repo_root, "rev-parse", f"{tag}^{{commit}}")
    return remote_commit == local_commit


def _prepare_oci_release_body_retry(
    repo_root: Path,
    project: "ProjectConfig",
    tag: str,
    *,
    git_auth: GitHubGitAuth | None,
    verify_origin: bool,
) -> tuple["ProjectConfig", str, str, str]:
    """Validate a post-tag OCI release-body retry and return its handler-only project.

    The retry is deliberately narrower than replaying ``push``: it runs only the
    configured final ``oci-image-release`` command, never an image build or push.
    Its local source must be a clean checkout at the explicit tag's peeled commit;
    a real run also requires origin's peeled tag to name that same commit.
    """
    from cmru.release import build_oci_image_release_body, is_release_version
    from cmru.version import _parse_semver

    prefix = _project_release_prefix(project)
    marker = f"{prefix}-v"
    version = tag[len(marker):] if tag.startswith(marker) else ""
    if not version:
        raise RefusedBeforeChange(
            f"{project.name}: --release-tag {tag!r} must be a "
            f"{marker}<version> tag for this project"
        )
    try:
        _parse_semver(version)
    except ValueError as exc:
        raise RefusedBeforeChange(
            f"{project.name}: --release-tag {tag!r} is not a valid CMRU version: {exc}"
        ) from exc
    if not is_release_version(version):
        raise RefusedBeforeChange(
            f"{project.name}: --release-tag {tag!r} is not a released version"
        )
    image = _validated_oci_release_image(project, repo_root)
    if image is None:
        raise RefusedBeforeChange(
            f"{project.name}: --release-tag requires a configured "
            "`oci-image-release` command as the final command of its push step"
        )
    try:
        build_oci_image_release_body(image, version)
    except ValueError as exc:
        raise RefusedBeforeChange(
            f"{project.name}: --release-tag {tag!r} is not a valid OCI release version: {exc}"
        ) from exc

    ref = f"refs/tags/{tag}"
    check_ref = run_local_git(
        repo_root, "check-ref-format", ref,
        capture_output=True, text=True, check=False,
    )
    if check_ref.returncode != 0:
        raise RefusedBeforeChange(f"{project.name}: --release-tag {tag!r} is not a valid Git tag")
    status = run_local_git(
        repo_root, "status", "--porcelain=v1", "--untracked-files=all",
        "--ignore-submodules=none",
        capture_output=True, text=True, check=False,
    )
    if status.returncode != 0:
        detail = status.stderr.strip() or status.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"cannot inspect checkout for {project.name} release-body retry: {detail}")
    if status.stdout.strip():
        raise RefusedBeforeChange(
            f"{project.name}: release-body retry requires a clean checkout; "
            "commit or restore its tracked and untracked changes"
        )

    tag_commit_result = run_local_git(
        repo_root, "rev-parse", "--verify", f"{ref}^{{commit}}",
        capture_output=True, text=True, check=False,
    )
    if tag_commit_result.returncode != 0:
        raise RefusedBeforeChange(
            f"{project.name}: local release tag {tag!r} is absent or does not resolve to a commit"
        )
    tag_commit = tag_commit_result.stdout.strip()
    if not transaction.COMMIT_ID_RE.fullmatch(tag_commit):
        raise RuntimeError(f"Git returned an invalid commit id for release tag {tag!r}")
    head = _git(repo_root, "rev-parse", "HEAD")
    if head != tag_commit:
        raise RefusedBeforeChange(
            f"{project.name}: HEAD {head[:12]} does not match local tag {tag} "
            f"at {tag_commit[:12]}"
        )

    if verify_origin:
        remote_commit = _release_tag_origin_commit(repo_root, tag, git_auth=git_auth)
        if remote_commit is None or remote_commit != tag_commit:
            observed = "absent" if remote_commit is None else remote_commit[:12]
            raise RefusedBeforeChange(
                f"{project.name}: origin tag {tag!r} is {observed}; expected "
                f"the local tagged commit {tag_commit[:12]}"
            )
        if _git(repo_root, "rev-parse", "HEAD") != head:
            raise RefusedBeforeChange(
                f"{project.name}: HEAD changed during origin tag verification; rerun the retry"
            )
        final_status = run_local_git(
            repo_root, "status", "--porcelain=v1", "--untracked-files=all",
            "--ignore-submodules=none",
            capture_output=True, text=True, check=False,
        )
        if final_status.returncode != 0:
            detail = final_status.stderr.strip() or final_status.stdout.strip() or "no diagnostic output"
            raise RuntimeError(f"cannot recheck checkout for {project.name} release-body retry: {detail}")
        if final_status.stdout.strip():
            raise RefusedBeforeChange(
                f"{project.name}: checkout became dirty during origin tag verification; rerun the retry"
            )

    # Run the exact command ``_validated_oci_release_image`` validated, in the
    # push step's declared environment (step env, env_command, required_env), so
    # the body targets what the original release would have. Registry login and
    # clean_dirs belong to the image push and are not repeated.
    declared_step = (getattr(project, "runner_steps", None) or {}).get("push")
    declared_commands = list(getattr(declared_step, "commands", None) or ())
    if not declared_commands:
        raise StepUnavailable(f"{project.name}: declared push command is absent")
    body_step = replace(
        declared_step,
        commands=[declared_commands[-1]],
        bake_set_prefix=None, bake_set_vars=[], no_cache_env=None,
        clean_dirs=[], login=None, registries=[],
    )
    retry_project = lazy_replace(
        project,
        runner_steps={**(project.runner_steps or {}), "push": body_step},
    )
    return retry_project, tag_commit, image, version


def _run_oci_release_body_retry(
    repo_root: Path,
    project: "ProjectConfig",
    tag: str,
    *,
    git_auth: GitHubGitAuth | None,
    github_config: "GitHubConfig",
    env_config: "ReleaseEnvConfig",
    gates_skipped: Optional[str] = None,
    gates_ran: bool = False,
) -> tuple[str, str]:
    """Run the configured OCI release-body command with its protected tag identity.

    The retry rewrites the whole Release body, so it must restate whether the
    release skipped its gates (CMRU-SKIP-01); see :func:`_retry_gates_fact`.
    """
    retry_project, tag_commit, image, version = _prepare_oci_release_body_retry(
        repo_root, project, tag, git_auth=git_auth, verify_origin=True,
    )
    reason = _retry_gates_fact(
        repo_root, project.name, tag, github_config,
        gates_skipped=gates_skipped, gates_ran=gates_ran,
    )
    apply_project_release_env(github_config, env_config, retry_project)
    from cmru.release_notes import GATES_SKIPPED_ENV
    protected = {"CMRU_RELEASE_TAG": tag, "CMRU_RELEASE_COMMIT": tag_commit}
    if reason is not None:
        protected[GATES_SKIPPED_ENV] = reason
        log_warn(f"release gates skipped by operator: {reason}")
    run_project_step(retry_project, "push", repo_root, repo_root / "logs", protected_env=protected)
    return image, version


def _retry_gates_fact(
    repo_root: Path, name: str, tag: str, github_config: "GitHubConfig",
    *, gates_skipped: Optional[str], gates_ran: bool,
) -> Optional[str]:
    """Whether the release being re-published skipped its gates: its reason, or ``None`` if gated.

    Derived from a durable fact bound to THIS release, never defaulted: (1) the
    retained transaction that created exactly this tag OBJECT (its gates record; a reused tag name never matches); else
    (2) the live Release body, but only when it already carries the
    ``Released without gates (operator):`` line (a body WITHOUT it proves
    nothing, since an earlier rewrite may have dropped it); else (3) refuse
    (exit 4) and require the operator's explicit ``--gates-skipped REASON`` or
    ``--gates-ran``. An explicit declaration that contradicts a derived fact
    refuses too.
    """
    from cmru.release import GitHubReleases
    from cmru.release_notes import GATES_SKIPPED_LINE_PREFIX

    derived: Optional[tuple[str, Optional[str]]] = None
    tag_oid = local_git_tag_oid(repo_root, tag)
    if tag_oid is None:
        raise RefusedBeforeChange(f"{name}: local release tag {tag!r} is absent")
    try:
        record = transaction.find_release_gates_for_tag(
            repo_root, tag, tag_oid, warn=log_warn,
        )
    except RuntimeError as exc:
        raise RefusedBeforeChange(
            f"{name}: cannot determine from the retained transaction records whether {tag} "
            f"was released without gates: {exc}"
        ) from exc
    if record is not None:
        reason = record["reason"]
        derived = ("transaction record", reason if isinstance(reason, str) else None)
    else:
        release = GitHubReleases(
            github_config.owner, github_config.repo, github_config.token,
        ).get_release_by_tag(tag)
        for line in str((release or {}).get("body") or "").splitlines():
            if line.startswith(GATES_SKIPPED_LINE_PREFIX) and line[len(GATES_SKIPPED_LINE_PREFIX):].strip():
                derived = ("existing Release body", line[len(GATES_SKIPPED_LINE_PREFIX):].strip())
                break
    explicit = gates_skipped if gates_skipped is not None else (None if gates_ran else ...)
    if derived is None:
        if explicit is ...:
            raise RefusedBeforeChange(
                f"{name}: cannot determine whether {tag} was released without gates: no retained "
                "transaction records it and the existing Release body does not state it. "
                "CMRU will not assume it was gated. State it explicitly: "
                "`--gates-ran` if its gates ran, or `--gates-skipped REASON` if they were skipped"
            )
        return explicit
    source, reason = derived
    if explicit is not ... and explicit != reason:
        raise RefusedBeforeChange(
            f"{name}: the {source} says {tag} was "
            + (f"released without gates ({reason!r})" if reason is not None else "gated")
            + "; the explicit declaration contradicts it"
        )
    log_info(f"{name}: gates fact for {tag} taken from the {source}")
    return reason


def _tag_on_head(repo_root: Path, prefix: str) -> Optional[str]:
    """Return the project's ``<prefix>*`` tag pointing at HEAD (highest semver), else None."""
    out = _git(repo_root, "tag", "--points-at", "HEAD", "--list", f"{prefix}*")
    if not out:
        return None
    tags = [t for t in out.splitlines() if t.strip() and not t.endswith("-latest")]
    if not tags:
        return None
    from cmru.release import _semver_key
    return max(tags, key=lambda t: _semver_key(t[len(prefix):]))


def _run_project_steps(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: List[str],
    steps: List[str],
    *,
    github_config: Optional[GitHubConfig] = None,
    env_config: Optional[ReleaseEnvConfig] = None,
    protected_env: Optional[Mapping[str, str]] = None,
) -> None:
    """Run ``steps`` (in order) for each named project through the unified runner (S3).

    Seeds reproducible-build + SETUPTOOLS_SCM pretend-version env first so a wheel
    built here matches the tag on HEAD. A requested missing step is a configuration
    error; it is never treated as a successful no-op."""
    resolve_versions_from_git(repo_root, dict(configs))
    log_dir = repo_root / "logs"
    for name in project_names:
        project = configs[name]
        if github_config is not None and env_config is not None:
            apply_project_release_env(github_config, env_config, project)
        for step in steps:
            if step not in (project.runner_steps or {}):
                raise StepUnavailable(
                    f"{name}: requested step {step!r} is not declared in "
                    f"{PROJECT_CONFIG_FILENAME}"
                )
            log_info(f"{name}: running step '{step}'")
            if protected_env is None:
                run_project_step(project, step, repo_root, log_dir)
            else:
                run_project_step(
                    project, step, repo_root, log_dir, protected_env=protected_env,
                )


def _run_isolated_build_projects(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: List[str],
) -> None:
    """Run the non-publishing half of each project's declared release contract.

    A retained ``cmru build`` performs source preparation (when declared), the
    required gate, and the project-selected artifact-producing step.  It never
    tags, publishes, or copies outputs back to the caller checkout.
    """
    for name in project_names:
        project = configs[name]
        artifact_step = project.build_step
        if not artifact_step:
            raise StepUnavailable(f"{name}: project.release.build_step is absent")
        phases: list[str] = []
        if "prepare" in (project.runner_steps or {}):
            phases.append("prepare")
        phases.append("run-tests")
        if artifact_step not in phases:
            phases.append(artifact_step)
        _run_project_steps(repo_root, configs, [name], phases)


def _run_untagged_project(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    name: str,
    *,
    github_config: GitHubConfig,
    env_config: ReleaseEnvConfig,
) -> None:
    """Run the build/push half of a declared no-Git-tag release contract.

    The project owns what it publishes (registry image, external package, or another
    declared artifact). CMRU only enforces its selected build step and required push step.
    """
    resolve_versions_from_git(repo_root, dict(configs))
    log_dir = repo_root / "logs"
    project = configs[name]
    apply_project_release_env(github_config, env_config, project)
    # Projects that extract tracked provenance must do their private build in
    # ``prepare``. It has already been committed and gated before cmru creates
    # any tags for this transaction; rebuilding here would both waste work and
    # risk producing artifacts from a post-tag HEAD.
    artifact_step = project.build_step
    if not artifact_step:
        raise StepUnavailable(f"{name}: project.release.build_step is absent")
    prepared_build = artifact_step == "prepare"
    if prepared_build:
        log_info(f"{name}: using artifact output deliberately produced by steps.prepare")
    else:
        log_info(f"{name}: running artifact step {artifact_step!r}")
        run_project_step(project, artifact_step, repo_root, log_dir)

    if not prepared_build and _worktree_changed_paths(repo_root):
        raise RuntimeError(
            f"{name}: build changed tracked source after tags were created; move it to steps.prepare "
            "and declare its outputs in release.commit_generated"
        )

    if "push" in (project.runner_steps or {}):
        log_info(f"{name}: running step 'push'")
        run_project_step(project, "push", repo_root, log_dir)
    else:  # config validation requires it; keep the runtime guard for direct callers.
        raise StepUnavailable(f"{name}: required push step is absent")


def _version_strategy(proj: "ProjectConfig") -> str:
    return proj.version.strategy if getattr(proj, "version", None) else "scm"


def _assert_release_candidate_unchanged(
    repo_root: Path, project_name: str, expected_sha: str, *, phase: str,
) -> None:
    """Require a release step to use the exact candidate commit and bytes.

    Release steps may create ignored logs and artifact output, but they must not
    move ``HEAD`` or change tracked source, including changes hidden by Git index
    flags. A later promotion must integrate the same bytes that were gated and
    built.
    """
    actual_sha = _git(repo_root, "rev-parse", "HEAD")
    if actual_sha != expected_sha:
        raise RuntimeError(
            f"{project_name}: {phase} moved HEAD from {expected_sha} to "
            f"{actual_sha}; refusing to promote a different commit"
        )
    _assert_release_gate_source_matches_commit(
        repo_root, expected_sha, phase=f"{phase} for {project_name}",
    )


def _project_release_paths(project: "ProjectConfig", name: str) -> list[str]:
    """Repo-relative paths whose change would alter what a release gated and built."""
    return list(
        getattr(project, "paths", None) or [getattr(project, "cwd", None) or name]
    )


def _release_tag_recovery_commands(tag: str, oid: str | None, branch: str) -> str:
    pinned = f":{oid}" if oid else ""
    return (
        f"  git push --force-with-lease=refs/tags/{tag}{pinned} origin :refs/tags/{tag}\n"
        f"  git tag -d {tag}\n"
        f"  cmru abandon {branch} --yes\n"
        "then start a fresh release"
    )


def _discard_unpushed_release_tags(
    repo_root: Path,
    workspace: transaction.ReleaseWorkspace,
    prefix: str,
    tagged_commit: str,
    *,
    cause: BaseException,
) -> None:
    """Remove the local release tag this attempt created before any push.

    Only a ``<prefix>*`` tag on the exact tagged commit is considered, and never
    one that origin already had when the transaction started or that CMRU has
    a recorded push attempt for: those belong to the post-push recovery path.
    Each deletion is pinned to the object observed here. A cleanup failure is
    reported with the manual command and never replaces the original error.
    """
    try:
        protected = set(transaction.read_release_tag_snapshot(repo_root, workspace) or {})
        protected |= set(transaction.read_release_tag_attempts(repo_root, workspace) or {})
        listed = _git(repo_root, "tag", "--points-at", tagged_commit, "--list", f"{prefix}*")
        for tag in listed.splitlines():
            tag = tag.strip()
            if not tag.startswith(prefix) or tag.endswith("-latest"):
                continue
            if f"refs/tags/{tag}" in protected:
                continue
            oid = local_git_tag_oid(repo_root, tag)
            if oid is None:
                continue
            delete_git_tag_local(
                repo_root, tag, False, expected_present=True, expected_oid=oid,
            )
            log_error(
                f"{tag}: removed the never-pushed local release tag after a failure "
                f"before tag publication ({cause}); the candidate stays resumable"
            )
    except Exception as cleanup_exc:
        log_error(
            f"could not remove a never-pushed local {prefix}* release tag after a failure "
            f"before tag publication ({cleanup_exc}). Inspect `git tag --points-at "
            f"{tagged_commit[:12]} --list '{prefix}*'` and delete a tag that origin does "
            "not have with `git tag -d <tag>` before resuming"
        )


def _rollback_unpublished_release_tag(
    repo_root: Path,
    workspace: transaction.ReleaseWorkspace,
    tag: str,
    *,
    git_auth: GitHubGitAuth | None,
    cause: BaseException,
) -> bool:
    """Undo a release tag after a NON-publishing step failed (REL-05).

    Both deletions are pinned to the exact object CMRU pushed, and an absence
    proof is recorded, so the candidate is resumable afterwards. Returns whether
    the rollback completed; on failure it prints the manual recovery commands.
    """
    ref = f"refs/tags/{tag}"
    attempts = transaction.read_release_tag_attempts(repo_root, workspace) or {}
    oid = attempts.get(ref)
    log_error(
        f"{tag}: a build step failed before any publication ({cause}); rolling the "
        "release tag back so the candidate stays resumable"
    )
    try:
        if oid is None:
            raise RuntimeError(f"no recorded push attempt for {tag}")
        delete_git_tag_remote(
            repo_root, tag, False, git_auth=git_auth,
            expected_present=True, expected_oid=oid,
        )
        remote_oid = list_remote_tag_refs_matching(
            repo_root, tag, git_auth=git_auth,
        ).get(tag)
        if remote_oid is not None:
            raise RuntimeError(f"origin still has {tag} at {remote_oid}")
        delete_git_tag_local(
            repo_root, tag, False, expected_present=True, expected_oid=oid,
        )
        local_oid = local_git_tag_oid(repo_root, tag, action="recheck")
        if local_oid is not None:
            raise RuntimeError(f"the local tag remains at {local_oid}")
        transaction.write_confirmed_absent_release_tag_attempts(
            repo_root, workspace, {ref: oid},
        )
    except _DOMAIN_ERRORS as exc:
        log_error(
            f"Could not roll back release tag {tag}: {exc}. The tag was kept; nothing was "
            "published. Recover by hand:\n"
            + _release_tag_recovery_commands(tag, oid, workspace.branch)
        )
        return False
    log_info(
        f"Rolled back release tag {tag} (local and origin); nothing was published. "
        f"Fix the build, then resume: cmru release --resume {workspace.path}"
    )
    return True


def _report_publication_started(
    repo_root: Path, workspace: transaction.ReleaseWorkspace, tag: str,
) -> None:
    """Print the tag, its object id and exact recovery once publishing has begun."""
    oid = (transaction.read_release_tag_attempts(repo_root, workspace) or {}).get(
        f"refs/tags/{tag}"
    )
    log_error(
        f"Publishing of {tag} had started when this release failed, so CMRU does NOT "
        f"roll the tag back (public artifacts may already exist). Tag: {tag}, object "
        f"id: {oid or 'unknown (see `git rev-parse refs/tags/' + tag + '`)'}. "
        "`--resume` refuses this candidate. Recovery, from the source checkout:\n"
        + _release_tag_recovery_commands(tag, oid, workspace.branch)
        + "\nAssets already published under the tag are removed with `cmru cleanup --policy` or `cmru cleanup --remove-assets AGE`."
    )


def _run_release_gates_on_exact_head(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    names: List[str],
    *,
    skip_gates: Optional[str] = None,
    release_version: Optional[str] = None,
) -> str:
    """Run the declared gate and return only the commit it actually judged.

    With ``skip_gates`` (the operator's reason) the gate is not executed but every source-consistency
    check around it still runs, and the returned commit is the one tagged."""
    judged_sha = _git(repo_root, "rev-parse", "HEAD")
    _assert_release_gate_source_matches_commit(repo_root, judged_sha, phase="before")
    _run_release_gates(
        repo_root, configs, names, candidate_sha=judged_sha, skip_gates=skip_gates,
        release_version=release_version,
    )
    current_sha = _git(repo_root, "rev-parse", "HEAD")
    if current_sha != judged_sha:
        raise RuntimeError(
            "a release gate changed the candidate commit "
            f"({judged_sha[:12]} -> {current_sha[:12]}); refusing to tag a commit "
            "that the gate did not judge"
        )
    _assert_release_gate_source_matches_commit(repo_root, judged_sha, phase="after")
    return judged_sha


def _assert_release_gate_source_matches_commit(
    repo_root: Path, expected_sha: str, *, phase: str,
) -> None:
    """Reject candidate changes hidden by index flags or ordinary Git status.

    `git status` and `git diff` honor index flags such as assume-unchanged and
    skip-worktree. Check those flags directly, then compare every tracked byte
    and mode with the exact commit before trusting the usual dirty-path scan.
    """
    index = _git(repo_root, "ls-files", "-v", "-z")
    flagged = [
        entry for entry in index.split("\0")
        if entry and (entry[:1] == "S" or entry[:1].islower())
    ]
    if flagged:
        raise RuntimeError(
            f"candidate source {phase} has assume-unchanged or "
            "skip-worktree index entries; clear them before CMRU uses this candidate"
        )
    try:
        from cmru.gate_snapshot import _verify_tracked_files_match_commit

        _verify_tracked_files_match_commit(repo_root, expected_sha)
    except RuntimeError as exc:
        raise RuntimeError(
            f"candidate source {phase} does not match commit "
            f"{expected_sha[:12]}: {exc}"
        ) from exc
    changed = _worktree_changed_paths(repo_root)
    if changed:
        raise RuntimeError(
            f"candidate source {phase} has non-ignored changes: "
            f"{', '.join(changed[:8])}"
        )


def _run_tagged_build_and_publish(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    name: str,
    workspace: transaction.ReleaseWorkspace,
    tag: str,
    artifact_phases: List[str],
    *,
    candidate_sha: str,
    git_auth: GitHubGitAuth | None,
    github_config: GitHubConfig,
    env_config: ReleaseEnvConfig,
) -> None:
    """Build (non-publishing), then publish, with the right failure handling.

    A failed build rolls the freshly pushed tag back (the candidate stays
    resumable). Once the publishing step has begun, the tag is never touched.
    """
    release_identity = {
        "CMRU_RELEASE_COMMIT": candidate_sha,
        "CMRU_RELEASE_TAG": tag,
    }
    if artifact_phases:
        try:
            _assert_release_candidate_unchanged(
                repo_root, name, candidate_sha, phase="before artifact build",
            )
            _run_project_steps(
                repo_root, configs, [name], artifact_phases,
                github_config=github_config, env_config=env_config,
                protected_env=release_identity,
            )
            _assert_release_candidate_unchanged(
                repo_root, name, candidate_sha, phase="after artifact build",
            )
        except Exception as exc:  # deliberately broad: ANY build failure must roll the tag back; re-raised
            _rollback_unpublished_release_tag(
                repo_root, workspace, tag, git_auth=git_auth, cause=exc,
            )
            raise
    record_stack = contextlib.ExitStack()
    push_env = dict(release_identity)
    try:
        if getattr(configs.get(name), "record_step", ""):
            try:
                push_env.update(_run_record_step(
                    repo_root, configs, name, tag, candidate_sha, release_identity,
                    record_stack, github_config=github_config, env_config=env_config,
                ))
            except Exception as exc:  # deliberately broad: the record step runs before publication; re-raised
                _rollback_unpublished_release_tag(
                    repo_root, workspace, tag, git_auth=git_auth, cause=exc,
                )
                raise
        try:
            _assert_release_candidate_unchanged(
                repo_root, name, candidate_sha, phase="before publication",
            )
        except Exception as exc:
            _rollback_unpublished_release_tag(
                repo_root, workspace, tag, git_auth=git_auth, cause=exc,
            )
            raise
        try:
            _run_project_steps(
                repo_root, configs, [name], ["push"],
                github_config=github_config, env_config=env_config,
                protected_env=push_env,
            )
            _assert_release_candidate_unchanged(
                repo_root, name, candidate_sha, phase="after publication",
            )
        except Exception:  # deliberately broad: ANY failure after publish began must report it; re-raised
            _report_publication_started(repo_root, workspace, tag)
            raise
    finally:
        record_stack.close()


def _run_record_step(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    name: str,
    tag: str,
    candidate_sha: str,
    release_identity: Mapping[str, str],
    stack: "contextlib.ExitStack",
    *,
    github_config: GitHubConfig,
    env_config: ReleaseEnvConfig,
) -> Mapping[str, str]:
    """Run the optional ``release.record_step`` and return the push step's extra env.

    Runs after the artifact build and before ``push`` with the release identity plus
    the protected record inputs (rigor design 5.1). Any failure is a pre-publication
    failure: the caller rolls the tag back and the candidate stays resumable."""
    project = configs[name]
    project_root = resolve_cwd(repo_root, _project_working_directory(project))
    private = stack.enter_context(record_step.private_record_dir())
    _assert_release_candidate_unchanged(
        repo_root, name, candidate_sha, phase="before record step",
    )
    artifacts = [
        {
            "directory": Path(raw_dir).name,
            "files": transaction._safe_digest_tree(project_root / raw_dir),
        }
        for raw_dir in project.artifact_dirs
    ]
    inventory = record_step.write_inventory(
        private, project=name, tag=tag, commit=candidate_sha, artifacts=artifacts,
    )
    inputs = record_step.protected_inputs(
        private, inventory,
        record_step.first_evidence_directory(project_root, project.evidence_paths),
    )
    log_info(f"{name}: running record step {project.record_step!r}")
    _run_project_steps(
        repo_root, configs, [name], [project.record_step],
        github_config=github_config, env_config=env_config,
        protected_env={**release_identity, **inputs},
    )
    _assert_release_candidate_unchanged(
        repo_root, name, candidate_sha, phase="after record step",
    )
    return record_step.validate_outputs(name, private / "out")


def _cmru_derives_version(project: "ProjectConfig") -> bool:
    """True when CMRU, not the project, chooses this project's release version."""
    return bool(getattr(project, "git_tag", True)) and not _version_strategy(
        project,
    ).startswith("external:")


def _planned_release_version(
    repo_root: Path, configs: Mapping[str, "ProjectConfig"], name: str, *,
    minor: bool, major: bool, set_version: Optional[str],
) -> Optional[str]:
    """The version this invocation's flags select for *name* (None when not CMRU's)."""
    from cmru.changelog import _project_release_plan

    if not _cmru_derives_version(configs[name]):
        return None
    version, _previous = _project_release_plan(
        repo_root, configs[name], minor=minor, major=major, set_version=set_version,
        known_projects=configs, known_project_names=_known_project_scope_names(configs),
    )
    return version


def _release_target_tag_exists(
    repo_root: Path, tag: str, *, git_auth: GitHubGitAuth | None,
) -> bool:
    """Whether the exact release tag already exists locally or on origin."""
    from cmru.version import ReleasePlanRefused

    local = run_local_git(
        repo_root, "tag", "--list", tag, capture_output=True, text=True, check=False,
    )
    if local.returncode != 0:
        detail = local.stderr.strip() or local.stdout.strip() or "no diagnostic output"
        raise ReleasePlanRefused(
            f"cannot inspect local release tags while checking {tag}: {detail}"
        )
    if local.stdout.strip():
        return True
    try:
        refs = _release_tag_origin_refs(repo_root, tag, git_auth=git_auth)
    except RuntimeError as exc:
        raise ReleasePlanRefused(
            f"cannot verify whether release tag {tag} already exists on origin: {exc}"
        ) from exc
    return bool(refs)


def _refuse_existing_release_targets(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    release_names: Sequence[str],
    version_plan: Optional[Mapping[str, Optional[str]]],
    *,
    minor: bool,
    major: bool,
    set_version: Optional[str],
    git_auth: GitHubGitAuth | None,
) -> None:
    """Refuse a stale release coordinate before prepare or changelog generation (KI-130)."""
    from cmru.changelog import _project_release_plan
    from cmru.version import ReleasePlanRefused

    for name in release_names:
        project = configs[name]
        if not getattr(project, "git_tag", True):
            continue
        planned = (version_plan or {}).get(name)
        if planned is None:
            planned, _previous = _project_release_plan(
                repo_root, project, minor=minor, major=major, set_version=set_version,
                known_projects=configs,
                known_project_names=_known_project_scope_names(configs),
            )
        if planned is None:
            continue
        tag = f"{getattr(project, 'prefix', None) or f'{name}-v'}{planned}"
        if _release_target_tag_exists(repo_root, tag, git_auth=git_auth):
            raise ReleasePlanRefused(
                f"{name}: release tag {tag} already exists; the version input was not "
                "advanced. Bump the project's release coordinate and rerun."
            )


def _changelog_versions_at(repo_root: Path, revision: str, path: str) -> set[str]:
    """Dated release headings of one changelog in a commit (empty when absent)."""
    from cmru.changelog import _dated_versions

    if not _git(repo_root, "ls-tree", "--name-only", revision, "--", path):
        return set()
    return _dated_versions(_git(repo_root, "show", f"{revision}:{path}"))


def _committed_release_versions(
    repo_root: Path, workspace: transaction.ReleaseWorkspace,
    configs: Mapping[str, "ProjectConfig"], names: Sequence[str],
) -> dict[str, Optional[str]]:
    """The version each project's committed candidate evidence proves, else None.

    The proof is the one dated changelog section a project's candidate added
    since the transaction base (the generated release-history commit). No
    changelog, no new section, or more than one new section proves nothing.
    """
    from cmru.changelog import _validate_changelog_path

    root = Path(repo_root).resolve()
    proven: dict[str, Optional[str]] = {}
    for name in names:
        if not getattr(configs[name], "changelog", None):
            proven[name] = None
            continue
        path = _validate_changelog_path(configs[name], root).relative_to(root).as_posix()
        added = (
            _changelog_versions_at(repo_root, "HEAD", path)
            - _changelog_versions_at(repo_root, workspace.base, path)
        )
        proven[name] = next(iter(added)) if len(added) == 1 else None
    return proven


def _release_version_plan(
    repo_root: Path, workspace: transaction.ReleaseWorkspace,
    configs: Mapping[str, "ProjectConfig"], release_names: Sequence[str], *,
    minor: bool, major: bool, set_version: Optional[str], dry_run: bool,
) -> Optional[dict[str, Optional[str]]]:
    """Resolve, record, or reuse the transaction's per-project version plan (D-001).

    A new transaction (no recorded plan, no recorded scope or results, candidate
    still at its base) records the plan its flags select before any side effect;
    a new ``--dry-run`` records nothing and keeps using the flags. A retry reuses
    the recorded plan. A transaction created before D-001 resumes only with the
    plan its committed candidate proves. A conflicting override, a project with
    no trustworthy planned version, or committed evidence naming another version
    refuses before the candidate, a tag or a publication changes. Returns None
    when the caller's flags apply unchanged.
    """
    from cmru.version import ReleasePlanRefused

    if not release_names:
        return None
    recorded = transaction.read_release_version_plan(repo_root, workspace)
    if recorded is None and (
        transaction.read_release_scope(repo_root, workspace) is None
        and not transaction.read_release_results(repo_root, workspace)
        and _git(repo_root, "rev-parse", "HEAD") == workspace.base
    ):
        if dry_run:
            return None
        plan = {
            name: _planned_release_version(
                repo_root, configs, name, minor=minor, major=major, set_version=set_version,
            )
            for name in release_names
        }
        transaction.write_release_version_plan(repo_root, workspace, plan)
        log_info(
            "Release version plan recorded: "
            + ", ".join(f"{name} {version or '(not CMRU-derived)'}" for name, version in plan.items())
        )
        return plan

    derived = [name for name in release_names if _cmru_derives_version(configs[name])]
    evidence = _committed_release_versions(repo_root, workspace, configs, derived)
    if recorded is None:
        unproven = sorted(name for name in derived if evidence[name] is None)
        if unproven:
            raise ReleasePlanRefused(
                f"retained transaction {workspace.branch} has no recorded version plan and its "
                "committed candidate does not prove the version for: " + ", ".join(unproven)
                + ". CMRU never recomputes a retried release's version (D-001); abandon this "
                "candidate and start a new release"
            )
        plan = {name: evidence.get(name) for name in release_names}
        source = "committed candidate evidence"
    else:
        untrusted = sorted(
            name for name in release_names
            if name not in recorded or (recorded[name] is None) == (name in derived)
        )
        disagree = sorted(
            name for name in derived
            if name in recorded and evidence[name] not in (None, recorded[name])
        )
        if untrusted or disagree:
            raise ReleasePlanRefused(
                f"retained transaction {workspace.branch} has no trustworthy recorded version for: "
                + ", ".join(sorted(set(untrusted) | set(disagree)))
                + "; refusing to recompute it (D-001). Inspect the candidate, then abandon it"
            )
        plan = {name: recorded[name] for name in release_names}
        source = "the recorded version plan"
    if minor or major or set_version:
        conflicts = [
            f"{name} {plan[name]} (override selects {requested})"
            for name in derived
            if (requested := _planned_release_version(
                repo_root, configs, name, minor=minor, major=major, set_version=set_version,
            )) != plan[name]
        ]
        if conflicts:
            raise ReleasePlanRefused(
                "a retried release keeps its original version plan (D-001); the version "
                "override conflicts for: " + ", ".join(conflicts)
                + ". Rerun without --minor/--major/--set-version, or abandon the candidate"
            )
    log_info(
        f"Resuming with {source}: "
        + ", ".join(f"{name} {version or '(not CMRU-derived)'}" for name, version in plan.items())
    )
    return plan


def _release_version_flags(
    version_plan: Optional[Mapping[str, Optional[str]]], name: str, *,
    minor: bool, major: bool, set_version: Optional[str],
) -> dict[str, object]:
    """The version arguments for one project: its planned version when there is one."""
    planned = (version_plan or {}).get(name)
    if planned is not None:
        return {"minor": False, "major": False, "set_version": planned}
    return {"minor": minor, "major": major, "set_version": set_version}


def _release_projects_sequentially(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    workspace: transaction.ReleaseWorkspace,
    release_names: List[str],
    *,
    github_config: GitHubConfig,
    env_config: ReleaseEnvConfig,
    git_auth: GitHubGitAuth | None = None,
    no_build: bool = False,
    minor: bool = False,
    major: bool = False,
    set_version: Optional[str] = None,
    version_plan: Optional[Mapping[str, Optional[str]]] = None,
    prepared_project_names: Sequence[str] = (),
    gates_skipped: Optional[str] = None,
) -> List[str]:
    """Release every named project one after another.

    Each project's own prepare → gate → tag → build → publish → promote cycle
    completes in full before the next project starts. Promotion is intentionally
    last: ``origin/main`` receives the exact candidate commit only after its
    public artifact has succeeded. This is what lets a later project (e.g. an OCI
    image) resolve an earlier project's (e.g. a wheel) brand-new release within
    this SAME run, instead of always trailing one ``cmru release`` behind.

    Progress is checkpointed after each project's full success
    (:func:`transaction.write_release_progress`). A failed candidate remains on
    its durable transaction branch; no source-tree revert is needed because the
    failed project's candidate was never promoted.

    Returns the "{name} (...)" labels actually built/published (empty entries for
    projects released with ``no_build=True`` are omitted).
    """
    from cmru.version import release_cmd

    feature_source = transaction.read_release_source(repo_root, workspace) is not None

    def finish_candidate(name: str, label: str, project: "ProjectConfig") -> None:
        if feature_source:
            log_info(
                f"{name}: candidate retained on origin/{workspace.branch}; "
                "main promotion is deferred until the PR is merged"
            )
            return
        try:
            transaction.promote_workspace(
                workspace, git_auth=git_auth,
                project_paths=_project_release_paths(project, name),
                release_label=label,
            )
        except Exception as exc:
            # The progress record is only updated after a project's whole
            # publish-and-promote cycle succeeds. On this failure it therefore
            # still names the previous checkpoint (often the transaction base),
            # not the candidate that the tag and retained branch carry.
            tagged_commit = _git(workspace.path, "rev-parse", "HEAD")
            transaction.write_release_promotion_failure(
                repo_root, workspace,
                candidate_commit=tagged_commit,
                error=str(exc),
            )
            log_error(
                f"{name}: release artifacts are published, but origin/main was NOT advanced. "
                f"The release branch origin/{workspace.branch} carries tagged commit "
                f"{tagged_commit}. Local main was left untouched. Recovery: merge "
                f"origin/{workspace.branch} into main (fast-forward or --no-ff, preserving "
                f"the tagged SHA), then run `cmru abandon {workspace.branch}`."
            )
            raise
        transaction.clear_release_promotion_failure(repo_root, workspace)
        log_info(f"{name}: promoted release candidate to origin/main")

    # Seed the checkpoint at this run's own starting point. Without this, a
    # --resume reusing the same branch token would read a previous attempt's
    # stale checkpoint and misreport the last completed source candidate.
    # Returning "the run's base" is exactly equivalent to "nothing has fully
    # succeeded yet in this run".
    # KI-98: BEFORE the seed below, because the seed's own file is how a resumed
    # (older) transaction is told apart from a brand-new one.
    transaction.start_untagged_publication_record(repo_root, workspace)
    transaction.write_release_progress(repo_root, workspace, workspace.base)

    released: List[str] = []
    for name in release_names:
        project = configs[name]
        apply_project_release_env(github_config, env_config, project)
        log_info(f"=== {name}: releasing ===")
        # D-001: a recorded plan pins this project's exact version for both the
        # generated history and the tag, whatever flags this retry was given.
        version_flags = _release_version_flags(
            version_plan, name, minor=minor, major=major, set_version=set_version,
        )

        _prepare_release_projects(
            repo_root, configs, [name],
            prepared_project_names=prepared_project_names,
            **version_flags,
        )
        # Keep the remote candidate branch current before the gate too. A gate
        # failure must leave the generated candidate available for inspection.
        transaction.push_backup_branch(
            workspace, git_auth=git_auth, require_feature_source=feature_source,
        )
        gated_sha = _run_release_gates_on_exact_head(
            repo_root, configs, [name], skip_gates=gates_skipped,
            release_version=(version_plan or {}).get(name),
        )

        strategy = _version_strategy(project)
        if not getattr(project, "git_tag", True):
            if not no_build:
                log_info(f"Building + publishing {name} (no git tag)")
                candidate_sha = _git(repo_root, "rev-parse", "HEAD")
                _assert_release_candidate_unchanged(
                    repo_root, name, candidate_sha, phase="before untagged release",
                )
                # KI-98: durable BEFORE anything can publish, so `cmru abandon`
                # can tell "failed before publishing" from "unknown".
                transaction.mark_untagged_publication_started(repo_root, workspace, name)
                _run_untagged_project(
                    repo_root, configs, name,
                    github_config=github_config, env_config=env_config,
                )
                _assert_release_candidate_unchanged(
                    repo_root, name, candidate_sha, phase="after untagged release",
                )
                released.append(f"{name} (no git tag)")
                transaction.write_release_result(
                    repo_root, workspace, name, f"source-{_git(repo_root, 'rev-parse', 'HEAD')[:12]}"
                )
            else:
                log_info(f"{name}: --no-build — skipped build/push")
            finish_candidate(name, name, project)
        else:
            release_cmd(
                repo_root, {name: project}, **version_flags, known_projects=configs,
                known_project_names=_known_project_scope_names(configs),
            )
            # release_cmd created the release tag locally. Until _push_tags runs
            # it exists nowhere else, so any failure in this window must remove
            # it: a stranded local-only tag makes every later plan (resume, a
            # fresh release, abandon) refuse on "local tag not present on origin".
            tagged_commit = _git(repo_root, "rev-parse", "HEAD")
            prefix = project.prefix or f"{name}-v"
            try:
                # A file:-strategy tag commits a version bump here. Refresh the
                # durable candidate before tags or public publication are touched.
                transaction.push_backup_branch(
                    workspace, git_auth=git_auth, require_feature_source=feature_source,
                )
                candidate_sha = _git(repo_root, "rev-parse", "HEAD")
                if candidate_sha != gated_sha:
                    # The file strategy adds a mechanical version commit after the
                    # initial pre-tag gate. Re-run the real gate on that exact
                    # candidate so the commit that produces the artifact has passed
                    # the same acceptance contract before publication begins.
                    log_info(
                        f"{name}: versioning changed the candidate; "
                        + ("re-checking the candidate source (release gate skipped by operator)"
                           if gates_skipped is not None else "re-running release gate")
                    )
                    gated_sha = _run_release_gates_on_exact_head(
                        repo_root, configs, [name], skip_gates=gates_skipped,
                        release_version=(version_plan or {}).get(name),
                    )
                    candidate_sha = _git(repo_root, "rev-parse", "HEAD")
                if candidate_sha != gated_sha:
                    raise RuntimeError(
                        f"{name}: refusing to tag candidate {candidate_sha[:12]} "
                        "because its "
                        + ("recorded source check (release gate skipped by operator)"
                           if gates_skipped is not None else "gate receipt")
                        + f" is for {gated_sha[:12]}"
                    )
                tag = _tag_on_head(repo_root, prefix)
                if tag:
                    candidate_sha = _git(repo_root, "rev-parse", "HEAD")
                    _assert_release_candidate_unchanged(
                        repo_root, name, candidate_sha, phase="before tag publication",
                    )
            except BaseException as exc:
                _discard_unpushed_release_tags(
                    repo_root, workspace, prefix, tagged_commit, cause=exc,
                )
                raise
            if tag:
                _push_tags(repo_root, [tag], git_auth=git_auth, workspace=workspace)
                try:
                    _assert_release_candidate_unchanged(
                        repo_root, name, candidate_sha, phase="after tag publication",
                    )
                except Exception as exc:
                    _rollback_unpublished_release_tag(
                        repo_root, workspace, tag, git_auth=git_auth, cause=exc,
                    )
                    raise
                if not no_build:
                    log_info(f"Building + publishing {name} ({tag})")
                    candidate_sha = _git(repo_root, "rev-parse", "HEAD")
                    artifact_phases = [] if project.build_step == "prepare" else [project.build_step]
                    _run_tagged_build_and_publish(
                        repo_root, configs, name, workspace, tag, artifact_phases,
                        candidate_sha=candidate_sha, git_auth=git_auth,
                        github_config=github_config, env_config=env_config,
                    )
                    released.append(f"{name} ({tag})")
                    transaction.write_release_result(repo_root, workspace, name, tag)
                else:
                    log_info(f"{name}: --no-build — tagged {tag}, skipped build/publish")
                    transaction.write_release_result(repo_root, workspace, name, tag)
                finish_candidate(name, tag, project)
            elif not no_build:
                raise RuntimeError(
                    f"{name}: gate passed and it was in this run's changed-project scope, "
                    "but no tag ended up on HEAD (release.git_tag produced nothing to "
                    "build/publish) — this should not happen; investigate before retrying"
                )
            else:
                finish_candidate(name, name, project)

        # This project's whole cycle succeeded — checkpoint it so a LATER
        # project's retained candidate can be compared with the last complete
        # source state.
        transaction.write_release_progress(repo_root, workspace, _git(repo_root, "rev-parse", "HEAD"))

    return released


def _transaction_workspace_from_env(repo_root: Path) -> transaction.ReleaseWorkspace:
    """Recover transaction provenance in the re-execed child process."""
    shared_path = os.environ.get("CMRU_WORKSPACE_PATH")
    if shared_path:
        try:
            shared = transaction._shared_worktree()
            path = Path(shared_path).resolve()
            _top, common, _branch, _head = shared.discover_git_context(path)
            record = shared.find_workspace(common, path)
            if record is not None:
                context = shared.ensure_workspace(record)
                return transaction.ReleaseWorkspace(
                    repo_root=context.source_git_root,
                    path=path,
                    branch=context.branch,
                    base=context.base_commit,
                    context=context,
                )
        except _DOMAIN_ERRORS as exc:
            raise RuntimeError(f"invalid shared workspace context: {exc}") from exc
    workspace = transaction.ReleaseWorkspace(
        repo_root=repo_root,
        path=repo_root,
        branch=os.environ.get(transaction.BRANCH_ENV, ""),
        base=os.environ.get(transaction.BASE_ENV, ""),
    )
    if not workspace.branch or not workspace.base:
        raise RuntimeError("release child is missing transaction provenance")
    return workspace


def _value_taking_flags(verb: str) -> frozenset[str]:
    """Option spellings of ``verb`` that consume the following argv token."""
    parser = _build_cli().command_parsers.get(verb)
    if parser is None:
        return frozenset()
    return frozenset(
        flag for flag, action in parser._option_string_actions.items()
        if action.nargs != 0
    )


def _forwarded_global_args(parsed: object | None, rest: Sequence[str]) -> List[str]:
    """The library-global flags the PARENT parsed, as child argv (CLI-19).

    ``runtime.command_argv`` is only the argv AFTER the verb, so a global given
    before it (``cmru --dry-run release``) is not in ``rest``. A child that did
    not receive ``--dry-run`` would run a REAL release while the parent believed
    it was previewing. Every global the parent parsed is therefore re-serialised
    from the namespace; a flag already present in ``rest`` is never doubled, and
    the mutually exclusive verbosity/colour families are skipped as a whole when
    ``rest`` already chose one.
    """
    if parsed is None:
        return []
    present = {token.partition("=")[0] for token in rest if token.startswith("-")}
    forwarded: List[str] = []
    if getattr(parsed, "dry_run", False) and "--dry-run" not in present:
        forwarded.append("--dry-run")
    if not present & {"--log-level", "--quiet", "--debug", "--verbose"}:
        level = getattr(parsed, "log_level", None)
        if level:
            forwarded.extend(["--log-level", str(level)])
        elif getattr(parsed, "quiet", False):
            forwarded.append("--quiet")
        elif getattr(parsed, "debug", False):
            forwarded.append("--debug")
    if getattr(parsed, "debug_raw", False) and "--debug-raw" not in present:
        forwarded.append("--debug-raw")
    if not present & {"--color", "--no-color"}:
        color = getattr(parsed, "color", None)
        if color is True:
            forwarded.append("--color")
        elif color is False:
            forwarded.append("--no-color")
    if (
        getattr(parsed, "log_prefix_time_short", False)
        and "--log-prefix-time-short" not in present
    ):
        forwarded.append("--log-prefix-time-short")
    return forwarded


def _child_release_args(
    rest: List[str], config_path: Path, repo_root: Path, *, source_git_root: Path | None = None,
    target_override: str | None = None, original_target: object | None = None,
    verb: str = "release", forward_from: object | None,
) -> List[str]:
    """Point a transaction child at its snapshot or central CMRU config.

    The child argv is the caller's argv with ``--config``/``--resume`` dropped,
    the target replaced by ``target_override``, and the deprecated ``--ref``
    spelling rewritten. The target is the first POSITIONAL token, found by
    walking the argv with the verb's own value-taking options (CLI-19): a value
    that merely equals the target text, like ``--set-version a``, is never
    mistaken for it.
    """
    value_flags = _value_taking_flags(verb)
    result: List[str] = []
    removed_target = original_target is None
    drop_next = keep_next = False
    for value in rest:
        if drop_next:
            drop_next = False
            continue
        if keep_next:
            keep_next = False
            result.append(value)
            continue
        flag, equals, remainder = value.partition("=")
        if flag in ("--config", "--resume", "--secret-file"):
            drop_next = not equals
            continue
        if flag == "--ref" and verb == "release":
            result.append(f"--ahead-check-ref{equals}{remainder}")
            keep_next = not equals
            continue
        if flag == "--drain-root":
            resolved = getattr(forward_from, "_resolved_release_drain_root", None)
            if isinstance(resolved, Path):
                result.extend(["--drain-root", str(resolved)])
                drop_next = not equals
                continue
        if value.startswith("-") and value != "-":
            result.append(value)
            keep_next = not equals and flag in value_flags
            continue
        if not removed_target:
            removed_target = True
            continue
        result.append(value)
    config_reference = config_path.expanduser()
    if not config_reference.is_absolute():
        config_reference = Path.cwd() / config_reference
    try:
        relative = _config_reference_relative_to_git_root(
            config_path, source_git_root or repo_root,
        )
    except ValueError:
        # The CMRU root is allowed to be a central directory above/around the
        # selected Git family. Such a root is still the authoritative config
        # source for the child; load_config remaps registered project documents
        # into the isolated worktree.
        config_arg = str(config_reference)
    else:
        config_arg = str(relative)
    if target_override is not None:
        result.insert(0, target_override)
    result.extend(_forwarded_global_args(forward_from, rest))
    result.extend(["--config", config_arg])
    return result


def _dispatch_independent_git_families(
    verb: str,
    rest: List[str],
    config_path: Path,
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: Sequence[str],
    *,
    original_target: str | None,
    origin_main_snapshots: Mapping[Path, str] | None = None,
    forward_from: object | None,
) -> int | None:
    """Run one normal transaction per independent selected Git family.

    Git cannot make commits in independent repositories atomic.  Keeping the
    existing single-family transaction as the child protocol, while dispatching
    each family as its own explicit invocation, preserves that limitation in
    observable state: every family has its own branch, workspace record, lock,
    promotion result, and recovery path.
    """
    if len(project_names) <= 1:
        return None
    groups = transaction.project_git_family_groups(
        repo_root, [configs[name] for name in project_names]
    )
    if len(groups) <= 1:
        return None
    if origin_main_snapshots is not None and (
        verb != "release" or set(origin_main_snapshots) != set(groups)
    ):
        raise RuntimeError(
            "preflighted origin/main snapshots do not match the selected release families"
        )
    if any(flag in rest or any(item.startswith(flag + "=") for item in rest)
           for flag in ("--resume",)):
        raise UsageRefusal(
            "resume must target one retained CMRU family workspace at a time; "
            "select one Git-family project set"
        )
    try:
        import shutil
        launcher = transaction.internal_launcher(repo_root) or shutil.which("cmru")
        if launcher:
            command_prefix = [launcher]
        else:
            command_prefix = [sys.executable, "-m", "cmru"]
        for family_root, members in groups.items():
            names = [getattr(project, "name") for project in members]
            child_args = _child_release_args(
                rest,
                config_path,
                repo_root,
                source_git_root=family_root,
                target_override=",".join(names),
                original_target=original_target,
                verb=verb,
                forward_from=forward_from,
            )
            child_env = os.environ.copy()
            child_env.pop("CMRU_RELEASE_PREFLIGHT_SNAPSHOT", None)
            child_env.pop(_RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV, None)
            snapshot_fd = None
            try:
                if origin_main_snapshots is not None:
                    snapshot_fd, write_fd = os.pipe()
                    try:
                        payload = (
                            f"{family_root.resolve()}:{origin_main_snapshots[family_root]}"
                        ).encode("utf-8")
                        if os.write(write_fd, payload) != len(payload):
                            raise RuntimeError("short write while handing off release snapshot")
                    finally:
                        os.close(write_fd)
                    child_env[_RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV] = str(snapshot_fd)
                completed = subprocess.run(
                    [*command_prefix, verb, *child_args],
                    cwd=Path.cwd(),
                    env=child_env,
                    **({"pass_fds": (snapshot_fd,)} if snapshot_fd is not None else {}),
                )
            finally:
                if snapshot_fd is not None:
                    os.close(snapshot_fd)
            if completed.returncode:
                return completed.returncode
    except OSError as exc:
        raise RuntimeError(f"could not dispatch per-Git-family {verb} transaction: {exc}") from exc
    return 0


def _release_source_commit(
    repo_root: Path, source_mode: str, *, git_auth: GitHubGitAuth | None,
) -> str:
    """Return the exact commit selected by a default release source mode."""
    if source_mode == "head":
        return transaction.local_head_commit(repo_root)
    if source_mode == "origin-main":
        return transaction.fetch_origin_main(repo_root, git_auth=git_auth)
    raise ValueError(f"unsupported default release source mode: {source_mode}")


def _default_release_source_mode(vargs) -> str:
    """Map release flags to the closed source-mode vocabulary."""
    if getattr(vargs, "from_worktree", False):
        return "worktree"
    if getattr(vargs, "from_origin_main", False):
        return "origin-main"
    return "head"


def _preflight_multi_family_release_tag_support(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: Sequence[str],
    *,
    config_path: Path,
    git_auth: GitHubGitAuth | None,
    source_mode: str = "origin-main",
) -> dict[Path, str] | None:
    """Check every tagged family before a release launcher dispatches any child.

    A later family's Git refusal must not come after an earlier independent
    family has already started its release cycle. Read ``git_tag`` from each
    family's selected release snapshot, which is the configuration the child
    will release. Each child repeats the capability check under its own release
    lock before doing family-local work.
    """
    if source_mode not in ("head", "origin-main"):
        raise ValueError(f"unsupported default release source mode: {source_mode}")
    groups = transaction.project_git_family_groups(
        repo_root, [configs[name] for name in project_names]
    )
    if len(groups) <= 1:
        return None
    snapshots: dict[Path, str] = {}
    for family_root in groups:
        snapshots[family_root] = _release_source_commit(
            family_root, source_mode, git_auth=git_auth,
        )

    tagged_families: dict[Path, bool] = {}
    for family_root, members in groups.items():
        base = snapshots[family_root]
        project_config_paths = _project_config_paths_at_snapshot(
            family_root, base, config_path, configs,
            [getattr(project, "name") for project in members],
            source_mode=source_mode,
        )
        has_tagged_project = False
        for project in members:
            has_tagged_project = (
                _project_git_tag_policy_at_snapshot(
                    family_root, base, project,
                    project_config_rel=project_config_paths[getattr(project, "name")],
                    source_mode=source_mode,
                ) or has_tagged_project
            )
        tagged_families[family_root] = has_tagged_project
    for family_root, is_tagged in tagged_families.items():
        if is_tagged:
            _require_local_tag_inspection_support(family_root)
    return snapshots


def _snapshot_source_name(
    repo_root: Path, base: str, *, source_mode: str | None = None,
) -> str:
    """Label a snapshot commit by the source mode that selected it.

    Without an explicit mode, retain the historical inference used by direct
    diagnostic callers: a commit equal to ``origin/main`` is labelled that way.
    Production release/build readers pass their chosen mode so a HEAD release
    whose local commit also equals ``origin/main`` is never mislabelled.
    """
    if source_mode == "head":
        return "checked-out commit"
    if source_mode == "origin-main":
        return "origin/main"
    if source_mode == "worktree":
        return "feature branch"
    if source_mode is not None:
        raise ValueError(f"unknown snapshot source mode: {source_mode}")
    try:
        if _git(repo_root, "rev-parse", "origin/main") == base:
            return "origin/main"
    except (RuntimeError, OSError):
        pass
    return "checked-out commit"


def _project_git_tag_policy_at_snapshot(
    repo_root: Path,
    base: str,
    project: "ProjectConfig",
    *,
    project_config_rel: Path | None = None,
    source_mode: str | None = None,
) -> bool:
    """Read one selected project's explicit release tag policy from a commit."""
    project_name = getattr(project, "name", "selected project")
    if project_config_rel is None:
        project_config_rel = _project_config_paths_from_loaded(
            repo_root, {project_name: project}, [project_name],
        )[project_name]
    if (
        project_config_rel.is_absolute()
        or ".." in project_config_rel.parts
        or project_config_rel.name != PROJECT_CONFIG_FILENAME
    ):
        raise RuntimeError(f"{project_name}: invalid project config path in Git family")
    config_rel = project_config_rel.as_posix()
    content = _read_git_path_at_commit(
        repo_root, base, project_config_rel,
        source_label=(
            f"{_snapshot_source_name(repo_root, base, source_mode=source_mode)} "
            f"({base}:{config_rel})"
        ),
    )
    return _parse_project_git_tag_policy(
        content, project_name,
        f"{_snapshot_source_name(repo_root, base, source_mode=source_mode)} "
        f"({base}:{config_rel})",
    )


def _resolve_git_file_at_commit(
    repo_root: Path, revision: str, relative_path: Path, *, source_label: str,
) -> tuple[Path, str]:
    """Resolve and read a regular file, following only in-tree Git symlinks."""
    if (
        relative_path.is_absolute()
        or ".." in relative_path.parts
        or not relative_path.parts
    ):
        raise RuntimeError(f"Invalid tracked path at {source_label}: {relative_path}")
    pending = PurePosixPath(relative_path.as_posix())
    for _ in range(40):
        parts = pending.parts
        treeish = revision
        parent_parts: list[str] = []
        for index, component in enumerate(parts):
            result = run_local_git(
                repo_root,
                "ls-tree", "-z", treeish, "--", f":(literal){component}",
                capture_output=True, text=True, check=False,
            )
            if result.returncode != 0:
                detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
                raise RuntimeError(f"Failed to inspect {source_label}: {detail}")
            entry = None
            tree_output = result.stdout
            if tree_output and not tree_output.endswith("\0"):
                raise RuntimeError(
                    f"Malformed Git tree response at {source_label}: missing NUL terminator"
                )
            raw_entries = tree_output[:-1].split("\0") if tree_output else []
            if any(not raw_entry for raw_entry in raw_entries):
                raise RuntimeError(
                    f"Malformed Git tree response at {source_label}: empty entry"
                )
            if len(raw_entries) > 1:
                raise RuntimeError(
                    f"Malformed Git tree response at {source_label}: expected a single entry"
                )
            if raw_entries:
                raw_entry = raw_entries[0]
                metadata, separator, entry_path = raw_entry.partition("\t")
                if not separator:
                    raise RuntimeError(
                        f"Malformed Git tree response at {source_label}: missing path separator"
                    )
                fields = metadata.split()
                if len(fields) != 3:
                    raise RuntimeError(
                        f"Malformed Git tree metadata at {source_label}: "
                        "expected mode, type and object ID"
                    )
                if entry_path != component:
                    raise RuntimeError(
                        f"Git returned an unexpected path at {source_label}: {entry_path!r}"
                    )
                entry = (fields[0], fields[1], fields[2])
            if entry is None:
                tracked_path = PurePosixPath(*parent_parts, component)
                raise RuntimeError(
                    f"Tracked path is missing from {source_label}: {tracked_path}"
                )
            mode, object_type, object_id = entry
            tracked_path = PurePosixPath(*parent_parts, component)
            if mode == "120000" and object_type == "blob":
                target_result = run_local_git(
                    repo_root, "cat-file", "blob", object_id,
                    capture_output=True, text=True, check=False,
                )
                if target_result.returncode != 0:
                    detail = (
                        target_result.stderr.strip() or target_result.stdout.strip()
                        or "no diagnostic output"
                    )
                    raise RuntimeError(
                        f"Failed to read symlink at {source_label} ({tracked_path}): {detail}"
                    )
                target_value = target_result.stdout
                target = PurePosixPath(target_value)
                if target.is_absolute():
                    raise RuntimeError(
                        f"Symlink escapes the Git family at {source_label}: {tracked_path}"
                    )
                resolved = list(parts[:index])
                for component in target_value.split("/"):
                    if component in {"", "."}:
                        continue
                    if component == "..":
                        if not resolved:
                            raise RuntimeError(
                                f"Symlink escapes the Git family at {source_label}: "
                                f"{tracked_path}"
                            )
                        resolved.pop()
                    else:
                        resolved.append(component)
                resolved.extend(parts[index + 1:])
                if not resolved:
                    raise RuntimeError(
                        f"Symlink does not resolve to a file at {source_label}: {tracked_path}"
                    )
                pending = PurePosixPath(*resolved)
                break
            if index < len(parts) - 1:
                if mode != "040000" or object_type != "tree":
                    raise RuntimeError(
                        f"Tracked path component is not a directory at {source_label}: "
                        f"{tracked_path}"
                    )
                treeish = object_id
                parent_parts.append(component)
                continue
            if mode not in {"100644", "100755"} or object_type != "blob":
                raise RuntimeError(
                    f"Tracked path is not a regular file at {source_label}: {tracked_path}"
                )
            content = run_local_git(
                repo_root, "cat-file", "blob", object_id,
                capture_output=True, text=True, check=False,
            )
            if content.returncode != 0:
                detail = content.stderr.strip() or content.stdout.strip() or "no diagnostic output"
                raise RuntimeError(f"Failed to read {source_label}: {detail}")
            return Path(tracked_path.as_posix()), content.stdout
    raise RuntimeError(f"Symlink resolution exceeded its limit at {source_label}: {relative_path}")


def _read_git_path_at_commit(
    repo_root: Path, revision: str, relative_path: Path, *, source_label: str,
) -> str:
    """Read a regular file from a commit, resolving only in-tree symlinks."""
    return _resolve_git_file_at_commit(
        repo_root, revision, relative_path, source_label=source_label,
    )[1]


def _resolve_project_config_paths_at_commit(
    repo_root: Path,
    revision: str,
    project_paths: Mapping[str, Path],
    *,
    source_label: str,
) -> dict[str, Path]:
    """Resolve selected configs and retain the loader's required basename."""
    result: dict[str, Path] = {}
    for name, path in project_paths.items():
        resolved_path, _content = _resolve_git_file_at_commit(
            repo_root, revision, path,
            source_label=f"{source_label}:{path.as_posix()}",
        )
        if resolved_path.name != PROJECT_CONFIG_FILENAME:
            raise RuntimeError(
                f"{name}: project config symlink target must be named "
                f"{PROJECT_CONFIG_FILENAME}, matching the shipped config loader "
                f"({source_label}:{resolved_path.as_posix()})"
            )
        result[name] = resolved_path
    return result


def _project_config_paths_from_loaded(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: Sequence[str],
) -> dict[str, Path]:
    """Resolve selected project config paths from an external/current config."""
    result: dict[str, Path] = {}
    for name in project_names:
        project_root_value = getattr(configs[name], "project_root", None)
        if project_root_value is None:
            raise RuntimeError(
                f"{name}: project_root is required to read release policy"
            )
        project_root = Path(project_root_value)
        if not project_root.is_absolute():
            project_root = repo_root / project_root
        try:
            project_rel = project_root.resolve().relative_to(repo_root.resolve())
        except ValueError as exc:
            raise RuntimeError(
                f"{name}: project config is outside Git family {repo_root}"
            ) from exc
        result[name] = project_rel / PROJECT_CONFIG_FILENAME
    return result


def _config_reference_relative_to_git_root(
    config_path: Path, git_root: Path,
) -> Path:
    """Map a selected config link to its Git path without resolving the link.

    The caller may reach the checkout through a symlinked repository alias.
    Find the lexical ancestor that resolves to the physical Git root, then keep
    every path component below that ancestor intact for Git-tree resolution.
    """
    reference = config_path.expanduser()
    if not reference.is_absolute():
        reference = Path.cwd() / reference
    physical_root = git_root.resolve()
    try:
        return reference.relative_to(physical_root)
    except ValueError:
        pass

    ancestor = reference.parent
    while True:
        if ancestor.resolve() == physical_root:
            return reference.relative_to(ancestor)
        if ancestor == ancestor.parent:
            break
        ancestor = ancestor.parent
    raise ValueError(f"{reference} is outside Git family {physical_root}")


def _parse_project_config_paths_from_orchestration(
    orchestration_rel: Path,
    content: str,
    project_names: Sequence[str],
    *,
    source_label: str,
) -> dict[str, Path]:
    """Read selected cmru.toml paths from one orchestration document."""
    try:
        orchestration = tomllib.loads(content)["orchestration"]
        entries = orchestration["project"]
    except (tomllib.TOMLDecodeError, KeyError, TypeError) as exc:
        raise RuntimeError(
            f"Invalid orchestration config at {source_label}: "
            "selected project config paths are unavailable"
        ) from exc

    result: dict[str, Path] = {}
    for name in project_names:
        try:
            entry = entries[name]
            config_value = entry["config"]
        except (KeyError, TypeError) as exc:
            raise RuntimeError(
                f"Invalid orchestration config at {source_label}: "
                f"project {name!r} has no config path"
            ) from exc
        if not isinstance(config_value, str) or not config_value.strip():
            raise RuntimeError(
                f"Invalid orchestration config at {source_label}: "
                f"project {name!r} config must be a non-empty relative path"
            )
        config_rel = Path(config_value)
        if (
            config_rel.is_absolute()
            or ".." in config_rel.parts
            or config_rel.name != PROJECT_CONFIG_FILENAME
        ):
            raise RuntimeError(
                f"Invalid orchestration config at {source_label}: "
                f"project {name!r} config must stay inside the family and end in "
                f"{PROJECT_CONFIG_FILENAME}"
            )
        result[name] = orchestration_rel.parent / config_rel
    return result


def _project_config_paths_at_snapshot(
    repo_root: Path,
    base: str,
    config_path: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: Sequence[str],
    *,
    source_mode: str | None = None,
) -> dict[str, Path]:
    """Resolve selected config paths from the exact release source snapshot."""
    try:
        config_rel = _config_reference_relative_to_git_root(config_path, repo_root)
    except ValueError:
        return _project_config_paths_from_loaded(repo_root, configs, project_names)

    resolved_config_rel, content = _resolve_git_file_at_commit(
        repo_root, base, config_rel,
        source_label=(
            f"{_snapshot_source_name(repo_root, base, source_mode=source_mode)} "
            f"({base}:{config_rel.as_posix()})"
        ),
    )
    if resolved_config_rel.name == PROJECT_CONFIG_FILENAME:
        if len(project_names) != 1:
            raise RuntimeError(
                f"{config_path}: a project config can select only one project"
            )
        return _resolve_project_config_paths_at_commit(
            repo_root, base, {project_names[0]: config_rel},
            source_label=(
                f"{_snapshot_source_name(repo_root, base, source_mode=source_mode)} ({base})"
            ),
        )
    if resolved_config_rel.name != ORCHESTRATION_CONFIG_FILENAME:
        raise RuntimeError(f"Unsupported CMRU config path in Git family: {config_path}")

    parsed_paths = _parse_project_config_paths_from_orchestration(
        resolved_config_rel, content, project_names,
        source_label=(
            f"{_snapshot_source_name(repo_root, base, source_mode=source_mode)} "
            f"({base}:{resolved_config_rel.as_posix()})"
        ),
    )
    return _resolve_project_config_paths_at_commit(
        repo_root, base, parsed_paths,
        source_label=(
            f"{_snapshot_source_name(repo_root, base, source_mode=source_mode)} ({base})"
        ),
    )


def _project_config_paths_in_candidate(
    source_git_root: Path,
    candidate_root: Path,
    config_path: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: Sequence[str],
) -> dict[str, Path]:
    """Resolve selected config paths from a committed retained candidate."""
    try:
        config_rel = _config_reference_relative_to_git_root(config_path, source_git_root)
    except ValueError:
        return _project_config_paths_from_loaded(source_git_root, configs, project_names)

    candidate_revision = run_local_git(
        candidate_root, "rev-parse", "--verify", "HEAD",
        capture_output=True, text=True, check=False,
    )
    if candidate_revision.returncode != 0:
        detail = (
            candidate_revision.stderr.strip() or candidate_revision.stdout.strip()
            or "no diagnostic output"
        )
        raise RuntimeError(f"Could not identify committed retained candidate: {detail}")
    candidate_sha = candidate_revision.stdout.strip()

    resolved_config_rel, content = _resolve_git_file_at_commit(
        candidate_root, candidate_sha, config_rel,
        source_label=f"retained candidate ({candidate_sha}:{config_rel.as_posix()})",
    )
    if resolved_config_rel.name == PROJECT_CONFIG_FILENAME:
        if len(project_names) != 1:
            raise RuntimeError(
                f"{config_path}: a project config can select only one project"
            )
        return _resolve_project_config_paths_at_commit(
            candidate_root, candidate_sha, {project_names[0]: config_rel},
            source_label=f"retained candidate ({candidate_sha})",
        )
    if resolved_config_rel.name != ORCHESTRATION_CONFIG_FILENAME:
        raise RuntimeError(f"Unsupported CMRU config path in Git family: {config_path}")
    parsed_paths = _parse_project_config_paths_from_orchestration(
        resolved_config_rel, content, project_names,
        source_label=(
            f"retained candidate ({candidate_sha}:{resolved_config_rel.as_posix()})"
        ),
    )
    return _resolve_project_config_paths_at_commit(
        candidate_root, candidate_sha, parsed_paths,
        source_label=f"retained candidate ({candidate_sha})",
    )


def _assert_resume_candidate_is_safe_to_replay(
    repo_root: Path,
    workspace: transaction.ReleaseWorkspace,
    project_names: Sequence[str],
    configs: Mapping[str, "ProjectConfig"],
    *,
    git_auth: GitHubGitAuth,
    release_policies: Mapping[str, tuple[str, bool]] | None = None,
    feature_source: bool = False,
) -> None:
    """Allow only safe pre-tag retries or results durable on the selected source."""
    scope = set(project_names)
    unknown_projects = sorted(scope - set(configs))
    if unknown_projects:
        raise UnsafeRecord(
            "retained release scope names unknown project(s): "
            + ", ".join(unknown_projects)
        )
    policies = {
        name: (
            getattr(configs[name], "prefix", None) or f"{name}-v",
            getattr(configs[name], "git_tag", True),
        )
        for name in project_names
    }
    if release_policies is not None:
        unknown_policies = sorted(set(release_policies) - scope)
        if unknown_policies:
            raise UnsafeRecord(
                "retained candidate release policy names project(s) outside the recorded "
                "scope: " + ", ".join(unknown_policies)
            )
        policies.update(release_policies)
    results = transaction.read_release_results(repo_root, workspace)
    unexpected_results = sorted(set(results) - scope)
    if unexpected_results:
        raise UnsafeRecord(
            "retained release result metadata names project(s) outside the recorded "
            "scope: " + ", ".join(unexpected_results)
        )

    pending_tagged = [
        name for name in project_names
        if name not in results and policies[name][1]
    ]
    has_tagged_results = any(
        name in configs and policies[name][1]
        for name in results
    )
    origin_tags: dict[str, str] | None = None
    if pending_tagged or has_tagged_results:
        origin_tags = _read_origin_tag_refs(
            repo_root, git_auth=git_auth,
            context="verify release tags before resuming a retained candidate",
        )

    if results:
        if feature_source:
            durable_tip = transaction.fetch_origin_branch(
                repo_root, workspace.branch, git_auth=git_auth,
            )
            local_candidate = _git(workspace.path, "rev-parse", "HEAD")
            candidate_is_durable = run_local_git(
                workspace.path, "merge-base", "--is-ancestor", durable_tip,
                local_candidate, capture_output=True, text=True, check=False,
            )
            if candidate_is_durable.returncode == 1:
                raise UnsafeRecord(
                    f"origin/{workspace.branch} is not an ancestor of the retained local "
                    "candidate; inspect the candidate ref before resuming"
                )
            if candidate_is_durable.returncode != 0:
                detail = (
                    candidate_is_durable.stderr.strip()
                    or candidate_is_durable.stdout.strip()
                    or "unknown Git error"
                )
                raise RuntimeError(f"cannot verify retained candidate ancestry: {detail}")
        else:
            durable_tip = transaction.fetch_origin_main(repo_root, git_auth=git_auth)
        tag_records = _tag_records_by_name(origin_tags or {})
        attempts = transaction.read_release_tag_attempts(repo_root, workspace) or {}
        for name, result_id in results.items():
            if policies[name][1]:
                prefix = policies[name][0]
                tag_name = result_id
                if not tag_name.startswith(prefix) or tag_name.endswith("-latest"):
                    raise UnsafeRecord(
                        f"retained release result for {name} is not a valid release tag: "
                        f"{result_id!r}"
                    )
                tag_record = tag_records.get(tag_name, {})
                result_commit = (
                    tag_record.get(f"refs/tags/{tag_name}^{{}}")
                    or tag_record.get(f"refs/tags/{tag_name}")
                )
                attempted_oid = attempts.get(f"refs/tags/{tag_name}")
                remote_oid = (origin_tags or {}).get(f"refs/tags/{tag_name}")
                if result_commit is None or remote_oid is None:
                    raise UnsafeRecord(
                        f"retained release result for {name} names {tag_name}, but origin "
                        "does not advertise that release tag; inspect the candidate and "
                        "published artifact before retrying"
                    )
                if attempted_oid is not None and remote_oid != attempted_oid:
                    raise UnsafeRecord(
                        f"origin release tag {tag_name} no longer matches CMRU's recorded "
                        "push attempt; inspect the candidate before retrying"
                    )
            else:
                if not result_id.startswith("source-"):
                    raise UnsafeRecord(
                        f"retained untagged release result for {name} is malformed"
                    )
                source_prefix = result_id.removeprefix("source-")
                if not re.fullmatch(r"[0-9a-f]{12,40}", source_prefix):
                    raise UnsafeRecord(
                        f"retained untagged release result for {name} is malformed"
                    )
                resolved = run_local_git(
                    repo_root, "rev-parse", "--verify", f"{source_prefix}^{{commit}}",
                    capture_output=True, text=True, check=False,
                )
                if resolved.returncode != 0:
                    raise RuntimeError(
                        f"cannot resolve retained source result for {name}: "
                        f"{resolved.stderr.strip() or resolved.stdout.strip() or 'unknown Git error'}"
                    )
                result_commit = resolved.stdout.strip()

            promoted = run_local_git(
                repo_root, "merge-base", "--is-ancestor", result_commit, durable_tip,
                capture_output=True, text=True, check=False,
            )
            durable_name = f"origin/{workspace.branch}" if feature_source else "origin/main"
            if promoted.returncode == 1:
                raise UnsafeRecord(
                    f"retained result for {name} is recorded, but its source commit "
                    f"is not in {durable_name}; publication or candidate persistence is incomplete, "
                    "so the candidate was kept for inspection"
                )
            if promoted.returncode != 0:
                raise RuntimeError(
                    f"cannot verify retained result for {name} against {durable_name}: "
                    f"{promoted.stderr.strip() or promoted.stdout.strip() or 'unknown Git error'}"
                )

    if not pending_tagged:
        return

    assert origin_tags is not None
    initial_tags = transaction.read_release_tag_snapshot(repo_root, workspace)
    tag_attempts = transaction.read_release_tag_attempts(repo_root, workspace) or {}
    absence_proofs = transaction.read_confirmed_absent_release_tag_attempts(
        repo_root, workspace,
    )
    local_tags = transaction.list_local_tag_refs(repo_root)
    completed_tag_names = {
        result_id for name, result_id in results.items()
        if policies[name][1]
    }

    for name in pending_tagged:
        prefix = policies[name][0]
        current_project_tags = {
            ref: oid for ref, oid in origin_tags.items()
            if _tag_ref_name(ref).startswith(prefix)
            and not _tag_ref_name(ref).endswith("-latest")
            and _tag_ref_name(ref) not in completed_tag_names
        }
        if initial_tags is not None:
            initial_project_tags = {
                ref: oid for ref, oid in initial_tags.items()
                if _tag_ref_name(ref).startswith(prefix)
                and not _tag_ref_name(ref).endswith("-latest")
                and _tag_ref_name(ref) not in completed_tag_names
            }
            if current_project_tags != initial_project_tags:
                raise UnsafeRecord(
                    f"origin release tags for {name} changed after this candidate was "
                    "created; refuse to replay it and inspect the candidate first"
                )

        attempted_refs = [
            ref for ref in tag_attempts
            if _tag_ref_name(ref).startswith(prefix)
            and not _tag_ref_name(ref).endswith("-latest")
            and _tag_ref_name(ref) not in completed_tag_names
        ]
        unresolved_attempts = [
            ref for ref in attempted_refs
            if (
                ref in local_tags
                or ref in origin_tags
                or absence_proofs.get(ref) != tag_attempts.get(ref)
            )
        ]
        if unresolved_attempts:
            names = ", ".join(sorted(_tag_ref_name(ref) for ref in unresolved_attempts))
            raise UnsafeRecord(
                f"CMRU attempted to push release tag(s) for {name} ({names}), but a tag "
                "is still present or CMRU has no exact record proving origin confirmed "
                "its absence after local removal. Refusing to replay this candidate; "
                "inspect the retained candidate and published artifact before manual "
                "recovery"
            )

        if initial_tags is None:
            head_result = run_local_git(
                workspace.path, "rev-parse", "--verify", "HEAD",
                capture_output=True, text=True, check=False,
            )
            if head_result.returncode != 0:
                raise RuntimeError(
                    "cannot identify retained candidate HEAD while checking legacy "
                    "release tags"
                )
            candidate_head = head_result.stdout.strip()
            tag_records = _tag_records_by_name(current_project_tags)
            for tag_name, records in tag_records.items():
                target = (
                    records.get(f"refs/tags/{tag_name}^{{}}")
                    or records.get(f"refs/tags/{tag_name}")
                )
                if target == candidate_head:
                    raise UnsafeRecord(
                        f"legacy retained candidate HEAD is tagged as {tag_name}, but no "
                        "pre-attempt tag snapshot proves whether this transaction pushed "
                        "it; inspect the candidate before retrying"
                    )


def _parse_project_git_tag_policy(
    content: str, project_name: str, source_label: str,
) -> bool:
    return _parse_project_release_policy(content, project_name, source_label)[1]


def _parse_project_release_policy(
    content: str, project_name: str, source_label: str,
) -> tuple[str, bool]:
    """Read the project tag prefix and tag policy from one project document."""
    try:
        project_document = tomllib.loads(content)["project"]
        project_id = project_document["id"]
        prefix = project_document["prefix"]
        git_tag = project_document["release"]["git_tag"]
    except (tomllib.TOMLDecodeError, KeyError, TypeError) as exc:
        raise RuntimeError(
            f"Invalid project config at {source_label}: "
            "project.id, project.prefix, and project.release.git_tag are required"
        ) from exc
    if project_id != project_name:
        raise RuntimeError(
            f"Invalid project config at {source_label}: project.id is {project_id!r}, "
            f"expected {project_name!r}"
        )
    if not isinstance(prefix, str) or not prefix.strip():
        raise RuntimeError(f"Invalid project config at {source_label}: project.prefix is required")
    if not isinstance(git_tag, bool):
        raise RuntimeError(
            f"Invalid project config at {source_label}: "
            "project.release.git_tag must be explicitly true or false"
        )
    return prefix.strip(), git_tag


def _project_release_policy_in_candidate(
    candidate_root: Path, project_name: str, project_config_rel: Path,
) -> tuple[str, bool]:
    """Read prefix and release.git_tag from one retained candidate config."""
    candidate_revision = run_local_git(
        candidate_root, "rev-parse", "--verify", "HEAD",
        capture_output=True, text=True, check=False,
    )
    if candidate_revision.returncode != 0:
        detail = (
            candidate_revision.stderr.strip() or candidate_revision.stdout.strip()
            or "no diagnostic output"
        )
        raise RuntimeError(f"Could not identify committed retained candidate: {detail}")
    candidate_sha = candidate_revision.stdout.strip()
    content = _read_git_path_at_commit(
        candidate_root, candidate_sha, project_config_rel,
        source_label=(
            f"retained candidate ({candidate_sha}:{project_config_rel.as_posix()})"
        ),
    )
    return _parse_project_release_policy(
        content, project_name,
        f"retained candidate ({candidate_sha}:{project_config_rel.as_posix()})",
    )


def _project_git_tag_policy_in_candidate(
    candidate_root: Path, project_name: str, project_config_rel: Path,
) -> bool:
    """Read release.git_tag from one project config in a retained worktree."""
    return _project_release_policy_in_candidate(
        candidate_root, project_name, project_config_rel,
    )[1]


def _best_effort_token(value_getter) -> str:
    """Read a (possibly lazy ``gh``) credential, or ``""`` when no login is available.

    Commands that need no credential (``status``, ``run``, a ``build`` whose steps
    do not use one) must work without a ``gh`` login, exactly as they did with an
    absent ``cmru.secret.toml``; a step that DOES need it then fails on its own
    ``required_env``/publish check.  The ``gh`` diagnostic is swallowed here.
    """
    import contextlib
    import io

    sink = io.StringIO()
    try:
        with contextlib.redirect_stderr(sink), contextlib.redirect_stdout(sink):
            return (value_getter() or "").strip()
    except SystemExit:
        return ""


def _credential_handoff(
    github_config: "GitHubConfig",
    configs: Mapping[str, "ProjectConfig"],
    project_names: Sequence[str],
    *,
    best_effort: bool = False,
) -> CredentialHandoff:
    """Collect the credentials this launcher already resolved, for the child.

    The values come from the loaded configuration (invocation-environment token
    first, else the root secret merged with the project overlay), i.e. from the
    caller's checkout on the host. They travel only over the child's private
    pipe; no secret file is ever written into the release worktree.

    ``best_effort`` (``cmru build``) hands over empty strings when a ``gh`` login
    is unavailable instead of failing the build.
    """
    if best_effort:
        return CredentialHandoff(
            root=_best_effort_token(lambda: github_config.token),
            projects={
                name: _best_effort_token(lambda n=name: configs[n].github_token)
                for name in project_names
            },
        )
    return CredentialHandoff(
        root=github_config.token or "",
        projects={name: configs[name].github_token or "" for name in project_names},
    )


def _consume_release_snapshot_handoff(
    repo_root: Path, handoff: str | None,
) -> str | None:
    """Validate the private family-launcher handoff for an exact commit."""
    if handoff is None:
        return None
    source_root, separator, base = handoff.rpartition(":")
    if (
        not separator
        or Path(source_root).resolve() != repo_root.resolve()
        or not transaction.COMMIT_ID_RE.fullmatch(base)
    ):
        raise RuntimeError("invalid CMRU preflighted origin/main snapshot handoff")
    result = run_local_git(
        repo_root, "cat-file", "-e", f"{base}^{{commit}}",
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"preflighted origin/main commit is unavailable: {detail}")
    return base


def _read_release_snapshot_handoff_from_pipe() -> str | None:
    """Read the private snapshot payload passed by a family-dispatch parent."""
    raw_fd = os.environ.pop(_RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV, None)
    if raw_fd is None:
        return None
    fd = None
    try:
        fd = int(raw_fd)
        if fd <= 2 or not stat.S_ISFIFO(os.fstat(fd).st_mode):
            raise ValueError("expected an inherited pipe descriptor")
        os.set_blocking(fd, False)
        payload = bytearray()
        while len(payload) <= 8192:
            chunk = os.read(fd, 8193 - len(payload))
            if not chunk:
                break
            payload.extend(chunk)
        if len(payload) > 8192:
            raise ValueError("snapshot handoff payload is too large")
        return payload.decode("utf-8")
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise RuntimeError(f"invalid internal release snapshot pipe: {exc}") from exc
    finally:
        if fd is not None and fd > 2:
            try:
                os.close(fd)
            except OSError:
                pass


def _configs_for_git_family(
    configs: Mapping[str, "ProjectConfig"],
    project_names: Sequence[str],
    git_root: Path,
) -> dict[str, "ProjectConfig"]:
    """Rebase the execution model for read-only/direct project verbs.

    ``load_config`` normally derives paths from the CMRU root.  When that root
    is above a repository, Git-facing helpers need the same projects expressed
    relative to the selected repository instead; command paths are rebased with
    them so direct verbs cannot accidentally run from the orchestration root.
    """
    result: dict[str, ProjectConfig] = {}
    selected_root = git_root.resolve()
    for name in project_names:
        project = configs[name]
        project_root = Path(getattr(project, "project_root", None) or "")
        if not project_root.is_absolute():
            project_root = selected_root / project_root
        project_root = project_root.resolve()
        try:
            relative = project_root.relative_to(selected_root)
        except ValueError as exc:
            raise UsageRefusal(
                f"{name}: project root {project_root} is outside selected Git root {selected_root}"
            ) from exc
        child_root = selected_root / relative
        rebased_steps: dict[str, list[Command]] = {}
        for step_name, commands in project.steps.items():
            rebased: list[Command] = []
            for command in commands:
                try:
                    command_relative = command.cwd.relative_to(project_root)
                except ValueError as exc:
                    raise UsageRefusal(
                        f"{name}: declared command cwd escapes project root: {command.cwd}"
                    ) from exc
                rebased.append(replace(command, cwd=child_root / command_relative))
            rebased_steps[step_name] = rebased
        cwd = relative.as_posix() if relative.parts else "."
        result[name] = lazy_replace(
            project,
            cwd=cwd,
            paths=[cwd],
            project_root=child_root,
            steps=rebased_steps,
        )
    return result


def _run_release_gates(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: List[str],
    *,
    candidate_sha: str | None = None,
    skip_gates: Optional[str] = None,
    release_version: Optional[str] = None,
) -> None:
    """Run every selected project's declared release gate before source promotion.

    ``skip_gates`` (the operator's recorded ``--skip-gates``) skips only the
    execution of ``run-tests``: a project that declares no gate is still refused,
    so the option never excuses a missing gate."""
    log_dir = repo_root / "logs"
    gate_commit = candidate_sha
    for name in project_names:
        project = configs[name]
        if not project.steps.get("run-tests"):
            raise RefusedBeforeChange(
                f"{name}: no release gate is declared ([project.{name}.steps.run-tests]); "
                "cmru refuses to tag or publish without a meaningful tester-unified gate"
            )
        if skip_gates:
            log_info(f"{name}: release gate skipped by operator (--skip-gates): {skip_gates}")
            continue
        if gate_commit is None:
            # Only a declared gate needs the commit identity; a missing gate is
            # a typed refusal that must not depend on a Git checkout.
            gate_commit = _git(repo_root, "rev-parse", "HEAD")
        log_info(f"{name}: running required release gate")
        protected_env = {"CMRU_RELEASE_GATE_COMMIT": gate_commit}
        if release_version is not None:
            protected_env["CMRU_RELEASE_GATE_VERSION"] = release_version
        run_project_step(
            project, "run-tests", repo_root, log_dir,
            protected_env=protected_env,
        )


def _check_release_tool_dependencies(
    scoped: Mapping[str, "ProjectConfig"],
    configs: Mapping[str, "ProjectConfig"],
    *,
    github_config: "GitHubConfig",
    allow_stale: bool,
) -> None:
    """Release-preflight tool-dependency verification (S15) -- the release refuses
    to ship a product whose vendored tool is stale or not what it claims to be.
    ``scoped`` is what THIS run will actually release; ``configs`` is the whole
    loaded estate, used only to resolve each dependency's PROVIDER project's tag
    ``prefix``. Raises :class:`cmru.version.ReleasePlanRefused` -- exactly like the
    tag-preflight beside it -- so a blocking finding is a typed, clean refusal
    before any project's prepare/gate cycle starts, never a mid-release
    failure. A project that declares nothing is a silent no-op: zero network calls."""
    from cmru.tool_deps import is_blocking, render_status, verify_project
    from cmru.version import ReleasePlanRefused

    blocking: List[str] = []
    for name, project in scoped.items():
        for status in verify_project(
            owner=github_config.owner, repo=github_config.repo, project=project, projects=configs,
        ):
            log_info(f"tool-deps: {render_status(status)}")
            if is_blocking(status, allow_stale=allow_stale):
                blocking.append(render_status(status))
    if blocking:
        raise ReleasePlanRefused(
            "tool dependency preflight refused release (S15) -- "
            + " | ".join(line.replace("\n", "; ") for line in blocking)
            + ". Pass --allow-stale-tool-deps to proceed despite a stale (behind-latest) pin "
              "only; there is no override for an integrity or authenticity failure. Run "
              "`cmru tool-deps --refresh <provider-project>` to re-vendor deliberately."
        )


def _worktree_changed_paths(repo_root: Path, *, paths: Optional[List[str]] = None) -> List[str]:
    """Return every non-ignored changed path (tracked diff + staged + untracked),
    optionally scoped to ``paths`` — otherwise repo-wide."""
    scope = list(paths) if paths else []
    commands = (
        ("diff", "--name-only"),
        ("diff", "--cached", "--name-only"),
        ("ls-files", "--others", "--exclude-standard"),
    )
    changed: list[str] = []
    for command in commands:
        args = (*command, "--", *scope) if scope else command
        out = _git(repo_root, *args)
        changed.extend(line for line in out.splitlines() if line)
    return list(dict.fromkeys(changed))


def _dirty_tracked_outside_projects(
    repo_root: Path, ordered: Mapping[str, "ProjectConfig"], names: Iterable[str],
) -> List[str]:
    """Dirty TRACKED paths in the Git family that lie outside every selected project dir.

    ``_uncommitted_release_paths`` only looks inside each project's own directory,
    but a HEAD build snapshot also omits uncommitted edits to shared code
    (``libraries/``, ``tester-base/``, the root config).  Untracked files are not
    listed: they are noise here and cannot alter a tracked-file build input.
    """
    roots: list[str] = []
    for name in names:
        project_root = getattr(ordered.get(name), "project_root", None)
        if project_root is None:
            continue
        try:
            relative = Path(project_root).resolve().relative_to(repo_root.resolve())
        except ValueError:
            continue
        roots.append(relative.as_posix() if relative.parts else ".")
    changed: list[str] = []
    try:
        for command in (("diff", "--name-only"), ("diff", "--cached", "--name-only")):
            changed.extend(line for line in _git(repo_root, *command).splitlines() if line)
    except (RuntimeError, OSError):
        return []  # an advisory warning must never fail the build
    return [
        path for path in dict.fromkeys(changed)
        if not any(root == "." or path == root or path.startswith(root + "/") for root in roots)
    ]


def _report_main_divergence(
    divergence: "transaction.MainDivergence", *, label: str, verb: str, base: str,
    source_mode: str = "origin-main",
) -> None:
    """Warn about a caller ref's divergence from origin/main; NEVER refuse (KI-238).

    Origin-main mode keeps the historical warning, because the fetched snapshot
    deliberately omits local commits. Head mode says that the checked-out commit
    (and therefore the release branch) includes local commits; local content
    being behind origin is the case that can make the post-release merge conflict.
    The shared helper also remains truthful for `build`:
      - uncomparable ref      -> says so, and says the operation proceeds anyway
      - ahead, paths touched  -> names up to 10 files and says they are OMITTED
      - ahead, none touched   -> says so only when the path question was ANSWERED
      - ahead, undetermined   -> says the impact could not be determined
      - behind, origin-main   -> says so (harmless; the snapshot is origin/main)
      - behind, head          -> warns that the post-release merge may conflict
    """
    snapshot = (
        f"checked-out commit {base[:12]}"
        if source_mode == "head"
        else f"fetched origin/main {base[:12]}"
    )
    if divergence.error:
        log_warn(
            f"Could not compare {label} with origin/main ({divergence.error}); "
            f"{verb} uses {snapshot} regardless."
        )
    elif divergence.ahead:
        count = f"{label} is {divergence.ahead} commit(s) ahead of origin/main"
        if source_mode == "head":
            log_info(
                f"{count}; this head release includes those local commits and the "
                f"release branch will carry them."
            )
        elif divergence.touched:
            touched = list(divergence.touched)
            shown = ", ".join(touched[:10]) + (
                f" (+{len(touched) - 10} more)" if len(touched) > 10 else ""
            )
            log_warn(
                f"{count} and those commits touch {shown}; {verb} uses {snapshot} and "
                "therefore OMITS them. Push them first if they belong in this release."
            )
        elif divergence.touched is None:
            log_warn(
                f"{count}; whether those commits touch a released project could not be "
                f"determined, and {verb} uses {snapshot} regardless."
            )
        else:
            log_warn(
                f"{count}; those commits touch no released project, and {verb} uses "
                f"{snapshot}."
            )
    if divergence.behind:
        if source_mode == "head":
            log_warn(
                f"{label} is {divergence.behind} commit(s) behind origin/main; this head "
                "release omits origin's newer commits, so merging it back into origin/main "
                "may conflict."
            )
        else:
            log_warn(
                f"{label} is {divergence.behind} commit(s) behind origin/main; {verb} uses "
                f"{snapshot}."
            )


def _project_relative_roots(
    repo_root: Path, ordered: Mapping[str, "ProjectConfig"], names: Iterable[str],
) -> List[str]:
    """Repo-root relative roots of the named projects, for path-scoped git queries.

    KI-238: the ahead-of-origin check names files when the ahead commits touch
    a project being released. A project whose root cannot be expressed below
    the selected Git root contributes nothing rather than aborting the message.
    """
    roots: List[str] = []
    for name in names:
        project = ordered.get(name)
        project_root = getattr(project, "project_root", None) if project is not None else None
        if project_root is None:
            continue
        project_root = Path(project_root)
        if not project_root.is_absolute():
            # Mirrors _uncommitted_release_paths: a relative project_root is
            # relative to the Git root, not to whatever cwd this process has.
            project_root = repo_root / project_root
        try:
            relative = project_root.resolve().relative_to(repo_root.resolve())
        except (ValueError, OSError):
            # OSError covers a symlink loop or an inaccessible directory. This
            # is an advisory helper running before the report: it must never
            # abort a release, so an unresolvable root simply contributes none.
            continue
        roots.append(relative.as_posix() if relative.parts else ".")
    return roots


def _uncommitted_release_paths(
    repo_root: Path, ordered: Mapping[str, "ProjectConfig"], names: Iterable[str],
) -> dict[str, List[str]]:
    """Map project name -> its uncommitted (tracked/staged/untracked) file paths,
    for every named project that currently has any. Empty when the scope is clean.

    This runs in the CALLER's own checkout, before an isolated worktree is even
    created — origin/main is the only release source, so local uncommitted work
    would otherwise be silently left out with no signal (see the note in
    ``main()``'s release verb handler)."""
    dirty: dict[str, List[str]] = {}
    for name in names:
        project = ordered.get(name)
        if project is None:
            continue
        project_root = getattr(project, "project_root", None)
        if project_root is None:
            continue
        project_root = Path(project_root)
        if not project_root.is_absolute():
            project_root = repo_root / project_root
        try:
            relative_root = project_root.resolve().relative_to(repo_root.resolve())
        except ValueError as exc:
            raise UsageRefusal(
                f"{name}: project root {project_root} is outside selected Git root {repo_root}"
            ) from exc
        paths = [relative_root.as_posix() if relative_root.parts else "."]
        changed = _worktree_changed_paths(repo_root, paths=paths)
        if changed:
            dirty[name] = changed
    return dirty


def _is_declared_generated(path: str, declared: List[str]) -> bool:
    return any(path == item or path.startswith(item.rstrip("/") + "/") for item in declared)


RELEASE_CANDIDATE_TRAILER = "Cmru-Release-Candidate"


def _commit_prepared_generated(
    repo_root: Path, project: "ProjectConfig", candidate_label: str | None = None,
) -> bool:
    """Commit only a prepare step's declared generated outputs, or fail closed.

    Generated source is part of the release input, never a side effect to sweep
    into a post-publish commit.  This deliberately checks the entire worktree so
    a prepare script cannot hide an unrelated mutation behind one allowlisted file.
    The commit carries a ``Cmru-Release-Candidate: <tag>`` trailer (REL-08) so the
    release-inputs commit is recognisably candidate-only history, never something
    to merge into main by hand.
    """
    cwd = _project_working_directory(project)
    declared_outputs = [*project.commit_generated]
    changelog = getattr(project, "changelog", None)
    if changelog:
        declared_outputs.append(changelog)
    declared = [f"{cwd}/{path}" for path in declared_outputs]
    changed = _worktree_changed_paths(repo_root)
    if not changed:
        return False
    unexpected = [path for path in changed if not _is_declared_generated(path, declared)]
    if unexpected:
        raise RefusedBeforeChange(
            f"{project.name}: prepare changed undeclared paths: {', '.join(unexpected)}; "
            "declare mechanical outputs in project.<name>.release.commit_generated"
        )
    subprocess.run(["git", "add", "-A", "--", *changed], cwd=repo_root, check=True)
    message = f"chore({project.name}): prepare release inputs"
    if candidate_label:
        message += f"\n\n{RELEASE_CANDIDATE_TRAILER}: {candidate_label}"
    run_local_git(repo_root, "commit", "-m", message, check=True)
    log_info(f"{project.name}: committed prepared release inputs")
    return True


_RELEASE_BODY_HANDLERS = frozenset({"wheel-publish", "tarball-publish", "oci-image-release"})
_OCI_RELEASE_HANDLER = "oci-image-release"


def _release_body_handler_argv(project) -> tuple[str, ...] | None:
    """The first CMRU release-body handler in the push step, as ``(handler, *options)``.

    ``oci-image-release`` owns the whole GitHub Release body and replaces
    whatever an earlier body handler wrote, so it cannot share a push step with
    another body handler (nor repeat): that is refused before any side effect.
    """
    step = (getattr(project, "runner_steps", None) or {}).get("push")
    found: list[tuple[str, ...]] = []
    for command in getattr(step, "commands", ()):
        argv = command.get("argv", ()) if isinstance(command, dict) else ()
        if len(argv) >= 3 and [str(item) for item in argv[:2]] == ["cmru", "handler"]:
            if str(argv[2]) in _RELEASE_BODY_HANDLERS:
                found.append(tuple(str(item) for item in argv[2:]))
    if any(item[0] == _OCI_RELEASE_HANDLER for item in found) and len(found) > 1:
        raise RefusedBeforeChange(
            f"{getattr(project, 'name', 'project')}: `{_OCI_RELEASE_HANDLER}` writes the whole "
            "GitHub Release body, so its push step cannot also run another CMRU "
            "release-body handler (wheel-publish, tarball-publish or a second "
            f"{_OCI_RELEASE_HANDLER}): the later one would overwrite the earlier body"
        )
    return found[0] if found else None


def _has_cmru_github_release_body(project) -> bool:
    """Whether the declared push step uses a CMRU handler that publishes notes."""
    return _release_body_handler_argv(project) is not None


_OCI_RELEASE_OPTIONS = ("--prefix", "--image", "--cwd")


def _parse_oci_release_options(options: Sequence[str]) -> dict[str, str]:
    """Strictly parse the three options of ``oci-image-release``; ``ValueError`` if malformed.

    Exactly one each of ``--prefix``, ``--image`` and ``--cwd`` (``--flag V`` or
    ``--flag=V``), non-empty, and nothing else: an unknown flag, a stray
    positional, a duplicate, a missing value or a missing option is refused.
    """
    found: dict[str, str] = {}
    index = 0
    while index < len(options):
        token = options[index]
        flag, equals, inline = token.partition("=")
        if flag not in _OCI_RELEASE_OPTIONS:
            raise ValueError(
                f"unexpected argument {token!r}; the only options are "
                f"{', '.join(_OCI_RELEASE_OPTIONS)}"
            )
        if flag in found:
            raise ValueError(f"{flag} is given more than once")
        if equals:
            value = inline
            index += 1
        else:
            if index + 1 >= len(options):
                raise ValueError(f"{flag} has no value")
            value = options[index + 1]
            index += 2
        if not value:
            raise ValueError(f"{flag} has an empty value")
        if value.startswith("-"):
            raise ValueError(f"{flag} value {value!r} looks like an option, not a value")
        found[flag] = value
    missing = [flag for flag in _OCI_RELEASE_OPTIONS if flag not in found]
    if missing:
        raise ValueError(f"missing required option(s): {', '.join(missing)}")
    return found


def _project_release_prefix(project) -> str:
    """The project's release prefix without ``-v`` (``<prefix>-v<version>`` is its tag)."""
    return (getattr(project, "prefix", None) or f"{project.name}-v").removesuffix("-v")


def _validated_oci_release_image(project, repo_root: Path) -> str | None:
    """Validate a configured ``oci-image-release`` command; return its ``--image``.

    ``None`` when the project's push step has no such command. EVERY check is made
    from CMRU's declared config and the candidate worktree, before any prepare
    step, gate, tag, image push or other release side effect; ``cmru release
    --dry-run`` calls this same function, so a preview refuses exactly what the
    release would. A violation raises ``RefusedBeforeChange``:

    * the body-handler conflict rule (one release-body handler per push step);
    * the project is tagged (the protected release identity exists only then);
    * exactly one well-formed ``--prefix``/``--image``/``--cwd`` and nothing else;
    * ``--prefix`` is the project's release prefix without ``-v``;
    * ``--image`` is a repository reference without a tag or digest;
    * the step appends no runner arguments (``bake_set_*``/``no_cache_env`` add
      tokens to every command's argv, which would corrupt this one's);
    * the command is the LAST of the push step (it publishes externally visible
      metadata, so it must follow the image push and nothing may follow it);
    * ``--cwd`` (relative, resolved from the command's declared ``cwd`` within
      the project root derived from the candidate) is the project root that holds
      the declared changelog.
    """
    from cmru.changelog import _validate_changelog_path
    from cmru.release import validate_oci_image_repository
    from cmru.runner import resolve_path

    argv = _release_body_handler_argv(project)
    if argv is None or argv[0] != _OCI_RELEASE_HANDLER:
        return None
    name = getattr(project, "name", "project")

    def refuse(detail: str) -> NoReturn:
        raise RefusedBeforeChange(f"{name}: `{_OCI_RELEASE_HANDLER}`: {detail}")

    if not getattr(project, "git_tag", True):
        refuse(
            "the project has no git tag (release.git_tag = false), so there is no "
            "protected release tag or commit for it to publish against"
        )
    try:
        options = _parse_oci_release_options(argv[1:])
    except ValueError as exc:
        refuse(str(exc))
    expected_prefix = _project_release_prefix(project)
    if options["--prefix"] != expected_prefix:
        refuse(
            f"--prefix {options['--prefix']!r} must be this project's release prefix "
            f"without -v, {expected_prefix!r}"
        )
    try:
        image = validate_oci_image_repository(options["--image"])
    except ValueError as exc:
        refuse(str(exc))

    step = (getattr(project, "runner_steps", None) or {}).get("push")
    if getattr(step, "no_cache_env", None) or (
        getattr(step, "bake_set_prefix", None) and getattr(step, "bake_set_vars", None)
    ):
        refuse(
            "the push step declares bake_set_prefix/bake_set_vars or no_cache_env, which "
            "make the runner append arguments to every command in the step and would "
            "corrupt this command's argv after the image was pushed"
        )

    commands = _push_commands(project)
    position = next(
        index for index, command in enumerate(commands)
        if _command_handler(command) == _OCI_RELEASE_HANDLER
    )
    if position != len(commands) - 1:
        following = commands[position + 1]
        refuse(
            "it publishes externally visible release metadata, so it must be the LAST "
            f"command of the push step, after the image push; "
            f"{len(commands) - 1 - position} command(s) follow it, starting with "
            f"{following.get('label', 'an unlabelled command') if isinstance(following, dict) else following!r}"
        )

    command = commands[position]
    raw_cwd = command.get("cwd") if isinstance(command, dict) else None
    if not isinstance(raw_cwd, str) or not raw_cwd.strip():
        refuse("the command declares no working directory (cwd)")
    if Path(raw_cwd).is_absolute() or Path(options["--cwd"]).is_absolute():
        refuse(
            "the command's cwd and --cwd must be relative: an absolute path would bake a "
            "candidate-specific location into the project configuration"
        )
    project_root = resolve_cwd(repo_root, _project_working_directory(project)).resolve()
    target = (resolve_path(project_root, raw_cwd) / options["--cwd"]).resolve()
    if target != project_root:
        refuse(
            f"--cwd {options['--cwd']!r}, resolved from the command's cwd {raw_cwd!r}, is "
            f"not the project root {_project_working_directory(project)!r} that holds the "
            "changelog; use --cwd . with cwd = \".\""
        )
    if getattr(project, "changelog", None):
        # ``--cwd`` is the project root (checked above) and this refuses, with its own
        # typed error, a changelog that escapes that root, so the declared changelog is
        # inside ``--cwd`` by construction; a separate containment test could not fail.
        _validate_changelog_path(project, repo_root)
    return image


def _validate_release_body_handlers(
    repo_root: Path, configs: Mapping[str, "ProjectConfig"], names: Sequence[str],
) -> None:
    """Validate every named project's release-body handlers before ANY of them is released."""
    for name in names:
        _validated_oci_release_image(configs[name], repo_root)


def _push_commands(project) -> list:
    """The command tables of the project's declared ``push`` step (possibly empty)."""
    step = (getattr(project, "runner_steps", None) or {}).get("push")
    return list(getattr(step, "commands", ()))


def _command_handler(command) -> str | None:
    """The CMRU handler a ``cmru handler <name> ...`` command table runs, else ``None``."""
    argv = command.get("argv", ()) if isinstance(command, dict) else ()
    if len(argv) >= 3 and [str(item) for item in argv[:2]] == ["cmru", "handler"]:
        return str(argv[2])
    return None


def _fold_pending_release_notes(repo_root: Path, project, version: str) -> bool:
    """Fold pending notes into the generated section before the release gate."""
    from cmru.changelog import _validate_changelog_path, fold_unreleased_notes
    from cmru.release_notes import ReleaseNotesError

    path = _validate_changelog_path(project, repo_root)
    try:
        updated = fold_unreleased_notes(path.read_text(encoding="utf-8"), version)
    except ReleaseNotesError as exc:
        raise RefusedBeforeChange(f"{project.name}: release notes: {exc}") from exc
    if updated is None:
        return False
    path.write_text(updated, encoding="utf-8")
    log_info(
        f"{project.name}: folded [Unreleased] notes into [{version}] in the release candidate"
    )
    return True


def _pending_release_notes_or_refuse(repo_root: Path, project, **plan):
    """Resolve the pending release's curated section or refuse before any side effect."""
    from cmru.changelog import pending_release_notes
    from cmru.release_notes import ReleaseNotesError

    try:
        return pending_release_notes(repo_root, project, **plan)
    except ReleaseNotesError as exc:
        raise RefusedBeforeChange(f"{project.name}: release notes: {exc}") from exc


def _preview_release_bodies(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: List[str],
    *,
    no_build: bool = False,
    **plan,
) -> None:
    """Preview tagged changelog notes and any GitHub Release body (dry-run).

    Uses the SAME builder as the publisher. The changelog section is generated
    exactly as the real prepare phase would and then restored, so the disposable
    candidate is unchanged. Only the artifact file name and its SHA256 are unknown
    before a build; they appear as marked placeholders.
    """
    from cmru.changelog import _validate_changelog_path, generate_release_changelog
    from cmru.release import build_oci_image_release_body, build_release_body
    from cmru.release_notes import ARTIFACT_PLACEHOLDER, SHA256_PLACEHOLDER

    # The release plan knows every project in the Git family, including scopes
    # that are not selected for this particular release. Changelog headings,
    # notes and tags must interpret scoped Conventional Commits the same way.
    plan = {
        **plan,
        "known_projects": configs,
        "known_project_names": _known_project_scope_names(configs),
    }

    for name in project_names:
        project = configs[name]
        # The SAME validator the release preparation runs, before anything else
        # (even for a project this preview would otherwise skip), so a dry run
        # refuses exactly what the release would refuse, before any change.
        oci_image = _validated_oci_release_image(project, repo_root)
        if getattr(project, "record_step", "") and not no_build:
            from cmru.runner import render_step_plan
            log_info(
                f"[DRY RUN] {name}: record step {project.record_step!r} would run after the "
                "build and before push (not run in a dry run: it needs the built artifacts); "
                "it must write exactly record.json and release-body.md (max "
                f"{record_step.RECORD_BODY_MAX_BYTES} bytes) to CMRU_RECORD_OUT:"
            )
            for line in render_step_plan(
                project.runner_steps[project.record_step],
                resolve_cwd(repo_root, _project_working_directory(project)),
            ):
                log_info(f"[DRY RUN] {name}:{project.record_step}: {line}")
        if not getattr(project, "changelog", None) or not getattr(project, "git_tag", True):
            continue
        handler_argv = _release_body_handler_argv(project)
        has_release_body = handler_argv is not None
        path = _validate_changelog_path(project, repo_root)
        original = path.read_bytes() if path.exists() else None
        try:
            generate_release_changelog(repo_root, project, **plan)
            notes = _pending_release_notes_or_refuse(repo_root, project, **plan)
            _fold_pending_release_notes(repo_root, project, notes.version)
            notes = _pending_release_notes_or_refuse(repo_root, project, **plan)
        finally:
            if original is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(original)
        prefix = _project_release_prefix(project)
        if no_build or not has_release_body:
            reason = (
                "--no-build skips publication" if no_build else
                "its push step has no CMRU GitHub Release-body handler"
            )
            log_info(
                f"[DRY RUN] {name}: candidate tag {prefix}-v{notes.version} will include "
                f"this changelog section; {reason}, so no GitHub Release body is published:"
            )
            print("----- begin release notes section -----")
            print(notes.text)
            print("----- end release notes section -----")
            continue
        if oci_image is not None:
            image = oci_image
            try:
                body = build_oci_image_release_body(image, notes.version, release_notes=notes)
            except ValueError as exc:
                raise RefusedBeforeChange(f"{name}: {_OCI_RELEASE_HANDLER}: {exc}") from exc
            log_info(
                f"[DRY RUN] {name}: GitHub Release body for {prefix}-v{notes.version} "
                f"(image {image}:{notes.version}, published by `{_OCI_RELEASE_HANDLER}` after "
                f"the image push; curated section from {project.changelog}; pending notes, when "
                "present, are folded into this version section in the candidate before its gate "
                "and tag):"
            )
            print("----- begin release body -----")
            print(_with_rigor_preview(project, body))
            print("----- end release body -----")
            continue
        body = build_release_body(
            prefix, notes.version, artifact_name=ARTIFACT_PLACEHOLDER,
            sha256=SHA256_PLACEHOLDER, release_notes=notes,
        )
        log_info(
            f"[DRY RUN] {name}: GitHub Release body for {prefix}-v{notes.version} "
            f"(curated section from {project.changelog}; pending notes, when present, "
            "are folded into this version section in the candidate before its gate and tag; "
            "the artifact name and SHA256 are placeholders until the build; a --notes-env "
            "text replaces only the opening line):"
        )
        print("----- begin release body -----")
        print(_with_rigor_preview(project, body))
        print("----- end release body -----")


def _with_rigor_preview(project: "ProjectConfig", body: str) -> str:
    """The dry-run body with the ``## Rigor at publication`` appendix (C-2).

    The record step is not run in a dry run, so the appendix is shown as its
    heading plus a marked placeholder; a project without a record step is unchanged.
    """
    step = getattr(project, "record_step", "")
    if not step:
        return body
    from cmru.rigor_publish import dry_run_appendix

    return f"{body}\n\n{dry_run_appendix(step)}"


def _prepare_release_projects(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: List[str],
    *,
    minor: bool = False,
    major: bool = False,
    set_version: Optional[str] = None,
    prepared_project_names: Sequence[str] = (),
) -> None:
    """Prepare declared inputs, folding pending notes into every tagged candidate."""
    from cmru.changelog import generate_release_changelog, pending_release_tag

    log_dir = repo_root / "logs"
    for name in project_names:
        project = configs[name]
        # Refuse an invalid release-body handler (conflict, config, order, root)
        # before the project's `prepare` step or any other side effect.
        _validated_oci_release_image(project, repo_root)
        if "prepare" in project.steps and name not in prepared_project_names:
            log_info(f"{name}: preparing release inputs")
            run_project_step(project, "prepare", repo_root, log_dir)
        changelog = getattr(project, "changelog", None)
        if changelog:
            log_info(f"{name}: generating release history")
            changed = generate_release_changelog(
                repo_root, project, minor=minor, major=major, set_version=set_version,
                known_projects=configs,
                known_project_names=_known_project_scope_names(configs),
            )
            if changed:
                log_info(f"{name}: updated {changelog}")
        notes = None
        if changelog and getattr(project, "git_tag", True):
            # Validate the exact version section before committing any generated
            # inputs. A supported CMRU GitHub publisher reads only this section
            # from the eventual tag, never the mutable [Unreleased] source.
            notes = _pending_release_notes_or_refuse(
                repo_root, project, minor=minor, major=major, set_version=set_version,
                known_projects=configs,
                known_project_names=_known_project_scope_names(configs),
            )
            _fold_pending_release_notes(repo_root, project, notes.version)
            notes = _pending_release_notes_or_refuse(
                repo_root, project, minor=minor, major=major, set_version=set_version,
                known_projects=configs,
                known_project_names=_known_project_scope_names(configs),
            )
            if not _has_cmru_github_release_body(project):
                log_info(
                    f"{name}: pending notes are in the tagged changelog; its push step "
                    "does not publish a CMRU GitHub Release body"
                )
        if "prepare" in project.steps or changelog:
            candidate_label = project.name
            if getattr(project, "git_tag", True):
                try:
                    candidate_label = pending_release_tag(
                        repo_root, project, minor=minor, major=major,
                        set_version=set_version, known_projects=configs,
                        known_project_names=_known_project_scope_names(configs),
                    ) or project.name
                except RuntimeError:
                    pass  # the trailer is provenance only; fall back to the name
            _commit_prepared_generated(repo_root, project, candidate_label)
        if notes is not None:
            if _has_cmru_github_release_body(project):
                log_info(
                    f"{name}: the release body will end with the [{notes.version}] "
                    f"section of {changelog}"
                )
            else:
                log_info(
                    f"{name}: the tagged changelog will include the [{notes.version}] "
                    f"section of {changelog}; no GitHub Release body is configured"
                )


def _prepare_dry_run_external_versions(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: List[str],
    *,
    github_config: "GitHubConfig",
    env_config: "ReleaseEnvConfig",
) -> None:
    """Populate disposable external-version inputs before a dry-run plan.

    ``external:VAR`` is intentionally derived by the project's declared
    ``prepare`` step. A dry run must therefore execute that narrow preparation
    in its isolated transaction before asking the version planner what the
    release would do; otherwise PWMCP's resolver cannot expose the version it
    just discovered. No gate, tag, build, push, or promotion is performed.
    """
    log_dir = repo_root / "logs"
    for name in project_names:
        project = configs[name]
        if not _version_strategy(project).startswith("external:"):
            continue
        if "prepare" not in (project.steps or {}):
            continue
        apply_project_release_env(github_config, env_config, project)
        log_info(f"{name}: preparing external version inputs for dry-run")
        run_project_step(project, "prepare", repo_root, log_dir)
        _commit_prepared_generated(repo_root, project)


def _prepare_real_external_version_inputs(
    repo_root: Path,
    configs: Mapping[str, "ProjectConfig"],
    project_names: Sequence[str],
    *,
    github_config: "GitHubConfig",
    env_config: "ReleaseEnvConfig",
) -> List[str]:
    """Run external-version preparation before its exact tag preflight.

    The D-001 plan records ``None`` for an external version before this step.
    Keep the generated files uncommitted here: the normal preparation phase
    still validates the changelog and commits declared outputs after the tag
    preflight succeeds. Its caller passes the returned names so each prepare
    command runs exactly once.
    """
    log_dir = repo_root / "logs"
    prepared: List[str] = []
    for name in project_names:
        project = configs[name]
        if not getattr(project, "git_tag", True):
            continue
        if not _version_strategy(project).startswith("external:"):
            continue
        if "prepare" not in (project.steps or {}):
            continue
        apply_project_release_env(github_config, env_config, project)
        log_info(f"{name}: preparing external version inputs")
        run_project_step(project, "prepare", repo_root, log_dir)
        prepared.append(name)
    return prepared


def _config_hint(repo_root: Path) -> str:
    """Return an explicit config argument for commands printed to operators."""
    for filename in (PROJECT_CONFIG_FILENAME, ORCHESTRATION_CONFIG_FILENAME):
        candidate = repo_root / filename
        if candidate.exists():
            return f" --config {shlex.quote(str(candidate))}"
    return ""


def _current_git_root() -> Path:
    """Resolve the current repository root through the shared Git API."""

    return transaction._shared_worktree().discover_git_root(Path.cwd())[0]


def _gate_snapshots(args, runtime) -> None:
    """List retained release-gate snapshots; ``--remove`` deletes the removable ones and
    drops the ``stale-record`` ones (directory and Git registration both gone).

    Removal is judged from fresh facts per snapshot (``gate_snapshot``): a live or
    unprovable lease, an unobservable source, or a mismatched record keeps the
    snapshot, so the verb is safe to repeat and never touches an active gate.
    """
    from cmru import gate_snapshot

    shared = transaction._shared_worktree()
    try:
        repo_root = _current_git_root()
    except shared.WorkspaceError as exc:
        _usage_error(
            "cmru gate-snapshots must run inside the repository whose gate "
            f"snapshots you want to manage: {exc}"
        )
    try:
        reports = gate_snapshot.inspect_gate_snapshots(
            repo_root, include_current=args.include_current,
        )
    except RuntimeError as exc:
        log_error(f"cannot inspect gate snapshots: {exc}")
        sys.exit(exit_codes.FAILURE)
    if args.json:
        runtime.output.primary([
            {
                "branch": item.record.branch,
                "path": str(item.record.worktree_path),
                "source": str(item.record.source_git_root),
                "status": item.status,
                "reason": item.reason,
            }
            for item in reports
        ])
    elif not reports:
        log_info("No retained CMRU gate snapshots.")
    for item in reports if not args.json else ():
        print(
            f"{item.status}: {item.record.branch}\n  path: {item.record.worktree_path}\n"
            f"  source: {item.record.source_git_root}\n  reason: {item.reason}"
        )
    if not args.remove:
        return
    failures = 0
    for item in reports:
        if item.status not in (gate_snapshot.REMOVABLE, gate_snapshot.STALE_RECORD):
            continue
        path = item.record.worktree_path
        if args.dry_run:
            what = ("drop the stale record of gate snapshot"
                    if item.status == gate_snapshot.STALE_RECORD else "remove gate snapshot")
            log_info(f"[DRY RUN] Would {what} {path}")
            continue
        try:
            gate_snapshot.remove_gate_snapshot(
                item.record.record_path, executor_git_root=repo_root,
                include_current=args.include_current,
            )
        except RuntimeError as exc:
            failures += 1
            log_error(f"could not remove gate snapshot {path}: {exc}")
        else:
            log_info(f"Removed gate snapshot {path}")
    if failures:
        sys.exit(exit_codes.FAILURE)


def _dispatch(args, runtime):
    """Run a root CMRU command from cli-extended's parsed grammar."""
    import sys as _sys

    verb = args.verb
    rest = list(runtime.command_argv)
    # The library's common controls are absent or None unless given; every
    # verb body below reads plain booleans.
    args.dry_run = bool(getattr(args, "dry_run", False))
    args.yes = bool(getattr(args, "yes", False))
    if verb == "run":
        _orchestrate(args)

    elif verb == "worktrees":
        vargs = args
        shared = transaction._shared_worktree()
        try:
            repo_root = _current_git_root()
        except shared.WorkspaceError as exc:
            _usage_error(
                "cmru worktrees must run inside the repository whose worktrees "
                f"you want to inspect: {exc}"
            )
        workspaces = transaction.list_cmru_workspaces(repo_root)
        release_scopes = {}
        for workspace in workspaces:
            if transaction.workspace_purpose(workspace.branch) != "release":
                continue
            try:
                scope = transaction.read_release_scope_for_workspace(repo_root, workspace)
            except RuntimeError:
                release_scopes[workspace.branch] = (None, "unreadable")
            else:
                release_scopes[workspace.branch] = (
                    scope, "recorded" if scope is not None else "missing",
                )
        if vargs.json:
            records = []
            for workspace in workspaces:
                record = {
                    "purpose": transaction.workspace_purpose(workspace.branch),
                    "branch": workspace.branch,
                    "path": str(workspace.path),
                    "source_commit": workspace.base or None,
                    "prunable": workspace.is_prunable,
                }
                if record["purpose"] == "release":
                    scope, state = release_scopes[workspace.branch]
                    record["project_scope"] = scope
                    record["project_scope_state"] = state
                records.append(record)
            runtime.output.primary(records)
        elif not workspaces:
            log_info("No retained CMRU build or release worktrees.")
        else:
            config_hint = _config_hint(repo_root)
            for workspace in workspaces:
                purpose = transaction.workspace_purpose(workspace.branch)
                source = workspace.base[:12] if workspace.base else "unknown"
                print(f"{purpose}: {workspace.branch}\n  path: {workspace.path}\n  source: {source}")
                if purpose == "release":
                    scope, state = release_scopes[workspace.branch]
                    if state == "recorded":
                        print(f"  project scope: {', '.join(scope)}")
                    else:
                        print(f"  project scope: {state}")
                    if workspace.is_prunable:
                        print(
                            "  action: withheld; Git marks this worktree registration prunable. "
                            "Inspect the checkout and its Git metadata before acting."
                        )
                    elif state == "recorded":
                        scope_arg = shlex.quote(",".join(scope))
                        print(
                            f"  resume: cmru release {scope_arg} --resume "
                            f"{shlex.quote(str(workspace.path))}"
                        )
                        print(
                            "  config: repeat the same --config PATH used by the original "
                            "release if it used an external config; its path is not recorded"
                        )
                    elif state == "missing":
                        print(
                            "  resume: inspect the candidate and pass its explicit target; "
                            "repeat the original external --config PATH if one was used"
                        )
                    else:
                        print("  resume: withheld; cannot verify recorded project scope")
                elif purpose == "build" and not workspace.is_prunable:
                    print(
                        "  discard: cmru abandon"
                        f"{config_hint} {shlex.quote(str(workspace.path))} --yes"
                    )
                elif workspace.is_prunable:
                    print(
                        "  action: withheld; Git marks this worktree registration prunable. "
                        "Inspect the checkout and its Git metadata before acting."
                    )


    elif verb == "gate-snapshots":
        _gate_snapshots(args, runtime)

    elif verb == "dependencies":
        vargs = args
        cfg_path = _resolve_config(vargs.config)
        resolved_cfg_path = cfg_path.expanduser().resolve()
        forge = load_forge_config(resolved_cfg_path)
        if (
            forge.orchestration is None
            or resolved_cfg_path.name != ORCHESTRATION_CONFIG_FILENAME
        ):
            _usage_error(f"dependencies requires {ORCHESTRATION_CONFIG_FILENAME}")
        report = build_report(
            repo_root=forge.repo_root,
            project_order=forge.orchestration.project_order,
            declared=forge.orchestration.dependencies,
            projects=forge.projects,
        )
        if vargs.write:
            from cmru.dependencies import write_comment_block
            if vargs.dry_run:
                if not write_comment_block(resolved_cfg_path, report, dry_run=True):
                    print(f"[INFO] Dependency graph already matches {cfg_path}")
            else:
                write_comment_block(resolved_cfg_path, report)
                print(f"[INFO] Wrote generated dependency graph to {cfg_path}")
        # (--dry-run without --write is refused by the verb's Requires constraint)
        if vargs.json:
            runtime.output.primary(report.as_dict())
        else:
            print(render_dependency_report(report))
        if report.errors:
            _sys.exit(exit_codes.CONFIG_ERROR)



    elif verb in ("build", "publish"):
        vargs = args
        _apply_output_options(vargs)
        cfg_path = _resolve_config(vargs.config)
        selected_secret_file = (
            Path(vargs.secret_file).expanduser()
            if verb == "publish" and getattr(vargs, "secret_file", None)
            else None
        )
        if selected_secret_file is None:
            (repo_root, configs, project_order, *_rest) = load_config(cfg_path)
        else:
            (repo_root, configs, project_order, *_rest) = load_config(
                cfg_path, secret_file=selected_secret_file,
            )
        github_config, env_config = _rest[-2], _rest[-1]
        github_config = _require_github_config(github_config, verb)
        refuse_secret_file_under_gh(selected_secret_file, github_config)
        git_auth = _git_auth_for_repository(github_config)
        apply_release_env(github_config, env_config)
        ordered = _ordered_configs(configs, project_order)
        names = _select_projects(cfg_path, vargs.target, configs, project_order)
        build_output_id = getattr(vargs, "build_output", None) if verb == "publish" else None
        release_body_tag = getattr(vargs, "release_tag", None) if verb == "publish" else None
        if verb == "publish" and not getattr(vargs, "from_checkout", False) and build_output_id is None:
            _usage_error("publish needs a source: --build-output ID or --from-checkout")
        # ``is not None``: an empty ID must fail validation, never become an
        # unverified checkout publish.
        if build_output_id is not None and not transaction.is_build_output_id(build_output_id):
            _usage_error(
                "publish --build-output must use the exact ID printed by cmru build "
                "(<UTC timestamp>_<40-character commit SHA>)"
            )
        if build_output_id is not None and len(names) != 1:
            _usage_error("publish --build-output requires exactly one selected project")
        if release_body_tag is not None and len(names) != 1:
            _usage_error("publish --release-tag requires exactly one selected project")
        if verb == "publish" and not vargs.dry_run and build_output_id is None:
            require_project_publish_credentials(configs, names)
        step = "build" if verb == "build" else "push"
        transaction_child = transaction.is_transaction_child(repo_root)

        if vargs.dry_run:
            if release_body_tag is not None:
                name = names[0]
                groups = transaction.project_git_family_groups(repo_root, [configs[name]])
                if len(groups) != 1:
                    raise RuntimeError(
                        f"{name}: could not determine exactly one Git family for --release-tag"
                    )
                family_root, members = next(iter(groups.items()))
                family_configs = _configs_for_git_family(
                    configs, [getattr(member, "name") for member in members], family_root,
                )
                retry_project, tag_commit, image, version = _prepare_oci_release_body_retry(
                    family_root, family_configs[name], release_body_tag,
                    git_auth=git_auth, verify_origin=False,
                )
                log_info(
                    f"[DRY RUN] {name}: would publish only the configured OCI GitHub "
                    f"Release body for {release_body_tag}; image {image}:{version} "
                    f"is not rebuilt or pushed; local tag commit {tag_commit[:12]} is checked, "
                    "origin is checked only during an actual run"
                )
                from cmru.runner import render_step_plan
                project_root = resolve_cwd(
                    family_root, _project_working_directory(retry_project),
                )
                for line in render_step_plan(retry_project.runner_steps["push"], project_root):
                    log_info(f"[DRY RUN] {name}:push: {line}")
                return
            log_info(f"[DRY RUN] Would run {step} for: {', '.join(names)}")
            build_records = {}
            if build_output_id:
                for name in names:
                    project = configs[name]
                    build_records[name] = transaction.validate_retained_build_output(
                        project, name, build_output_id,
                    )
                    manifest = build_records[name]["manifest"]
                    log_info(
                        f"[DRY RUN] {name}: publish build {build_output_id} "
                        f"from {manifest['source_commit']} via "
                        f"{build_records[name]['artifact_root']}"
                    )
                    log_info(
                        f"[DRY RUN] {name}: push receives protected "
                        "CMRU_BUILD_OUTPUT_ROOT, CMRU_BUILD_OUTPUT_ID, "
                        "CMRU_BUILD_OUTPUT_PROJECT, CMRU_BUILD_SOURCE_COMMIT, "
                        "and CMRU_BUILD_SOURCE_DATE"
                    )
                    for artifact in manifest["artifacts"]:
                        for item in artifact["files"]:
                            log_info(
                                f"[DRY RUN] {name}: verified "
                                f"{artifact['directory']}/{item['path']} "
                                f"sha256={item['sha256']} bytes={item['bytes']}"
                            )
            from cmru.runner import render_step_plan
            for name in names:
                project = configs[name]
                step_config = (project.runner_steps or {}).get(step)
                if step_config is None:
                    raise StepUnavailable(f"{name}: required declared step {step!r} is absent")
                project_root = resolve_cwd(repo_root, _project_working_directory(project))
                for line in render_step_plan(step_config, project_root):
                    log_info(f"[DRY RUN] {name}:{step}: {line}")
            return

        if verb == "build" and not transaction_child:
            dispatched = _dispatch_independent_git_families(
                verb,
                rest,
                cfg_path,
                repo_root,
                configs,
                names,
                original_target=vargs.target,
                forward_from=vargs,
            )
            if dispatched is not None:
                _sys.exit(dispatched)
            # A normal build uses the exact same isolated source boundary as a
            # release, but intentionally stops before every release action.  A
            # successful build copies its local-only evidence to the caller tree
            # and removes the worktree; a failure retains the worktree exactly
            # where the diagnostic source/log/artifact state exists.
            try:
                transaction_root = transaction.source_git_root_for_projects(
                    repo_root, [configs[name] for name in names]
                )
                child_args = _child_release_args(
                    rest, cfg_path, repo_root, source_git_root=transaction_root,
                    target_override=",".join(names), original_target=vargs.target,
                    verb="build", forward_from=vargs,
                )
                from_origin_main = bool(getattr(vargs, "from_origin_main", False))
                allow_uncommitted = bool(getattr(vargs, "allow_uncommitted", False))
                with transaction.release_lock(transaction_root):
                    dirty = {} if allow_uncommitted else _uncommitted_release_paths(
                        transaction_root, configs, names,
                    )
                    if dirty:
                        for project_name, files in dirty.items():
                            log_error(f"{project_name}: uncommitted changes — {', '.join(files)}")
                        source_name = "origin/main" if from_origin_main else "the checked-out commit (HEAD)"
                        raise transaction.RefusedBeforeChange(
                            f"cmru build snapshots {source_name}, so the uncommitted changes above "
                            "would be silently left out. Commit them (a push is not needed for the "
                            "default HEAD source), or pass --allow-uncommitted to build the "
                            "committed state without them."
                        )
                    if from_origin_main:
                        base = transaction.fetch_origin_main(transaction_root, git_auth=git_auth)
                        # The snapshot IS the fetched origin/main commit, so tracking
                        # origin/main would make merge-base HEAD @{upstream} == HEAD and
                        # assay refuses BASE_IS_HEAD. Leave the snapshot without an
                        # upstream and say what a base-delegating lane needs instead.
                        upstream_ref = None
                        log_warn(
                            "--from-origin-main builds the fetched origin/main snapshot itself; "
                            "the snapshot has no upstream tracking ref because origin/main is the "
                            "snapshot's own HEAD. Lanes that derive a comparison base from "
                            "@{upstream} or a delta to origin/main need an explicit --base."
                        )
                        # KI-238: advisory only; this branch builds the fetched
                        # origin/main snapshot, while the comparison remains advisory.
                        _report_main_divergence(
                            transaction.local_main_divergence_report(
                                transaction_root, against=base,
                                paths=_project_relative_roots(transaction_root, configs, names),
                            ),
                            label="Local main", verb="build", base=base,
                        )
                    else:
                        # Default: the commit this checkout (or worktree) is on, pushed or not.
                        # This lets a feature branch or release-candidate worktree be built
                        # as-is.  Its output is recorded as a `head` build (build.json
                        # source_mode) and `publish --build-output` refuses it unless the
                        # commit is contained in a freshly fetched origin/main (H1).
                        base = transaction.local_head_commit(transaction_root)
                        head_branch = transaction.local_head_branch(transaction_root)
                        upstream_ref = None
                        if head_branch is None:
                            log_warn(
                                "Build source is a detached HEAD; the snapshot has no source "
                                "branch to inherit an upstream from, so it has no usable "
                                "upstream. Lanes that derive a comparison base from "
                                "@{upstream} need --base (or build from a branch that tracks "
                                "its upstream)."
                            )
                        else:
                            upstream_ref = transaction.local_branch_upstream_ref(
                                transaction_root, head_branch,
                            )
                            if upstream_ref is None:
                                log_warn(
                                    f"Build source branch {head_branch!r} has no configured "
                                    "upstream that resolves to a commit (none is configured, or "
                                    "the configured ref does not resolve); the snapshot has no "
                                    "usable upstream. Lanes that derive a comparison base from "
                                    "@{upstream} need --base (or build from a branch that tracks "
                                    "a resolvable upstream)."
                                )
                        outside = _dirty_tracked_outside_projects(transaction_root, configs, names)
                        if outside:
                            shown = ", ".join(outside[:10]) + (
                                f" (+{len(outside) - 10} more)" if len(outside) > 10 else ""
                            )
                            log_warn(
                                "uncommitted tracked changes outside the selected project "
                                f"directories are NOT in this HEAD build: {shown}"
                            )
                        log_info(
                            f"Build source: checked-out commit {base[:12]} "
                            "(use --from-origin-main to build fetched origin/main instead)"
                        )
                    # Validates every selected project config exists at the snapshot.
                    _project_config_paths_at_snapshot(
                        transaction_root, base, cfg_path, configs, names,
                        source_mode="origin-main" if from_origin_main else "head",
                    )
                    workspace = transaction.create_workspace(
                        repo_root, base=base, purpose="build", scope=','.join(names),
                        source_git_root=transaction_root,
                        source_mode="origin-main" if from_origin_main else "head",
                        upstream_ref=upstream_ref,
                    )
                    log_info(
                        f"Build transaction {workspace.branch}: snapshot {workspace.base[:12]} "
                        f"at {workspace.path}"
                    )
                    rc = transaction.run_child(
                        workspace, child_args, verb="build", project_names=names,
                        credentials=_credential_handoff(
                            github_config, configs, names, best_effort=True,
                        ),
                    )
                    if rc:
                        log_error(
                            f"Build transaction failed; worktree retained for debugging: {workspace.path}"
                        )
                        _sys.exit(rc)
                    try:
                        retained = transaction.retain_successful_build_outputs(
                            repo_root, workspace, configs, names,
                            source_mode="origin-main" if from_origin_main else "head",
                        )
                    except _DOMAIN_ERRORS as exc:
                        log_error(
                            "Build completed but local-output retention failed; worktree retained for "
                            f"debugging: {workspace.path}\n{exc}"
                        )
                        _sys.exit(1)
                    if rollout.has_destinations(configs, names, "after_build"):
                        _report_rollout_outcomes(rollout.run_post_transaction(
                            configs, names, retained, {name: retained[0].name for name in names},
                            channel="internal", commit=base,
                        ))
                    try:
                        transaction.remove_workspace(workspace)
                    except _DOMAIN_ERRORS as exc:
                        log_error(
                            "Build outputs were retained but worktree cleanup failed; remove the exact "
                            f"worktree after inspection: {workspace.path}\n{exc}"
                        )
                        _sys.exit(1)
                    log_info(
                        "Build transaction complete; retained local non-release outputs:\n"
                        + "\n".join(f"  {path}" for path in retained)
                    )
                    output_id = retained[0].name
                    config_hint = f" --config {shlex.quote(str(cfg_path))}"
                    for name in names:
                        try:
                            transaction.validate_retained_build_output(
                                configs[name], name, output_id,
                            )
                        except (OSError, RuntimeError, ValueError) as exc:
                            log_warn(
                                f"{name}: retained build output is not eligible for publication: {exc}"
                            )
                        else:
                            log_info(
                                f"{name}: publish these exact retained bytes with: "
                                f"cmru publish {shlex.quote(name)}{config_hint} "
                                f"--build-output {output_id}"
                            )
                        log_info(
                            f"{name}: remove this local record only when no longer needed:\n"
                            f"  cmru cleanup{config_hint} {name} "
                            f"--delete-build-output {output_id} --yes"
                        )
                    _sys.exit(0)
            except CmruError as exc:
                # A deliberate domain refusal/failure (refused before the build
                # changed anything, a missing prerequisite, a failed step): its
                # taxonomy exit code, never "failed after start" by default.
                _exit_for_domain_error(exc)
            except _DOMAIN_ERRORS as exc:
                # The build worktree is only removed after full success above, so a
                # failure here has already retained it; a programming error (any
                # other type) keeps its traceback instead of becoming str(exc).
                log_error(str(exc))
                _sys.exit(1)
        if release_body_tag is not None:
            name = names[0]
            groups = transaction.project_git_family_groups(repo_root, [configs[name]])
            if len(groups) != 1:
                raise RuntimeError(
                    f"{name}: could not determine exactly one Git family for --release-tag"
                )
            family_root, members = next(iter(groups.items()))
            family_configs = _configs_for_git_family(
                configs, [getattr(member, "name") for member in members], family_root,
            )
            image, version = _run_oci_release_body_retry(
                family_root, family_configs[name], release_body_tag,
                git_auth=git_auth,
                github_config=github_config,
                env_config=env_config,
                gates_skipped=getattr(vargs, "gates_skipped", None),
                gates_ran=bool(getattr(vargs, "gates_ran", False)),
            )
            log_info(
                f"cmru publish complete: updated GitHub Release metadata for "
                f"{release_body_tag} (image {image}:{version})"
            )
            return
        if verb == "build":
            _run_isolated_build_projects(repo_root, configs, names)
        elif build_output_id:
            build_records = {
                name: transaction.validate_retained_build_output(
                    configs[name], name, build_output_id,
                )
                for name in names
            }
            missing_push = [
                name for name in names
                if "push" not in (configs[name].runner_steps or {})
            ]
            if missing_push:
                _usage_error(
                    "build-output publication requires each selected project's declared push step; "
                    f"missing for: {', '.join(missing_push)}"
                )
            require_project_publish_credentials(configs, names)
            groups = transaction.project_git_family_groups(
                repo_root, [configs[name] for name in names]
            )
            # H1: refuse every HEAD build whose commit origin/main does not contain
            # BEFORE any push step runs, so a refusal never publishes a prefix.
            try:
                for family_root, members in groups.items():
                    for member in members:
                        member_name = getattr(member, "name")
                        transaction.assert_build_source_publishable(
                            family_root, member_name, build_records[member_name]["manifest"],
                            git_auth=git_auth,
                        )
            except CmruError as exc:
                _exit_for_domain_error(exc)
            for family_root, members in groups.items():
                family_names = [getattr(project, "name") for project in members]
                family_configs = _configs_for_git_family(configs, family_names, family_root)
                for name in family_names:
                    project = family_configs[name]
                    record = build_records[name]
                    manifest = record["manifest"]
                    apply_project_release_env(github_config, env_config, project)
                    run_project_step(
                        project, "push", family_root, family_root / "logs",
                        protected_env={
                            "CMRU_BUILD_OUTPUT_ROOT": str(record["artifact_root"]),
                            "CMRU_BUILD_OUTPUT_ID": build_output_id,
                            "CMRU_BUILD_OUTPUT_PROJECT": name,
                            "CMRU_BUILD_SOURCE_COMMIT": manifest["source_commit"],
                            "CMRU_BUILD_SOURCE_DATE": manifest["source_commit_date"],
                        },
                    )
            log_info(f"cmru publish complete from retained build output {build_output_id}")
            return
        else:
            groups = transaction.project_git_family_groups(
                repo_root, [configs[name] for name in names]
            )
            for family_root, members in groups.items():
                family_names = [getattr(project, "name") for project in members]
                family_configs = _configs_for_git_family(configs, family_names, family_root)
                _run_project_steps(
                    family_root, family_configs, family_names, [step],
                    github_config=github_config, env_config=env_config,
                )
        log_info(f"cmru {verb} complete")



    elif verb == "changelog":
        from cmru.changelog import backfill_release_changelog

        vargs = args
        cfg_path = _resolve_config(vargs.config)
        repo_root, configs, project_order, *_ = load_config(cfg_path)
        selected_names = _select_projects(cfg_path, vargs.target, configs, project_order)
        assignments: dict[str, str] = {}
        for tag in vargs.backfill_tag:
            matches = [
                name for name in selected_names
                if tag.startswith(configs[name].prefix)
            ]
            if len(matches) != 1:
                _usage_error(
                    f"backfill tag {tag!r} must match exactly one selected project prefix; "
                    f"matched {matches or 'none'}"
                )
            if matches[0] in assignments:
                _usage_error(f"more than one backfill tag was supplied for {matches[0]}")
            assignments[matches[0]] = tag
        missing_tags = [name for name in selected_names if name not in assignments]
        if missing_tags:
            _usage_error("missing --backfill-tag for project(s): " + ", ".join(missing_tags))
        for name in selected_names:
            project = configs[name]
            if not project.changelog:
                _usage_error(
                    f"{name}: release history is explicitly disabled; "
                    "remove release.changelog = false before backfilling"
                )
            tag = assignments[name]
            print(f"===== Changelog Project: {name.upper()} " + "=" * 25)
            changed = backfill_release_changelog(
                repo_root, project, tag, dry_run=vargs.dry_run,
            )
            if changed:
                if vargs.dry_run:
                    log_info(f"[DRY RUN] Would backfill {project.changelog} for {tag}")
                else:
                    log_info(
                        f"{name}: backfilled {project.changelog} for {tag}; "
                        "review and commit this post-release migration explicitly"
                    )
            else:
                log_info(f"{name}: {project.changelog} already records {tag}")



    elif verb in ("release", "status"):
        _release_or_status(verb, args, rest, runtime)

    elif verb == "cleanup":
        vargs = args

        cfg_path = _resolve_config(vargs.config)

        (repo_root, configs, project_order, _default_projects, _default_steps,
         _execution_mode, _step_project_order, cleanup, github_config, env_config) = load_config(cfg_path)
        selected_names = _select_projects(cfg_path, vargs.target, configs, project_order)
        plan = CleanupPlan()

        # Every mode is selected by ``is not None`` (never truthiness): an empty
        # value such as ``--remove-assets "$UNSET"`` must not fall through to the
        # destructive policy cleanup. The parser also rejects empty strings.
        if vargs.delete_unmanaged_release_tag is not None:
            if len(selected_names) != 1:
                _usage_error("--delete-unmanaged-release-tag requires exactly one project target")
            selected_name = selected_names[0]
            project = configs.get(selected_name)
            if project is None:
                _usage_error(f"unknown project: {selected_name}")
            prefix = project.prefix or ""
            bare = _bare_prefix(prefix)
            tag = vargs.delete_unmanaged_release_tag
            if not bare or not tag.startswith(f"{bare}-"):
                _usage_error(
                    f"{tag!r} is outside project {selected_name!r}'s release namespace {bare!r}"
                )
            if tag.startswith(prefix) or tag == f"{bare}-latest":
                _usage_error(
                    f"{tag!r} is CMRU-managed; use ordinary cleanup policy, not "
                    "--delete-unmanaged-release-tag"
                )
            project_github = github_for_project(
                _require_github_config(github_config, "cleanup --delete-unmanaged-release-tag"),
                project,
            )
            if not project_github.token:
                _usage_error("an explicit CMRU publish credential is required to delete a GitHub Release")
            action = lambda dry_run: delete_unmanaged_release_tag(
                project_github.owner, project_github.repo, project_github.token, tag,
                dry_run=dry_run, plan=plan,
            )
        elif vargs.delete_build_output is not None:
            if len(selected_names) != 1:
                _usage_error("--delete-build-output requires exactly one project target")
            selected_name = selected_names[0]
            project = configs.get(selected_name)
            if project is None:
                _usage_error(f"unknown project: {selected_name}")
            def action(dry_run):
                expected_identity = transaction.retained_build_output_identity(
                    repo_root, project, selected_name, vargs.delete_build_output,
                )
                targets = transaction.delete_retained_build_output(
                    repo_root, project, selected_name, vargs.delete_build_output,
                    dry_run=dry_run, expected_identity=expected_identity,
                )
                label = "Would delete" if dry_run else "Deleted"
                for target in targets:
                    log_info(f"{label} retained local build output: {target}")
                plan.add(
                    f"retained local build output {vargs.delete_build_output}",
                    lambda target_project=project, target_name=selected_name,
                    target_id=vargs.delete_build_output,
                    expected_identity=expected_identity:
                        transaction.delete_retained_build_output(
                            repo_root, target_project, target_name, target_id,
                            dry_run=False, expected_identity=expected_identity,
                        ),
                )
        elif vargs.remove_assets is not None:
            # Explicit age-based cleanup mode. It applies the estate-wide [cleanup]
            # policy, so a project target would be silently ignored (CLI-05).
            if vargs.target is not None:
                _usage_error("--remove-assets applies estate-wide [cleanup] policy; omit the target")
            github_config = _require_github_config(github_config, "cleanup --remove-assets")
            action = lambda dry_run: remove_assets(
                vargs.remove_assets, dry_run, cleanup, github_config, env_config,
                plan=plan, configs=configs,
            )
        elif vargs.policy:
            github_config = _require_github_config(github_config, "cleanup --policy")
            action = lambda dry_run: run_cleanup_verb(
                repo_root, configs, project_order, cleanup,
                github_config, env_config,
                project_filter=selected_names,
                dry_run=dry_run,
                plan=plan,
            )
        else:
            # Unreachable through the required mode group; fail closed rather
            # than default to the destructive policy cleanup.
            _usage_error(
                "cleanup needs a mode: --policy, --remove-assets AGE, "
                "--delete-unmanaged-release-tag TAG or --delete-build-output ID"
            )

        # Enumerate and show an immutable action set before confirmation. Applying
        # that captured plan cannot widen to assets that appeared while the prompt
        # was open or crossed an age cutoff after the preview.
        action(True)
        if vargs.dry_run:
            return
        if not (vargs.yes or runtime.confirm(
            "Apply the cleanup actions listed above?"
        )):
            return
        plan.apply()

    else:
        write_config_diagnostic(f"Unknown verb '{verb}'. Run 'cmru --help' for usage.")
        _sys.exit(2)


def _resolve_ahead_check_ref(vargs) -> None:
    """Fold the deprecated ``release --ref`` spelling into ``--ahead-check-ref``."""
    legacy = getattr(vargs, "ref", None)
    if legacy is None:
        return
    if vargs.ahead_check_ref is not None:
        _usage_error("--ref is a deprecated alias of --ahead-check-ref; pass only one of them")
    log_warn(
        "release --ref is deprecated; use --ahead-check-ref "
        "(the --ref spelling is removed in the next release)"
    )
    vargs.ahead_check_ref = legacy


@_release_logging_scoped
def _release_or_status(verb: str, args, rest: List[str], runtime=None) -> None:
    """Shared prefix of ``release`` and ``status``, then route to the right role.

    ``status`` is read-only (:func:`_status`). ``release`` is either the
    launcher (:func:`_release_launcher`, never publishes from the caller's
    checkout) or, inside the isolated transaction worktree, the child
    (:func:`_release_child`).
    """
    vargs = args
    if verb == "release":
        _resolve_ahead_check_ref(vargs)
        if vargs.resume and getattr(vargs, "skip_gates", None) is not None:
            _usage_error(
                "--skip-gates cannot be combined with --resume: whether a release skips its "
                "gates is recorded when the transaction starts, and a resume uses that record "
                "(it can neither add nor remove a skip). Run `cmru release --resume` without "
                "--skip-gates, or abandon the candidate and start a new release"
            )
    _apply_output_options(vargs)
    cfg_path = _resolve_config(vargs.config)
    selected_secret_file = (
        Path(vargs.secret_file).expanduser()
        if verb == "release" and getattr(vargs, "secret_file", None)
        else None
    )
    if selected_secret_file is None:
        (repo_root, configs, project_order, *_rest) = load_config(cfg_path)
    else:
        (repo_root, configs, project_order, *_rest) = load_config(
            cfg_path, secret_file=selected_secret_file,
        )
    github_config, env_config = _rest[-2], _rest[-1]
    if verb == "release":
        github_config = _require_github_config(github_config, "release")
    refuse_secret_file_under_gh(selected_secret_file, github_config)
    git_auth = (
        _git_auth_for_repository(github_config)
        if github_config is not None else None
    )
    transaction_child = transaction.is_transaction_child(repo_root)
    # CLI-01: only a release owns the aggregate log. ``status`` is read-only and
    # must not truncate cmru.release.log or redirect the caller's stderr.
    if verb == "release" and not transaction_child:
        _configure_native_release_logging(repo_root, append=vargs.log_append)
    if verb == "release" and not transaction_child:
        vargs._cmru_process_build_image_env = _release_process_build_image_env()
    apply_release_env(github_config, env_config)
    # Restrict versioning verbs to the orchestrated set so un-migrated projects
    # with their own pipelines (tls-edge, empyrion) are never auto-tagged.
    ordered = _ordered_configs(configs, project_order)
    selection_target = vargs.target
    resume_scope = None
    if verb == "release" and vargs.resume:
        resume_scope = transaction.read_release_scope_for_path(
            Path(vargs.resume).expanduser()
        )
        selection_target = _release_resume_target(
            cfg_path, selection_target, resume_scope, ordered, project_order,
        )
        if vargs.target is None:
            log_info(f"Resuming recorded project scope: {selection_target}")
    selected_names = _select_projects(cfg_path, selection_target, ordered, project_order)

    if vargs.set_version and len(selected_names) != 1:
        # CLI-11: one explicit version cannot meaningfully name several projects.
        _usage_error(
            "--set-version needs exactly one selected project; "
            f"selected {len(selected_names)}: {', '.join(selected_names) or '(none)'}"
        )

    if vargs.minor or vargs.major or vargs.set_version:
        ignored_overrides = [
            name for name in selected_names
            if not configs[name].git_tag
            or _version_strategy(configs[name]).startswith("external:")
        ]
        if ignored_overrides:
            _usage_error(
                "version overrides (--minor, --major, --set-version) do not apply "
                "to external-version or no-tag project(s): "
                + ", ".join(ignored_overrides)
            )

    if verb == "status":
        _status(vargs, runtime, repo_root, configs, selected_names)
        return

    release_scope = selected_names
    if not vargs.dry_run:
        try:
            require_project_publish_credentials(configs, release_scope)
        except CredentialMissing as exc:
            advice = _main_tree_secret_advice(
                cfg_path, repo_root, configs, release_scope,
            )
            raise CredentialMissing(f"{exc}\n{advice}") from exc

    preflight_snapshot_handoff = _ACTIVE_RELEASE_PREFLIGHT_SNAPSHOT
    if preflight_snapshot_handoff is not None:
        if transaction_child or vargs.dry_run or vargs.resume:
            log_error(
                "the internal origin/main snapshot handoff is valid only for a "
                "new family release launcher"
            )
            sys.exit(exit_codes.FAILURE)
        if len(transaction.project_git_family_groups(
            repo_root, [configs[name] for name in release_scope],
        )) != 1:
            log_error(
                "the internal origin/main snapshot handoff cannot span Git families"
            )
            sys.exit(exit_codes.FAILURE)

    if not transaction_child:
        # Never returns: the launcher always ends in ``sys.exit``.
        _release_launcher(
            rest, vargs, cfg_path, repo_root, configs, ordered, project_order,
            selected_names, resume_scope, git_auth, preflight_snapshot_handoff,
            github_config=github_config,
        )
    else:
        with _resumed_dry_run_leaves_candidate_tip_unchanged(vargs, repo_root):
            _release_child(
                vargs, repo_root, configs, ordered, project_order, selected_names,
                github_config, env_config, git_auth,
            )


@contextmanager
def _resumed_dry_run_leaves_candidate_tip_unchanged(vargs, repo_root: Path) -> Iterator[None]:
    """KI-102: a ``--dry-run --resume`` must leave the retained candidate's tip alone.

    The dry run prepares external-version inputs and the release-body preview
    commits the prepared outputs; on a resumed run that worktree is the retained
    candidate, which the launcher then reports as retained unchanged. Restore
    the tip afterwards, on every exit path.
    """
    if not (vargs.dry_run and getattr(vargs, "resume", None)):
        yield
        return
    head_before = _git(repo_root, "rev-parse", "HEAD")
    try:
        yield
    finally:
        if _git(repo_root, "rev-parse", "HEAD") != head_before:
            run_local_git(repo_root, "reset", "--hard", head_before, check=True)
            log_info(
                f"[DRY RUN] discarded the prepared-inputs commit(s); the candidate tip is "
                f"back at {head_before[:12]}"
            )


def _status(vargs, runtime, repo_root: Path, configs, selected_names: List[str]) -> None:
    """Read-only version/plan preview for each selected Git family.

    ``--json`` emits ONE list holding a record per SELECTED project across every
    family, each with a ``changed`` field (see :func:`cmru.version.status_records`).
    The text table lists only changed projects.
    """
    from cmru.version import status_cmd, status_records

    groups = transaction.project_git_family_groups(
        repo_root, [configs[name] for name in selected_names]
    )
    all_groups = transaction.project_git_family_groups(repo_root, list(configs.values()))
    records: list = []
    for family_root, members in groups.items():
        family_names = [getattr(project, "name") for project in members]
        family_configs = _configs_for_git_family(configs, family_names, family_root)
        known_members = all_groups.get(family_root, members)
        known_names = [getattr(project, "name") for project in known_members]
        known_configs = _configs_for_git_family(configs, known_names, family_root)
        family = {name: family_configs[name] for name in family_names}
        options = dict(
            minor=vargs.minor, major=vargs.major, set_version=vargs.set_version,
            ref=vargs.ref or "HEAD", known_projects=known_configs,
            known_project_names=_known_project_scope_names(known_configs),
        )
        if vargs.json:
            records.extend(status_records(family_root, family, **options))
        else:
            status_cmd(family_root, family, **options)
    if vargs.json:
        runtime.output.primary(records)


def _exit_for_domain_error(exc: CmruError) -> NoReturn:
    """Process-boundary rendering of a domain error for the legacy exit paths.

    The library renders a ``CmruError`` itself where it propagates; the release
    and build launchers instead catch everything in ``_DOMAIN_ERRORS`` to print
    a plain line and ``sys.exit``, so they route the family here to keep its
    taxonomy exit code (and hint) instead of flattening it to exit 1.
    """
    log_error(str(exc))
    if exc.hint:
        log_info(exc.hint)
    sys.exit(exc.exit_code)


def _record_release_controller_identity(phase: str) -> Mapping[str, str]:
    """Validate the installed release controller and return its audit identity."""
    from cmru.release_controller import release_controller_identity

    identity = release_controller_identity(Path(__file__))
    log_debug(
        f"verified CMRU release controller during {phase}: "
        f"module={identity['module_path']}"
    )
    return identity


def _record_installed_release_controller_identity(phase: str) -> Mapping[str, str]:
    """Hash the installed controller when CMRU self-release loads candidate source."""
    from cmru.release_controller import installed_release_controller_identity

    identity = installed_release_controller_identity()
    log_debug(
        f"verified installed CMRU release controller during {phase}: "
        f"module={identity['module_path']}"
    )
    return identity


def _release_child_controller_identity(
    repo_root: Path, selected_names: Sequence[str],
) -> Mapping[str, str]:
    """Require the transaction child to see the launcher's installed wheel."""
    expected = {
        "version": os.environ.get(transaction.RELEASE_CONTROLLER_VERSION_ENV),
        "wheel_sha256": os.environ.get(
            transaction.RELEASE_CONTROLLER_WHEEL_SHA256_ENV,
        ),
        "distribution_sha256": os.environ.get(
            transaction.RELEASE_CONTROLLER_FILES_SHA256_ENV,
        ),
    }
    if not all(isinstance(value, str) and value for value in expected.values()):
        raise RuntimeError(
            "CMRU transaction child has no complete launcher controller identity"
        )
    selected = {
        "version": expected["version"],
        "wheel_sha256": expected["wheel_sha256"],
        "distribution_sha256": expected["distribution_sha256"],
    }
    if any(
        re.fullmatch(r"[0-9a-f]{64}", selected[key]) is None
        for key in ("wheel_sha256", "distribution_sha256")
    ):
        raise RuntimeError("CMRU transaction child launcher controller identity is malformed")

    if "cmru" in selected_names:
        # A CMRU self-release intentionally imports the candidate source tree.
        # Its installed bootstrap wheel still must match the parent launcher.
        try:
            active_module = Path(__file__).resolve(strict=True)
            candidate_module = (
                repo_root / "cmru" / "src" / "cmru" / "cli.py"
            ).resolve(strict=True)
        except OSError as exc:
            raise RuntimeError(
                f"cannot resolve the CMRU self-release candidate controller: {exc}"
            ) from exc
        if active_module != candidate_module:
            raise RuntimeError(
                "CMRU self-release controller is not loaded from its selected candidate: "
                f"active={active_module}, candidate={candidate_module}"
            )
        actual = _record_installed_release_controller_identity("transaction")
    else:
        actual = _record_release_controller_identity("transaction")
    actual_identity = {
        key: actual.get(key)
        for key in ("version", "wheel_sha256", "distribution_sha256")
    }
    if actual_identity != selected:
        raise RuntimeError(
            "CMRU release controller identity changed between launcher and transaction: "
            f"launcher={selected}, transaction={actual_identity}; refusing to release"
        )
    return actual


def _preflight_feature_worktree_source(
    transaction_root: Path, repo_root: Path, *,
    git_auth: GitHubGitAuth | None,
) -> tuple[str, str]:
    """Pin a clean named caller worktree to the exact matching origin branch."""
    try:
        caller_root, caller_common, branch, head = transaction._shared_worktree().discover_git_context(
            Path.cwd(),
        )
    except _DOMAIN_ERRORS as exc:
        raise RefusedBeforeChange(
            f"--from-worktree requires the caller to be inside a registered Git worktree: {exc}"
        ) from exc
    if (
        Path(caller_root).resolve() != transaction_root.resolve()
        or Path(caller_common).resolve() != transaction._common_git_dir(transaction_root)
    ):
        raise RefusedBeforeChange(
            "--from-worktree requires the selected projects and caller to belong to "
            "the same Git worktree"
        )
    # The shared worktree library reports a detached checkout as the literal
    # branch "HEAD" (and ``refs/heads/HEAD`` passes check-ref-format), so an
    # empty-name test alone would let detached HEAD through to a raw Git error.
    if not branch or branch == "HEAD":
        raise RefusedBeforeChange(
            "--from-worktree requires a named local branch; detached HEAD cannot be paired "
            "with origin/<branch>. Check out the pushed feature branch and rerun"
        )
    if branch == "main":
        raise RefusedBeforeChange(
            "--from-worktree requires a feature branch; use the default release mode for main"
        )
    if not transaction._valid_local_branch_name(branch, transaction_root):
        raise RefusedBeforeChange(
            f"the checked-out branch name {branch!r} is not a valid origin branch name"
        )
    status = run_local_git(
        transaction_root, "status", "--porcelain=v1", "--untracked-files=all",
        "--ignore-submodules=none",
        capture_output=True, text=True, check=False,
    )
    if status.returncode != 0:
        detail = status.stderr.strip() or status.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"cannot inspect caller worktree status: {detail}")
    if status.stdout.strip():
        entries = [line[3:] if len(line) >= 3 else line for line in status.stdout.splitlines()]
        preview = ", ".join(entries[:8])
        if len(entries) > 8:
            preview += ", ..."
        raise RefusedBeforeChange(
            "--from-worktree requires a clean caller worktree so the release source is "
            f"exactly its commit; uncommitted paths: {preview}"
        )
    local_head = _git(transaction_root, "rev-parse", "HEAD")
    if local_head != head:
        raise RefusedBeforeChange(
            "the caller's branch and HEAD changed during source preflight; rerun the release"
        )
    branch_head = _git(transaction_root, "rev-parse", f"refs/heads/{branch}")
    if branch_head != local_head:
        raise RefusedBeforeChange(
            f"local branch {branch} points at {branch_head[:12]} but its worktree HEAD is "
            f"{local_head[:12]}; check out or repair the intended branch before releasing"
        )
    remote_head = transaction.fetch_origin_branch(
        transaction_root, branch, git_auth=git_auth,
    )
    if local_head != remote_head:
        local_behind = run_local_git(
            transaction_root, "merge-base", "--is-ancestor", local_head, remote_head,
            capture_output=True, text=True, check=False,
        )
        remote_behind = run_local_git(
            transaction_root, "merge-base", "--is-ancestor", remote_head, local_head,
            capture_output=True, text=True, check=False,
        )
        if local_behind.returncode == 0:
            remedy = (
                f"fast-forward local {branch} to origin/{branch}, review it, and rerun"
            )
        elif remote_behind.returncode == 0:
            remedy = (
                f"push the intended commit with `git push origin HEAD:refs/heads/"
                f"{branch}` and rerun"
            )
        elif local_behind.returncode == 1 and remote_behind.returncode == 1:
            remedy = f"reconcile local {branch} with origin/{branch}, then rerun"
        else:
            remedy = "repair Git's ancestry data and rerun"
        raise RefusedBeforeChange(
            f"local {branch} is at {local_head[:12]} but fetched origin/{branch} is at "
            f"{remote_head[:12]}; the release requires identical commits. {remedy}."
        )
    # Fetching can take long enough for an operator to switch branches, move the
    # ref from another process, or edit the caller worktree. Recheck the exact
    # selected source after the network operation before creating a candidate.
    try:
        current_root, current_common, current_branch, current_head = (
            transaction._shared_worktree().discover_git_context(Path.cwd())
        )
    except _DOMAIN_ERRORS as exc:
        raise RefusedBeforeChange(
            f"the caller worktree changed during origin preflight: {exc}"
        ) from exc
    if (
        Path(current_root).resolve() != Path(caller_root).resolve()
        or Path(current_common).resolve() != Path(caller_common).resolve()
        or current_branch != branch
        or current_head != local_head
        or _git(transaction_root, "rev-parse", f"refs/heads/{branch}") != local_head
    ):
        raise RefusedBeforeChange(
            f"the caller's worktree or local branch {branch} changed during origin preflight; "
            "rerun the release"
        )
    final_status = run_local_git(
        transaction_root, "status", "--porcelain=v1", "--untracked-files=all",
        "--ignore-submodules=none",
        capture_output=True, text=True, check=False,
    )
    if final_status.returncode != 0:
        detail = final_status.stderr.strip() or final_status.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"cannot recheck caller worktree status: {detail}")
    if final_status.stdout.strip():
        raise RefusedBeforeChange(
            "the caller worktree became dirty during origin preflight; restore or commit the "
            "changed paths and rerun the release"
        )
    return branch, local_head


def _release_gate_preconditions_before_dispatch(
    repo_root: Path, config_path: Path, configs, project_names: Sequence[str], vargs, *,
    git_auth: GitHubGitAuth | None, report: bool, source_mode: str = "origin-main",
) -> str | None:
    """Check CMRU's Run-Gate identity and bootstrap rows before dispatch."""
    if (
        getattr(vargs, "resume", None)
        or "cmru" not in project_names
    ):
        return None
    dry_run = bool(getattr(vargs, "dry_run", False))

    from cmru.release_preconditions import (
        GatePrecondition,
        evaluate_release_gate_preconditions,
        format_gate_precondition_report,
    )
    from cmru.version import status_records

    groups = transaction.project_git_family_groups(repo_root, [configs["cmru"]])
    source_git_root = next(iter(groups))
    if getattr(vargs, "from_worktree", False):
        _branch, revision = _preflight_feature_worktree_source(
            source_git_root, repo_root, git_auth=git_auth,
        )
    else:
        revision = _release_source_commit(
            source_git_root, source_mode, git_auth=git_auth,
        )

    cmru_project = _project_config_for_release_snapshot(
        source_git_root, revision, config_path, configs,
        source_mode="worktree" if getattr(vargs, "from_worktree", False) else source_mode,
    )
    all_families = transaction.project_git_family_groups(repo_root, list(configs.values()))
    known_members = all_families.get(source_git_root, [cmru_project])
    known_names = [getattr(project, "name") for project in known_members]
    known_configs = _configs_for_git_family(configs, known_names, source_git_root)
    records = status_records(
        source_git_root,
        {"cmru": cmru_project},
        minor=getattr(vargs, "minor", False),
        major=getattr(vargs, "major", False),
        set_version=getattr(vargs, "set_version", None),
        ref=revision,
        known_projects=known_configs,
        known_project_names=_known_project_scope_names(known_configs),
    )
    record = records[0]
    next_tag = record["next_version"]
    prefix = getattr(cmru_project, "prefix", None) or "cmru-v"
    planned_version = (
        next_tag[len(prefix):]
        if record["changed"] and isinstance(next_tag, str) and next_tag.startswith(prefix)
        else None
    )
    if getattr(vargs, "skip_gates", None) is not None:
        rows = [GatePrecondition(
            "cmru", "Release gate", "SKIPPED",
            f"release gates were explicitly skipped: {vargs.skip_gates}",
        )]
    elif planned_version is None:
        rows = [GatePrecondition(
            "cmru", "Release gate", "SKIPPED",
            "cmru has no CMRU-derived tagged release version in this plan.",
        )]
    else:
        rows = evaluate_release_gate_preconditions(
            repo_root, source_git_root, revision, {"cmru": planned_version},
            require_docker=not dry_run,
        )
    if any(row.status == "FAIL" for row in rows):
        print(format_gate_precondition_report(rows), file=sys.stderr)
        log_error("release gate preconditions failed; no release workspace was created")
        raise SystemExit(exit_codes.REFUSED)
    if report:
        if all(row.status == "PASS" for row in rows):
            log_info(
                f"Release gate preconditions: PASS (cmru {planned_version})."
            )
        else:
            print(format_gate_precondition_report(rows))
    return revision


def _orchestration_env_for_release_snapshot(
    source_git_root: Path, revision: str, config_path: Path, *,
    source_mode: str | None = None,
) -> dict[str, str]:
    """Read orchestration defaults from the exact source revision being preflighted."""
    if config_path.name != ORCHESTRATION_CONFIG_FILENAME:
        return {}
    try:
        config_rel = config_path.resolve().relative_to(source_git_root.resolve())
    except ValueError as exc:
        raise RuntimeError(
            "the selected CMRU orchestration config is outside the release source; "
            "cannot resolve its image defaults from the checked revision"
        ) from exc
    content = _read_git_path_at_commit(
        source_git_root, revision, config_rel,
        source_label=(
            f"{_snapshot_source_name(source_git_root, revision, source_mode=source_mode)} "
            f"({revision[:12]}:{config_rel.as_posix()})"
        ),
    )
    try:
        document = tomllib.loads(content)
        orchestration = document["orchestration"]
        defaults = orchestration.get("defaults", {})
        raw_env = defaults.get("env", {})
    except (KeyError, TypeError, tomllib.TOMLDecodeError) as exc:
        raise RuntimeError(
            "cannot resolve image defaults from the selected CMRU orchestration config"
        ) from exc
    from cmru.config import _scalar_env

    return _scalar_env(
        raw_env, "orchestration.defaults.env", reject_credentials=True,
    )


def _release_process_build_image_env() -> dict[str, str]:
    """Snapshot caller overrides before configured release env mutates os.environ."""
    return {
        name: os.environ[name]
        for name in BUILD_IMAGE_ENV_NAMES
        if name in os.environ
    }


def _release_source_changed_retry_message(*, dry_run: bool) -> str:
    action = "dry-run" if dry_run else "release"
    return (
        "the release source changed after CMRU's gate precondition check; "
        f"rerun the {action} against one consistent source snapshot"
    )


def _project_snapshot_config_text(
    source_git_root: Path, revision: str, config_path: Path,
    configs: Mapping[str, ProjectConfig], name: str,
    *, source_mode: str | None = None,
) -> tuple[Path, str]:
    """Return one project's config path and text at the exact source commit."""
    config_rel = _project_config_paths_at_snapshot(
        source_git_root, revision, config_path, configs, [name],
        source_mode=source_mode,
    )[name]
    content = _read_git_path_at_commit(
        source_git_root, revision, config_rel,
        source_label=f"release source ({revision[:12]}:{config_rel.as_posix()})",
    )
    return config_rel, content


def _cmru_snapshot_config_text(
    source_git_root: Path, revision: str, config_path: Path,
    configs: Mapping[str, ProjectConfig],
    *, source_mode: str | None = None,
) -> tuple[Path, str]:
    """Return CMRU's project config path and text at the exact source commit."""
    return _project_snapshot_config_text(
        source_git_root, revision, config_path, configs, "cmru",
        source_mode=source_mode,
    )


def _release_handler_preconditions(
    repo_root: Path, config_path: Path, configs, project_names: Sequence[str], vargs, *,
    git_auth: GitHubGitAuth | None, report: bool | None = None,
    source_mode: str = "origin-main",
) -> None:
    """Refuse a release whose declared cmru handlers need absent or mismatched inputs.

    Evaluated independently for EVERY project in the release scope. The wheel-builder row is
    keyed on ``cmru handler wheel-build``; the cgroup-probe row on wheel-build or
    ``cmru tester-gate``; the DinD row on ``--enable-docker``. An explicit
    ``wheel-publish --glob`` is checked against the project's ``scm_dist`` and planned version.
    *report* defaults to reporting only when the scope is one Git family (the parent of
    several family dispatches stays quiet).
    """
    if report is None:
        report = len(transaction.project_git_family_groups(
            repo_root, [configs[name] for name in project_names],
        )) <= 1
    from cmru.config import _scalar_env
    from cmru.release_preconditions import (
        check_release_handler_images_precondition,
        format_gate_precondition_report,
        project_scm_dist,
        release_config_handler_usage,
        wheel_publish_selector_precondition,
    )

    dry_run = bool(getattr(vargs, "dry_run", False))
    revisions: dict[Path, str] = {}
    rows = []
    for name in project_names:
        source_git_root = next(iter(
            transaction.project_git_family_groups(repo_root, [configs[name]])
        ))
        if source_git_root not in revisions:
            if getattr(vargs, "from_worktree", False):
                _branch, revisions[source_git_root] = _preflight_feature_worktree_source(
                    source_git_root, repo_root, git_auth=git_auth,
                )
            else:
                revisions[source_git_root] = _release_source_commit(
                    source_git_root, source_mode, git_auth=git_auth,
                )
        revision = revisions[source_git_root]
        _config_rel, config_text = _project_snapshot_config_text(
            source_git_root, revision, config_path, configs, name,
            source_mode="worktree" if getattr(vargs, "from_worktree", False) else source_mode,
        )
        usage = release_config_handler_usage(config_text)
        configured_env = _orchestration_env_for_release_snapshot(
            source_git_root, revision, config_path,
            source_mode="worktree" if getattr(vargs, "from_worktree", False) else source_mode,
        )
        configured_env.update(_scalar_env(
            tomllib.loads(config_text).get("env", {}), "env", reject_credentials=True,
        ))
        rows.extend(check_release_handler_images_precondition(
            usage, configured_env,
            process_env=getattr(vargs, "_cmru_process_build_image_env", None),
            require_docker=not dry_run, project=name,
            distinguish=name != "cmru" or len(project_names) > 1,
        ))
        if any(selector is not None for selector in usage.wheel_publish_globs):
            from cmru.version import status_records

            record = status_records(
                source_git_root,
                {name: configs[name]},
                minor=getattr(vargs, "minor", False),
                major=getattr(vargs, "major", False),
                set_version=getattr(vargs, "set_version", None),
                ref=revision,
            )[0]
            prefix = getattr(configs[name], "prefix", None) or f"{name}-v"
            next_tag = record["next_version"]
            version = (
                next_tag[len(prefix):]
                if record["changed"] and isinstance(next_tag, str)
                and next_tag.startswith(prefix)
                else None
            )
            selector_row = wheel_publish_selector_precondition(
                usage,
                project=name,
                distribution=project_scm_dist(config_text),
                version=version,
            )
            rows.append(selector_row)

    if any(row.status == "FAIL" for row in rows):
        print(format_gate_precondition_report(rows), file=sys.stderr)
        log_error("release handler preconditions failed; no release workspace was created")
        raise SystemExit(exit_codes.REFUSED)
    if report and rows:
        if all(row.status == "PASS" for row in rows):
            log_info(
                "Release handler preconditions: PASS ("
                + ", ".join(dict.fromkeys(row.project for row in rows)) + ")."
            )
        else:
            print(format_gate_precondition_report(rows))


def _project_config_for_release_snapshot(
    source_git_root: Path, revision: str, config_path: Path,
    configs: Mapping[str, ProjectConfig],
    *, source_mode: str | None = None,
) -> ProjectConfig:
    """Parse CMRU's project config from the exact source commit, without a worktree."""
    config_rel, content = _cmru_snapshot_config_text(
        source_git_root, revision, config_path, configs, source_mode=source_mode,
    )
    with tempfile.TemporaryDirectory(prefix="cmru-release-config-") as temporary:
        snapshot_config = Path(temporary) / PROJECT_CONFIG_FILENAME
        snapshot_config.write_text(content, encoding="utf-8")
        from cmru.config import _parse_project_document

        parsed, _github, _targets = _parse_project_document(
            snapshot_config, require_repository_facts=False,
        )
    document = tomllib.loads(content)
    project_raw = document["project"]
    installer = getattr(parsed, "installer", None)
    version = _parse_version_spec(project_raw.get("version"), "cmru")
    artifacts, git_tag, commit_generated = _parse_release_policy(
        project_raw, "cmru", version,
    )
    project_rel = config_rel.parent
    cwd = project_rel.as_posix() if project_rel.parts else "."
    extra_paths = list(version.paths) if version else []
    paths = [cwd] + [
        (project_rel / Path(path)).as_posix() if project_rel.parts else path
        for path in extra_paths
    ]
    # [github] is a central orchestration fact, never inside a project document;
    # carry it from the loaded project record so the vendored probe can reach it.
    loaded = configs.get("cmru")
    # The snapshot is built from one source document, but the vendored probe
    # must still resolve a provider outside the snapshot's Git family (KI-249).
    snapshot_facts: dict[str, object] = {}
    for loaded_name, loaded_config in configs.items():
        snapshot_facts.update(
            getattr(loaded_config, "known_project_facts", None) or {}
        )
        snapshot_facts[loaded_name] = loaded_config
    return ProjectConfig(
        name="cmru", env=parsed.env, steps={}, template_revision=parsed.template_revision,
        prefix=parsed.prefix, scm_dist=parsed.scm_dist, cwd=cwd, version=version,
        paths=paths, artifacts=artifacts, git_tag=git_tag,
        commit_generated=commit_generated, changelog=parsed.changelog,
        project_root=source_git_root / project_rel, build_metadata=parsed.build_metadata,
        artifact_dirs=tuple(parsed.artifact_dirs), evidence_paths=tuple(parsed.evidence_paths),
        build_step=parsed.build_step, record_step=parsed.record_step,
        runtime_kind=parsed.runtime_kind, tool_dependencies=tuple(parsed.tool_dependencies),
        vendored=tuple(getattr(parsed, "vendored", ())),
        github_owner=getattr(loaded, "github_owner", ""),
        github_repo=getattr(loaded, "github_repo", ""),
        asset_suffix=installer.asset_suffix if installer is not None else "",
        manifest_name=(
            installer.manifest_name if installer is not None else ""
        ),
        auto_install=getattr(parsed, "auto_install", {}),
        remote_rollout=getattr(parsed, "remote_rollout", {}),
        known_project_facts=snapshot_facts,
    )


def _release_launcher(
    rest: List[str], vargs, cfg_path: Path, repo_root: Path, configs, ordered,
    project_order, selected_names: List[str], resume_scope, git_auth,
    preflight_snapshot_handoff, *, github_config: "GitHubConfig",
) -> None:
    """The caller-side half of ``release``: set up and drive the transaction.

    Always exits the process (``sys.exit``); it never returns normally.
    """
    release_scope = selected_names
    origin_main_snapshots = None
    feature_requested = bool(getattr(vargs, "from_worktree", False))
    source_mode = _default_release_source_mode(vargs)
    if feature_requested and getattr(vargs, "from_origin_main", False):
        raise UsageRefusal(
            "--from-origin-main and --from-worktree select different release sources; "
            "pass only one"
        )
    if (
        source_mode == "head"
        and not feature_requested
        and not getattr(vargs, "resume", None)
        and getattr(vargs, "allow_uncommitted", False)
    ):
        raise UsageRefusal(
            "--allow-uncommitted cannot be used with the default checked-out-commit "
            "release source; a head release tags a real commit and cannot omit local edits. "
            "Use --from-origin-main to release fetched origin/main instead."
        )
    cmru_precondition_base = None
    selected_drain_root = None
    if getattr(vargs, "drain_root", None) is not None:
        try:
            selected_drain_root = transaction._resolve_release_drain_root(
                repo_root, Path(vargs.drain_root).expanduser(),
            )
        except CmruError as exc:
            _exit_for_domain_error(exc)
        except _DOMAIN_ERRORS as exc:
            log_error(str(exc))
            sys.exit(1)
        vargs._resolved_release_drain_root = selected_drain_root
        if vargs.dry_run:
            log_info(
                "[DRY RUN] Successful release evidence would be drained to: "
                f"{selected_drain_root}"
            )
    if feature_requested:
        if vargs.allow_uncommitted:
            raise UsageRefusal(
                "--allow-uncommitted cannot be used with --from-worktree; "
                "feature-source releases require a clean caller worktree"
            )
        if vargs.ahead_check_ref is not None:
            raise UsageRefusal(
                "--ahead-check-ref does not apply with --from-worktree; "
                "this mode pins the checked-out branch to origin/<branch>"
            )
        groups = transaction.project_git_family_groups(
            repo_root, [configs[name] for name in release_scope],
        )
        if len(groups) != 1:
            raise UsageRefusal(
                "--from-worktree currently supports one Git family per release; "
                "select projects from one worktree"
            )
    elif not vargs.dry_run and not vargs.resume:
        try:
            origin_main_snapshots = _preflight_multi_family_release_tag_support(
                repo_root, configs, release_scope,
                config_path=cfg_path, git_auth=git_auth,
                source_mode=source_mode,
            )
        except CmruError as exc:
            _exit_for_domain_error(exc)
        except _DOMAIN_ERRORS as exc:
            log_error(str(exc))
            sys.exit(1)

    if not getattr(vargs, "resume", None) and "cmru" in release_scope:
        try:
            selected_families = transaction.project_git_family_groups(
                repo_root, [configs[name] for name in release_scope],
            )
            cmru_precondition_base = _release_gate_preconditions_before_dispatch(
                repo_root, cfg_path, configs, release_scope, vargs, git_auth=git_auth,
                report=len(selected_families) <= 1, source_mode=source_mode,
            )
        except CmruError as exc:
            _exit_for_domain_error(exc)
        except _DOMAIN_ERRORS as exc:
            log_error(str(exc))
            sys.exit(1)

    if not getattr(vargs, "resume", None):
        try:
            _release_handler_preconditions(
                repo_root, cfg_path, configs, release_scope, vargs, git_auth=git_auth,
                source_mode=source_mode,
            )
        except CmruError as exc:
            _exit_for_domain_error(exc)
        except _DOMAIN_ERRORS as exc:
            log_error(str(exc))
            sys.exit(1)

    dispatched = _dispatch_independent_git_families(
        "release",
        rest,
        cfg_path,
        repo_root,
        configs,
        release_scope,
        original_target=vargs.target,
        origin_main_snapshots=origin_main_snapshots,
        forward_from=vargs,
    )
    if dispatched is not None:
        sys.exit(dispatched)

    # The normal command is a launcher, never a publisher from the caller's
    # checkout: the checked-out commit is the default source,
    # --from-origin-main opts into the fetched snapshot, and --from-worktree pins
    # a clean named feature branch to its matching origin ref. All three run in an
    # isolated worktree. Local-only *commits* are advisory (KI-238: the shared
    # refs/heads/main is advanced by concurrent sessions, so ahead commits warn,
    # naming the released paths they touch, but never refuse; see
    # local_main_divergence_report below).
    # Uncommitted work is still fail-closed, but only when it touches a released
    # project's own path (--allow-uncommitted overrides): otherwise it would be
    # silently left out with no warning, since the build never looks at it.
    try:
        launcher_identity = None
        if not vargs.dry_run:
            launcher_identity = _record_release_controller_identity("launcher")
            log_info(
                "CMRU release controller: "
                f"version={launcher_identity['version']} "
                f"wheel-sha256={launcher_identity['wheel_sha256']} "
                f"installed-files-sha256={launcher_identity['distribution_sha256']}"
            )
        transaction_root = transaction.source_git_root_for_projects(
            repo_root, [configs[name] for name in release_scope]
        )
        feature_source_branch = None
        feature_source_commit = None
        feature_source_expected = feature_requested
        if feature_requested and preflight_snapshot_handoff is not None:
            raise UsageRefusal(
                "--from-worktree cannot use the internal origin/main preflight handoff"
            )
        preflighted_base = _consume_release_snapshot_handoff(
            transaction_root, preflight_snapshot_handoff,
        )
        child_args = _child_release_args(
            rest, cfg_path, repo_root, source_git_root=transaction_root,
            target_override=",".join(release_scope), original_target=vargs.target,
            forward_from=vargs,
        )
        # KI-254: a read-only dry run must not take the exclusive release lock.
        # There is no separate planning path to hoist above the transaction -- the
        # launch, workspace lifecycle and child run are one interleaved block -- so
        # the lock is acquired only by the mutating path.
        release_lock_scope = (
            contextlib.nullcontext()
            if vargs.dry_run
            else transaction.release_lock(transaction_root)
        )
        with release_lock_scope:
            if feature_requested and not vargs.resume:
                try:
                    feature_source_branch, feature_source_commit = _preflight_feature_worktree_source(
                        transaction_root, repo_root, git_auth=git_auth,
                    )
                except RuntimeError as exc:
                    detail = str(exc)
                    if (
                        "cannot inspect origin branch refs/heads/" in detail
                        or "could not fetch origin/" in detail
                    ):
                        advice = _main_tree_secret_advice(
                            cfg_path, repo_root, configs, release_scope,
                        )
                        raise RuntimeError(f"{detail}\n{advice}") from exc
                    raise
            if (
                cmru_precondition_base is not None
                and not feature_requested
                and preflighted_base is None
            ):
                preflighted_base = cmru_precondition_base
            if preflighted_base is not None:
                verified_base = _release_source_commit(
                    transaction_root, source_mode, git_auth=git_auth,
                )
                if verified_base != preflighted_base:
                    raise RefusedBeforeChange(
                        f"the {source_mode} release source changed after preflight "
                        f"(checked {preflighted_base}, now {verified_base}); "
                        "rerun the release so every family is checked against "
                        "one consistent snapshot"
                    )
            # Not --dry-run: a preview has no publish step to protect, and "I have
            # local edits I haven't committed yet" is exactly when you'd run one.
            if (
                not vargs.resume
                and not vargs.dry_run
                and (source_mode == "head" or not vargs.allow_uncommitted)
            ):
                # release actually iterates `ordered` (== project_order), which is
                # independently configurable from the default target — check
                # what will really run, not a possibly different default.
                dirty = _uncommitted_release_paths(transaction_root, ordered, release_scope)
                if dirty:
                    for name, files in dirty.items():
                        log_error(f"{name}: uncommitted changes — {', '.join(files)}")
                    from cli_extended import CliFailure

                    raise CliFailure(
                        "Uncommitted local changes touch the project path(s) above. "
                        + (
                            "The checked-out feature commit is the release source, so these "
                            "uncommitted paths cannot enter it. Restore them or commit and push "
                            "the intended change, then rerun."
                            if feature_requested else
                            "The checked-out commit is the default release source, so these "
                            "uncommitted paths cannot enter the tag. Commit them and rerun; "
                            "--allow-uncommitted is valid only with --from-origin-main."
                            if source_mode == "head" else
                            "origin/main is the only default release source, so this run would "
                            "silently leave them out. Commit (and push) them first, or "
                            "pass --allow-uncommitted to release without them."
                        ),
                        exit_code=exit_codes.REFUSED,
                    )

            if getattr(vargs, "resume", None):
                workspace = transaction.resume_workspace(
                    transaction_root, Path(vargs.resume), git_auth=git_auth,
                )
                source = transaction.read_release_source(transaction_root, workspace)
                feature_source = source is not None
                feature_source_expected = feature_source
                recorded_source_mode = transaction.read_release_source_mode(
                    transaction_root, workspace, feature_source=feature_source,
                )
                requested_origin_main = bool(getattr(vargs, "from_origin_main", False))
                if requested_origin_main and recorded_source_mode != "origin-main":
                    raise UsageRefusal(
                        f"retained release {workspace.branch} records source mode "
                        f"{recorded_source_mode!r}; a resume cannot switch it to 'origin-main'"
                    )
                source_mode = recorded_source_mode
                if feature_source and vargs.allow_uncommitted:
                    raise UsageRefusal(
                        "--allow-uncommitted cannot be used with a feature-source resume; "
                        "the retained candidate is already pinned to committed source"
                    )
                if source_mode == "head" and vargs.allow_uncommitted:
                    raise UsageRefusal(
                        "--allow-uncommitted cannot be used with a retained head release; "
                        "the candidate is already pinned to a committed source"
                    )
                if feature_source and vargs.ahead_check_ref is not None:
                    raise UsageRefusal(
                        "--ahead-check-ref does not apply to a feature-source resume; "
                        "the candidate is bound to its recorded source and origin branch"
                    )
                if feature_requested and not feature_source:
                    raise UsageRefusal(
                        "--from-worktree with --resume requires a retained feature-source transaction"
                    )
                dirty = {}
                if (
                    not feature_source
                    and source_mode != "head"
                    and not vargs.dry_run
                    and not vargs.allow_uncommitted
                ):
                    dirty = _uncommitted_release_paths(
                        transaction_root, ordered, release_scope,
                    )
                if dirty:
                    for name, files in dirty.items():
                        log_error(f"{name}: uncommitted changes — {', '.join(files)}")
                    from cli_extended import CliFailure

                    source_note = (
                        "The checked-out feature commit is the release source, so uncommitted "
                        "paths cannot enter it. Restore them and rerun."
                        if feature_requested else
                        "origin/main is the only default release source, so this run would "
                        "silently leave them out. Commit (and push) them first, or pass "
                        "--allow-uncommitted to release without them."
                    )
                    raise CliFailure(
                        "Uncommitted local changes touch the project path(s) above. "
                        + source_note,
                        exit_code=exit_codes.REFUSED,
                    )
                current_scope = transaction.read_release_scope_for_path(workspace.path)
                if current_scope != resume_scope:
                    raise RefusedBeforeChange(
                        "retained release scope changed while acquiring its lock; "
                        "inspect the candidate and retry"
                    )
                transaction.assert_resume_workspace_committed(workspace.path)
                candidate_config_paths = _project_config_paths_in_candidate(
                    transaction_root, workspace.path, cfg_path, configs,
                    release_scope,
                )
                candidate_release_policies = {
                    name: _project_release_policy_in_candidate(
                        workspace.path, name, candidate_config_paths[name],
                    )
                    for name in release_scope
                }
                _assert_resume_candidate_is_safe_to_replay(
                    transaction_root, workspace, release_scope, configs,
                    git_auth=git_auth,
                    release_policies=candidate_release_policies,
                    feature_source=feature_source,
                )
                if feature_source:
                    if "--from-worktree" not in child_args:
                        child_args.append("--from-worktree")
                    recorded_results = transaction.read_release_results(
                        transaction_root, workspace,
                    )
                    if recorded_results and set(recorded_results) == set(release_scope):
                        raise UsageRefusal(
                            "this feature-source candidate has already published every project; "
                            f"its PR branch is retained at origin/{workspace.branch}. After a "
                            "merge that preserves the tagged commits, use `cmru abandon` to retire it"
                        )
                if not vargs.dry_run:
                    if any(policy[1] for policy in candidate_release_policies.values()):
                        _require_local_tag_inspection_support(transaction_root)
            else:
                base = (
                    feature_source_commit
                    if feature_source_commit is not None
                    else preflighted_base or _release_source_commit(
                        transaction_root, source_mode, git_auth=git_auth,
                    )
                )
                if (
                    cmru_precondition_base is not None
                    and base != cmru_precondition_base
                ):
                    raise RefusedBeforeChange(
                        _release_source_changed_retry_message(dry_run=vargs.dry_run)
                    )
                snapshot_config_paths = _project_config_paths_at_snapshot(
                    transaction_root, base, cfg_path, configs, release_scope,
                    source_mode=(
                        "worktree" if feature_source_branch is not None else source_mode
                    ),
                )
                if not vargs.dry_run:
                    if any(
                        _project_git_tag_policy_at_snapshot(
                            transaction_root, base, configs[name],
                            project_config_rel=snapshot_config_paths[name],
                            source_mode=(
                                "worktree" if feature_source_branch is not None else source_mode
                            ),
                        )
                        for name in release_scope
                    ):
                        _require_local_tag_inspection_support(transaction_root)
                initial_tag_refs = None
                if not vargs.dry_run:
                    initial_tag_refs = _read_origin_tag_refs(
                        transaction_root,
                        git_auth=git_auth,
                        context="capture origin release tags before the transaction",
                    )
                if feature_source_branch is None:
                    check_ref = vargs.ahead_check_ref or "main"
                    divergence = transaction.local_main_divergence_report(
                        transaction_root, ref=check_ref,
                        against=(base if source_mode == "origin-main" else "origin/main"),
                        paths=_project_relative_roots(transaction_root, configs, release_scope),
                    )
                    _report_main_divergence(
                        divergence,
                        label="Local main" if check_ref == "main" else repr(check_ref),
                        verb="release", base=base, source_mode=source_mode,
                    )
                workspace = transaction.create_workspace(
                    repo_root, base=base, scope=','.join(release_scope),
                    source_git_root=transaction_root,
                    git_auth=git_auth,
                    require_remote_branch_absent=feature_source_branch is not None,
                    feature_source=feature_source_branch is not None,
                    source_mode=(
                        "worktree" if feature_source_branch is not None else source_mode
                    ),
                )
                if selected_drain_root is not None:
                    transaction._require_release_drain_root_outside_transaction(
                        selected_drain_root, workspace.path,
                    )
                if feature_source_branch is not None:
                    try:
                        transaction.write_release_source(
                            transaction_root, workspace, branch=feature_source_branch,
                            commit=feature_source_commit,
                        )
                    except Exception:
                        try:
                            transaction.remove_workspace(workspace)
                        except Exception as cleanup_exc:
                            log_error(
                                "feature-source identity could not be recorded and its new "
                                f"worktree could not be removed ({cleanup_exc}); inspect "
                                f"{workspace.path} before any release action"
                            )
                        raise
                    feature_source_expected = True
                if initial_tag_refs is not None:
                    transaction.write_release_tag_snapshot(
                        transaction_root, workspace, initial_tag_refs,
                    )
            log_info(
                f"Release source: {_snapshot_source_name(transaction_root, workspace.base, source_mode=source_mode)} "
                f"{workspace.base[:12]} (mode {source_mode})"
            )
            log_info(
                f"Release transaction {workspace.branch}: "
                f"snapshot {workspace.base[:12]} at {workspace.path}"
            )
            if getattr(vargs, "resume", None) and selected_drain_root is not None:
                transaction._require_release_drain_root_outside_transaction(
                    selected_drain_root, workspace.path,
                )
            transaction.clear_plan_refused(transaction_root, workspace)
            rc = transaction.run_child(
                workspace, child_args, project_names=release_scope,
                credentials=_credential_handoff(github_config, configs, release_scope),
                controller_identity=launcher_identity,
            )
            if rc == 0:
                retained: list[Path] = []
                discarded = set(vargs.discard or ())
                retain_logs = "logs" not in discarded
                retain_artifacts = "artifacts" not in discarded
                retain_evidence = "evidence" not in discarded
                has_declared_evidence = any(
                    bool(getattr(configs.get(name), "evidence_paths", ()) or ())
                    for name in configs
                )
                release_results = transaction.read_release_results(transaction_root, workspace)
                if retain_logs or retain_artifacts or (retain_evidence and has_declared_evidence):
                    retention_kwargs = {
                        "retain_logs": retain_logs,
                        "retain_artifacts": retain_artifacts,
                        "retain_evidence": retain_evidence,
                    }
                    if selected_drain_root is not None:
                        retention_kwargs["drain_root"] = selected_drain_root
                        retention_kwargs["drain_root_resolved"] = True
                    retained = transaction.retain_success_outputs(
                        repo_root,
                        workspace,
                        configs,
                        release_results,
                        **retention_kwargs,
                    )
                if rollout.has_destinations(configs, release_scope, "after_release"):
                    _report_rollout_outcomes(rollout.run_post_transaction(
                        configs, release_scope, retained, release_results,
                        channel="released", commit=_git(workspace.path, "rev-parse", "HEAD"),
                    ))
                _report_successful_release_retention(
                    retained,
                    drain_root=selected_drain_root,
                )
                source = transaction.read_release_source(transaction_root, workspace)
                feature_source = source is not None
                if feature_source_expected and not feature_source:
                    raise UnsafeRecord(
                        "the feature-source transaction lost its source identity record; "
                        f"candidate {workspace.path} on branch {workspace.branch} was retained"
                    )
                candidate_pushed = transaction.backup_was_pushed(
                    transaction_root, workspace,
                )
                if feature_source and not candidate_pushed:
                    local_candidate_sha = _git(workspace.path, "rev-parse", "HEAD")
                    existing_candidate_sha = transaction._origin_branch_oid(
                        transaction_root, workspace.branch, git_auth=git_auth,
                    )
                    if existing_candidate_sha is not None:
                        if vargs.dry_run or existing_candidate_sha != local_candidate_sha:
                            raise UnsafeRecord(
                                f"origin/{workspace.branch} exists at {existing_candidate_sha[:12]} "
                                "without this transaction's ownership marker; candidate "
                                f"{workspace.path} was retained for inspection"
                            )
                        # Recover the narrow crash window where the first candidate
                        # push reached origin but the process stopped before writing
                        # the local ownership marker. The ref already equals this
                        # transaction's exact HEAD, so no overwrite occurs.
                        transaction.mark_backup_pushed(transaction_root, workspace)
                        candidate_pushed = True
                if release_results and not candidate_pushed:
                    raise UnsafeRecord(
                        "the release transaction has published results but no durable "
                        f"candidate-branch ownership record; candidate {workspace.path} was retained"
                    )
                if vargs.dry_run and vargs.resume:
                    log_info(
                        f"[DRY RUN] Existing release candidate {workspace.path} on branch "
                        f"{workspace.branch} was retained unchanged."
                    )
                elif vargs.dry_run:
                    transaction.remove_workspace(workspace)
                    transaction.forget_release_scope(transaction_root, workspace)
                    log_info(
                        "[DRY RUN] Release preview complete; no release branch was pushed and "
                        "the isolated worktree was removed."
                    )
                elif feature_source and candidate_pushed and not vargs.dry_run:
                    candidate_sha = _git(workspace.path, "rev-parse", "HEAD")
                    remote_candidate_sha = transaction.fetch_origin_branch(
                        transaction_root, workspace.branch, git_auth=git_auth,
                    )
                    progress_sha = transaction.read_release_progress(
                        transaction_root, workspace,
                    )
                    if remote_candidate_sha != candidate_sha or progress_sha != candidate_sha:
                        raise UnsafeRecord(
                            "the completed feature candidate, its progress record, and "
                            "origin candidate branch do not name the same final commit; "
                            f"candidate {workspace.path} on branch {workspace.branch} was retained"
                        )
                    if release_results:
                        log_info(
                            f"Release published from feature source {source['source_ref']} at "
                            f"{source['source_commit'][:12]}; retained PR candidate "
                            f"origin/{workspace.branch} at {candidate_sha[:12]}."
                        )
                        log_warn(
                            "The release is public while its PR may still be open or blocked. "
                            "Merge the PR without squash or rebase to preserve the tagged commit; "
                            "CMRU did not update origin/main or local main."
                        )
                    else:
                        log_info(
                            "No public release result was recorded; retained candidate "
                            f"origin/{workspace.branch} at {candidate_sha[:12]} for inspection. "
                            "CMRU did not update origin/main or local main."
                        )
                else:
                    if candidate_pushed:
                        candidate_sha = _git(workspace.path, "rev-parse", "HEAD")
                        remote_candidate_sha = transaction.fetch_origin_branch(
                            transaction_root, workspace.branch, git_auth=git_auth,
                        )
                        if remote_candidate_sha != candidate_sha:
                            raise UnsafeRecord(
                                "the completed release candidate and its release branch do not "
                                "name the same final commit; candidate "
                                f"{workspace.path} on branch {workspace.branch} was retained"
                            )
                        log_info(
                            f"Release branch retained at origin/{workspace.branch} at "
                            f"{candidate_sha[:12]}; it carries the tagged release commit. "
                            f"Retire it with `cmru abandon {workspace.branch}`."
                        )
                    else:
                        log_info("No release branch was pushed; there was no release to retain.")
                    transaction.remove_workspace(workspace)
                    transaction.forget_release_scope(transaction_root, workspace)
                    if _sync_local_main_and_report(transaction_root, git_auth=git_auth):
                        log_info("Local main synced with origin/main.")
                    log_info(
                        "Release transaction complete; isolated worktree removed."
                        + (
                            " The origin release branch was retained."
                            if candidate_pushed else ""
                        )
                    )
            elif transaction.plan_was_refused(transaction_root, workspace):
                if vargs.resume:
                    log_error(
                        "Release plan refused before any project started; the "
                        f"existing candidate {workspace.path} on branch "
                        f"{workspace.branch} was retained for inspection. "
                        "Resolve the refusal before retrying or abandoning it."
                    )
                else:
                    # A new workspace has no prior work or remote backup to
                    # preserve when its first release-plan check refuses.
                    feature_source = feature_source_expected or transaction.read_release_source(
                        transaction_root, workspace,
                    ) is not None
                    transaction.remove_workspace(workspace)
                    transaction.forget_release_scope(transaction_root, workspace)
                    if not feature_source:
                        _sync_local_main_and_report(transaction_root, git_auth=git_auth)
                    log_error(
                        "Release plan refused before any project started; no changes "
                        "were made (see the error above). Worktree discarded."
                    )
            elif (
                vargs.dry_run and not vargs.resume
                and not transaction.backup_was_pushed(transaction_root, workspace)
                and not transaction.read_release_results(transaction_root, workspace)
            ):
                # KI-91: a dry run's child stops before the candidate push, so a
                # failed NEW dry-run candidate exists only locally, with nothing to
                # inspect that the error above did not already say. Retaining it
                # left a worktree and branch that `cmru abandon` withheld (no scope
                # record is written for a dry run). A resumed dry run is not ours
                # to discard; a candidate with a pushed backup or a result is never
                # a dry run's and keeps the retained path below.
                transaction.remove_workspace(workspace)
                transaction.forget_release_scope(transaction_root, workspace)
                log_error(
                    "Release dry run failed (see the error above); its disposable "
                    f"worktree {workspace.path} and branch {workspace.branch} were "
                    "discarded. No tags were pushed, nothing was built or published."
                )
            else:
                # Promotion is now the final step of every project's
                # candidate cycle. A failed project therefore leaves its
                # source commit on the retained candidate branch while
                # origin/main contains only earlier, fully completed
                # projects. Never manufacture a revert commit for a
                # candidate whose public artifact may already exist.
                feature_source = feature_source_expected or transaction.read_release_source(
                    transaction_root, workspace,
                ) is not None
                promotion_failure = (
                    None
                    if feature_source
                    else transaction.read_release_promotion_failure(
                        transaction_root, workspace,
                    )
                )
                if feature_source:
                    log_error(
                        "Feature-source release did not complete; origin/main and local main "
                        f"were not updated. Candidate branch origin/{workspace.branch} was "
                        "retained for inspection."
                    )
                elif promotion_failure is not None:
                    log_error(
                        "The release artifacts are published and the release branch "
                        f"origin/{workspace.branch} carries tagged commit "
                        f"{promotion_failure['candidate_commit']}; origin/main was NOT "
                        "advanced. Local main was left untouched. Recovery: merge "
                        f"origin/{workspace.branch} into main (fast-forward or --no-ff, "
                        "preserving the tagged SHA), then run "
                        f"`cmru abandon {workspace.branch}`."
                    )
                else:
                    log_error(
                        "Release candidate was not promoted; origin/main was left "
                        "at the last fully completed project. The durable candidate "
                        f"branch {workspace.branch} was retained for inspection."
                    )
                # REL-06: say where the candidate is BEFORE any best-effort caller
                # sync, so the path is never lost behind a sync problem.
                if promotion_failure is not None:
                    log_error(
                        f"The published release was retained at {workspace.path} on branch "
                        f"{workspace.branch}; do not repeat the release. Follow the merge "
                        "recovery above, then retire the branch with `cmru abandon`."
                    )
                else:
                    log_error(
                        f"Release transaction failed; retained {workspace.path} "
                        f"on branch {workspace.branch} for inspection. Follow the recovery "
                        "steps printed above: `cmru release --resume` works only when no "
                        "release tag was left behind (a failed build rolls its tag back "
                        "automatically); once publishing has started the tag is kept and "
                        "the candidate must be abandoned and re-released."
                    )
                if not feature_source and promotion_failure is None:
                    _sync_local_main_and_report(transaction_root, git_auth=git_auth)
            sys.exit(rc)
    except CmruError as exc:
        _exit_for_domain_error(exc)
    except _DOMAIN_ERRORS as exc:
        # Retention of the candidate worktree already happened above (a failed
        # child leaves it in place); any other exception type is a bug and
        # propagates with its traceback.
        log_error(str(exc))
        sys.exit(1)


def _release_gates_plan(
    repo_root: Path, workspace: transaction.ReleaseWorkspace, requested: Optional[str],
    *, dry_run: bool,
) -> Optional[str]:
    """The transaction's ``--skip-gates`` reason (``None`` = gated), recorded once.

    A new transaction records what its flag selected; a retry (``--resume``)
    uses the recorded choice, and the launcher already refused a flag given with
    ``--resume``. A flag that contradicts an existing record refuses here too,
    because silently preferring either side would change what was gated
    (CMRU-SKIP-01). A dry run records nothing.
    """
    from cmru.version import ReleasePlanRefused

    try:
        recorded = transaction.read_release_gates(repo_root, workspace)
    except RuntimeError as exc:
        raise ReleasePlanRefused(
            f"retained transaction {workspace.branch} has an unusable gates record: {exc}. "
            "CMRU will not guess whether this release skips its gates; inspect the candidate, "
            "then abandon it"
        ) from exc
    if recorded is None:
        if not dry_run:
            transaction.write_release_gates(repo_root, workspace, requested)
        return requested
    reason = recorded["reason"]
    if requested is not None and requested != reason:
        raise ReleasePlanRefused(
            f"retained transaction {workspace.branch} recorded "
            + ("--skip-gates " + repr(reason) if reason is not None else "gated (no --skip-gates)")
            + f"; it cannot change to --skip-gates {requested!r}. Resume without --skip-gates, "
            "or abandon the candidate and start a new release"
        )
    return reason if isinstance(reason, str) else None


def _announce_gates_skipped(release_names: Sequence[str], reason: Optional[str]) -> None:
    """Make an ungated release impossible to miss, and export it to the publishers.

    Sets (or clears) the protected ``CMRU_RELEASE_GATES_SKIPPED`` input that the
    release-body builder reads, so the reason is public in every project's
    GitHub Release body.
    """
    from cmru.release_notes import GATES_SKIPPED_ENV

    if reason is None:
        os.environ.pop(GATES_SKIPPED_ENV, None)
        return
    os.environ[GATES_SKIPPED_ENV] = reason
    log_warn(f"release gates skipped by operator: {reason}")
    for name in release_names:
        log_info(f"{name}: phase run-tests: skipped (operator: {reason})")


def _resolve_versions_for_release(
    repo_root: Path, candidate_root: Path, vargs, release_names: Sequence[str], *, expected_base: str,
) -> bool:
    """Resolve and commit version inputs only when the release option requests it."""
    if getattr(vargs, "_release_versions_resolved", False):
        return True
    if not getattr(vargs, "resolve_versions", False) or not release_names:
        return False

    # release never resolves implicitly; this asks for it once.
    dry_run = bool(getattr(vargs, "dry_run", False))
    head = _git(repo_root, "rev-parse", "HEAD")
    if head != expected_base:
        raise UnsafeRecord(
            "--resolve-versions requires the untouched committed release base; "
            f"candidate HEAD is {head[:12]}, expected {expected_base[:12]}"
        )
    changed = _worktree_changed_paths(repo_root)
    if changed:
        raise RefusedBeforeChange(
            "--resolve-versions requires a clean release candidate before resolution; "
            "changed paths: " + ", ".join(changed[:8])
        )

    config_reference = getattr(vargs, "config", None)
    if not config_reference:
        raise UnsafeRecord(
            "release transaction did not receive its pinned CMRU config path"
        )
    config_path = Path(config_reference).expanduser()
    if not config_path.is_absolute():
        config_path = candidate_root / config_path
    resolved_config = config_path.resolve()
    try:
        resolved_config.relative_to(candidate_root.resolve())
    except ValueError as exc:
        raise RefusedBeforeChange(
            "--resolve-versions requires the selected CMRU config to be committed "
            "inside the release transaction; resolve external config before release"
        ) from exc
    config_path = resolved_config
    config_relative = config_path.relative_to(candidate_root.resolve())
    if not _git(
        candidate_root, "ls-tree", "--name-only", expected_base,
        "--", config_relative.as_posix(),
    ):
        raise RefusedBeforeChange(
            "--resolve-versions requires the selected CMRU config to be tracked at the "
            "release transaction's committed base"
        )
    argv = ["resolve"]
    argv.extend(("--config", str(config_path)))
    if dry_run:
        argv.append("--dry-run")

    from cmru.versions import main as versions_main

    log_info(
        "Resolving versions in the committed release candidate"
        + (" (dry run)" if dry_run else "")
    )
    result = versions_main(argv)
    if result not in (None, 0):
        raise SystemExit(result)
    vargs._release_versions_resolved = True
    if dry_run:
        return True

    changed = _worktree_changed_paths(repo_root)
    if not changed:
        return True
    subprocess.run(["git", "add", "-A", "--", *changed], cwd=repo_root, check=True)
    run_local_git(
        repo_root, "commit", "-m", "chore: resolve versions for release",
        "-m", f"{RELEASE_CANDIDATE_TRAILER}: version resolution", check=True,
    )
    log_info("Committed resolved version inputs to the release candidate")
    return True


def _release_dev_build_internal_targets(
    config_path: Path | None, candidate_root: Path, configs, project_names: Sequence[str],
) -> list[tuple[str, str]]:
    """Find selected internal targets whose committed records carry dev-build."""
    from cmru.version_config import deep_merge_versions, parse_versions_section
    from cmru.version import ReleasePlanRefused

    def versions_at(path: Path) -> dict:
        try:
            contents = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except UnicodeDecodeError as exc:
            raise ReleasePlanRefused(
                f"cannot decode release version records in {path}: {exc}"
            ) from exc
        except OSError as exc:
            raise ReleasePlanRefused(
                f"cannot read release version records from {path}: {exc}"
            ) from exc
        try:
            document = tomllib.loads(contents)
            return parse_versions_section(
                document.get("versions"), f"{path} [versions]",
            )
        except (tomllib.TOMLDecodeError, ValueError) as exc:
            raise ReleasePlanRefused(
                f"cannot parse release version records in {path}: {exc}"
            ) from exc

    root_versions = (
        versions_at(config_path)
        if config_path is not None and config_path.name == ORCHESTRATION_CONFIG_FILENAME else {}
    )
    root_targets = root_versions.get("targets", {})
    if not isinstance(root_targets, dict):
        root_targets = {}
    records: list[tuple[str, str]] = []
    root_dev_targets: set[str] = set()
    reason = (
        "the internal pin was selected in the dev-build regime and does not prove "
        "a released artifact"
    )

    def is_internal_dev(target: object) -> bool:
        if not isinstance(target, dict):
            return False
        oci = target.get("oci")
        resolved = target.get("resolved")
        return (
            isinstance(oci, dict) and oci.get("internal", False) is True
            and isinstance(resolved, dict)
            and resolved.get("resolved_regime") == "dev-build"
        )

    for target_id, target in root_targets.items():
        if is_internal_dev(target):
            root_dev_targets.add(target_id)
            records.append((f"root:{target_id}", reason))

    for name in project_names:
        project = configs.get(name) if isinstance(configs, Mapping) else None
        project_root = getattr(project, "project_root", None)
        if project_root is None:
            project_config = candidate_root / name / PROJECT_CONFIG_FILENAME
        else:
            project_root = Path(project_root)
            if not project_root.is_absolute():
                project_root = candidate_root / project_root
            project_config = project_root / PROJECT_CONFIG_FILENAME
        local_versions = versions_at(project_config)
        local_targets = local_versions.get("targets", {})
        if not isinstance(local_targets, dict):
            continue
        for target_id, overlay in local_targets.items():
            base = root_targets.get(target_id, {})
            merged = deep_merge_versions(
                base if isinstance(base, dict) else {},
                overlay if isinstance(overlay, dict) else {},
            )
            if not is_internal_dev(merged):
                continue
            # A local declaration that inherits the same root record does not
            # create another affected target; report the shared record once.
            if target_id in root_dev_targets and not (
                isinstance(overlay, dict) and "resolved" in overlay
            ):
                continue
            records.append((f"{name}:{target_id}", reason))
    return records


def _check_release_dev_versions(
    config_path: Path | None, candidate_root: Path, configs, project_names: Sequence[str], vargs,
) -> None:
    """Refuse internal dev-build pins unless this release explicitly accepts them."""
    from cmru.version import ReleasePlanRefused

    if not project_names or (
        getattr(vargs, "dry_run", False)
        and getattr(vargs, "resolve_versions", False)
    ):
        return
    affected = _release_dev_build_internal_targets(
        config_path, candidate_root, configs, project_names,
    )
    if not affected:
        return
    if getattr(vargs, "allow_dev_versions", False):
        for target, reason in affected:
            log_warn(
                "release override --allow-dev-versions: "
                f"{target} has resolved_regime=dev-build; reason: {reason}"
            )
        return
    details = "; ".join(
        f"{target} (resolved_regime=dev-build): {reason}"
        for target, reason in affected
    )
    raise ReleasePlanRefused(
        "release refuses dev-build records for internal target(s): " + details
        + ". Run `cmru versions resolve` under the released regime, or pass "
        "`cmru release --resolve-versions` to refresh inside this transaction."
    )


def _release_child(
    vargs, repo_root: Path, configs, ordered, project_order,
    selected_names: List[str], github_config, env_config, git_auth,
) -> None:
    """The in-worktree half of ``release``: detect, tag, push, build, publish."""
    from cmru.version import ReleasePlanRefused, release_cmd, detect_changed_projects

    # A caller's exported value must never reach a step that runs before the
    # transaction's own gates decision (e.g. the dry-run external-version prepare).
    from cmru.release_notes import GATES_SKIPPED_ENV
    os.environ.pop(GATES_SKIPPED_ENV, None)
    workspace = _transaction_workspace_from_env(repo_root)
    source = (
        transaction.read_release_source(repo_root, workspace)
        if isinstance(workspace, transaction.ReleaseWorkspace) else None
    )
    feature_source = source is not None
    if feature_source != bool(getattr(vargs, "from_worktree", False)):
        candidate_path = getattr(workspace, "path", repo_root)
        raise UnsafeRecord(
            "release child source mode does not match its recorded transaction identity; "
            f"candidate {candidate_path} was retained without release actions"
        )

    if not vargs.dry_run:
        identity = _release_child_controller_identity(repo_root, selected_names)
        log_info(
            "CMRU transaction controller: "
            f"version={identity['version']} "
            f"wheel-sha256={identity['wheel_sha256']} "
            f"installed-files-sha256={identity['distribution_sha256']}"
        )

    selected_ordered = {name: ordered[name] for name in selected_names}

    # Scope to what this run will actually touch *before* computing the plan
    # (not by filtering the result afterward): an unrelated orchestrated
    # project's degenerate tag state must not abort a target-scoped run
    # that never touches it.
    release_scope = selected_names
    scoped_for_plan = {name: ordered[name] for name in release_scope}
    # A configured release-body handler (`oci-image-release`) is validated for
    # EVERY selected project before anything else can happen: before a dry run's
    # external-version `prepare` step below (which executes project code and may
    # write files), before the plan, and so before any changelog write, gate, tag,
    # push or publication of any project. It is pure configuration, so it needs
    # neither the plan nor a changed-project list; an invalid handler in a project
    # that turns out unchanged is still refused. Same typed refusal and the same
    # validator as the dry-run preview and per-project preparation use.
    try:
        # ``ordered`` holds the very ProjectConfig objects ``configs`` does (it is
        # ``_ordered_configs(configs, project_order)``) and is what the plan below reads.
        _validate_release_body_handlers(repo_root, ordered, release_scope)
    except RefusedBeforeChange as exc:
        log_error(str(exc))
        transaction.mark_plan_refused(repo_root, _transaction_workspace_from_env(repo_root))
        sys.exit(exit_codes.REFUSED)
    if vargs.dry_run and getattr(vargs, "resolve_versions", False):
        _resolve_versions_for_release(
            repo_root, Path(workspace.path), vargs, selected_names,
            expected_base=workspace.base,
        )
    if vargs.dry_run:
        # External version strategies read a fact emitted by prepare. Run
        # only that declared input-discovery step in this disposable
        # transaction before the single release-plan comparison below.
        _prepare_dry_run_external_versions(
            repo_root, configs, release_scope,
            github_config=github_config, env_config=env_config,
        )
    # S12.2a/S12.2b (KI-12): the release plan — unlike a read-only `status`
    # preview or a `changelog` migration — MUST be a function of the pushed
    # repository, and a tag pushed but strictly ahead of the snapshot commit
    # MUST abort loudly rather than look identical to a genuinely unchanged
    # project (S-CLI.5: continuing here would silently produce an empty
    # release). `--allow-tag-ahead-of-head` downgrades only that one check;
    # a tag exactly AT the snapshot commit is always reported and skipped,
    # never an error. A refusal here means no project's cycle ever started
    # -- nothing was gated, promoted, or tagged -- so the parent discards
    # this worktree exactly like a success, never retaining it for
    # inspection (there would be nothing there to inspect).
    try:
        changed = detect_changed_projects(
            repo_root, scoped_for_plan,
            require_pushed_baseline=True,
            check_tag_at_head=True,
            allow_tag_ahead_of_head=vargs.allow_tag_ahead_of_head,
            git_auth=git_auth,
            known_projects=configs,
            known_project_names=_known_project_scope_names(configs),
        )
    except ReleasePlanRefused as exc:
        log_error(str(exc))
        transaction.mark_plan_refused(repo_root, _transaction_workspace_from_env(repo_root))
        sys.exit(exit_codes.REFUSED)
    changed_names = {c[0] for c in changed}

    release_names = [name for name in project_order if name in changed_names]
    if release_names:
        log_info(
            f"Release plan: {len(release_names)}/{len(project_order)} project(s) changed "
            f"— releasing in order: {', '.join(release_names)}"
        )
    else:
        log_info("Release plan: no changed projects detected; nothing to release.")
    # KI-13/S12.2e: every unchanged project already printed its own specific
    # "[INFO] Unchanged, skipping: <name> (<baseline tag> @ <reason>)" line
    # above, from inside detect_changed_projects (this isolated transaction
    # always passes check_tag_at_head=True) -- one line per project naming
    # its exact baseline and reason, not a second, bare name-only list here.
    # This also runs identically whether or not --dry-run is set (KI-14):
    # the plan above is computed once, before the dry-run/real branch below.

    # (Release-body handlers were validated for every selected project at the
    # very top of this function, before any prepare step could run.)

    # S15: declared tool dependencies for external/copy consumers
    # are verified here, alongside the tag-preflight above -- same phase (no
    # project's cycle has started), same network-touching plan-computation
    # step, same typed refusal. This is deliberately scoped to `release_names`
    # (what THIS run will actually ship), so an unrelated orchestrated
    # project's stale/unreachable tool dependency never blocks a run that
    # never touches it -- and NEVER runs when nothing changed (no network
    # call for a no-op run). It runs identically for --dry-run too, for the
    # same S-CLI.5c reason the tag preflight above does.
    try:
        _check_release_tool_dependencies(
            {name: configs[name] for name in release_names},
            configs,
            github_config=github_config,
            allow_stale=vargs.allow_stale_tool_deps,
        )
    except ReleasePlanRefused as exc:
        log_error(str(exc))
        transaction.mark_plan_refused(repo_root, _transaction_workspace_from_env(repo_root))
        sys.exit(exit_codes.REFUSED)

    # D-001: record the exact per-project version plan before any side effect,
    # or reuse a retry's recorded plan; a conflicting override refuses here.
    try:
        version_plan = _release_version_plan(
            repo_root, workspace, configs, release_names,
            minor=vargs.minor, major=vargs.major, set_version=vargs.set_version,
            dry_run=vargs.dry_run,
        )
    except ReleasePlanRefused as exc:
        log_error(str(exc))
        transaction.mark_plan_refused(repo_root, _transaction_workspace_from_env(repo_root))
        sys.exit(exit_codes.REFUSED)

    # A dry run that requested resolution has already performed its read-only
    # refresh before external prepare and plan computation. Do not resolve it a
    # second time here; real releases reach this call after recording the plan.
    if not getattr(vargs, "_release_versions_resolved", False):
        _resolve_versions_for_release(
            repo_root, Path(workspace.path), vargs, release_names,
            expected_base=workspace.base,
        )
    config_reference = getattr(vargs, "config", None)
    release_config = Path(config_reference).expanduser() if config_reference else None
    if release_config is not None and not release_config.is_absolute():
        release_config = Path(workspace.path) / release_config
    try:
        _check_release_dev_versions(
            release_config.resolve() if release_config is not None else None,
            Path(workspace.path), configs,
            release_names, vargs,
        )
    except ReleasePlanRefused as exc:
        log_error(str(exc))
        transaction.mark_plan_refused(repo_root, _transaction_workspace_from_env(repo_root))
        sys.exit(exit_codes.REFUSED)

    # KI-130: CMRU-derived versions are already known, so retain the refusal
    # before prepare. External versions need the project's declared prepare
    # step to exist in this transaction before their exact target tag can be
    # checked; run that narrow step below, before scope, candidate push or gates.
    derived_version_names = [
        name for name in release_names if _cmru_derives_version(configs[name])
    ]
    external_version_names = [
        name for name in release_names
        if getattr(configs[name], "git_tag", True)
        and _version_strategy(configs[name]).startswith("external:")
    ]
    try:
        _refuse_existing_release_targets(
            repo_root, configs, derived_version_names, version_plan,
            minor=vargs.minor, major=vargs.major, set_version=vargs.set_version,
            git_auth=git_auth,
        )
    except ReleasePlanRefused as exc:
        log_error(str(exc))
        transaction.mark_plan_refused(repo_root, _transaction_workspace_from_env(repo_root))
        sys.exit(exit_codes.REFUSED)

    prepared_project_names: Sequence[str] = ()
    if not vargs.dry_run:
        prepared_project_names = _prepare_real_external_version_inputs(
            repo_root, configs, external_version_names,
            github_config=github_config, env_config=env_config,
        )
    # Dry runs prepared external versions before plan computation above; real
    # releases prepared them after recording D-001's null external-version plan.
    try:
        _refuse_existing_release_targets(
            repo_root, configs, external_version_names, version_plan,
            minor=vargs.minor, major=vargs.major, set_version=vargs.set_version,
            git_auth=git_auth,
        )
    except ReleasePlanRefused as exc:
        log_error(str(exc))
        transaction.mark_plan_refused(repo_root, _transaction_workspace_from_env(repo_root))
        sys.exit(exit_codes.REFUSED)

    try:
        gates_skipped = _release_gates_plan(
            repo_root, workspace, getattr(vargs, "skip_gates", None), dry_run=vargs.dry_run,
        )
    except ReleasePlanRefused as exc:
        log_error(str(exc))
        transaction.mark_plan_refused(repo_root, _transaction_workspace_from_env(repo_root))
        sys.exit(exit_codes.REFUSED)
    _announce_gates_skipped(release_names, gates_skipped)

    if vargs.dry_run:
        # Preview only: show what would be tagged for every changed project, no
        # commits/gates/promotion/tags — nothing here has side effects.
        if version_plan is None:
            _preview_release_bodies(
                repo_root, ordered, release_names,
                no_build=vargs.no_build,
                minor=vargs.minor, major=vargs.major, set_version=vargs.set_version,
                known_projects=configs,
            )
            release_cmd(
                repo_root, selected_ordered,
                minor=vargs.minor, major=vargs.major, set_version=vargs.set_version,
                dry_run=True, known_projects=configs,
                known_project_names=_known_project_scope_names(configs),
            )
        else:
            # A retry previews its recorded plan, one project's exact version at a time.
            for name in release_names:
                version_flags = _release_version_flags(
                    version_plan, name,
                    minor=vargs.minor, major=vargs.major, set_version=vargs.set_version,
                )
                _preview_release_bodies(
                    repo_root, ordered, [name], no_build=vargs.no_build,
                    **version_flags, known_projects=configs,
                )
                release_cmd(
                    repo_root, {name: ordered[name]}, **version_flags,
                    dry_run=True, known_projects=configs,
                    known_project_names=_known_project_scope_names(configs),
                )
        log_info("[DRY RUN] No tags pushed, nothing built/published.")
        return

    if not release_names:
        log_info("Nothing to release (no changed projects).")
        return

    # Build all projects after another (S-REL): each project's own
    # prepare → gate → tag → build → publish → promote cycle runs to completion
    # before the next project starts. This is what lets a later project (e.g. an
    # OCI image) resolve an earlier project's (e.g. a wheel) brand-new release
    # within this SAME `cmru release` run, instead of always trailing one run
    # behind. If project N fails, its exact candidate remains on the retained
    # transaction branch and already-published projects before it are left alone.
    source = transaction.read_release_source(repo_root, workspace)
    if (source is not None) != feature_source:
        raise UnsafeRecord(
            "release child source mode does not match its recorded transaction identity; "
            f"candidate {workspace.path} was retained without release actions"
        )
    transaction.write_release_scope(repo_root, workspace, release_names)
    transaction.push_backup_branch(
        workspace, git_auth=git_auth, require_feature_source=feature_source,
    )
    log_info(f"Pushed release candidate {workspace.branch} to origin (durability).")

    released = _release_projects_sequentially(
        repo_root, configs, workspace, release_names,
        github_config=github_config, env_config=env_config,
        git_auth=git_auth,
        no_build=vargs.no_build, minor=vargs.minor, major=vargs.major,
        set_version=vargs.set_version, version_plan=version_plan,
        prepared_project_names=prepared_project_names,
        gates_skipped=gates_skipped,
    )

    if released:
        log_info(f"Released: {', '.join(released)}")
    elif vargs.no_build:
        log_info("Tagged only (--no-build); nothing built or published.")
    else:
        log_info("Nothing built or published (see per-project log above for why).")


def _non_empty(value: str) -> str:
    """argparse ``type`` for mode values: an empty string (``--remove-assets "$UNSET"``) is a usage error."""
    import argparse

    if not value.strip():
        raise argparse.ArgumentTypeError("the value must not be empty")
    return value


_GATES_REASON_MAX = 500


def _gates_reason(value: str) -> str:
    """argparse ``type`` of ``--skip-gates``: one non-empty line (inner whitespace collapsed).

    The reason is recorded and published verbatim, so it must be a real, single-line
    statement; an empty or whitespace-only one (``--skip-gates "$UNSET"``) is a usage error.
    """
    import argparse

    reason = " ".join(value.split())
    if not reason:
        raise argparse.ArgumentTypeError("the reason must not be empty")
    if len(reason) > _GATES_REASON_MAX:
        raise argparse.ArgumentTypeError(
            f"the reason is {len(reason)} characters; at most {_GATES_REASON_MAX} are allowed "
            "(it is published in the Release body)"
        )
    return reason


def _usage_error(message: str) -> None:
    from cli_extended import CliFailure

    raise CliFailure(message, exit_code=2, show_help=True)


def _abandon(args, runtime) -> int:
    """Serialize abandonment with releases, then inspect and discard candidates."""
    from cli_extended import CliFailure

    try:
        repo_root = _current_git_root()
    except _DOMAIN_ERRORS as exc:
        raise CliFailure(f"cannot inspect CMRU release worktrees: {exc}", exit_code=2) from exc
    try:
        # Keep the same lock from the initial state inspection through the
        # confirmation and cleanup. A local release cannot resume this candidate
        # while the operator is deciding whether to abandon it.
        with transaction.release_lock(repo_root):
            return _abandon_locked(args, runtime, repo_root)
    except CliFailure:
        # ``ReleaseLockHeld`` is a ``CmruError`` (hence a ``CliFailure``) with exit 4.
        raise


def _release_tag_prefixes_for_scope(
    scope: Sequence[str], configs: Mapping[str, "ProjectConfig"],
) -> tuple[str, ...]:
    prefixes = {
        getattr(configs[name], "prefix", None) or f"{name}-v"
        for name in scope
        if name in configs and getattr(configs[name], "git_tag", False)
    }
    return tuple(sorted(prefix for prefix in prefixes if isinstance(prefix, str) and prefix))


def _tag_ref_name(tag_ref: str) -> str:
    name = tag_ref.removeprefix("refs/tags/")
    return name[:-3] if name.endswith("^{}") else name


def _release_tag_ref_records(
    tag_refs: Mapping[str, str], prefixes: Sequence[str],
) -> dict[str, str]:
    return {
        ref: oid for ref, oid in tag_refs.items()
        if any(_tag_ref_name(ref).startswith(prefix) for prefix in prefixes)
    }


def _tag_records_by_name(tag_refs: Mapping[str, str]) -> dict[str, dict[str, str]]:
    records: dict[str, dict[str, str]] = {}
    for ref, oid in tag_refs.items():
        name = _tag_ref_name(ref)
        records.setdefault(name, {})[ref] = oid
    return records


def _abandon_tag_change_decision(
    repo_root: Path,
    workspace: transaction.ReleaseWorkspace,
    remote_main: str,
    tag_refs: Mapping[str, str],
    changed_tags: Sequence[str],
    remote_candidate: str | None,
    withhold_reason: str | None = None,
) -> tuple[bool, str]:
    """Decide whether changed release tags alone still withhold this candidate."""
    branch_ref = "refs/heads/" + workspace.branch
    head_result = run_local_git(
        repo_root, "rev-parse", branch_ref, capture_output=True, text=True, check=False,
    )
    head = (head_result.stdout or "").strip()
    head_is_valid = head_result.returncode == 0 and bool(
        transaction.COMMIT_ID_RE.fullmatch(head)
    )
    tag_targets = {
        name: record.get(f"refs/tags/{name}^{{}}") or record.get(f"refs/tags/{name}")
        for name, record in _tag_records_by_name(tag_refs).items()
    }
    tags_at_head = sorted(
        name for name, target in tag_targets.items() if head_is_valid and target == head
    )
    absent_changes = sorted(name for name in changed_tags if name not in tag_targets)
    ancestry_note = "not checked: candidate head is unavailable"
    if head_is_valid:
        ancestry = run_local_git(
            repo_root, "merge-base", "--is-ancestor", head, remote_main,
            capture_output=True, check=False,
        )
        if ancestry.returncode == 0:
            ancestry_note = "yes"
        elif ancestry.returncode == 1:
            ancestry_note = "no"
        else:
            ancestry_note = f"unknown (git merge-base exit {ancestry.returncode})"

    evidence = (
        f"candidate head: {head if head_is_valid else 'unavailable'}; "
        f"reachable from origin/main ({remote_main}): {ancestry_note}; "
        "origin tags pointing at candidate head: "
        + (", ".join(tags_at_head) if tags_at_head else "none")
        + f"; changed selected-scope release tags: {', '.join(changed_tags)}"
    )
    if (
        head_is_valid
        and ancestry_note == "no"
        and not tags_at_head
        and not absent_changes
        and withhold_reason is None
    ):
        return (
            True,
            evidence
            + "; retirable: origin/main does not contain the candidate head, no origin "
            "tag points at it, and every changed tag ref still exists outside it",
        )

    reasons = []
    if withhold_reason is not None:
        reasons.append(withhold_reason)
    if not head_is_valid:
        reasons.append("the candidate head cannot be verified")
    elif ancestry_note == "yes":
        reasons.append("the candidate head is reachable from origin/main")
    elif ancestry_note != "no":
        reasons.append("candidate ancestry cannot be determined")
    if tags_at_head:
        reasons.append("origin tag(s) point at the candidate head")
    if absent_changes:
        reasons.append(
            "changed selected-scope tag ref(s) disappeared: " + ", ".join(absent_changes)
        )
    verify_commands = (
        f"git rev-parse {shlex.quote(branch_ref)}; "
        f"git merge-base --is-ancestor {head or branch_ref} {remote_main}; "
        "git ls-remote --tags origin"
    )
    manual_commands = (
        f"git worktree remove {shlex.quote(str(workspace.path))}; "
        f"git branch -D {shlex.quote(workspace.branch)}"
    )
    if remote_candidate is not None:
        manual_commands += (
            f"; git push --force-with-lease={shlex.quote(branch_ref)}:{remote_candidate} "
            f"origin {shlex.quote(':' + branch_ref)}"
        )
    return (
        False,
        evidence
        + "; withholding because "
        + "; ".join(reasons)
        + "; verify with: "
        + verify_commands
        + "; if the candidate becomes untagged and unreachable, re-run "
        + f"`cmru abandon {workspace.branch} --dry-run` then `cmru abandon {workspace.branch} --yes`; "
        + "if a listed tag or Release is the intended publication, inspect it, then retire "
        + "the candidate manually with: "
        + manual_commands,
    )


def _abandon_build_worktree(args, runtime, repo_root: Path, workspace) -> int:
    """Discard one retained failed BUILD worktree (formerly ``cleanup --discard-build-worktree``)."""
    path = Path(workspace.path)
    inspected = transaction.discard_build_workspace(repo_root, path, dry_run=True)
    log_info(f"Would discard retained build worktree: {inspected.path} ({inspected.branch})")
    if args.dry_run:
        log_info("[DRY RUN] No branch, worktree, metadata, or remote state was changed.")
        return 0
    if not (getattr(args, "yes", False) or runtime.confirm("Discard the retained build worktree listed above?")):
        return 0
    transaction.discard_build_workspace(
        repo_root, path, dry_run=False, expected_workspace=inspected,
    )
    log_info(f"Discarded retained build worktree: {inspected.path} ({inspected.branch})")
    return 0


def _abandon_remote_candidate(args, runtime, repo_root: Path) -> int | None:
    """Retire an origin-only release candidate branch (KI-35); ``None`` if absent on origin.

    Only a branch whose every commit is already on origin/main is retired: the
    delete then loses no commit, and origin/main, tags and assets are untouched.
    A branch with unique commits is refused with the exact fact and the manual
    command, never deleted.
    """
    from cli_extended import CliFailure

    try:
        github_config = _require_github_config(
            load_config(_resolve_config(getattr(args, "config", None)))[8], "abandon",
        )
        git_auth = _git_auth_for_repository(github_config)
        candidate = transaction.inspect_remote_candidate(
            repo_root, args.branch, git_auth=git_auth,
        )
    except _DOMAIN_ERRORS as exc:
        raise CliFailure(
            f"cannot inspect origin candidate {args.branch}: {exc}", exit_code=2,
        ) from exc
    if candidate is None:
        return None
    print(
        f"Retire (origin-only candidate): {candidate.branch}\n"
        f"  origin tip: {candidate.oid}\n"
        f"  commits not on origin/main: {candidate.unique_commits}\n"
        "  after retirement: the origin branch and any orphan transaction sidecars are "
        "removed; origin/main, release tags and assets are unchanged"
    )
    if candidate.unique_commits:
        print(
            f"Withheld: {candidate.branch}\n"
            f"  reason: {candidate.unique_commits} commit(s) are not on origin/main\n"
            f"  inspect: git log --oneline {candidate.main_oid[:12]}..{candidate.oid[:12]}\n"
            f"  if they are unneeded: git push origin --delete {candidate.branch}"
        )
        if args.dry_run:
            log_info("[DRY RUN] No branch, worktree, metadata, or remote state was changed.")
            return exit_codes.REFUSED
        raise CliFailure(
            f"{candidate.branch} has commits that origin/main does not contain; nothing was abandoned",
            exit_code=exit_codes.REFUSED,
        )
    if args.dry_run:
        log_info("[DRY RUN] No branch, worktree, metadata, or remote state was changed.")
        return 0
    if not (getattr(args, "yes", False) or runtime.confirm(
        "Delete exactly the origin candidate branch listed above?"
    )):
        return 0
    try:
        transaction.retire_remote_candidate(repo_root, candidate, git_auth=git_auth)
    except _DOMAIN_ERRORS as exc:
        raise CliFailure(
            f"could not retire {candidate.branch}: {exc}", exit_code=exit_codes.REFUSED,
        ) from exc
    log_info(f"Retired origin candidate {candidate.branch}")
    return 0


def _abandon_orphan_sidecars(args, runtime, repo_root: Path) -> int | None:
    """Retire the sidecar files of a release transaction that has no worktree,
    no local branch and (checked by the caller) no origin branch; ``None`` when
    there are no such files.

    Sidecars outlive a candidate when its worktree and branch were removed by
    hand, or by an older cmru that did not know every sidecar name (the 7.0.0
    release left ``.untagged-publish.json`` files behind this way). They hold no
    state that anything can still resume, so retiring them touches nothing but
    those files; what they record is shown before confirmation.
    """
    from cli_extended import CliFailure

    try:
        sidecars = transaction.release_sidecar_paths(repo_root, args.branch)
    except _DOMAIN_ERRORS as exc:
        raise CliFailure(f"cannot inspect transaction sidecars for {args.branch}: {exc}", exit_code=2) from exc
    if not sidecars:
        return None
    local = run_local_git(
        repo_root, "show-ref", "--verify", "--quiet", "refs/heads/" + args.branch,
        capture_output=True, text=True, check=False,
    )
    if local.returncode == 0:
        raise CliFailure(
            f"a local branch {args.branch} exists without a registered worktree; inspect it "
            "(`git log`) and delete it by hand before its transaction sidecars can be retired",
            exit_code=exit_codes.REFUSED,
        )
    if local.returncode != 1:
        raise CliFailure(
            f"cannot tell whether a local branch {args.branch} exists: "
            + (local.stderr.strip() or f"git show-ref exit {local.returncode}"),
            exit_code=2,
        )
    workspace = transaction.ReleaseWorkspace(repo_root, repo_root, args.branch, "")
    # The sidecars are the ONLY remaining record of what this transaction
    # published. Like every other abandon path, publication evidence withholds:
    # a recorded result, an untagged publication that started, or a release-tag
    # push attempt without a confirmed-absent record, and any record that
    # cannot be read (its content is then unknown, not absent).
    withhold: list[str] = []

    def _read(label: str, reader):
        try:
            return reader(repo_root, workspace)
        except _DOMAIN_ERRORS as exc:
            withhold.append(f"the {label} record cannot be read ({exc})")
            return None

    scope = _read("scope", transaction.read_release_scope)
    results = _read("results", transaction.read_release_results) or {}
    started_record = _read("untagged-publication", transaction.read_untagged_publication_record)
    started = started_record or []
    attempts = _read("tag-attempt", transaction.read_release_tag_attempts) or {}
    absent = _read("tag-absence", transaction.read_confirmed_absent_release_tag_attempts) or {}
    unconfirmed = sorted(
        _tag_ref_name(ref) for ref, oid in attempts.items() if absent.get(ref) != oid
    )
    if started_record is None:
        # KI-98: without the record (a transaction older than it) an untagged
        # project's publication state cannot be proven, exactly as on the
        # normal abandon path. Which scope projects are untagged is a config
        # fact; an unknown project or an unreadable scope is treated as such.
        try:
            scoped_configs = load_config(_resolve_config(getattr(args, "config", None)))[1]
        except _DOMAIN_ERRORS as exc:
            raise CliFailure(
                f"cannot load project release policy to classify {args.branch}: {exc}",
                exit_code=2,
            ) from exc
        if scope is None:
            withhold.append(
                "no untagged-publication record and no readable scope: whether an untagged "
                "project published cannot be proven"
            )
        else:
            unprovable = [
                name for name in scope
                if name not in scoped_configs or not getattr(scoped_configs[name], "git_tag", False)
            ]
            if unprovable:
                withhold.append(
                    "no untagged-publication record (transaction predates it), so publication "
                    "cannot be proven for untagged project(s): " + ", ".join(unprovable)
                )
    if results:
        withhold.append(
            "recorded published result(s): "
            + ", ".join(f"{name}:{tag}" for name, tag in sorted(results.items()))
        )
    if started:
        withhold.append("untagged publication started for: " + ", ".join(sorted(started)))
    if unconfirmed:
        withhold.append(
            "release tag push attempt(s) with no confirmed-absent record: " + ", ".join(unconfirmed)
        )
    print(
        f"{'Withheld' if withhold else 'Retire'} (orphan transaction sidecars): {args.branch}\n"
        "  worktree: none registered; local branch: none; origin branch: none\n"
        f"  sidecars: {', '.join(path.name for path in sidecars)}\n"
        f"  recorded scope: {', '.join(scope) if scope else 'unavailable'}\n"
        "  recorded results: "
        + (", ".join(f"{name}:{tag}" for name, tag in sorted(results.items())) if results else "none")
        + "\n  untagged publications started: "
        + (
            "no record (transaction predates KI-98)" if started_record is None
            else ", ".join(sorted(started)) if started else "none"
        )
        + "\n  release tag push attempts: "
        + (", ".join(sorted(_tag_ref_name(ref) for ref in attempts)) if attempts else "none")
        + (
            "\n  reason: " + "; ".join(withhold)
            + "\n  the sidecars are the only record of that publication state; inspect the "
            "published tags/Releases, then remove the files by hand if they are unneeded"
            if withhold else
            "\n  after retirement: only the sidecar files above are removed; no branch, "
            "worktree, tag, Release or asset is touched"
        )
    )
    if withhold:
        if args.dry_run:
            log_info("[DRY RUN] No branch, worktree, metadata, or remote state was changed.")
            return exit_codes.REFUSED
        raise CliFailure(
            f"{args.branch} has publication evidence in its sidecars; nothing was retired",
            exit_code=exit_codes.REFUSED,
        )
    if args.dry_run:
        log_info("[DRY RUN] No branch, worktree, metadata, or remote state was changed.")
        return 0
    if not (getattr(args, "yes", False) or runtime.confirm(
        "Remove exactly the orphan transaction sidecar files listed above?"
    )):
        return 0
    transaction.forget_release_scope(repo_root, workspace)
    remaining = transaction.release_sidecar_paths(repo_root, args.branch)
    if remaining:
        raise CliFailure(
            "unknown sidecar file(s) were left in place; inspect and remove them by hand: "
            + ", ".join(str(path) for path in remaining),
            exit_code=1,
        )
    log_info(f"Retired orphan transaction sidecars of {args.branch}")
    return 0


def _abandon_locked(args, runtime, repo_root: Path) -> int:
    """Inspect and, after exact confirmation, discard candidates under release lock."""
    from cli_extended import CliFailure

    try:
        all_workspaces = transaction.list_cmru_workspaces(repo_root)
    except _DOMAIN_ERRORS as exc:
        raise CliFailure(f"cannot inspect CMRU release worktrees: {exc}", exit_code=2) from exc

    releases = [item for item in all_workspaces if transaction.workspace_purpose(item.branch) == "release"]
    if args.branch is None:
        selected = releases
    else:
        requested_path = Path(args.branch).expanduser()
        selected = [
            item for item in all_workspaces
            if item.branch == args.branch
            or (requested_path.is_absolute() and Path(item.path) == requested_path)
        ]
        if not selected and (
            args.branch.startswith("cmru-gate-") or requested_path.name.startswith("cmru-gate-")
        ):
            # A release-gate snapshot is a sidecar of the aggregate gate, not a
            # transaction: it has its own lifecycle verb with its own proofs.
            raise CliFailure(
                f"{args.branch!r} is a release-gate snapshot, not a build or release "
                "transaction; `cmru abandon` does not manage it. List it with "
                "`cmru gate-snapshots`, preview with `cmru gate-snapshots --remove --dry-run`, "
                "then remove with `cmru gate-snapshots --remove`",
                exit_code=2,
            )
        if not selected and transaction._is_release_branch(args.branch):
            # KI-35: an origin-only candidate (its worktree is long gone).
            handled = _abandon_remote_candidate(args, runtime, repo_root)
            if handled is None:
                # Neither here nor on origin: only sidecars can remain.
                handled = _abandon_orphan_sidecars(args, runtime, repo_root)
            if handled is not None:
                return handled
        if not selected:
            raise CliFailure(
                f"no exact managed CMRU build or release branch or worktree path "
                f"named {args.branch!r}"
                + (
                    "; pass the absolute path shown by `cmru worktrees`"
                    if not requested_path.is_absolute() and "/" in args.branch else ""
                ), exit_code=2,
            )
        if transaction.workspace_purpose(selected[0].branch) == "build":
            return _abandon_build_worktree(args, runtime, repo_root, selected[0])

    if not selected:
        log_info("No retained release transactions to abandon.")
        return 0

    try:
        (
            _loaded_root, scoped_configs, _loaded_order, _default_projects,
            _default_steps, _execution_mode, _step_project_order, _cleanup,
            github_config, _env_config,
        ) = load_config(_resolve_config(getattr(args, "config", None)))
        github_config = _require_github_config(github_config, "abandon")
        git_auth = _git_auth_for_repository(github_config)
    except _DOMAIN_ERRORS as exc:
        raise CliFailure(
            f"cannot load project release policy to inspect retained transactions: {exc}",
            exit_code=2,
        ) from exc

    blockers: list[tuple[transaction.ReleaseWorkspace, str, list[str], list[str]]] = []
    plans: list[tuple[
        transaction.ReleaseWorkspace,
        list[str],
        list[str],
        str | None,
        dict[str, str],
        dict[str, str],
        tuple[str, ...],
        dict[str, str],
        dict[str, str],
        bool,
        tuple[str, tuple[str, ...]] | None,
    ]] = []
    untagged_records: dict[str, list[str] | None] = {}
    for workspace in selected:
        scope: list[str] = []
        remote_assets: list[str] = []
        try:
            if workspace.is_prunable:
                raise RuntimeError("Git marks this worktree registration prunable")
            scope = transaction.read_release_scope(repo_root, workspace)
            if not scope or any(not isinstance(name, str) or not name for name in scope) or len(scope) != len(set(scope)):
                raise RuntimeError("release scope metadata is missing, malformed, or ambiguous")
            source = transaction.read_release_source(repo_root, workspace)
            feature_source = source is not None
            results = transaction.read_release_results(repo_root, workspace)
            if results and not feature_source:
                raise RuntimeError(
                    "release result metadata records a published project: "
                    + ", ".join(sorted(results))
                )
            if feature_source and results and set(results) != set(scope):
                raise RuntimeError(
                    "feature-source transaction has partial publication results; inspect the "
                    "candidate and publication state before retiring it"
                )
            if feature_source and set(results) - set(scoped_configs):
                raise RuntimeError(
                    "feature-source release results name an unknown project: "
                    + ", ".join(sorted(set(results) - set(scoped_configs)))
                )
            progress = transaction.read_release_progress(repo_root, workspace)
            if progress is None:
                raise RuntimeError("release progress metadata is missing")
            if not transaction.COMMIT_ID_RE.fullmatch(progress):
                raise RuntimeError("release progress metadata is malformed")
            base_commit = getattr(workspace.context, "base_commit", None)
            if not base_commit or not transaction.COMMIT_ID_RE.fullmatch(str(base_commit)):
                raise RuntimeError("original snapshot commit is unavailable; promotion state is ambiguous")
            remote = run_remote_git(
                repo_root, "ls-remote", "--heads", "origin",
                "refs/heads/" + workspace.branch, "refs/heads/main",
                auth=git_auth, capture_output=True, text=True, check=False,
            )
            if remote.returncode != 0:
                raise RuntimeError("could not determine origin branch state: " + (remote.stderr.strip() or "git ls-remote failed"))
            requested_refs = {
                "refs/heads/" + workspace.branch,
                "refs/heads/main",
            }
            remote_refs = transaction.parse_ls_remote_refs(
                remote.stdout, namespace="refs/heads/", description="origin branch lookup",
            )
            unexpected_refs = set(remote_refs) - requested_refs
            if unexpected_refs:
                raise RuntimeError(
                    "origin branch lookup returned unexpected ref(s): "
                    + ", ".join(sorted(unexpected_refs))
                )
            remote_candidate = remote_refs.get("refs/heads/" + workspace.branch)
            remote_main = remote_refs.get("refs/heads/main")
            if remote_main is None:
                raise RuntimeError(
                    "origin/main ref is missing; cannot determine whether release progress was promoted"
                )
            if remote_candidate is not None:
                remote_assets.append("origin/refs/heads/" + workspace.branch)
            pushed = transaction.backup_was_pushed(repo_root, workspace)
            removed = transaction.backup_was_removed(repo_root, workspace)
            expected_remote_candidate = pushed and not removed
            if expected_remote_candidate != (remote_candidate is not None):
                if not (
                    feature_source and results and pushed and not removed
                    and remote_candidate is None
                ):
                    raise RuntimeError("backup-branch marker and origin ref disagree")
            if remote_candidate is not None:
                candidate = run_local_git(
                    repo_root, "merge-base", "--is-ancestor", remote_candidate,
                    "refs/heads/" + workspace.branch,
                    capture_output=True, text=True, check=False,
                )
                if candidate.returncode != 0:
                    raise RuntimeError("origin candidate ref is not a known ancestor of the retained worktree")
            allow_missing_remote_candidate = False
            if feature_source and results:
                if not pushed:
                    raise RuntimeError(
                        "published feature transaction has no candidate-branch ownership "
                        "record; inspect it before retiring"
                    )
                candidate_tip = _git(repo_root, "rev-parse", f"refs/heads/{workspace.branch}")
                if (
                    (remote_candidate is not None and remote_candidate != candidate_tip)
                    or progress != candidate_tip
                ):
                    raise RuntimeError(
                        "published feature candidate and completed progress do not name the "
                        "same final commit"
                    )
                fetched_main = transaction.fetch_origin_branch(
                    repo_root, "main", git_auth=git_auth,
                )
                if remote_candidate is not None:
                    fetched_candidate = transaction.fetch_origin_branch(
                        repo_root, workspace.branch, git_auth=git_auth,
                    )
                else:
                    fetched_candidate = None
                if (
                    fetched_main != remote_main
                    or fetched_candidate != remote_candidate
                ):
                    raise RuntimeError("origin branch refs changed while checking PR retirement")
                merged = run_local_git(
                    repo_root, "merge-base", "--is-ancestor", candidate_tip,
                    remote_main, capture_output=True, text=True, check=False,
                )
                if merged.returncode == 1:
                    if remote_candidate is None:
                        raise RuntimeError(
                            "the origin candidate branch is absent but its published commit is "
                            "not in origin/main; keep the candidate worktree and recover the PR"
                        )
                    raise RuntimeError(
                        "the published feature candidate is not yet an ancestor of origin/main; "
                        "keep its PR branch until a merge or fast-forward preserves the exact "
                        "tagged commits (squash and rebase do not qualify)"
                    )
                if merged.returncode != 0:
                    raise RuntimeError("could not verify the published candidate against origin/main")
                allow_missing_remote_candidate = remote_candidate is None
            else:
                promoted = run_local_git(
                    repo_root, "merge-base", "--is-ancestor", progress, remote_main,
                    capture_output=True, text=True, check=False,
                )
                if progress != base_commit and promoted.returncode == 0:
                    remote_assets.append("origin/refs/heads/main")
                    raise RuntimeError("origin/main contains the recorded release progress; transaction was promoted")
                if promoted.returncode not in (0, 1):
                    raise RuntimeError("could not determine whether release progress reached origin/main")
            # Only this transaction's projects can make a tag relevant to its
            # release or abandonment. A new tag in a different project's
            # namespace must not turn an ordinary retained candidate into a
            # false publication refusal.
            tag_ref_records = _read_origin_tag_refs(
                repo_root, git_auth=git_auth, context="inspect origin release tags",
            )
            tag_prefixes = _release_tag_prefixes_for_scope(scope, scoped_configs)
            # KI-98: a scope with NO git_tag project owns no tag namespace; an
            # empty prefix set then simply means there are no tag refs to check.
            # Only a tagged project without a usable prefix is unclassifiable.
            if not tag_prefixes and any(
                name in scoped_configs and getattr(scoped_configs[name], "git_tag", False)
                for name in scope
            ):
                raise RuntimeError("release scope has no usable Git tag prefix")
            scoped_remote_tags = _release_tag_ref_records(tag_ref_records, tag_prefixes)
            initial_tag_refs = transaction.read_release_tag_snapshot(repo_root, workspace)
            new_tags: list[str] = []
            tag_change_check: tuple[str, tuple[str, ...]] | None = None
            if initial_tag_refs is None:
                # Legacy candidates have no baseline. Keep their original
                # conservative ancestry test, but restrict it to this scope.
                for tag_name, tag_record in _tag_records_by_name(scoped_remote_tags).items():
                    tag_sha = tag_record.get(f"refs/tags/{tag_name}^{{}}") or tag_record.get(
                        f"refs/tags/{tag_name}"
                    )
                    tag_on_candidate = run_local_git(
                        repo_root, "merge-base", "--is-ancestor", tag_sha,
                        "refs/heads/" + workspace.branch,
                        capture_output=True, text=True, check=False,
                    )
                    if tag_on_candidate.returncode == 0:
                        # REL-03: every earlier release tag is reachable from the
                        # candidate. Only a tag that is NOT a strict ancestor of the
                        # transaction base can have been created by this transaction;
                        # a tag exactly at the base stays suspicious.
                        if tag_sha != base_commit:
                            below_base = run_local_git(
                                repo_root, "merge-base", "--is-ancestor", tag_sha,
                                str(base_commit),
                                capture_output=True, text=True, check=False,
                            )
                            if below_base.returncode == 0:
                                continue
                            if below_base.returncode != 1:
                                raise RuntimeError(f"could not inspect remote tag {tag_name}")
                        new_tags.append(tag_name)
                    elif tag_on_candidate.returncode != 1:
                        raise RuntimeError(f"could not inspect remote tag {tag_name}")
            else:
                initial_scoped_tags = _release_tag_ref_records(initial_tag_refs, tag_prefixes)
                current_records = _tag_records_by_name(scoped_remote_tags)
                initial_records = _tag_records_by_name(initial_scoped_tags)
                new_tags = sorted(
                    tag_name
                    for tag_name in set(current_records) | set(initial_records)
                    if current_records.get(tag_name, {}) != initial_records.get(tag_name, {})
                )
            if feature_source and results:
                attempts = transaction.read_release_tag_attempts(repo_root, workspace) or {}
                current_by_name = _tag_records_by_name(scoped_remote_tags)
                allowed_names: set[str] = set()
                for name, result_id in results.items():
                    if not scoped_configs[name].git_tag:
                        continue
                    tag_record = current_by_name.get(result_id, {})
                    direct_ref = f"refs/tags/{result_id}"
                    direct_oid = tag_record.get(direct_ref)
                    tag_commit = (
                        tag_record.get(direct_ref + "^{}") or direct_oid
                    )
                    attempted_oid = attempts.get(direct_ref)
                    if (
                        direct_oid is None
                        or tag_commit is None
                        or attempted_oid is None
                        or direct_oid != attempted_oid
                    ):
                        raise RuntimeError(
                            f"published result tag {result_id} does not match CMRU's "
                            "recorded origin push"
                        )
                    tag_in_candidate = run_local_git(
                        repo_root, "merge-base", "--is-ancestor", tag_commit,
                        candidate_tip,
                        capture_output=True, text=True, check=False,
                    )
                    if tag_in_candidate.returncode != 0:
                        raise RuntimeError(
                            f"published tag {result_id} is not an ancestor of the retained candidate"
                        )
                    allowed_names.add(result_id)
                    latest_name = f"{result_id}-latest"
                    latest_record = current_by_name.get(latest_name, {})
                    latest_commit = (
                        latest_record.get(f"refs/tags/{latest_name}^{{}}")
                        or latest_record.get(f"refs/tags/{latest_name}")
                    )
                    if latest_commit == tag_commit:
                        allowed_names.add(latest_name)
                new_tags = [name for name in new_tags if name not in allowed_names]
            if new_tags:
                if initial_tag_refs is None:
                    remote_assets.extend("origin/refs/tags/" + tag for tag in new_tags)
                    _retirable, evidence = _abandon_tag_change_decision(
                        repo_root, workspace, remote_main, tag_ref_records,
                        tuple(sorted(new_tags)), remote_candidate,
                        "the transaction has no pre-attempt origin tag snapshot, so "
                        "selected-scope release tags cannot be classified safely",
                    )
                    raise RuntimeError(evidence)
                retirable, evidence = _abandon_tag_change_decision(
                    repo_root, workspace, remote_main, tag_ref_records,
                    tuple(sorted(new_tags)), remote_candidate,
                )
                tag_change_check = (evidence, tuple(sorted(new_tags)))
                if not retirable:
                    remote_assets.extend("origin/refs/tags/" + tag for tag in new_tags)
                    raise RuntimeError(
                        "origin contains selected-scope release tag refs that changed "
                        "during this transaction: " + evidence
                    )
            tag_attempts = transaction.read_release_tag_attempts(repo_root, workspace)
            if tag_attempts is not None:
                outside_scope = [
                    ref for ref in tag_attempts
                    if not any(_tag_ref_name(ref).startswith(prefix) for prefix in tag_prefixes)
                ]
                if outside_scope:
                    raise RuntimeError(
                        "release tag attempt metadata names refs outside the recorded project scope: "
                        + ", ".join(sorted(outside_scope))
                    )
            current_local_tags = transaction.list_local_tag_refs(repo_root)
            scoped_local_tags = _release_tag_ref_records(current_local_tags, tag_prefixes)
            current_origin_names = {
                _tag_ref_name(ref) for ref in tag_ref_records
            }
            local_tags_to_remove: dict[str, str] = {}
            unclassified_local_tags: list[str] = []
            for ref, oid in scoped_local_tags.items():
                tag_name = _tag_ref_name(ref)
                if tag_name.endswith("-latest") or tag_name in current_origin_names:
                    continue
                if tag_attempts is None or ref not in tag_attempts:
                    unclassified_local_tags.append(tag_name)
                    continue
                if tag_attempts[ref] != oid:
                    raise RuntimeError(
                        f"local release tag {tag_name} changed after its CMRU push attempt"
                    )
                # The selected-scope snapshot comparison above already refused
                # any tag ref that existed before the attempt but disappeared.
                if initial_tag_refs is None:
                    raise RuntimeError(
                        f"local release tag {tag_name} has no origin tag baseline; "
                        "inspect it before abandoning the candidate"
                    )
                local_tags_to_remove[ref] = oid
            if unclassified_local_tags:
                remote_assets.extend(
                    "local/refs/tags/" + tag_name
                    for tag_name in sorted(set(unclassified_local_tags))
                )
                raise RuntimeError(
                    "local-only release tag(s) in the selected project scope have no recorded "
                    "CMRU push attempt: " + ", ".join(sorted(set(unclassified_local_tags)))
                    + ". Inspect each tag; if it is an unneeded local ref and is absent from origin, "
                    "remove it with `git tag -d TAG` before abandoning this candidate."
                )
            untagged = [name for name in scope if name not in scoped_configs or not scoped_configs[name].git_tag]
            if untagged:
                # KI-98: an untagged project is provably unpublished when this
                # transaction's own record (written before any publication
                # starts) exists and neither names the project nor holds a
                # result for it. No record (older transaction) stays withheld.
                started = transaction.read_untagged_publication_record(repo_root, workspace)
                untagged_records[workspace.branch] = started
                if started is not None:
                    unproven = [
                        name for name in untagged
                        if name not in scoped_configs or name in started or name in results
                    ]
                    if len(unproven) < len(untagged):
                        # A --no-build untagged project is promoted without any
                        # mark; a crash after promotion leaves no trace but the
                        # source already being in origin/main.
                        tip = run_local_git(
                            repo_root, "rev-parse", "refs/heads/" + workspace.branch,
                            capture_output=True, text=True, check=False,
                        )
                        tip_oid = (tip.stdout or "").strip() if tip.returncode == 0 else ""
                        if tip_oid != str(base_commit):
                            promoted_src = run_local_git(
                                repo_root, "merge-base", "--is-ancestor",
                                "refs/heads/" + workspace.branch, remote_main,
                                capture_output=True, text=True, check=False,
                            )
                            if promoted_src.returncode != 1:
                                remote_assets.append("origin/refs/heads/main")
                                raise RuntimeError(
                                    "the candidate source is already in origin/main (or that "
                                    "could not be ruled out), so an untagged project may have "
                                    "been promoted: inspect before abandoning"
                                )
                    untagged = unproven
            if untagged:
                remote_assets.extend(f"external publication state unknown for {name}" for name in untagged)
                raise RuntimeError(
                    "transaction scope contains project(s) that can publish without a Git tag, "
                    "and local result metadata cannot prove whether publication completed: "
                    + ", ".join(untagged)
                )
            plans.append((
                workspace, scope, remote_assets, remote_candidate, remote_refs,
                scoped_remote_tags, tag_prefixes, scoped_local_tags, local_tags_to_remove,
                allow_missing_remote_candidate, tag_change_check,
            ))
        except _DOMAIN_ERRORS as exc:
            # Nothing has been mutated at this point, so a programming error
            # (any other type) may crash; only domain failures are classified
            # as a "Withheld" blocker.
            try:
                if not scope:
                    recorded_scope = transaction.read_release_scope(repo_root, workspace)
                    if recorded_scope:
                        scope = recorded_scope
            except _DOMAIN_ERRORS:
                pass  # best-effort decoration of the blocker row
            try:
                if transaction.backup_was_pushed(repo_root, workspace):
                    branch_ref = "origin/refs/heads/" + workspace.branch
                    if branch_ref not in remote_assets:
                        remote_assets.append(branch_ref)
            except _DOMAIN_ERRORS:
                pass  # best-effort decoration of the blocker row
            try:
                recorded_results = transaction.read_release_results(repo_root, workspace)
                remote_assets.extend(
                    f"published release {name}:{tag}"
                    for name, tag in sorted(recorded_results.items())
                )
            except _DOMAIN_ERRORS:
                pass  # best-effort decoration of the blocker row
            blockers.append((workspace, str(exc), scope, remote_assets))

    for (
        workspace, scope, assets, _candidate_oid, _branch_refs, _remote_tags,
        _tag_prefixes, _local_tags, local_tags_to_remove, _allow_missing_candidate,
        tag_change_check,
    ) in plans:
        feature_published = (
            transaction.read_release_source(repo_root, workspace) is not None
            and bool(transaction.read_release_results(repo_root, workspace))
        )
        candidate_ref_effect = (
            "already absent; exact published candidate tip verified in origin/main"
            if _allow_missing_candidate
            else "removed if present"
        )
        candidate_ref_line = (
            f"  origin candidate ref: {candidate_ref_effect}\n"
            if feature_published else ""
        )
        tag_change_line = (
            f"  tag-change evidence: {tag_change_check[0]}\n"
            if tag_change_check is not None else ""
        )
        retirement_effect = (
            "  after retirement: candidate worktree (including logs/artifacts), local branch, and transaction sidecars are "
            f"removed; origin candidate ref {candidate_ref_effect}; published release tags and public assets are "
            "preserved; origin/main is unchanged"
            if feature_published
            else "  after abandonment: candidate worktree (including its logs/artifacts), branch, "
            "local attempt tags, and transaction sidecars are removed; origin/main is unchanged"
        )
        print(
            f"Candidate: {workspace.branch}\n"
            f"  worktree: {workspace.path}\n"
            f"  transaction scope: {', '.join(scope)}\n"
            f"  remote refs/assets removed: {', '.join(assets) if assets else 'none'}\n"
            f"{candidate_ref_line}"
            f"  local release tags removed: "
            f"{', '.join(ref.removeprefix('refs/tags/') for ref in sorted(local_tags_to_remove)) if local_tags_to_remove else 'none'}\n"
            f"{tag_change_line}"
            f"{retirement_effect}"
        )
    for workspace, reason, scope, assets in blockers:
        print(
            f"Withheld: {workspace.branch}\n"
            f"  worktree: {workspace.path}\n"
            f"  transaction scope: {', '.join(scope) if scope else 'unavailable'}\n"
            f"  refs/assets involved: {', '.join(assets) if assets else 'unknown'}\n"
            f"  reason: {reason}"
        )
    if args.dry_run:
        log_info("[DRY RUN] No branch, worktree, metadata, or remote state was changed.")
        return exit_codes.REFUSED if blockers else exit_codes.OK
    if blockers:
        raise CliFailure(
            "one or more selected release transactions are ambiguous or published; "
            "nothing was abandoned",
            exit_code=exit_codes.REFUSED,
        )
    prompt = (
        "Abandon exactly the listed retained release transaction(s), removing their CMRU candidate refs "
        "where present, listed local attempt tags, worktrees, and local transaction sidecars? "
        "For a completed feature release whose exact candidate tip is already in origin/main, "
        "an absent origin candidate ref will be recorded as verified. Published release tags and "
        "public assets are preserved."
    )
    if not getattr(args, "yes", False) and not runtime.confirm(prompt):
        return 0

    # Confirmation may take arbitrarily long. Recheck every captured remote
    # fact before the first mutation so one stale candidate cannot make a
    # multi-candidate confirmation partially apply.
    for (
        workspace, _scope, _assets, _candidate_oid, expected_refs, expected_tags,
        tag_prefixes, expected_local_tags, _local_tags_to_remove,
        _allow_missing_candidate, tag_change_check,
    ) in plans:
        try:
            remote = run_remote_git(
                repo_root, "ls-remote", "--heads", "origin",
                "refs/heads/" + workspace.branch, "refs/heads/main",
                auth=git_auth, capture_output=True, text=True, check=False,
            )
            if remote.returncode != 0:
                raise RuntimeError("could not recheck origin branch state")
            current_refs = transaction.parse_ls_remote_refs(
                remote.stdout, namespace="refs/heads/", description="origin branch recheck",
            )
            if current_refs != expected_refs:
                raise RuntimeError("origin branch refs changed after confirmation")
            current_tag_records = _read_origin_tag_refs(
                repo_root, git_auth=git_auth, context="recheck origin release tags",
            )
            current_remote_tags = _release_tag_ref_records(
                current_tag_records, tag_prefixes,
            )
            if current_remote_tags != expected_tags:
                raise RuntimeError("origin release tags changed after confirmation")
            if tag_change_check is not None:
                retirable, evidence = _abandon_tag_change_decision(
                    repo_root, workspace, current_refs["refs/heads/main"],
                    current_tag_records, tag_change_check[1],
                    current_refs.get("refs/heads/" + workspace.branch),
                )
                if not retirable or evidence != tag_change_check[0]:
                    raise RuntimeError(
                        "candidate head or origin tag evidence changed after confirmation"
                    )
            if _release_tag_ref_records(
                transaction.list_local_tag_refs(repo_root), tag_prefixes,
            ) != expected_local_tags:
                raise RuntimeError("local release tags changed after confirmation")
            if workspace.branch in untagged_records and (
                transaction.read_untagged_publication_record(repo_root, workspace)
                != untagged_records[workspace.branch]
            ):
                raise RuntimeError("untagged publication record changed after confirmation")
        except _DOMAIN_ERRORS as exc:
            raise CliFailure(
                "origin state changed or could not be rechecked after confirmation; "
                f"nothing was abandoned: {exc}",
                exit_code=exit_codes.REFUSED,
            ) from exc

    for (
        workspace, _scope, _assets, candidate_oid, branch_refs, tag_refs,
        tag_prefixes, local_tag_refs, local_tags_to_remove,
        allow_missing_remote_candidate, _tag_change_check,
    ) in plans:
        transaction.abandon_workspace(
            repo_root, workspace, git_auth=git_auth,
            expected_remote_candidate_oid=candidate_oid,
            expected_remote_main_oid=branch_refs.get("refs/heads/main"),
            allow_missing_remote_candidate=allow_missing_remote_candidate,
            expected_remote_tag_refs=tag_refs,
            release_tag_prefixes=tag_prefixes,
            expected_local_tag_refs=local_tag_refs,
            local_tags_to_remove=local_tags_to_remove,
        )
        log_info(f"Abandoned release transaction {workspace.branch}")
    return 0


def _build_cli():
    from cli_extended import ArgumentSpec, Conflicts, OptionSpec, Requires, VerbGroup, VerbSpec
    from cmru.cli_support import cmru_registry, target_argument

    registry = cmru_registry(
        "cmru",
        "Independent releases for products that share one repository.",
        getting_started=("cmru status", "cmru release", "cmru cleanup --policy --dry-run"),
    )
    direct = lambda: (lambda args, runtime: _dispatch(args, runtime))
    target = target_argument()
    config_opt = OptionSpec(("--config",), f"path to {PROJECT_CONFIG_FILENAME} or {ORCHESTRATION_CONFIG_FILENAME}", metavar="PATH", parser_kwargs={"default": None})
    detail_opts = (
        OptionSpec(("--show-run-details",), "stream full project subprocess output", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--log-append",), "append a divider and retain existing stable per-step logs", parser_kwargs={"action": "store_true", "default": False}),
    )
    delegated = []
    from cmru.scaffold import init_cli
    from cmru.versions import versions_cli
    from cmru.handlers import handlers_cli
    from cmru.tester_gate import tester_gate_cli
    from cmru.resolve import resolve_cli
    from cmru.getpy import getpy_cli, installer_cli
    from cmru.standards import standards_cli
    from cmru.tool_deps import tool_deps_cli
    delegated.extend((
        VerbSpec("init", description="Adopt a project with the guided scaffolding wizard.", group=VerbGroup.MODIFICATION.value, mutating=True, delegate=init_cli(), include_json=False, include_progress=False),
        VerbSpec("versions", description="Adopt, resolve, and preview declared dependency versions.", group=VerbGroup.MODIFICATION.value, mutating=True, delegate=versions_cli(), include_json=False, include_progress=False),
        VerbSpec("handler", description="Run a concrete project-step handler.", group=VerbGroup.MODIFICATION.value, mutating=True, delegate=handlers_cli(), include_json=False, include_progress=False),
        VerbSpec("tester-gate", description="Run one command inside tester-unified.", group=VerbGroup.MODIFICATION.value, mutating=True, delegate=tester_gate_cli(), include_json=False, include_progress=False),
        VerbSpec("resolve", description="Resolve a project's latest published artifact.", group=VerbGroup.EXPLORATION.value, delegate=resolve_cli(), include_json=False, include_progress=False),
        VerbSpec("installer", description="Render or check a project's generated standalone installer (get.py).", group=VerbGroup.MODIFICATION.value, mutating=True, delegate=installer_cli(), include_json=False, include_progress=False),
        VerbSpec("get-py", description="DEPRECATED alias of 'installer render' (removal in a later major release).", group=VerbGroup.MODIFICATION.value, mutating=True, delegate=getpy_cli(), include_json=False, include_progress=False),
        VerbSpec("standards", description="Check or update CMRU framework markers.", group=VerbGroup.MIXED.value, mutating=True, delegate=standards_cli(), include_json=False, include_progress=False),
        VerbSpec("tool-deps", description="Verify declared tool dependency integrity, authenticity, and freshness.", group=VerbGroup.MIXED.value, mutating=True, delegate=tool_deps_cli(), include_json=False, include_progress=False),
    ))
    # Every conditionally or fully mutating root verb takes the library's
    # ``--dry-run`` (VerbSpec(dry_run=True)); no verb declares its own.
    registry.register(VerbSpec(
        "run",
        description=(
            "Run declared project steps in the CALLER'S checkout (not an isolated "
            "worktree); configured default_steps when no --step is given."
        ),
        group=VerbGroup.MODIFICATION.value, arguments=(target,),
        options=(
            config_opt,
            OptionSpec(("--step",), "declared step to run; repeat for several, in the order given (default: the configured default_steps)", metavar="NAME", parser_kwargs={"action": "append", "default": None}),
            *detail_opts,
        ),
        mutating=True, dry_run=True, include_confirmation=False, include_json=False,
        include_progress=False, handler=direct(),
    ))
    registry.register(VerbSpec("worktrees", description="Discover retained CMRU build and release worktrees (read-only).", group=VerbGroup.EXPLORATION.value, include_json=True, include_progress=False, handler=direct()))
    registry.register(VerbSpec(
        "gate-snapshots",
        description="List retained release-gate snapshots; --remove deletes only those proven unneeded.",
        group=VerbGroup.MIXED.value,
        options=(
            OptionSpec(("--remove",), "remove every snapshot judged removable (default: list only)", parser_kwargs={"action": "store_true", "default": False}),
            OptionSpec(("--include-current",), "also treat a snapshot whose source is still at its commit as removable (it can then no longer resume)", parser_kwargs={"action": "store_true", "default": False}),
        ),
        mutating=True, dry_run=True, include_confirmation=False, include_json=True,
        include_progress=False, handler=direct(),
        constraints=(Requires("--dry-run", ("--remove",), "a removal preview is only meaningful with --remove"),),
    ))
    registry.register(VerbSpec(
        "dependencies",
        description="Show and preflight the project dependency graph; --write updates its generated block (read-only without it).",
        group=VerbGroup.MIXED.value,
        options=(
            config_opt,
            OptionSpec(("--write",), "write the generated graph into the orchestration document", parser_kwargs={"action": "store_true", "default": False}),
        ),
        mutating=True, dry_run=True, include_confirmation=False, include_json=True,
        include_progress=False, handler=direct(),
        constraints=(Requires("--dry-run", ("--write",), "a dependency preview is only meaningful for the --write block"),),
    ))
    common_target = (target,)
    build_options = (config_opt, *detail_opts)
    build_source_options = (
        OptionSpec(("--from-origin-main",), "build the fetched origin/main snapshot instead of the checked-out commit (the default; HEAD needs no push)", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--allow-uncommitted",), "build the committed state even when the selected projects have uncommitted edits (they are omitted)", parser_kwargs={"action": "store_true", "default": False}),
    )
    registry.register(VerbSpec("build", description="Run the isolated build step on the checked-out commit (or origin/main with --from-origin-main).", group=VerbGroup.MODIFICATION.value, arguments=common_target, options=(*build_options, *build_source_options), mutating=True, dry_run=True, include_confirmation=False, include_json=False, include_progress=False, handler=direct()))
    publish_options = (
        OptionSpec(("--build-output",), "publish the verified retained build ID printed by cmru build", metavar="ID", parser_kwargs={"default": None, "type": _non_empty}, mutually_exclusive_group="publish-source", mutually_exclusive_required=True),
        OptionSpec(("--from-checkout",), "publish from the CALLER'S checkout (not isolated); --release-tag enables a tag-verified OCI release-body retry", parser_kwargs={"action": "store_true", "default": False}, mutually_exclusive_group="publish-source", mutually_exclusive_required=True),
        OptionSpec(("--release-tag",), "retry only the configured OCI GitHub Release body for this explicit tag; requires --from-checkout", metavar="TAG", parser_kwargs={"default": None, "type": _non_empty}),
        OptionSpec(("--gates-skipped",), "declare that the release being re-published skipped its gates, with the REASON; needed by --release-tag only when no retained transaction or existing Release body states it", metavar="REASON", parser_kwargs={"default": None, "type": _gates_reason}, mutually_exclusive_group="gates-fact"),
        OptionSpec(("--gates-ran",), "declare that the release being re-published ran its gates; needed by --release-tag only when no retained transaction or existing Release body states it", parser_kwargs={"action": "store_true", "default": False}, mutually_exclusive_group="gates-fact"),
        OptionSpec(("--secret-file",), "explicit root cmru.secret.toml path for this publish; another worktree's file is never read automatically", metavar="PATH", parser_kwargs={"default": None}),
        *build_options,
    )
    registry.register(VerbSpec("publish", description="Run a project's publish step from a verified retained build (--build-output) or from the caller's checkout (--from-checkout); --release-tag retries only a configured OCI GitHub Release body.", group=VerbGroup.MODIFICATION.value, arguments=common_target, options=publish_options, mutating=True, dry_run=True, include_confirmation=False, include_json=False, include_progress=False, handler=direct(), constraints=(
        Requires("--release-tag", ("--from-checkout",), "--release-tag needs --from-checkout"),
        Requires("--gates-skipped", ("--release-tag",), "--gates-skipped only declares the gates fact of a --release-tag retry"),
        Requires("--gates-ran", ("--release-tag",), "--gates-ran only declares the gates fact of a --release-tag retry"),
    )))
    registry.register(VerbSpec("changelog", description="Backfill history for an already-published tagged release.", group=VerbGroup.MODIFICATION.value, arguments=common_target, options=(OptionSpec(("--backfill-tag",), "tag to backfill; repeat once per selected project", metavar="TAG", parser_kwargs={"action": "append", "required": True}), config_opt), mutating=True, dry_run=True, include_confirmation=False, include_json=False, include_progress=False, handler=direct()))
    release_options = (
        OptionSpec(("--minor",), "bump minor versions", parser_kwargs={"action": "store_true", "default": False}, mutually_exclusive_group="version-override"),
        OptionSpec(("--major",), "bump major versions", parser_kwargs={"action": "store_true", "default": False}, mutually_exclusive_group="version-override"),
        OptionSpec(("--set-version",), "set an explicit version (exactly one project must be selected)", metavar="VER", parser_kwargs={"default": None}, mutually_exclusive_group="version-override"),
        OptionSpec(("--resolve-versions",), "explicitly resolve versions once inside the committed release candidate before building", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--allow-dev-versions",), "allow internal targets recorded with resolved_regime=dev-build and print each exception", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--no-build",), "tag and push only; skip build and publish", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--from-worktree",), "release the clean checked-out feature branch when origin/<branch> has the exact same commit; retain the generated origin candidate branch for a PR", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--from-origin-main",), "release the fetched origin/main snapshot instead of the checked-out commit (the default is HEAD; the tag names a real commit)", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--secret-file",), "explicit root cmru.secret.toml path for this release; another worktree's file is never read automatically", metavar="PATH", parser_kwargs={"default": None}),
        config_opt,
        OptionSpec(("--resume",), "resume a retained failed release worktree", metavar="WORKTREE", parser_kwargs={"default": None}),
        OptionSpec(("--allow-uncommitted",), "with --from-origin-main, omit project edits from the fetched snapshot (refused for HEAD or a feature-source release/resume)", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--allow-tag-ahead-of-head",), "allow a tag strictly ahead of the snapshot", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--allow-stale-tool-deps",), "allow declared tool dependencies behind their latest release", parser_kwargs={"action": "store_true", "default": False}),
        OptionSpec(("--skip-gates",), "release WITHOUT running the run-tests gate; the reason is recorded and published in each Release body (not valid with --resume)", metavar="REASON", parser_kwargs={"default": None, "type": _gates_reason}),
        *detail_opts,
        OptionSpec(("--discard",), "do not retain this kind of output after a successful release; repeat for several", metavar="{logs,artifacts,evidence}", parser_kwargs={"action": "append", "choices": ("logs", "artifacts", "evidence"), "default": None}),
        OptionSpec(("--drain-root",), "move validated successful-release logs, artifacts, and evidence to an existing durable directory outside the caller worktree", metavar="PATH", parser_kwargs={"default": None, "type": _non_empty}),
        OptionSpec(("--ahead-check-ref",), "git ref the advisory comparison with origin/main uses (never blocks)", metavar="REF", parser_kwargs={"default": None}),
        OptionSpec(("--ref",), "DEPRECATED alias of --ahead-check-ref; removed in the next release", metavar="REF", parser_kwargs={"default": None}),
    )
    status_options = (
        OptionSpec(("--minor",), "bump minor versions", parser_kwargs={"action": "store_true", "default": False}, mutually_exclusive_group="version-override"),
        OptionSpec(("--major",), "bump major versions", parser_kwargs={"action": "store_true", "default": False}, mutually_exclusive_group="version-override"),
        OptionSpec(("--set-version",), "set an explicit version (exactly one project must be selected)", metavar="VER", parser_kwargs={"default": None}, mutually_exclusive_group="version-override"),
        config_opt,
        OptionSpec(("--ref",), "git ref used for status comparison", metavar="REF", parser_kwargs={"default": None}),
    )
    registry.register(VerbSpec("release", description="Release selected projects from the checked-out commit by default (or --from-origin-main), or with --from-worktree from a clean feature branch already pushed to its same-named origin branch.", group=VerbGroup.MIXED.value, arguments=common_target, options=release_options, mutating=True, dry_run=True, include_confirmation=False, include_json=False, include_progress=False, handler=direct(), constraints=(
        Conflicts(("--resolve-versions", "--resume"), "a resumed release cannot change its committed version inputs"),
        Conflicts(("--from-origin-main", "--from-worktree"), "--from-origin-main and --from-worktree select different release sources"),
    )))
    registry.register(VerbSpec("status", description="Preview changed projects and their next versions (read-only).", group=VerbGroup.EXPLORATION.value, arguments=common_target, options=status_options, include_json=True, include_progress=False, handler=direct()))
    cleanup_options = (
        OptionSpec(("--policy",), "apply the configured [cleanup] policy per selected project: delete EVERY <prefix>-v* Release and Git tag except <prefix>-latest, keep_release_tags and (only when max_age_days is set) Releases published within that window; delete the packages in ghcr_delete_packages; run steps.clean and commit", parser_kwargs={"action": "store_true", "default": False}, mutually_exclusive_group="cleanup-mode", mutually_exclusive_required=True),
        OptionSpec(("--remove-assets",), "age-based remote Releases and GHCR cleanup (estate-wide; takes no project target)", metavar="AGE", parser_kwargs={"default": None, "type": _non_empty}, mutually_exclusive_group="cleanup-mode", mutually_exclusive_required=True),
        OptionSpec(("--delete-unmanaged-release-tag",), "delete one exact non-CMRU GitHub Release, never its Git tag", metavar="TAG", parser_kwargs={"default": None, "type": _non_empty}, mutually_exclusive_group="cleanup-mode", mutually_exclusive_required=True),
        OptionSpec(("--delete-build-output",), "delete one exact local build record", metavar="ID", parser_kwargs={"default": None, "type": _non_empty}, mutually_exclusive_group="cleanup-mode", mutually_exclusive_required=True),
        config_opt,
    )
    registry.register(VerbSpec("cleanup", description="Remove remote release assets (--policy, --remove-assets, --delete-unmanaged-release-tag) or one retained local build record (--delete-build-output); one mode is required. It does not abandon release transactions.", group=VerbGroup.MAINTENANCE.value, arguments=common_target, options=cleanup_options, mutating=True, dry_run=True, include_confirmation=True, include_json=False, include_progress=False, handler=direct()))
    registry.register(VerbSpec(
        "abandon",
        description=("Inspect and discard retained local release transactions (no argument) or one retained build or release worktree (BRANCH or PATH). Removes the exact CMRU candidate branch if present, worktree, in-worktree logs/artifacts, and transaction sidecars. Published candidates are withheld except a completed feature-source release whose exact final commit is already in origin/main; if its origin branch is absent, that exact ancestry must still be verified. Retirement preserves public tags and assets. A cmru-release-* BRANCH that exists only on origin is retired only when every commit is already on origin/main; otherwise it is withheld (exit 4). A BRANCH gone everywhere that left only transaction sidecars has exactly those files retired. A cmru-gate-* snapshot is refused (exit 2): use gate-snapshots."),
        group=VerbGroup.MAINTENANCE.value,
        arguments=(ArgumentSpec("branch", "exact managed build or release branch, or the path of its worktree; omit to select all retained release transactions", metavar="BRANCH|PATH", parser_kwargs={"nargs": "?", "default": None}),),
        options=(config_opt,),
        mutating=True,
        dry_run=True,
        include_json=False,
        include_progress=False,
        handler=_abandon,
    ))
    for spec in delegated:
        registry.register(spec)
    # The packaged agent skill (AC-19) and the environment doctor (AC-20); the
    # library adds the automatic ``skills`` doctor check once both are present.
    from cli_extended import register_doctor, register_skills_verbs
    from cmru.doctor import doctor_checks

    register_skills_verbs(registry, package="cmru")
    register_doctor(registry, doctor_checks())
    return registry.build()


def usage() -> str:
    """Return usage rendered from the registered grammar."""
    return _build_cli().parser.format_help()


def main(argv: Optional[List[str]] = None) -> int:
    global _ACTIVE_RELEASE_PREFLIGHT_SNAPSHOT
    from cmru.output import configure_from_environment

    # Discard the previous environment-based handoff protocol. A release
    # snapshot comes only from the private descriptor inherited by a family
    # launcher; configured environment values are applied later in dispatch.
    os.environ.pop("CMRU_RELEASE_PREFLIGHT_SNAPSHOT", None)
    previous_handoff = _ACTIVE_RELEASE_PREFLIGHT_SNAPSHOT
    try:
        _ACTIVE_RELEASE_PREFLIGHT_SNAPSHOT = _read_release_snapshot_handoff_from_pipe()
    except RuntimeError as exc:
        log_error(str(exc))
        return 2
    arguments = list(argv) if argv is not None else sys.argv[1:]
    from cli_extended.identity import VersionLookupError
    from cmru.cli_support import INTERACTIVE_EXTRA, report_not_installed

    try:
        configure_from_environment()
        try:
            # Built here, never at import: the identity is read from the
            # installed distribution and a missing one must be a clean exit 3.
            cli = _build_cli()
        except VersionLookupError:
            return report_not_installed()
        return cli.run(argv=arguments, interactive_extra=INTERACTIVE_EXTRA)
    finally:
        _ACTIVE_RELEASE_PREFLIGHT_SNAPSHOT = previous_handoff


if __name__ == "__main__":
    raise SystemExit("Use the installed 'cmru' command; python -m cmru.cli is not supported.")
