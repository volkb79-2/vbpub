#!/usr/bin/env python3
"""Generic execution engine for the strict project-local ``cmru.toml`` grammar."""
from __future__ import annotations

import math
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Iterable, Iterator, Mapping, Optional

from cli_extended import procio

from cmru.config_names import ORCHESTRATION_CONFIG_FILENAME, PROJECT_CONFIG_FILENAME
from cmru.errors import CredentialMissing, StepFailed


DEFAULT_NO_PROGRESS_TIMEOUT_SECONDS = 1800.0
DEFAULT_NO_PROGRESS_TIMEOUT_SOURCE = "default runner.no_progress_timeout_seconds"


@dataclass(frozen=True)
class StepConfig:
    name: str
    commands: list[dict]
    bake_set_prefix: Optional[str]
    bake_set_vars: list[str]
    no_cache_env: Optional[str]
    clean_dirs: list[str]
    required_env: list[str]
    login: Optional[dict]
    step_env: Mapping[str, str]
    env_command: Optional[list[str]]
    registries: list = None  # [targets].registry for multi-push
    quiet: bool = False  # suppress live line-by-line stdout tee; log file only + tail-on-failure
    no_progress_timeout_seconds: float = DEFAULT_NO_PROGRESS_TIMEOUT_SECONDS
    no_progress_timeout_source: str = DEFAULT_NO_PROGRESS_TIMEOUT_SOURCE
    progress_paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class CommandResult:
    """Compact, non-invented command outcome for the orchestration console."""
    elapsed_seconds: float
    evidence: Optional[str]


def log_info(message: str) -> None:
    print(f"[INFO] {message}", flush=True)


def log_error(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr, flush=True)


def resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw)
    if path.is_absolute():
        return path
    return (base / path).resolve()


def render_step_plan(step: StepConfig, project_root: Path) -> list[str]:
    """Describe a step's declared effects without running its helpers or commands.

    Environment commands may compute values at runtime, so a dry-run names that
    unresolved input instead of executing it and pretending to know its output.
    The same formatter is used by run, run --step, build, and publish.
    """
    lines = [f"Would run declared step {step.name} from {project_root}"]
    for relative in step.clean_dirs:
        lines.append(f"Would remove {resolve_path(project_root, str(relative))}")
    if step.env_command:
        lines.append(
            "Would resolve dynamic environment with: "
            + shlex.join(step.env_command)
            + " (not executed during dry-run)"
        )
    if step.required_env:
        lines.append("Requires environment variables: " + ", ".join(step.required_env))
    if step.login:
        lines.append(f"Would log in to configured registry: {step.login.get('registry', '(configured)')}")
    if step.bake_set_prefix and step.bake_set_vars:
        lines.append(
            "May append build arguments from environment variables: "
            + ", ".join(step.bake_set_vars)
        )
    if step.no_cache_env:
        lines.append(f"May append --no-cache when {step.no_cache_env}=1")
    if step.step_env:
        lines.append("Sets step environment keys: " + ", ".join(sorted(step.step_env)))
    for command in step.commands:
        if not isinstance(command, dict) or not command.get("argv") or not command.get("cwd"):
            raise ValueError(f"Step '{step.name}' contains an invalid command")
        cwd = resolve_path(project_root, str(command["cwd"]))
        lines.append(
            f"{command.get('label') or 'command'}: cwd={cwd}; "
            f"argv={shlex.join([str(item) for item in command['argv']])}"
        )
    return lines


def _git_out(start: Path, *args: str) -> Optional[str]:
    """Run ``git <args>`` under *start*; return stripped stdout or None."""
    try:
        result = subprocess.run(
            ["git", "-C", str(start), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    out = result.stdout.strip()
    return out if (result.returncode == 0 and out) else None


def apply_reproducible_env(project_root: Path) -> None:
    """Derive reproducibility metadata from this worktree's HEAD commit.

    The checkout is the authoritative source. An inherited shell value must
    not make a build describe different source than it actually consumes.
    """
    epoch = _git_out(project_root, "log", "-1", "--format=%ct")
    if epoch:
        os.environ["SOURCE_DATE_EPOCH"] = epoch
        os.environ["OCI_CREATED"] = datetime.fromtimestamp(
            int(epoch), timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
    head = _git_out(project_root, "rev-parse", "HEAD")
    if head:
        os.environ["OCI_REVISION"] = head


def compute_build_date(config: dict, project_root: Path) -> None:
    """Seed the reproducible-build env and a commit-derived ``BUILD_DATE``.

    No wall clock and no auto-increment counter: ``BUILD_DATE`` (consumed by docker
    image tags) is derived from the HEAD commit time, so rebuilding the same commit
    yields the same tag. Wheel versions come from setuptools-scm, not from here.
    """
    apply_reproducible_env(project_root)

    metadata = config.get("build_metadata")
    if not metadata:
        return
    if not isinstance(metadata, dict):
        raise ValueError("build_metadata must be a table")

    date_env = (metadata.get("date_env") or "BUILD_DATE").strip()
    date_format = (metadata.get("date_format") or "%Y%m%d").strip()
    if not os.getenv(date_env):
        epoch = os.getenv("SOURCE_DATE_EPOCH")
        if not epoch:
            raise RuntimeError(
                "Cannot derive BUILD_DATE: SOURCE_DATE_EPOCH is absent and the "
                "project is not at a Git commit. Run from a Git worktree or set "
                "SOURCE_DATE_EPOCH explicitly."
            )
        base = datetime.fromtimestamp(int(epoch), timezone.utc)
        os.environ[date_env] = base.strftime(date_format)


def parse_step(config: dict, step_name: str) -> StepConfig:
    steps = config.get("steps")
    if not steps or not isinstance(steps, dict):
        raise ValueError(f"[steps] section is required in {PROJECT_CONFIG_FILENAME}")
    step = steps.get(step_name)
    if not step or not isinstance(step, dict):
        raise ValueError(f"Step '{step_name}' not found in {PROJECT_CONFIG_FILENAME}")

    commands = step.get("commands")
    if not commands or not isinstance(commands, list):
        raise ValueError(f"steps.{step_name}.commands must be a list")

    bake_set_prefix = step.get("bake_set_prefix")
    if bake_set_prefix is not None:
        bake_set_prefix = str(bake_set_prefix)

    bake_set_vars = step.get("bake_set_vars") or []
    if not isinstance(bake_set_vars, list):
        raise ValueError(f"steps.{step_name}.bake_set_vars must be a list")

    no_cache_env = step.get("no_cache_env")
    if no_cache_env is not None:
        no_cache_env = str(no_cache_env)

    clean_dirs = step.get("clean_dirs") or []
    if not isinstance(clean_dirs, list):
        raise ValueError(f"steps.{step_name}.clean_dirs must be a list")

    required_env = step.get("required_env") or []
    if not isinstance(required_env, list):
        raise ValueError(f"steps.{step_name}.required_env must be a list")

    login = step.get("login")
    if login is not None and not isinstance(login, dict):
        raise ValueError(f"steps.{step_name}.login must be a table")

    step_env = step.get("env") or {}
    if not isinstance(step_env, dict):
        raise ValueError(f"steps.{step_name}.env must be a table")

    env_command = step.get("env_command")
    if env_command is not None and not isinstance(env_command, list):
        raise ValueError(f"steps.{step_name}.env_command must be a list")

    quiet = step.get("quiet")
    if not isinstance(quiet, bool):
        raise ValueError(f"steps.{step_name}.quiet must be explicitly true or false")

    runner_settings = config.get("runner")
    if runner_settings is None:
        runner_settings = {}
    if not isinstance(runner_settings, dict):
        raise ValueError("[runner] must be a table")
    step_timeout_key = f"steps.{step_name}.no_progress_timeout_seconds"
    runner_timeout_key = "runner.no_progress_timeout_seconds"
    if "no_progress_timeout_seconds" in step:
        timeout_value = step["no_progress_timeout_seconds"]
        timeout_source = step_timeout_key
    elif "no_progress_timeout_seconds" in runner_settings:
        timeout_value = runner_settings["no_progress_timeout_seconds"]
        timeout_source = runner_timeout_key
    else:
        timeout_value = DEFAULT_NO_PROGRESS_TIMEOUT_SECONDS
        timeout_source = DEFAULT_NO_PROGRESS_TIMEOUT_SOURCE
    finite = False
    if isinstance(timeout_value, (int, float)) and not isinstance(timeout_value, bool):
        try:
            finite = math.isfinite(float(timeout_value))
        except OverflowError:
            finite = False
    if not finite or timeout_value <= 0:
        raise ValueError(
            f"{timeout_source} must be a finite number of seconds greater than 0; "
            f"got {timeout_value!r}"
        )

    progress_paths = step.get("progress_paths", [])
    if not isinstance(progress_paths, list) or not all(
        isinstance(item, str) and item for item in progress_paths
    ):
        raise ValueError(
            f"steps.{step_name}.progress_paths must be a list of non-empty strings"
        )

    return StepConfig(
        name=step_name,
        commands=commands,
        bake_set_prefix=bake_set_prefix,
        bake_set_vars=bake_set_vars,
        no_cache_env=no_cache_env,
        clean_dirs=clean_dirs,
        required_env=required_env,
        login=login,
        step_env=step_env,
        env_command=[str(item) for item in env_command] if env_command else None,
        quiet=quiet,
        no_progress_timeout_seconds=float(timeout_value),
        no_progress_timeout_source=timeout_source,
        progress_paths=tuple(progress_paths),
    )


def ensure_required_env(required: Iterable[str]) -> None:
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise CredentialMissing(f"Missing required environment variables: {', '.join(missing)}")


def apply_env_command(env_command: Optional[list[str]], cwd: Path) -> None:
    if not env_command:
        return
    log_info(f"Resolving dynamic environment via: {' '.join(env_command)}")
    result = subprocess.run(
        env_command,
        cwd=str(cwd),
        text=True,
        capture_output=True,
        check=True,
    )
    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"env_command output must be KEY=VALUE lines. Got: {line}")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            raise ValueError(f"env_command produced empty key in line: {line}")
        os.environ[key] = value


def _docker_login(registry: str, username: str, token: str) -> None:
    log_info(f"Logging into {registry} as {username}")
    subprocess.run(
        ["docker", "login", registry, "-u", username, "--password-stdin"],
        input=f"{token}\n",
        text=True,
        check=True,
    )


def maybe_login(login: Optional[dict]) -> None:
    if not login:
        return
    registry = login["registry"]
    username_env = login["username_env"]
    token_env = login["token_env"]
    required = login["required"]

    username = os.getenv(username_env)
    token = os.getenv(token_env)
    if not token:
        if required:
            raise CredentialMissing(f"{token_env} is required for registry login")
        return
    if not username:
        raise CredentialMissing(f"{username_env} is required for registry login")
    _docker_login(registry, username, token)


def maybe_login_multi(login: Optional[dict], registries: Optional[list]) -> None:
    """Login to the step's single registry then any additional [targets].registry entries (S11)."""
    maybe_login(login)

    if not registries or len(registries) <= 1:
        return

    # Additional registries beyond the first (which is handled by REGISTRY/login above)
    username = os.getenv("GITHUB_USERNAME")
    token = os.getenv("GITHUB_PUSH_PAT")
    if not username or not token:
        missing = "GITHUB_USERNAME" if not username else "GITHUB_PUSH_PAT"
        raise CredentialMissing(
            f"{missing} is required for additional registry login"
        )
    for reg in registries[1:]:
        _docker_login(reg, username, token)


TAIL_LINES_ON_FAILURE = 40
ERROR_LINES_ON_FAILURE = 20
# KI-178: how long output is still drained after the child has exited. EOF on the pipe means
# "every holder of the write end closed it", which a grandchild can postpone forever.
OUTPUT_DRAIN_SECONDS = 2.0
# KI-178: SIGTERM-to-SIGKILL grace when an interrupt reaps the step's process group.
GROUP_TERM_GRACE_SECONDS = 5.0
# Matches this codebase's own "[ERROR] ..." convention (wherever it appears in a line,
# e.g. after a buildkit "#63 89.30 " progress prefix) and docker/buildkit's own
# top-level "ERROR: target ... failed to solve" summary line.
# pytest's short-summary lines ("FAILED tests/x.py::t - ...", "ERROR tests/x.py::t")
# must surface too, or a quiet console never names the failing test (BG-03).
_ERROR_LINE_RE = re.compile(r"\[ERROR\]|^ERROR:|^(?:FAILED|ERROR) ")
_PYTEST_SUCCESS_RE = re.compile(r"=+ .*?\b\d+ passed(?:, \d+ skipped)? in [^=]+ =+")
_UNITTEST_RUN_RE = re.compile(r"^Ran \d+ tests? in .+$")
_UNITTEST_OK_RE = re.compile(r"^OK(?: \(.+\))?$")


def _success_evidence(lines: Iterable[str]) -> Optional[str]:
    """Return only a known test-framework success fact; never guess from tool noise."""
    recent = list(lines)
    for line in reversed(recent):
        normalized = line.strip()
        if _PYTEST_SUCCESS_RE.search(normalized):
            return normalized.strip("= ")
    for index, line in enumerate(recent):
        if _UNITTEST_RUN_RE.match(line.strip()):
            for candidate in recent[index + 1:index + 4]:
                if _UNITTEST_OK_RE.match(candidate.strip()):
                    return f"{line.strip()}; {candidate.strip()}"
    return None


def _truthy_env(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def _apply_protected_environment(
    protected_env: Optional[Mapping[str, Optional[str]]],
) -> None:
    if not protected_env:
        return
    for key, value in protected_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = str(value)


def _write_line(handle, line: str) -> None:
    handle.write(line)
    handle.flush()


def _open_aggregate_log(local_log: Path, *, quiet: bool):
    """Open the wrapper-owned full run log only while details are console-quiet.

    In ``--show-run-details`` mode the root wrapper's tee already receives the raw
    stream; mirroring again would duplicate every line.  A direct CMRU invocation
    without the wrapper still has its stable per-step file and does not invent a
    repository-wide log path.
    """
    raw_path = (os.getenv("CMRU_INTERNAL_RUN_LOG") or "").strip()
    if not quiet or not raw_path:
        return None
    aggregate_path = Path(raw_path).expanduser().resolve()
    if aggregate_path == local_log.resolve():
        return None
    aggregate_path.parent.mkdir(parents=True, exist_ok=True)
    return aggregate_path.open("a", encoding="utf-8", buffering=1)


def run_command(
    argv: list[str],
    cwd: Path,
    log_handle,
    *,
    quiet: bool = False,
    log_path: Optional[Path] = None,
    mirror_handle=None,
    no_progress_timeout_seconds: float = DEFAULT_NO_PROGRESS_TIMEOUT_SECONDS,
    no_progress_timeout_source: str = DEFAULT_NO_PROGRESS_TIMEOUT_SOURCE,
    progress_paths: Iterable[Path] = (),
) -> CommandResult:
    """Run argv, streaming its combined stdout/stderr into log_handle.

    ``cli_extended.procio`` owns the bounded drain, no-progress watchdog and caller-signal
    reaping for the command's whole process group.
    """
    return _run_command(
        argv, cwd, log_handle, quiet=quiet, log_path=log_path,
        mirror_handle=mirror_handle,
        no_progress_timeout_seconds=no_progress_timeout_seconds,
        no_progress_timeout_source=no_progress_timeout_source,
        progress_paths=tuple(progress_paths),
    )


def _run_command(
    argv: list[str],
    cwd: Path,
    log_handle,
    *,
    quiet: bool,
    log_path: Optional[Path],
    mirror_handle,
    no_progress_timeout_seconds: float,
    no_progress_timeout_source: str,
    progress_paths: tuple[Path, ...],
) -> CommandResult:
    """Stream the command's combined stdout/stderr into log_handle through procio.

    When ``quiet`` is set (build/push steps whose subprocess is itself very
    noisy, e.g. `docker buildx bake`), individual lines are not echoed live —
    only written to the log file — so the top-level release output stays
    readable. On failure, lines that look like actual errors are surfaced
    immediately; a raw tail is shown as a fallback when nothing matched (a
    failing `docker buildx bake` re-echoes the whole compiled RUN script after
    its real error, so a blind tail often shows that script instead of the
    error that caused it).
    """
    location = f" (full output: {log_path})" if (quiet and log_path) else ""
    log_info(f"Running: {' '.join(argv)}{location}")
    command_env = os.environ.copy()
    # Pipes make Python programs block-buffer by default.  This makes the common
    # case immediate; arbitrary child tools still control their own buffering.
    command_env["PYTHONUNBUFFERED"] = "1"
    start = monotonic()
    tail: deque[str] = deque(maxlen=TAIL_LINES_ON_FAILURE) if quiet else deque(maxlen=0)
    # First-seen, not last-seen: docker buildx bake always ends with a generic
    # "ERROR: failed to solve: ..." summary line, so a last-N policy would let
    # that crowd out an earlier, actually-informative "[ERROR] ..." line once a
    # failure produces more than ERROR_LINES_ON_FAILURE matches.
    error_lines: list[str] = []
    evidence_lines: deque[str] = deque(maxlen=300)

    def receive_line(line: str) -> None:
        _write_line(log_handle, line)
        if mirror_handle is not None:
            _write_line(mirror_handle, line)
        evidence_lines.append(line)
        if quiet:
            tail.append(line)
            if len(error_lines) < ERROR_LINES_ON_FAILURE and _ERROR_LINE_RE.search(line):
                error_lines.append(line)
        else:
            print(line, end="", flush=True)

    result = procio.run_streaming(
        argv,
        cwd=str(cwd),
        env=command_env,
        on_line=receive_line,
        drain_seconds=OUTPUT_DRAIN_SECONDS,
        no_progress_seconds=no_progress_timeout_seconds,
        progress_paths=progress_paths,
        term_grace_seconds=GROUP_TERM_GRACE_SECONDS,
    )
    exit_code = result.returncode
    elapsed_seconds = monotonic() - start
    if result.warning is not None:
        print(f"[WARN] {result.warning}", flush=True)
        _write_line(log_handle, f"[cmru] {result.warning}\n")
    if result.watchdog is not None:
        diagnostic = result.watchdog.render(no_progress_timeout_source)
        log_error(diagnostic)
        _write_line(log_handle, f"[cmru] {diagnostic}\n")
        tree_header = "process tree before termination:"
        print(tree_header, file=sys.stderr, flush=True)
        _write_line(log_handle, f"[cmru] {tree_header}\n")
        for tree_line in result.watchdog.tree_lines:
            print(tree_line, file=sys.stderr, flush=True)
            _write_line(log_handle, tree_line + "\n")
        raise subprocess.CalledProcessError(1, argv)
    if exit_code != 0:
        if quiet and error_lines:
            sys.stderr.write(f"[ERROR] {len(error_lines)} error-looking line(s) from the output:\n")
            sys.stderr.write("".join(error_lines))
        if quiet and tail:
            context_note = " (context)" if error_lines else ""
            sys.stderr.write(f"[ERROR] Last {len(tail)} line(s) of output{context_note}:\n")
            sys.stderr.write("".join(tail))
        sys.stderr.flush()
        raise subprocess.CalledProcessError(exit_code, argv)
    return CommandResult(elapsed_seconds=elapsed_seconds, evidence=_success_evidence(evidence_lines))


def execute_step(
    step: StepConfig,
    project_root: Path,
    log_dir: Path,
    *,
    extra_env: Optional[Mapping[str, str]] = None,
    protected_env: Optional[Mapping[str, Optional[str]]] = None,
    path_prefixes: Optional[Iterable[Path]] = None,
    build_metadata: Optional[Mapping[str, str]] = None,
) -> None:
    """Execute a pre-parsed StepConfig. Reached through ``cli.run_project_step``, which both the
    orchestrator (``cmru run``/``release``/``build``) and the ``run_step()`` API call.

    This is the single execution path every build step flows through (S3 contract).
    ``extra_env`` carries project-level declared environment from the orchestrator.
    Declared values override ambient values for this scoped step, so a stale shell setting
    cannot silently change a project contract. A ``None`` protected value removes an
    inherited key after project settings and environment helpers. The process environment is
    restored after the step and cannot leak into a later project in the same orchestration run.
    """
    original_environment = os.environ.copy()
    try:
        if build_metadata:
            compute_build_date({"build_metadata": build_metadata}, project_root)
        _execute_step(
            step, project_root, log_dir, extra_env=extra_env,
            protected_env=protected_env, path_prefixes=path_prefixes,
        )
    finally:
        os.environ.clear()
        os.environ.update(original_environment)


def _execute_step(
    step: StepConfig,
    project_root: Path,
    log_dir: Path,
    *,
    extra_env: Optional[Mapping[str, str]] = None,
    protected_env: Optional[Mapping[str, Optional[str]]] = None,
    path_prefixes: Optional[Iterable[Path]] = None,
) -> None:
    """Implementation for :func:`execute_step` inside its scoped environment."""
    log_dir.mkdir(parents=True, exist_ok=True)

    if extra_env:
        for key, value in extra_env.items():
            if value is None:
                continue
            # Empty is a meaningful declared value: it masks a stale ambient
            # setting rather than falling through to it.
            os.environ[key] = str(value)

    for key, value in step.step_env.items():
        if value is None:
            continue
        os.environ[key] = str(value)

    _prepend_path_entries(path_prefixes)
    # Environment helpers are part of the project step's execution boundary.
    # They must see the same protected release identity as the step itself,
    # and ordinary steps must not inherit ambient release identity values.
    _apply_protected_environment(protected_env)
    apply_env_command(step.env_command, project_root)
    _prepend_path_entries(path_prefixes)
    # A helper can emit values with reserved names; the CMRU-owned values win.
    _apply_protected_environment(protected_env)
    ensure_required_env(step.required_env)
    maybe_login_multi(step.login, step.registries)

    for target in step.clean_dirs:
        clean_path = resolve_path(project_root, str(target))
        if clean_path.exists():
            shutil.rmtree(clean_path)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    log_file = log_dir / f"{step.name}.log"
    quiet = step.quiet and not _truthy_env("CMRU_INTERNAL_SHOW_RUN_DETAILS")
    append = _truthy_env("CMRU_INTERNAL_LOG_APPEND")
    if quiet:
        log_info(f"Details: {log_file} (kept out of the console; use --show-run-details to stream them)")
    else:
        log_info(f"Logging to {log_file}")

    mode = "a" if append else "w"
    aggregate_handle = _open_aggregate_log(log_file, quiet=quiet)
    try:
        with log_file.open(mode, encoding="utf-8", buffering=1) as handle:
            header = f"[cmru] {timestamp} step={step.name} project_root={project_root}\n"
            if append:
                _write_line(handle, "\n---\n")
            _write_line(handle, header)
            if aggregate_handle is not None:
                _write_line(aggregate_handle, f"\n---\n{header}")
            for command in step.commands:
                if not isinstance(command, dict):
                    raise ValueError(f"Command entry must be a table in step '{step.name}'")
                label = command.get("label") or "command"
                argv = command.get("argv")
                cwd_raw = command.get("cwd")
                if not argv or not isinstance(argv, list):
                    raise ValueError(f"Command '{label}' must define argv list")
                if not cwd_raw:
                    raise ValueError(f"Command '{label}' must define cwd")
                cwd = resolve_path(project_root, str(cwd_raw))

                effective_argv = [str(item) for item in argv]
                if step.bake_set_prefix and step.bake_set_vars:
                    for var_name in step.bake_set_vars:
                        value = os.getenv(var_name)
                        if value:
                            effective_argv.extend([
                                "--set",
                                f"{step.bake_set_prefix}{var_name}={value}",
                            ])

                if step.no_cache_env and os.getenv(step.no_cache_env) == "1":
                    effective_argv.append("--no-cache")

                command_header = f"[cmru] command label={label!r} argv={effective_argv!r}\n"
                _write_line(handle, command_header)
                if aggregate_handle is not None:
                    _write_line(aggregate_handle, command_header)
                log_info(label)
                try:
                    result = run_command(
                        effective_argv,
                        cwd,
                        handle,
                        quiet=quiet,
                        log_path=log_file,
                        mirror_handle=aggregate_handle,
                        no_progress_timeout_seconds=step.no_progress_timeout_seconds,
                        no_progress_timeout_source=step.no_progress_timeout_source,
                        progress_paths=[
                            resolve_path(cwd, raw)
                            for raw in step.progress_paths
                        ],
                    )
                except subprocess.CalledProcessError as exc:
                    # A failing project step is an expected outcome, not an
                    # internal error. ``StepFailed`` is still a
                    # ``CalledProcessError`` (and a ``RuntimeError``), so every
                    # existing handler and ``.returncode`` consumer keeps working.
                    raise StepFailed(
                        f"step '{step.name}' of project '{project_root.name}' failed "
                        f"(exit {exc.returncode}); see {log_file}",
                        returncode=exc.returncode,
                        cmd=exc.cmd,
                    ) from exc
                evidence = f"; {result.evidence}" if result.evidence else ""
                log_info(
                    f"{label}: succeeded in {result.elapsed_seconds:.1f}s{evidence} "
                    f"(details: {log_file})"
                )
    finally:
        if aggregate_handle is not None:
            aggregate_handle.close()


def _prepend_path_entries(entries: Optional[Iterable[Path]]) -> None:
    """Place framework-owned executables before project and ambient PATH entries."""
    if not entries:
        return
    prefixes = [str(path) for path in entries]
    current = os.environ.get("PATH", "")
    parts = [part for part in current.split(os.pathsep) if part]
    remainder = [part for part in parts if part not in prefixes]
    os.environ["PATH"] = os.pathsep.join([*prefixes, *remainder])


def _prepare_project_environment(project_config_path: Path):
    from cmru.cli import apply_project_release_env, load_config
    from cmru.config import resolve_invocation_context

    project_config_path = project_config_path.expanduser().resolve()
    context = resolve_invocation_context(cwd=project_config_path.parent)
    selected_config = context.config_path
    (repo_root, projects, _order, _defaults, _steps, _mode, _step_order,
     _cleanup, github, env) = load_config(selected_config)
    if selected_config.name == ORCHESTRATION_CONFIG_FILENAME:
        matches = [
            candidate for candidate in projects.values()
            if candidate.project_root is not None
            and candidate.project_root.resolve() == project_config_path.parent
        ]
        if len(matches) != 1:
            raise RuntimeError(
                f"nearest {ORCHESTRATION_CONFIG_FILENAME} does not register "
                f"exactly one project at {project_config_path.parent}"
            )
        project = matches[0]
    else:
        if len(projects) != 1:
            raise RuntimeError(
                f"cmru.runner.run_step requires a project-local {PROJECT_CONFIG_FILENAME} "
                "that declares exactly one project"
            )
        project = next(iter(projects.values()))
    apply_project_release_env(github, env, project)
    project_root = project.project_root or repo_root
    return repo_root, project_root, project


def prepare_project_environment(project_config_path: Path) -> None:
    """Apply a project's declared CMRU environment without executing a step.

    Supported Python API for consumers that must evaluate commands or image
    references before calling :func:`run_step`. It uses the same nearest-config
    and project-selection rules as ``run_step``; configuration remains the
    authority for registry and repository identity.
    """
    _prepare_project_environment(project_config_path)


def run_step(project_config_path: Path, step_name: str) -> None:
    """Run one named step from the strict project-local ``cmru.toml``.

    Supported Python API (consumed by ``mdt-cockpit/build-push.py``).
    This is intentionally a thin direct entry point over the same parser and
    executor as orchestration.  There is no standalone runner configuration,
    shell-evaluation adapter, or inferred release config to drift from it.
    """
    repo_root, project_root, project = _prepare_project_environment(project_config_path)
    step = project.runner_steps.get(step_name) if project.runner_steps else None
    if step is None:
        raise ValueError(f"Step '{step_name}' is not declared in {project_config_path}")
    from cmru.cli import run_project_step
    run_project_step(
        project, step_name, repo_root, project_root / "logs" / "cmru",
        project_root_override=project_root,
    )


if __name__ == "__main__":
    raise SystemExit("Use the installed 'cmru run --step' command; cmru.runner is not a CLI.")
