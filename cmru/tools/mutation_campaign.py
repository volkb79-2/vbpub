#!/usr/bin/env python3
"""Run Assay-discovered source-diff mutants against CMRU in disposable copies.

This is a consumer-side evidence runner, not an Assay rigor claim.  Assay's
published R2 runner correctly refuses vbpub's full tree because Topos contains
tracked hostile absolute-symlink fixtures.  The runner reuses the Assay source
selected for this worktree for its Python mutation vocabulary, diff parser, and
byte-exact mutation sites; only the disposable execution directory is scoped
to CMRU. The evidence records the Assay distribution version and source commit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Sequence

try:
    from . import project_fixture
    from .project_fixture import copy_project_fixture
except ImportError:  # direct ``python tools/mutation_campaign.py`` execution
    import project_fixture
    from project_fixture import copy_project_fixture

OPERATORS = (
    "python:compare-swap",
    "python:boolop-swap",
    "python:bool-const-flip",
    "python:falsy-swap",
)
EVIDENCE_SCHEMA_VERSION = 8
_CANDIDATE_CLEANUP_SECONDS = 10.0
_CANDIDATE_OUTPUT_TAIL_BYTES = 1 << 20
_MUTATION_PROGRESS_INTERVAL_SECONDS = 30.0
# The 2026-11-26 relay measured controls at 1684s and 1794s and candidates at
# 26s to 1855s (run rgw-r2-20261126T195900-v1001 and its sibling shard), but
# did not record output gaps. Until a control gap is measured, its silence window
# is fixed at 600s. A candidate window stays a margin above both silent stretches
# known before the candidate runs: the longest subprocess timeout the tracked
# suite declares (a mutant that hangs there must reach that timeout and fail the
# test) and the longest output gap the control measured. It is twice that gap
# when larger, capped at 600s so 180s remains for RG-320-style pressure credit.
# A control gap that leaves no margin under the cap judges nothing. These are
# silence bounds, never elapsed-time limits.
_CONTROL_IDLE_WINDOW_SECONDS = 600.0
# cmru/tests/test_release_end_to_end_real_git.py declares timeout=300; a test
# fails when a tracked test declares a longer one.
_SUITE_SILENT_TIMEOUT_SECONDS = 300.0
# Room for the test's setup and teardown around that stretch (pytest prints only
# when a test ends) and for slowdown that memory PSI credit does not see.
_CANDIDATE_IDLE_MARGIN_SECONDS = 120.0
_CANDIDATE_IDLE_FLOOR_SECONDS = _SUITE_SILENT_TIMEOUT_SECONDS + _CANDIDATE_IDLE_MARGIN_SECONDS
_CANDIDATE_IDLE_WINDOW_MAX_SECONDS = 600.0
_CANDIDATE_IDLE_CONTROL_GAP_MULTIPLIER = 2.0
# RG-320 pauses an automatic stall clock only while memory PSI full avg10 > 5
# and caps credited pressure at 1800s (run-gate-project/run_gate.py:722,
# 8800-8867 at 5ea5145d657). This tool follows that signal and cap, then
# constrains the credit further: each child's effective idle age is capped at
# 780s to fit the R2 lane's 900s stall_timeout. Allow one 30s poll and the existing
# 10s process-tree cleanup. The resulting 820s maximum leaves 80s for Run-Gate
# to observe the timeout and prevents its stall watch from ending the lane first.
_MAX_EFFECTIVE_IDLE_SECONDS = 780.0
_MAX_PRESSURE_CREDIT_SECONDS = 1800.0
_MEMORY_PRESSURE_FULL_AVG10_THRESHOLD = 5.0
_R2_STALL_TIMEOUT_SECONDS = 900.0
_IDLE_BOUND_POLICY = {
    "version": "output-growth/1",
    "control_idle_window_seconds": _CONTROL_IDLE_WINDOW_SECONDS,
    "suite_silent_timeout_seconds": _SUITE_SILENT_TIMEOUT_SECONDS,
    "candidate_idle_margin_seconds": _CANDIDATE_IDLE_MARGIN_SECONDS,
    "candidate_idle_floor_seconds": _CANDIDATE_IDLE_FLOOR_SECONDS,
    "candidate_idle_window_max_seconds": _CANDIDATE_IDLE_WINDOW_MAX_SECONDS,
    "candidate_control_gap_multiplier": _CANDIDATE_IDLE_CONTROL_GAP_MULTIPLIER,
    "max_effective_idle_seconds": _MAX_EFFECTIVE_IDLE_SECONDS,
    "poll_interval_seconds": _MUTATION_PROGRESS_INTERVAL_SECONDS,
    "pressure_trigger": "memory-full-avg10>5",
    "pressure_credit_max_seconds": _MAX_PRESSURE_CREDIT_SECONDS,
    "process_cleanup_seconds": _CANDIDATE_CLEANUP_SECONDS,
    "r2_stall_timeout_seconds": _R2_STALL_TIMEOUT_SECONDS,
}
_SETUPTOOLS_SOURCE_KEYS = frozenset({
    "include-package-data",
    "package-data",
    "package-dir",
    "packages",
})
_SETUPTOOLS_FIND_KEYS = frozenset({"where", "include", "exclude", "namespaces"})


class CandidateIsolationError(RuntimeError):
    """The candidate process tree could not be proven empty and reaped."""


class NoOutputGrowthExpired(RuntimeError):
    """The child exceeded its silence bound and was stopped by this tool."""

    def __init__(self, command: Sequence[str], *, silence_evidence: dict[str, Any],
                 stdout: str, process_tree_evidence: dict[str, Any],
                 descendants_killed: int):
        super().__init__("child output did not grow within its silence bound")
        self.command = list(command)
        self.silence_evidence = silence_evidence
        self.stdout = stdout
        self.process_tree_evidence = process_tree_evidence
        self.descendants_killed = descendants_killed


@dataclass(frozen=True)
class CommandRun:
    returncode: int
    stdout: str
    descendants_killed: int
    process_tree_evidence: dict[str, Any]
    silence_evidence: dict[str, Any]


@dataclass(frozen=True)
class Result:
    path: str
    line: int
    operator: str
    description: str
    exit_code: int
    outcome: str
    termination: str
    elapsed_seconds: float
    descendants_killed: int = 0
    resource_limit_evidence: dict[str, Any] | None = None
    resource_limit_advisories: tuple[str, ...] = ()
    process_tree_evidence: dict[str, Any] | None = None
    silence_evidence: dict[str, Any] | None = None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--assay-source",
        type=Path,
        help="Assay source tree (default: <repo-root>/assay)",
    )
    parser.add_argument("--repo-root", type=Path)
    parser.add_argument("--project-root", type=Path)
    parser.add_argument("--base")
    parser.add_argument("--max-mutants", type=int)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--progress", type=Path)
    parser.add_argument("--shard", metavar="INDEX/COUNT")
    parser.add_argument("--merge-shards", type=int, metavar="COUNT")
    parser.add_argument("--shard-evidence", type=Path, action="append", default=[])
    parser.add_argument("--merge-output", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--require-candidates", action="store_true")
    parser.add_argument("test_argv", nargs=argparse.REMAINDER)
    return parser


def _require_directory(path: Path, label: str) -> Path:
    resolved = path.resolve()
    if not resolved.is_dir() or resolved.is_symlink():
        raise ValueError(f"{label} must be a real directory: {path}")
    return resolved


def _write_evidence(path: Path, document: dict[str, Any]) -> None:
    parent = path.parent
    if not parent.is_dir() or parent.is_symlink():
        raise ValueError(f"evidence parent must be a real directory: {path.parent}")
    parent = parent.resolve()
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=parent, prefix=".mutation-", delete=False
    ) as stream:
        temporary = Path(stream.name)
        json.dump(document, stream, indent=2, sort_keys=True)
        stream.write("\n")
    try:
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _read_output_tail(stream) -> str:
    size = os.fstat(stream.fileno()).st_size
    stream.seek(max(0, size - _CANDIDATE_OUTPUT_TAIL_BYTES))
    return stream.read().decode("utf-8", errors="replace")


def _read_memory_pressure_full_avg10() -> float | None:
    """Read host memory PSI using Run-Gate RG-320's signal and threshold."""
    proc_root = Path(os.environ.get("RUN_GATE_PROC_ROOT", "/proc"))
    try:
        lines = (proc_root / "pressure" / "memory").read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeError):
        return None
    for line in lines:
        fields = line.split()
        if not fields or fields[0] != "full":
            continue
        for field in fields[1:]:
            if field.startswith("avg10="):
                try:
                    return float(field.partition("=")[2])
                except ValueError:
                    return None
    return None


class ControlGapTooWide(ValueError):
    """The control was silent so long that no capped candidate window can sit a margin above it."""


def candidate_idle_window_seconds(control_gap_seconds: float) -> float:
    """Give candidates at least the floor and twice the measured control gap."""
    if not math.isfinite(control_gap_seconds) or control_gap_seconds < 0:
        raise ValueError("control output-gap measurement must be finite and non-negative")
    if control_gap_seconds + _CANDIDATE_IDLE_MARGIN_SECONDS > _CANDIDATE_IDLE_WINDOW_MAX_SECONDS:
        raise ControlGapTooWide(
            f"known-good control output gap of up to {control_gap_seconds:g}s leaves less than "
            f"{_CANDIDATE_IDLE_MARGIN_SECONDS:g}s under the {_CANDIDATE_IDLE_WINDOW_MAX_SECONDS:g}s "
            "candidate silence cap"
        )
    derived = max(
        _CANDIDATE_IDLE_FLOOR_SECONDS,
        _CANDIDATE_IDLE_CONTROL_GAP_MULTIPLIER * control_gap_seconds,
    )
    return min(_CANDIDATE_IDLE_WINDOW_MAX_SECONDS, derived)


def _pressure_credit_cap(idle_window_seconds: float) -> float:
    """Constrain RG-320-style memory-pressure credit to the lane's safe window."""
    if not math.isfinite(idle_window_seconds) or idle_window_seconds <= 0:
        raise ValueError("idle window must be finite and positive")
    available = max(0.0, _MAX_EFFECTIVE_IDLE_SECONDS - idle_window_seconds)
    return min(_MAX_PRESSURE_CREDIT_SECONDS, available)


class _OutputGrowthWatch:
    """Observe child output growth and bound only silence, with capped PSI credit."""

    def __init__(
        self, *, idle_window_seconds: float, pressure_credit_cap_seconds: float,
        started_at: float, initial_size: int, clock, pressure_reader,
    ):
        self.idle_window_seconds = idle_window_seconds
        self.pressure_credit_cap_seconds = pressure_credit_cap_seconds
        self.clock = clock
        self.pressure_reader = pressure_reader
        self.last_growth_at = started_at
        self.last_growth_observed_at = started_at
        self.last_size = initial_size
        self.longest_observed_gap_seconds = 0.0
        self.pressure_paused_total_seconds = 0.0
        self.pressure_pause_started_at: float | None = None

    def _pressure_high(self) -> bool:
        try:
            value = self.pressure_reader()
        except Exception:
            return False
        return (
            isinstance(value, (int, float)) and not isinstance(value, bool)
            and value > _MEMORY_PRESSURE_FULL_AVG10_THRESHOLD
        )

    def _pressure_credit(self, now: float) -> float:
        if self._pressure_high():
            if self.pressure_pause_started_at is None:
                self.pressure_pause_started_at = now
        elif self.pressure_pause_started_at is not None:
            self.pressure_paused_total_seconds += max(
                0.0, now - self.pressure_pause_started_at,
            )
            self.pressure_pause_started_at = None

        paused = self.pressure_paused_total_seconds
        if self.pressure_pause_started_at is not None:
            paused += max(0.0, now - self.pressure_pause_started_at)
        return min(self.pressure_credit_cap_seconds, paused)

    def sample(self, *, now: float, size: int) -> bool:
        grew = size > self.last_size
        if grew:
            self.longest_observed_gap_seconds = max(
                self.longest_observed_gap_seconds,
                max(0.0, now - self.last_growth_observed_at),
            )
            self.last_growth_at = now
            self.last_growth_observed_at = now
            self.last_size = size
        return grew

    def idle_age(self, now: float) -> float:
        credit = self._pressure_credit(now)
        return max(0.0, now - self.last_growth_at - credit)

    def expired(self, now: float) -> bool:
        return self.idle_age(now) >= self.idle_window_seconds

    def seconds_until_expiry(self, now: float) -> float:
        credit = self._pressure_credit(now)
        active_remaining = max(
            0.0,
            self.idle_window_seconds - max(0.0, now - self.last_growth_at - credit),
        )
        pressure_remaining = (
            max(0.0, self.pressure_credit_cap_seconds - credit)
            if self.pressure_pause_started_at is not None else 0.0
        )
        return active_remaining + pressure_remaining

    def evidence(self, *, now: float, size: int) -> dict[str, Any]:
        return {
            "idle_window_seconds": round(self.idle_window_seconds, 3),
            "pressure_credit_cap_seconds": round(self.pressure_credit_cap_seconds, 3),
            "pressure_credit_seconds": round(self._pressure_credit(now), 3),
            "max_effective_idle_seconds": round(
                self.idle_window_seconds + self.pressure_credit_cap_seconds, 3,
            ),
            "longest_output_gap_upper_bound_seconds": round(max(
                self.longest_observed_gap_seconds,
                max(0.0, now - self.last_growth_observed_at),
            ) + _MUTATION_PROGRESS_INTERVAL_SECONDS, 3),
            "output_gap_measurement_resolution_seconds": _MUTATION_PROGRESS_INTERVAL_SECONDS,
            "output_bytes": size,
        }


def _copy_full_output(output, log) -> None:
    """Copy the child's complete output into ``log`` (an open binary file)."""
    output.seek(0)
    shutil.copyfileobj(output, log)
    log.flush()


def _stream_control_output(control_log) -> None:
    """Write the failed known-good control's complete output to stderr (KI-87).

    The retained lane log is the only copy that outlives a disposable gate
    container, so the full output goes there rather than to a file beside the
    evidence.
    """
    control_log.seek(0)
    sys.stderr.write("--- known-good mutation control: complete output ---\n")
    sys.stderr.flush()
    shutil.copyfileobj(control_log, sys.stderr.buffer)
    sys.stderr.buffer.flush()
    sys.stderr.write("\n--- end of known-good mutation control output ---\n")
    sys.stderr.flush()


def _run(
    argv: Sequence[str], *, cwd: Path, idle_window_seconds: float,
    pressure_credit_cap_seconds: float | None = None,
    output_dir: Path | None = None, full_output_log=None,
    progress_label: str | None = None,
    clock=None, pressure_reader=None,
) -> CommandRun:
    """Run one command without an elapsed cap; stop it only after output idles."""
    try:
        from assay.process_tree import ProcessTreeError, ProcessTreeWindow
    except ImportError as exc:
        raise CandidateIsolationError(
            "the selected Assay source does not provide process-tree isolation"
        ) from exc

    clock = time.monotonic if clock is None else clock
    pressure_reader = (
        _read_memory_pressure_full_avg10 if pressure_reader is None else pressure_reader
    )
    if not math.isfinite(idle_window_seconds) or idle_window_seconds <= 0:
        raise ValueError("idle window must be finite and positive")
    if pressure_credit_cap_seconds is None:
        pressure_credit_cap_seconds = _pressure_credit_cap(idle_window_seconds)
    if (
        not math.isfinite(pressure_credit_cap_seconds)
        or pressure_credit_cap_seconds < 0
        or idle_window_seconds + pressure_credit_cap_seconds > _MAX_EFFECTIVE_IDLE_SECONDS
    ):
        raise ValueError("effective idle bound exceeds the R2 lane silence allowance")

    command = list(argv)
    if output_dir is not None:
        output_dir = _require_directory(output_dir, "candidate output directory")
    with tempfile.TemporaryDirectory(prefix="cmru-mutation-pycache-") as pycache:
        child_env = os.environ.copy()
        child_env["PYTHONPYCACHEPREFIX"] = pycache
        child_env["PYTHONUNBUFFERED"] = "1"
        with tempfile.TemporaryFile(mode="w+b", dir=output_dir) as output:
            window = ProcessTreeWindow(cleanup_seconds=_CANDIDATE_CLEANUP_SECONDS)
            try:
                with window:
                    if progress_label is not None:
                        print(f"mutation: {progress_label} starting", flush=True)
                    try:
                        process = window.spawn(
                            command,
                            cwd=cwd,
                            env=child_env,
                            stdin=subprocess.DEVNULL,
                            stdout=output,
                            stderr=subprocess.STDOUT,
                            start_new_session=True,
                        )
                    except OSError as exc:
                        window.finish()
                        raise CandidateIsolationError(
                            f"cannot start candidate command: {exc}"
                        ) from exc
                    wait_started = clock()
                    watch = _OutputGrowthWatch(
                        idle_window_seconds=idle_window_seconds,
                        pressure_credit_cap_seconds=pressure_credit_cap_seconds,
                        started_at=wait_started,
                        initial_size=os.fstat(output.fileno()).st_size,
                        clock=clock,
                        pressure_reader=pressure_reader,
                    )
                    try:
                        while True:
                            try:
                                wait_seconds = min(
                                    _MUTATION_PROGRESS_INTERVAL_SECONDS,
                                    watch.seconds_until_expiry(clock()),
                                )
                                returncode = process.wait(timeout=wait_seconds)
                                break
                            except subprocess.TimeoutExpired:
                                now = clock()
                                size = os.fstat(output.fileno()).st_size
                                grew = watch.sample(now=now, size=size)
                                if grew and progress_label is not None:
                                    print(
                                        f"mutation: {progress_label} still running; "
                                        f"elapsed={now - wait_started:.0f}s; "
                                        f"output_bytes={size}",
                                        flush=True,
                                    )
                                if watch.expired(now):
                                    silence_evidence = watch.evidence(now=now, size=size)
                                    evidence = window.finish(timed_out=True, force=True)
                                    if full_output_log is not None:
                                        _copy_full_output(output, full_output_log)
                                    if progress_label is not None:
                                        print(
                                            f"mutation: {progress_label} ended without output growth "
                                            f"for the {silence_evidence['idle_window_seconds']:g}s window "
                                            f"plus {silence_evidence['pressure_credit_seconds']:g}s "
                                            "pressure credit",
                                            flush=True,
                                        )
                                    idle_error = NoOutputGrowthExpired(
                                        command,
                                        silence_evidence=silence_evidence,
                                        stdout=_read_output_tail(output),
                                        process_tree_evidence=evidence.to_dict(),
                                        descendants_killed=evidence.outliving_descendants,
                                    )
                                    raise idle_error
                    except NoOutputGrowthExpired:
                        raise
                    except BaseException:
                        window.finish(force=True)
                        raise
                    now = clock()
                    size = os.fstat(output.fileno()).st_size
                    watch.sample(now=now, size=size)
                    silence_evidence = watch.evidence(now=now, size=size)
                    evidence = window.finish()
                    if full_output_log is not None:
                        _copy_full_output(output, full_output_log)
                    stdout = _read_output_tail(output)
                    if progress_label is not None:
                        print(
                            f"mutation: {progress_label} command exited "
                            f"{returncode}; elapsed={now - wait_started:.0f}s",
                            flush=True,
                        )
                    return CommandRun(
                        returncode=returncode,
                        stdout=stdout,
                        descendants_killed=evidence.outliving_descendants,
                        process_tree_evidence=evidence.to_dict(),
                        silence_evidence=silence_evidence,
                    )
            except ProcessTreeError as exc:
                raise CandidateIsolationError(str(exc)) from exc


def _append_progress(path: Path, event: dict[str, Any]) -> None:
    if path.is_symlink() or not path.parent.is_dir() or path.parent.is_symlink():
        raise ValueError(f"progress parent must be a real directory: {path.parent}")
    with path.open("a", encoding="utf-8") as stream:
        json.dump(event, stream, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _job_identity(job: Any) -> tuple[str, int, str, str]:
    return job.path, job.site.lineno, job.site.operator, job.site.description


def _result_identity(result: dict[str, Any]) -> tuple[str, int, str, str]:
    return result["path"], result["line"], result["operator"], result["description"]


def _parse_shard_spec(raw: str) -> tuple[int, int]:
    parts = raw.split("/")
    if len(parts) != 2 or any(not part.isascii() or not part.isdecimal() for part in parts):
        raise ValueError(
            f"--shard {raw!r} must be INDEX/COUNT with zero-based integers"
        )
    index, count = (int(part) for part in parts)
    if count < 1 or not 0 <= index < count:
        raise ValueError(
            f"--shard {raw!r} requires 1 <= COUNT and 0 <= INDEX < COUNT"
        )
    return index, count


def validate_r2_lane_args(argv: Sequence[str]) -> tuple[int, int] | None:
    """Accept no lane args or exactly the shard selector, before lane setup."""
    if not argv:
        return None
    if len(argv) != 2 or argv[0] != "--shard":
        raise ValueError("only --shard K/N is accepted by the r2 lane")
    try:
        return _parse_shard_spec(argv[1])
    except ValueError as exc:
        raise ValueError(f"invalid r2 lane shard selector: {exc}") from exc


def shard_evidence_paths(shard: tuple[int, int] | None) -> tuple[str, str]:
    """Return the r2 lane's (evidence, progress) paths for one shard or whole campaign."""
    if shard is None:
        return ".assay/mutation-cmru.json", ".assay/progress-mutation-cmru.jsonl"
    index, count = shard
    suffix = f"shard{index}of{count}"
    return (
        f".assay/mutation-cmru-{suffix}.json",
        f".assay/progress-mutation-cmru-{suffix}.jsonl",
    )


def _candidate_manifest(jobs: Sequence[Any]) -> list[dict[str, Any]]:
    """Return the full, ordered identity manifest used by every shard."""
    return [
        {
            "index": index,
            "path": job.path,
            "line": job.site.lineno,
            "operator": job.site.operator,
            "description": job.site.description,
        }
        for index, job in enumerate(jobs)
    ]


def _shard_candidate_indices(
    candidate_total: int, shard: tuple[int, int] | None,
) -> list[int]:
    """Assign identity-ordered candidates round-robin to zero-based shards."""
    if shard is None:
        return list(range(candidate_total))
    index, count = shard
    return [candidate for candidate in range(candidate_total) if candidate % count == index]


def _validate_manifest(manifest: Any, *, source: Path) -> list[dict[str, Any]]:
    if not isinstance(manifest, list) or not manifest:
        raise ValueError(f"shard evidence {source}: candidate_manifest must be a non-empty list")
    for index, entry in enumerate(manifest):
        if (
            not isinstance(entry, dict)
            or type(entry.get("index")) is not int
            or entry["index"] != index
        ):
            raise ValueError(
                f"shard evidence {source}: candidate_manifest index {index} is missing or out of order"
            )
        if (
            not isinstance(entry.get("path"), str) or not entry["path"]
            or isinstance(entry.get("line"), bool)
            or not isinstance(entry.get("line"), int) or entry["line"] < 1
            or not isinstance(entry.get("operator"), str) or not entry["operator"]
            or not isinstance(entry.get("description"), str) or not entry["description"]
        ):
            raise ValueError(
                f"shard evidence {source}: candidate_manifest entry {index} is malformed"
            )
    return manifest


def _resource_limit_was_hit(evidence: Any, *, shard_label: str) -> bool:
    if not isinstance(evidence, dict) or set(evidence) != {
        "cgroup_version", "pids_events", "memory_events",
    } or evidence.get("cgroup_version") != 2:
        raise ValueError(f"shard {shard_label}: malformed resource-limit evidence")
    pids = evidence.get("pids_events")
    memory = evidence.get("memory_events")
    if not isinstance(pids, dict) or set(pids) != {"max"}:
        raise ValueError(f"shard {shard_label}: malformed pids resource-limit evidence")
    if not isinstance(memory, dict) or set(memory) != {
        "max", "oom", "oom_kill", "oom_group_kill",
    }:
        raise ValueError(f"shard {shard_label}: malformed memory resource-limit evidence")
    counters = {
        "pids.max": pids["max"],
        **{f"memory.{name}": memory[name] for name in (
            "max", "oom", "oom_kill", "oom_group_kill",
        )},
    }
    for counter in counters.values():
        if (
            not isinstance(counter, dict) or set(counter) != {"before", "after", "delta"}
            or any(type(value) is not int or value < 0 for value in counter.values())
            or counter["after"] - counter["before"] != counter["delta"]
        ):
            raise ValueError(f"shard {shard_label}: malformed resource-limit counter")
    # memory.events:max is telemetry; only pids.max and the OOM counters
    # invalidate a kill or survivor claim.
    return any(counters[name]["delta"] for name in (
        "pids.max", "memory.oom", "memory.oom_kill", "memory.oom_group_kill",
    ))


def _validate_shard_result(
    result: Any, manifest_entry: dict[str, Any], *, shard_label: str,
) -> dict[str, Any]:
    candidate_index = manifest_entry["index"]
    if not isinstance(result, dict):
        raise ValueError(
            f"shard {shard_label}: candidate {candidate_index} has no completed result"
        )
    try:
        identity = _result_identity(result)
    except (KeyError, TypeError) as exc:
        raise ValueError(
            f"shard {shard_label}: candidate {candidate_index} has a malformed result identity"
        ) from exc
    if (
        not isinstance(result.get("path"), str)
        or type(result.get("line")) is not int
        or not isinstance(result.get("operator"), str)
        or not isinstance(result.get("description"), str)
    ):
        raise ValueError(
            f"shard {shard_label}: candidate {candidate_index} has a malformed result identity"
        )
    expected_identity = (
        manifest_entry["path"], manifest_entry["line"],
        manifest_entry["operator"], manifest_entry["description"],
    )
    if identity != expected_identity:
        raise ValueError(
            f"shard {shard_label}: candidate {candidate_index} result does not match its manifest entry"
        )
    if (
        not isinstance(result.get("outcome"), str)
        or result["outcome"] not in {"killed", "survived", "crashed", "timeout"}
    ):
        raise ValueError(
            f"shard {shard_label}: candidate {candidate_index} has an invalid outcome"
        )
    if (
        not isinstance(result.get("termination"), str)
        or type(result.get("exit_code")) is not int
        or not isinstance(result.get("resource_limit_advisories"), list)
        or any(not isinstance(item, str) or not item for item in result["resource_limit_advisories"])
    ):
        raise ValueError(
            f"shard {shard_label}: candidate {candidate_index} has incomplete evidence"
        )
    resource_limit_hit = _resource_limit_was_hit(
        result.get("resource_limit_evidence"), shard_label=shard_label,
    )
    process_tree = result.get("process_tree_evidence")
    valid_leader_statuses = {"exited", "signaled", "timeout-killed", "not-started"}
    if (
        not isinstance(process_tree, dict)
        or set(process_tree) != {
            "protocol", "leader_status", "group_signalled_before_reap",
            "outliving_descendants", "descendants_signalled", "signal",
            "descendants", "clean",
        }
        or process_tree.get("protocol") != "assay-process-tree/2"
        or not isinstance(process_tree.get("leader_status"), str)
        or process_tree["leader_status"] not in valid_leader_statuses
        or type(process_tree.get("group_signalled_before_reap")) is not bool
        or type(process_tree.get("outliving_descendants")) is not int
        or process_tree["outliving_descendants"] < 0
        or type(process_tree.get("descendants_signalled")) is not int
        or process_tree["descendants_signalled"] < 0
        or process_tree["descendants_signalled"] > process_tree["outliving_descendants"]
        or process_tree.get("clean") is not True
        or not isinstance(process_tree.get("descendants"), list)
        or len(process_tree["descendants"]) != process_tree["outliving_descendants"]
        or any(
            not isinstance(descendant, dict)
            or set(descendant) not in ({"pid", "ppid", "comm"}, {"pid", "ppid", "comm", "cmdline"})
            or type(descendant.get("pid")) is not int
            or descendant["pid"] < 1
            for descendant in process_tree["descendants"]
        )
    ):
        raise ValueError(
            f"shard {shard_label}: candidate {candidate_index} has incomplete process-tree evidence"
        )
    if result["outcome"] in {"killed", "survived"}:
        if (
            resource_limit_hit
            or process_tree.get("leader_status") != "exited"
            or process_tree.get("outliving_descendants") != 0
            or type(result.get("descendants_killed")) is not int
            or result["descendants_killed"] != 0
        ):
            raise ValueError(
                f"shard {shard_label}: candidate {candidate_index} has an unsupported "
                "kill or survivor claim"
            )
        expected_exit = 1 if result["outcome"] == "killed" else 0
        if result["termination"] != "exit" or result["exit_code"] != expected_exit:
            raise ValueError(
                f"shard {shard_label}: candidate {candidate_index} has an unsupported "
                f"{result['outcome']} claim"
            )
    if result["outcome"] == "timeout" and (
        result["termination"] != "no-output"
        or result["exit_code"] != 124
        or process_tree.get("leader_status") != "timeout-killed"
        or resource_limit_hit
        or type(result.get("descendants_killed")) is not int
        or result["descendants_killed"] != process_tree.get("outliving_descendants")
    ):
        raise ValueError(
            f"shard {shard_label}: candidate {candidate_index} has an unsupported timeout claim"
        )
    _validate_silence_evidence(
        result.get("silence_evidence"),
        source=f"shard {shard_label}: candidate {candidate_index}",
        allow_control_window=False,
    )
    return result


def _validate_silence_evidence(
    evidence: Any, *, source: str, allow_control_window: bool,
) -> dict[str, Any]:
    required = {
        "idle_window_seconds", "pressure_credit_cap_seconds",
        "pressure_credit_seconds", "max_effective_idle_seconds",
        "longest_output_gap_upper_bound_seconds",
        "output_gap_measurement_resolution_seconds", "output_bytes",
    }
    if not isinstance(evidence, dict) or not required <= set(evidence):
        raise ValueError(f"{source}: missing silence-bound evidence")
    numeric_fields = required - {
        "output_gap_measurement_resolution_seconds", "output_bytes",
    }
    if any(
        not isinstance(evidence.get(field), (int, float))
        or isinstance(evidence.get(field), bool)
        or not math.isfinite(evidence[field])
        or evidence[field] < 0
        for field in numeric_fields
    ):
        raise ValueError(f"{source}: malformed silence-bound evidence")
    if (
        evidence["idle_window_seconds"] <= 0
        or evidence["pressure_credit_seconds"] > evidence["pressure_credit_cap_seconds"]
        or evidence["max_effective_idle_seconds"]
        != evidence["idle_window_seconds"] + evidence["pressure_credit_cap_seconds"]
        or evidence["max_effective_idle_seconds"] > _MAX_EFFECTIVE_IDLE_SECONDS
        or evidence["output_gap_measurement_resolution_seconds"]
        != _MUTATION_PROGRESS_INTERVAL_SECONDS
        or type(evidence["output_bytes"]) is not int
        or evidence["output_bytes"] < 0
    ):
        raise ValueError(f"{source}: inconsistent silence-bound evidence")
    if allow_control_window:
        return evidence
    if evidence["idle_window_seconds"] < _CANDIDATE_IDLE_FLOOR_SECONDS:
        raise ValueError(f"{source}: candidate silence window is below its policy floor")
    if evidence["idle_window_seconds"] > _CANDIDATE_IDLE_WINDOW_MAX_SECONDS or not math.isclose(
        evidence["pressure_credit_cap_seconds"],
        _pressure_credit_cap(evidence["idle_window_seconds"]),
        rel_tol=0.0, abs_tol=2e-3,
    ):
        raise ValueError(f"{source}: candidate silence bounds are not ones the policy derives")
    return evidence


def _validate_baseline_evidence(document: dict[str, Any], *, shard_label: str) -> None:
    if type(document.get("baseline_exit_code")) is not int or document["baseline_exit_code"] != 0:
        raise ValueError(f"shard {shard_label}: baseline_exit_code must be 0")
    try:
        resource_limit_hit = _resource_limit_was_hit(
            document.get("baseline_resource_limit_evidence"), shard_label=shard_label,
        )
    except ValueError as exc:
        raise ValueError(f"shard {shard_label}: malformed baseline resource evidence") from exc
    if resource_limit_hit:
        raise ValueError(f"shard {shard_label}: baseline resource limit was hit")
    tree = document.get("baseline_process_tree_evidence")
    if (
        not isinstance(tree, dict)
        or set(tree) != {
            "protocol", "leader_status", "group_signalled_before_reap",
            "outliving_descendants", "descendants_signalled", "signal",
            "descendants", "clean",
        }
        or tree.get("protocol") != "assay-process-tree/2"
        or tree.get("leader_status") != "exited"
        or tree.get("group_signalled_before_reap") is not False
        or tree.get("outliving_descendants") != 0
        or tree.get("descendants_signalled") != 0
        or tree.get("signal") is not None
        or tree.get("descendants") != []
        or tree.get("clean") is not True
    ):
        raise ValueError(f"shard {shard_label}: baseline process tree is not clean")
    if document.get("baseline_termination") != "exit":
        raise ValueError(f"shard {shard_label}: baseline termination must be exit")
    advisories = document.get("baseline_resource_limit_advisories")
    if not isinstance(advisories, list) or any(
        not isinstance(item, str) or not item for item in advisories
    ):
        raise ValueError(f"shard {shard_label}: invalid baseline resource advisories")
    _validate_silence_evidence(
        document.get("baseline_silence_evidence"),
        source=f"shard {shard_label}: baseline",
        allow_control_window=True,
    )
    if document.get("baseline_silence_evidence", {}).get("idle_window_seconds") != \
            _CONTROL_IDLE_WINDOW_SECONDS:
        raise ValueError(f"shard {shard_label}: baseline silence window differs from policy")
    bounds = document.get("candidate_silence_bounds")
    if not isinstance(bounds, dict):
        raise ValueError(f"shard {shard_label}: missing candidate silence bounds")
    try:
        expected_window = candidate_idle_window_seconds(
            document["baseline_silence_evidence"]["longest_output_gap_upper_bound_seconds"]
        )
        expected_credit_cap = _pressure_credit_cap(expected_window)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"shard {shard_label}: malformed candidate silence bounds") from exc
    if bounds != {
        "idle_window_seconds": round(expected_window, 3),
        "pressure_credit_cap_seconds": round(expected_credit_cap, 3),
        "max_effective_idle_seconds": round(expected_window + expected_credit_cap, 3),
    }:
        raise ValueError(f"shard {shard_label}: candidate silence bounds disagree with control evidence")


def _validate_merge_common_fields(document: dict[str, Any], *, shard_label: str) -> None:
    for field in (
        "head", "base", "project_prefix", "assay_source_commit",
        "assay_distribution_version",
    ):
        if not isinstance(document.get(field), str) or not document[field]:
            raise ValueError(f"shard {shard_label}: missing non-empty common field {field}")
    if type(document.get("candidate_count")) is not int or document["candidate_count"] < 1:
        raise ValueError(f"shard {shard_label}: candidate_count must be positive")
    if not isinstance(document.get("test_argv"), list) or not document["test_argv"] or any(
        not isinstance(argument, str) or not argument for argument in document["test_argv"]
    ):
        raise ValueError(f"shard {shard_label}: test_argv must be a non-empty string list")
    if not isinstance(document.get("test_manifest"), dict) or not document["test_manifest"]:
        raise ValueError(f"shard {shard_label}: test_manifest must be non-empty")
    if not isinstance(document.get("operators"), list) or not document["operators"] or any(
        not isinstance(operator, str) or not operator for operator in document["operators"]
    ):
        raise ValueError(f"shard {shard_label}: operators must be a non-empty string list")
    if type(document.get("max_mutants")) is not int or document["max_mutants"] < 1:
        raise ValueError(f"shard {shard_label}: max_mutants must be positive")
    if document.get("silence_policy") != _IDLE_BOUND_POLICY:
        raise ValueError(f"shard {shard_label}: silence_policy does not match schema 8")


def _prepare_merge_output(evidence_paths: Sequence[Path], output_path: Path) -> None:
    """Remove a stale merge result only after proving it aliases no input."""
    resolved_paths = [path.resolve(strict=False) for path in evidence_paths]
    if len(set(resolved_paths)) != len(resolved_paths):
        raise ValueError("--merge-shards received the same --shard-evidence path more than once")
    if output_path.resolve(strict=False) in resolved_paths:
        raise ValueError("--merge-output must not replace a --shard-evidence file")
    if not (output_path.exists() or output_path.is_symlink()):
        return
    for path in evidence_paths:
        if path.exists():
            try:
                is_same_file = os.path.samefile(output_path, path)
            except OSError as exc:
                raise ValueError(
                    "cannot verify whether --merge-output aliases --shard-evidence"
                ) from exc
            if is_same_file:
                raise ValueError("--merge-output must not be the same file as --shard-evidence")
    if output_path.is_file() or output_path.is_symlink():
        output_path.unlink()


def merge_shard_evidence(
    *, shard_count: int, evidence_paths: Sequence[Path], output_path: Path,
) -> dict[str, Any]:
    """Validate exactly one complete evidence document for every shard."""
    _prepare_merge_output(evidence_paths, output_path)
    if type(shard_count) is not int or shard_count < 1:
        raise ValueError(f"--merge-shards COUNT must be positive, got {shard_count}")
    if len(evidence_paths) != shard_count:
        raise ValueError(
            f"--merge-shards {shard_count} requires exactly {shard_count} "
            f"--shard-evidence paths, got {len(evidence_paths)}"
        )
    documents: dict[int, tuple[Path, dict[str, Any]]] = {}
    common_fields = (
        "head", "base", "candidate_count", "candidate_manifest", "project_prefix",
        "assay_source_commit", "assay_distribution_version", "test_argv", "test_manifest",
        "operators", "max_mutants", "silence_policy",
    )
    reference: dict[str, Any] | None = None
    manifest: list[dict[str, Any]] | None = None
    for path in evidence_paths:
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"shard evidence {path}: expected a regular file")
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"shard evidence {path}: cannot read valid JSON") from exc
        if not isinstance(document, dict):
            raise ValueError(f"shard evidence {path}: expected a JSON object")
        if (
            document.get("schema_version") != EVIDENCE_SCHEMA_VERSION
            or document.get("candidate_isolation") != "process-tree/1"
        ):
            raise ValueError(
                f"shard evidence {path}: unsupported schema_version; expected "
                f"{EVIDENCE_SCHEMA_VERSION}, got {document.get('schema_version')!r}"
            )
        shard = document.get("shard")
        if not isinstance(shard, dict):
            raise ValueError(f"shard evidence {path}: missing shard identity")
        index, count = shard.get("index"), shard.get("count")
        if (
            isinstance(index, bool) or not isinstance(index, int)
            or isinstance(count, bool) or not isinstance(count, int)
        ):
            raise ValueError(f"shard evidence {path}: shard index/count must be integers")
        label = f"{index}/{count}"
        if count != shard_count or not 0 <= index < shard_count:
            raise ValueError(
                f"shard {label} in {path}: expected an index in 0..{shard_count - 1} "
                f"with count {shard_count}"
            )
        if index in documents:
            raise ValueError(f"duplicate shard {label}: {path} and {documents[index][0]}")
        if document.get("scope") != "shard" or document.get("status") != "partial":
            raise ValueError(f"shard {label} in {path}: evidence is not marked partial")
        if document.get("shard_complete") is not True:
            raise ValueError(f"shard {label} in {path}: evidence is incomplete")
        if (
            not isinstance(document.get("shard_outcome"), str)
            or document["shard_outcome"] not in {"passed", "failed"}
        ):
            raise ValueError(f"shard {label} in {path}: missing completed shard outcome")

        _validate_merge_common_fields(document, shard_label=label)
        _validate_baseline_evidence(document, shard_label=label)
        current_manifest = _validate_manifest(document.get("candidate_manifest"), source=path)
        if (
            type(document.get("candidate_count")) is not int
            or document["candidate_count"] != len(current_manifest)
        ):
            raise ValueError(f"shard {label} in {path}: candidate_count does not match manifest")
        expected_indices = _shard_candidate_indices(len(current_manifest), (index, shard_count))
        candidate_indices = document.get("candidate_indices")
        if (
            not isinstance(candidate_indices, list)
            or any(type(candidate_index) is not int for candidate_index in candidate_indices)
            or candidate_indices != expected_indices
        ):
            raise ValueError(f"shard {label} in {path}: candidate assignment does not match manifest")
        results = document.get("results")
        if not isinstance(results, list) or len(results) != len(current_manifest):
            raise ValueError(f"shard {label} in {path}: result list does not match manifest")
        assigned = set(expected_indices)
        for candidate_index, result in enumerate(results):
            if candidate_index not in assigned:
                if result is not None:
                    raise ValueError(
                        f"shard {label} in {path}: has a result for unassigned candidate {candidate_index}"
                    )
                continue
            _validate_shard_result(
                result, current_manifest[candidate_index], shard_label=label,
            )
            result_bounds = result["silence_evidence"]
            candidate_bounds = document["candidate_silence_bounds"]
            # A kill is a failed test and does not depend on the silence window; a
            # kill reused by a resumed run keeps the window of the control that judged
            # it. Every other outcome must carry this shard's bounds.
            if result["outcome"] != "killed" and any(
                result_bounds[field] != candidate_bounds[field]
                for field in (
                    "idle_window_seconds", "pressure_credit_cap_seconds",
                    "max_effective_idle_seconds",
                )
            ):
                raise ValueError(
                    f"shard {label}: candidate {candidate_index} silence evidence "
                    "does not match the shard's candidate bounds"
                )
        shard_outcome = (
            "passed"
            if all(results[candidate_index]["outcome"] == "killed" for candidate_index in expected_indices)
            else "failed"
        )
        if document["shard_outcome"] != shard_outcome:
            raise ValueError(f"shard {label} in {path}: shard_outcome disagrees with its results")

        if reference is None:
            reference = document
            manifest = current_manifest
        else:
            for field in common_fields:
                if document.get(field) != reference.get(field):
                    raise ValueError(f"shard {label} in {path}: {field} differs from the other shards")
        documents[index] = (path, document)

    missing = sorted(set(range(shard_count)) - set(documents))
    if missing:
        names = ", ".join(f"{index}/{shard_count}" for index in missing)
        raise ValueError(f"--merge-shards {shard_count} is missing shard(s): {names}")
    assert reference is not None and manifest is not None

    combined_results: list[dict[str, Any] | None] = [None] * len(manifest)
    for index in range(shard_count):
        _path, document = documents[index]
        for candidate_index in document["candidate_indices"]:
            combined_results[candidate_index] = document["results"][candidate_index]
    if any(result is None for result in combined_results):
        missing_candidates = [
            index for index, result in enumerate(combined_results) if result is None
        ]
        raise ValueError(
            "--merge-shards left candidate(s) uncovered: "
            + ", ".join(str(index) for index in missing_candidates)
        )
    survivors = [result for result in combined_results if result["outcome"] != "killed"]
    shard_records = [
        {
            "index": index,
            "count": shard_count,
            "evidence": str(documents[index][0]),
            "shard_outcome": documents[index][1]["shard_outcome"],
            "control_seconds": documents[index][1].get("control_seconds"),
            "candidate_silence_bounds": documents[index][1].get("candidate_silence_bounds"),
            "baseline_silence_evidence": documents[index][1].get("baseline_silence_evidence"),
        }
        for index in range(shard_count)
    ]
    first_shard = documents[0][1]
    merged = {
        **{field: reference.get(field) for field in common_fields},
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "candidate_isolation": "process-tree/1",
        "tool": "cmru mutation campaign shard merge",
        "assay_source": first_shard.get("assay_source"),
        "scope": "whole",
        "shard": None,
        "candidate_indices": list(range(len(manifest))),
        "status": "failed" if survivors else "passed",
        "results": combined_results,
        "control_seconds": first_shard.get("control_seconds"),
        "baseline_silence_evidence": first_shard.get("baseline_silence_evidence"),
        "candidate_silence_bounds": first_shard.get("candidate_silence_bounds"),
        "baseline_termination": first_shard.get("baseline_termination"),
        "baseline_exit_code": first_shard.get("baseline_exit_code"),
        "baseline_resource_limit_evidence": first_shard.get("baseline_resource_limit_evidence"),
        "baseline_resource_limit_advisories": first_shard.get("baseline_resource_limit_advisories"),
        "baseline_process_tree_evidence": first_shard.get("baseline_process_tree_evidence"),
        "shard_merge": {"count": shard_count, "shards": shard_records},
    }
    _write_evidence(output_path, merged)
    return merged


def _candidate_result(
    job: Any, *, returncode: int | None, elapsed_seconds: float, idle_stopped: bool,
    descendants_killed: int = 0,
    resource_limit_evidence: Any | None = None,
    resource_limit_advisories: Sequence[str] = (),
    process_tree_evidence: dict[str, Any],
    silence_evidence: dict[str, Any] | None = None,
) -> Result:
    evidence = (
        resource_limit_evidence.to_dict()
        if resource_limit_evidence is not None else None
    )
    resource_limited = bool(
        resource_limit_evidence is not None
        and resource_limit_evidence.limit_hit
    )
    if idle_stopped:
        exit_code = 124
        outcome = "timeout"
        termination = "no-output"
    else:
        assert returncode is not None
        exit_code = returncode
        if resource_limited:
            outcome = "crashed"
            termination = "resource-limit"
        elif descendants_killed:
            outcome = "crashed"
            termination = "descendant-leak"
        else:
            outcome = "killed" if returncode == 1 else "survived" if returncode == 0 else "crashed"
            termination = "exit"
    return Result(
        path=job.path,
        line=job.site.lineno,
        operator=job.site.operator,
        description=job.site.description,
        exit_code=exit_code,
        outcome=outcome,
        termination=termination,
        elapsed_seconds=round(elapsed_seconds, 3),
        descendants_killed=descendants_killed,
        resource_limit_evidence=evidence,
        resource_limit_advisories=tuple(resource_limit_advisories),
        process_tree_evidence=process_tree_evidence,
        silence_evidence=silence_evidence,
    )


def _read_resource_limit_counters():
    """Read the current tester cgroup, using the observer for hidden ancestors."""
    from assay.resource_limits import read_candidate_resource_counters

    return read_candidate_resource_counters(
        observer_socket_path=os.environ.get("ASSAY_RESOURCE_OBSERVER_SOCKET")
    )


def _resource_limit_evidence(before: Any, after: Any):
    """Compare exact cgroup-v2 counters; ambiguity is an infrastructure error."""
    from assay.resource_limits import ResourceLimitEvidence

    return ResourceLimitEvidence.between(before, after)


def _changed_since(
    repo_root: Path,
    older: str,
    newer: str,
    paths: Sequence[str],
    *,
    assay_git,
) -> bool:
    """Compare resume inputs through Assay's sanitized Git boundary.

    Assay discovers the campaign's source diff with replacement refs disabled.
    A raw Git resume check can therefore mistake a replaced commit for an
    unchanged tree and reuse killed results for a different candidate set.
    """
    from assay.errors import AssayError

    remaining = lambda: math.inf
    try:
        if not assay_git.is_ancestor(
            repo_root, older, newer, remaining=remaining,
        ):
            return True
        return any(
            not assay_git.path_is_current(
                repo_root, older, newer, path, remaining=remaining,
            )
            for path in paths
        )
    except AssayError as exc:
        raise RuntimeError(
            f"could not verify mutation resume history through Assay's Git boundary: {exc}"
        ) from exc


def _campaign_tree_status(repo_root: Path, project_prefix: Path) -> str:
    prefix = project_prefix.as_posix().rstrip("/")
    paths = [prefix or "."]
    paths.append(f":(exclude){prefix + '/' if prefix else ''}.assay")
    paths.append(f":(exclude){prefix + '/' if prefix else ''}.run-gate")
    paths.extend(path.as_posix() for path in project_fixture.ROOT_CMRU_ARTIFACTS)
    paths.extend(path.as_posix() for path in project_fixture.EXTERNAL_DOC_ARTIFACTS)
    paths.extend(path.as_posix() for path in project_fixture.SHARED_LIBRARIES)
    paths.extend(path.as_posix() for path in project_fixture.ESTATE_CONFIG_FIXTURES)
    paths.extend(
        f":(exclude){relative.as_posix()}/{state_dir}"
        for relative in project_fixture.SHARED_LIBRARIES
        for state_dir in (".assay", ".run-gate")
    )
    status = _git_worktree_status(repo_root, paths, include_ignored=True)
    return "\0".join(
        record for record in status.split("\0")
        if record
        and record[3:] not in {
            f"{prefix}/coverage.json", f"{prefix}/junit-coverage.xml",
        }
        and not _is_generated_ignored_path(record, repo_root)
    )


def _git_command_context(worktree: Path) -> tuple[str, Path, Path, dict[str, str]]:
    """Resolve a worktree with Git itself, without importing the Assay boundary."""
    git_executable = shutil.which("git")
    if not git_executable:
        raise RuntimeError("Git is required to verify mutation source cleanliness")
    worktree = worktree.resolve(strict=True)
    env = {
        "PATH": os.path.dirname(git_executable),
        "HOME": "/nonexistent",
        "XDG_CONFIG_HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_PAGER": "cat",
        "PAGER": "cat",
        "LC_ALL": "C",
        "LANG": "C",
    }
    common = [
        git_executable,
        "-c", "core.fsmonitor=false",
        "-c", "core.excludesFile=/dev/null",
        "-c", "core.hooksPath=/dev/null",
        "-c", "core.pager=cat",
        "-c", "maintenance.auto=false",
        "-c", "gc.auto=0",
        "-c", "gc.autoDetach=false",
    ]
    try:
        top_result = subprocess.run(
            [*common, "-C", str(worktree), "rev-parse", "--show-toplevel"],
            check=False, text=True, capture_output=True, env=env, timeout=10,
        )
        git_dir_result = subprocess.run(
            [*common, "-C", str(worktree), "rev-parse", "--absolute-git-dir"],
            check=False, text=True, capture_output=True, env=env, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"could not resolve Git worktree for {worktree}") from exc
    if top_result.returncode or git_dir_result.returncode:
        detail = (top_result.stderr or git_dir_result.stderr).strip()
        raise RuntimeError(f"could not resolve Git worktree for {worktree}: {detail}")
    repo_top = Path(top_result.stdout.rstrip("\n")).resolve(strict=True)
    git_dir = Path(git_dir_result.stdout.rstrip("\n")).resolve(strict=True)
    try:
        worktree.relative_to(repo_top)
    except ValueError as exc:
        raise RuntimeError(f"resolved Git worktree does not contain {worktree}") from exc
    return git_executable, repo_top, git_dir, env


def _git_worktree_status(
    worktree: Path,
    pathspecs: Sequence[str],
    *,
    include_ignored: bool = False,
    include_untracked: bool = True,
) -> str:
    """Read status with a sanitized Git process, independent of imported Assay."""
    git_executable, repo_top, git_dir, env = _git_command_context(worktree)
    args = [
        git_executable,
        "-c", "core.fsmonitor=false",
        "-c", "core.excludesFile=/dev/null",
        "-c", "core.hooksPath=/dev/null",
        "-c", "core.pager=cat",
        "-c", "maintenance.auto=false",
        "-c", "gc.auto=0",
        "-c", "gc.autoDetach=false",
        f"--git-dir={git_dir}",
        f"--work-tree={repo_top}",
        "status", "--porcelain=v1", "-z",
        "--untracked-files=all" if include_untracked else "--untracked-files=no",
    ]
    args.extend(["--", *pathspecs])
    try:
        result = subprocess.run(
            args, cwd=repo_top, check=False, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env=env, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"could not inspect Git worktree status at {repo_top}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"could not inspect Git worktree status at {repo_top}: {detail}")
    output = result.stdout
    try:
        index_flags = subprocess.run(
            [
                git_executable,
                "-c", "core.fsmonitor=false",
                f"--git-dir={git_dir}",
                f"--work-tree={repo_top}",
                "ls-files", "-v", "-z", "--", *pathspecs,
            ],
            cwd=repo_top, check=False, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env=env, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"could not inspect Git index flags at {repo_top}") from exc
    if index_flags.returncode != 0:
        detail = index_flags.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"could not inspect Git index flags at {repo_top}: {detail}")
    if any(
        record and (record[:1].islower() or record[:1] == b"S")
        for record in index_flags.stdout.split(b"\0")
    ):
        raise RuntimeError(
            f"mutation inputs have assume-unchanged or skip-worktree Git index flags at {repo_top}"
        )
    if include_ignored:
        try:
            ignored = subprocess.run(
                [
                    git_executable,
                    "-c", "core.fsmonitor=false",
                    "-c", "core.excludesFile=/dev/null",
                    f"--git-dir={git_dir}",
                    f"--work-tree={repo_top}",
                    "ls-files", "--others", "--ignored", "--exclude-standard", "-z",
                    "--", *pathspecs,
                ],
                cwd=repo_top, check=False, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, env=env, timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"could not inspect ignored Git worktree files at {repo_top}") from exc
        if ignored.returncode != 0:
            detail = ignored.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"could not inspect ignored Git worktree files at {repo_top}: {detail}")
        output += b"".join(b"!! " + path + b"\0" for path in ignored.stdout.split(b"\0") if path)
    return output.decode("utf-8", errors="replace")


def _git_head(worktree: Path) -> str:
    """Read HEAD with Git, without trusting Assay code from the measured source."""
    git_executable, repo_top, git_dir, env = _git_command_context(worktree)
    try:
        result = subprocess.run(
            [git_executable, f"--git-dir={git_dir}", f"--work-tree={repo_top}", "rev-parse", "HEAD"],
            cwd=repo_top, check=False, text=True, capture_output=True,
            env=env, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"could not read Git HEAD at {repo_top}") from exc
    if result.returncode != 0:
        raise RuntimeError(f"could not read Git HEAD at {repo_top}: {result.stderr.strip()}")
    return result.stdout.strip()


def _assay_source_package_paths(assay_source: Path) -> list[str]:
    """Derive every supported Assay source root from its build configuration."""
    source_root = assay_source.resolve()
    pyproject = source_root / "pyproject.toml"
    if pyproject.is_symlink() or not pyproject.is_file():
        raise RuntimeError(f"Assay's build configuration must be a regular file: {pyproject}")
    try:
        config = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        build_system = config["build-system"]
        setuptools = config["tool"]["setuptools"]
        packages = setuptools["packages"]
        package_finder = packages["find"]
        where = package_finder["where"]
    except (OSError, KeyError, TypeError, tomllib.TOMLDecodeError) as exc:
        raise RuntimeError(
            f"could not derive Assay's packaged source roots from {pyproject}"
        ) from exc
    if not isinstance(build_system, dict) or build_system.get("build-backend") != "setuptools.build_meta":
        raise RuntimeError(
            f"Assay must use the supported setuptools.build_meta backend: {pyproject}"
        )
    if not isinstance(setuptools, dict) or not isinstance(packages, dict) or not isinstance(package_finder, dict):
        raise RuntimeError(f"Assay's setuptools package configuration is invalid: {pyproject}")
    unsupported = set(setuptools) - _SETUPTOOLS_SOURCE_KEYS
    if unsupported:
        names = ", ".join(sorted(str(name) for name in unsupported))
        raise RuntimeError(f"Assay uses unsupported setuptools settings: {names}")
    unsupported_find = set(package_finder) - _SETUPTOOLS_FIND_KEYS
    if unsupported_find:
        names = ", ".join(sorted(str(name) for name in unsupported_find))
        raise RuntimeError(f"Assay uses unsupported setuptools package finder settings: {names}")
    if set(packages) != {"find"}:
        raise RuntimeError(f"Assay must use the supported setuptools package finder: {pyproject}")
    package_data = setuptools.get("package-data", {})
    if not isinstance(package_data, dict):
        raise RuntimeError(f"Assay's setuptools package-data must be a mapping: {pyproject}")
    include_package_data = setuptools.get("include-package-data", True)
    if not isinstance(include_package_data, bool):
        raise RuntimeError(f"Assay's setuptools include-package-data must be boolean: {pyproject}")
    if not isinstance(where, list) or not where:
        raise RuntimeError(
            f"Assay's setuptools package finder must declare non-empty `where` roots: {pyproject}"
        )

    roots: list[str] = []
    repo_top: Path | None = None

    def validate_root(raw: object) -> tuple[str, Path]:
        nonlocal repo_top
        if not isinstance(raw, str) or not raw:
            raise RuntimeError(f"Assay declares an invalid package source root: {raw!r}")
        if any(character in raw for character in "*?[]:\\"):
            raise RuntimeError(f"Assay declares a non-literal package source root: {raw!r}")
        path = PurePosixPath(raw)
        if path.is_absolute():
            raise RuntimeError(f"Assay declares an unsafe package source root: {raw!r}")
        package_root = source_root.joinpath(*path.parts)
        try:
            resolved_root = package_root.resolve(strict=True)
        except (OSError, ValueError) as exc:
            raise RuntimeError(
                f"Assay's declared package source root escapes or is missing: {package_root}"
            ) from exc

        component = source_root
        for part in path.parts:
            if part == "..":
                component = component.parent
                continue
            component = component / part
            if component.is_symlink():
                raise RuntimeError(
                    "Assay's declared package source root contains a symlinked path component: "
                    f"{package_root}"
                )
        try:
            resolved_root.relative_to(source_root)
        except ValueError:
            if repo_top is None:
                _, repo_top, _, _ = _git_command_context(source_root)
            try:
                resolved_root.relative_to(repo_top)
            except ValueError as exc:
                raise RuntimeError(
                    "Assay's declared package source root escapes its Git worktree: "
                    f"{package_root}"
                ) from exc
        if not package_root.is_dir():
            raise RuntimeError(f"Assay's declared package source root is missing: {package_root}")
        for directory, child_directories, files in os.walk(package_root, followlinks=False):
            if any((Path(directory) / name).is_symlink() for name in [*child_directories, *files]):
                raise RuntimeError(
                    f"Assay's declared package source root contains a symlink entry: {package_root}"
                )
        normalized = Path(os.path.relpath(resolved_root, source_root)).as_posix()
        return normalized, resolved_root

    def add_root(raw: object, *, allow_existing: bool = False) -> None:
        normalized, _ = validate_root(raw)
        if normalized in roots:
            if allow_existing:
                return
            raise RuntimeError(f"Assay declares a duplicate package source root: {raw!r}")
        roots.append(normalized)

    for raw in where:
        add_root(raw)

    package_dir = setuptools.get("package-dir", {})
    if not isinstance(package_dir, dict):
        raise RuntimeError(f"Assay's setuptools `package-dir` must be a mapping: {pyproject}")
    for package_name, raw in package_dir.items():
        if not isinstance(package_name, str):
            raise RuntimeError(f"Assay declares an invalid package-dir key: {package_name!r}")
        if package_name and any(
            not component.isidentifier() for component in package_name.split(".")
        ):
            raise RuntimeError(
                f"Assay declares an invalid package-dir key: {package_name!r}"
            )
        add_root(raw, allow_existing=package_name == "")

    return [*roots, "pyproject.toml"]


def _assay_source_package_git_paths(
    assay_source: Path, *, repo_top: Path | None = None,
) -> list[str]:
    """Return declared package roots as pathspecs relative to Assay's Git worktree."""
    source_root = assay_source.resolve()
    if repo_top is None:
        _, repo_top, _, _ = _git_command_context(source_root)
    paths: list[str] = []
    for relative in _assay_source_package_paths(source_root):
        resolved = (source_root / relative).resolve(strict=True)
        try:
            paths.append(resolved.relative_to(repo_top).as_posix())
        except ValueError as exc:
            raise RuntimeError(
                f"Assay's declared package source root escapes its Git worktree: {relative}"
            ) from exc
    return paths


def _is_generated_ignored_path(status_record: str, worktree: Path) -> bool:
    """Ignore known generated caches only when each ignored entry is a regular file."""
    if status_record[:2] != "!!":
        return False
    relative = status_record[3:].rstrip("/")
    path = PurePosixPath(relative)
    parts = path.parts
    candidate = worktree / Path(*parts)
    if candidate.is_symlink() or not candidate.is_file():
        return False
    if any(part.endswith(".egg-info") for part in parts):
        return True
    if "__pycache__" in parts:
        cache_index = parts.index("__pycache__")
        entries = parts[cache_index + 1:]
        return len(entries) == 1 and entries[0].endswith(".pyc")
    if ".pytest_cache" in parts or ".hypothesis" in parts:
        return True
    return (
        path.name in {".coverage", "coverage.json", "coverage.xml", "junit-coverage.xml"}
        or path.name.startswith(".coverage.")
    )


def _assay_import_is_bound_to_source(assay_source: Path, module_file: str | None) -> bool:
    """Require the imported Assay package to come from a declared source root."""
    if not isinstance(module_file, str) or not module_file:
        return False
    source_root = assay_source.resolve()
    imported_file = Path(module_file).resolve()
    if imported_file.name != "__init__.py" or imported_file.parent.name != "assay":
        return False
    package_dir = imported_file.parent
    for relative in _assay_source_package_paths(source_root):
        if relative == "pyproject.toml":
            continue
        configured_root = (source_root / relative).resolve()
        if package_dir.parent == configured_root or package_dir == configured_root:
            return True
    return False


def _assay_source_tree_status(assay_source: Path) -> str:
    """Report edits to Assay's packaged sources or package configuration."""
    _, repo_top, _, _ = _git_command_context(assay_source)
    source_root = assay_source.resolve()
    try:
        prefix = source_root.relative_to(repo_top).as_posix()
    except ValueError as exc:
        raise RuntimeError("Assay source is outside its resolved Git worktree") from exc
    paths = _assay_source_package_git_paths(source_root, repo_top=repo_top)
    paths.append(f":(exclude){prefix + '/' if prefix != '.' else ''}.assay")
    status = _git_worktree_status(repo_top, paths, include_ignored=True)
    return "\0".join(
        record for record in status.split("\0")
        if record and not _is_generated_ignored_path(record, repo_top)
    )


def _assay_install_tree_status(assay_source: Path) -> str:
    """Check all Assay build inputs before pip can execute its build backend."""
    _, repo_top, _, _ = _git_command_context(assay_source)
    source_root = assay_source.resolve()
    try:
        prefix = source_root.relative_to(repo_top).as_posix()
    except ValueError as exc:
        raise RuntimeError("Assay source is outside its resolved Git worktree") from exc
    prefix = "" if prefix == "." else prefix
    paths = [prefix or "."]
    for package_path in _assay_source_package_git_paths(source_root, repo_top=repo_top):
        if prefix and (package_path == prefix or package_path.startswith(f"{prefix}/")):
            continue
        paths.append(package_path)
    for state_dir in (".assay", ".run-gate"):
        paths.append(f":(exclude){prefix + '/' if prefix else ''}{state_dir}")
    status = _git_worktree_status(repo_top, paths, include_ignored=True)
    return "\0".join(
        record for record in status.split("\0")
        if record and not _is_generated_ignored_path(record, repo_top)
    )


def _test_manifest(repo_root: Path, project_prefix: Path) -> dict[str, Any]:
    """Fingerprint tests and every tracked file copied into candidate fixtures."""
    project_root = repo_root / project_prefix
    pathspecs = [project_prefix.as_posix() or "."]
    pathspecs.extend(path.as_posix() for path in project_fixture.ROOT_CMRU_ARTIFACTS)
    pathspecs.extend(path.as_posix() for path in project_fixture.EXTERNAL_DOC_ARTIFACTS)
    pathspecs.extend(path.as_posix() for path in project_fixture.SHARED_LIBRARIES)
    pathspecs.extend(path.as_posix() for path in project_fixture.ESTATE_CONFIG_FIXTURES)
    listed_paths = project_fixture.tracked_paths(repo_root, pathspecs)
    files: dict[str, str] = {}
    fixture_files: dict[str, str] = {}
    test_prefix = (project_prefix / "tests").as_posix().rstrip("/") + "/"
    pyproject_relative = (project_prefix / "pyproject.toml").as_posix()
    pyproject_sha256 = None
    for relative in listed_paths:
        path = repo_root / relative
        if path.is_symlink():
            fingerprint = b"symlink\0" + os.fsencode(os.readlink(path))
        elif path.is_file():
            fingerprint = b"file\0" + path.read_bytes()
        else:
            raise ValueError(
                f"mutation test-closure input must be a regular file or symlink: {relative}"
            )
        digest = hashlib.sha256(fingerprint).hexdigest()
        if relative.startswith(test_prefix):
            files[relative] = digest
        elif relative == pyproject_relative:
            pyproject_sha256 = digest
        else:
            fixture_files[relative] = digest
    if pyproject_sha256 is None:
        pyproject = project_root / "pyproject.toml"
        if pyproject.is_symlink() or not pyproject.is_file():
            raise ValueError(f"mutation pytest configuration must be a regular file: {pyproject}")
        pyproject_sha256 = hashlib.sha256(pyproject.read_bytes()).hexdigest()
    return {
        "files": files,
        "pyproject_sha256": pyproject_sha256,
        "fixture_files": fixture_files,
    }


def _test_manifest_matches(previous: Any, current: dict[str, Any]) -> bool:
    """Reuse mutation outcomes only for the identical tests and copied fixtures."""
    return isinstance(previous, dict) and previous == current


def _clean_survivor_evidence(
    result: dict[str, Any], resource_evidence: Any, process_tree_evidence: Any,
) -> bool:
    """A survivor is reusable only when its whole run was complete and event-free."""
    if (
        result.get("outcome") != "survived"
        or result.get("termination") != "exit"
        or result.get("exit_code") != 0
        or result.get("descendants_killed") != 0
        or result.get("resource_limit_advisories") != []
    ):
        return False
    counters = (
        resource_evidence.pids_events_max,
        resource_evidence.memory_events_max,
        resource_evidence.memory_events_oom,
        resource_evidence.memory_events_oom_kill,
        resource_evidence.memory_events_oom_group_kill,
    )
    if any(counter.delta != 0 for counter in counters):
        return False
    return (
        process_tree_evidence.leader_status == "exited"
        and process_tree_evidence.group_signalled_before_reap is False
        and process_tree_evidence.outliving_descendants == 0
        and process_tree_evidence.descendants_signalled == 0
        and process_tree_evidence.signal is None
        and process_tree_evidence.descendants == ()
        and process_tree_evidence.clean is True
    )


def _copy_frozen_fixture(
    *, template_root: Path, project_prefix: Path, workspace: Path,
) -> Path:
    """Make a disposable baseline/candidate copy of the one tracked snapshot."""
    copied_root = workspace / "fixture"
    shutil.copytree(template_root, copied_root, symlinks=True)
    return copied_root / project_prefix


def _fixture_matches_manifest(
    *, template_root: Path, project_prefix: Path, manifest: dict[str, Any],
) -> bool:
    """Verify the shared template still contains exactly its pinned file closure."""
    expected = {
        **manifest.get("files", {}),
        **manifest.get("fixture_files", {}),
    }
    pyproject = (project_prefix / "pyproject.toml").as_posix()
    expected[pyproject] = manifest.get("pyproject_sha256")
    actual_paths: set[str] = set()
    for directory, child_directories, files in os.walk(template_root, followlinks=False):
        base = Path(directory)
        for name in list(child_directories):
            path = base / name
            if path.is_symlink():
                actual_paths.add(path.relative_to(template_root).as_posix())
                child_directories.remove(name)
        for name in files:
            actual_paths.add((base / name).relative_to(template_root).as_posix())
    if actual_paths != set(expected):
        return False
    for relative, expected_digest in expected.items():
        path = template_root / relative
        if path.is_symlink():
            content = b"symlink\0" + os.fsencode(os.readlink(path))
        elif path.is_file():
            content = b"file\0" + path.read_bytes()
        else:
            return False
        if hashlib.sha256(content).hexdigest() != expected_digest:
            return False
    return True


def _copy_frozen_fixture(
    *, template_root: Path, project_prefix: Path, workspace: Path,
) -> Path:
    """Make a disposable baseline/candidate copy of the one tracked snapshot."""
    copied_root = workspace / "fixture"
    shutil.copytree(template_root, copied_root, symlinks=True)
    return copied_root / project_prefix


def _resume_results(
    *,
    evidence_path: Path,
    repo_root: Path,
    resume: bool,
    base: str,
    head: str,
    project_prefix: Path,
    assay_source_commit: str,
    assay_source_root: Path,
    assay_git,
    test_argv: Sequence[str],
    jobs: Sequence[Any],
    max_mutants: int,
    silence_policy: dict[str, Any],
    shard: tuple[int, int] | None = None,
    candidate_manifest: Sequence[dict[str, Any]] | None = None,
) -> list[dict[str, Any] | None]:
    candidate_manifest = list(candidate_manifest or _candidate_manifest(jobs))
    candidate_indices = _shard_candidate_indices(len(jobs), shard)
    shard_document = None if shard is None else {"index": shard[0], "count": shard[1]}
    if assay_source_root is None:
        raise ValueError("mutation resume requires an Assay source root")
    if evidence_path.is_symlink():
        raise ValueError(f"mutation evidence must not be a symlink: {evidence_path}")
    if not evidence_path.exists():
        return [None] * len(jobs)
    if not resume:
        raise ValueError(f"mutation evidence already exists; pass --resume to continue: {evidence_path}")
    if not evidence_path.is_file() or evidence_path.is_symlink():
        raise ValueError(f"--resume requires a regular mutation evidence file: {evidence_path}")
    try:
        previous = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not read mutation resume evidence: {evidence_path}") from exc
    previous_head = previous.get("head") if isinstance(previous, dict) else None
    if not isinstance(previous, dict) \
            or previous.get("schema_version") != EVIDENCE_SCHEMA_VERSION \
            or previous.get("candidate_isolation") != "process-tree/1":
        raise ValueError(
            f"mutation resume evidence has an unsupported schema version; expected "
            f"{EVIDENCE_SCHEMA_VERSION}, got "
            f"{previous.get('schema_version') if isinstance(previous, dict) else 'missing'}; "
            f"archive or remove {evidence_path} and start a fresh campaign"
        )
    if previous.get("silence_policy") != silence_policy:
        raise ValueError("mutation resume evidence does not match the current silence policy")
    baseline_exit_code = previous.get("baseline_exit_code")
    if type(baseline_exit_code) is not int:
        raise ValueError("mutation resume evidence has an invalid baseline exit code")
    baseline_silence = previous.get("baseline_silence_evidence")
    if baseline_exit_code == 0:
        _validate_baseline_evidence(previous, shard_label="resume")
    elif (
        baseline_exit_code != 124
        or previous.get("baseline_termination") != "no-output"
        or previous.get("status") != "inconclusive"
        or not isinstance(previous.get("candidate_silence_bounds"), type(None))
    ):
        raise ValueError("mutation resume evidence has an invalid baseline outcome")
    else:
        _validate_silence_evidence(
            baseline_silence,
            source="mutation resume baseline",
            allow_control_window=True,
        )
        if baseline_silence.get("idle_window_seconds") != _CONTROL_IDLE_WINDOW_SECONDS:
            raise ValueError("mutation resume evidence has an invalid baseline silence window")
    baseline_advisories = previous.get("baseline_resource_limit_advisories")
    if not isinstance(baseline_advisories, list) or any(
        not isinstance(item, str) or not item for item in baseline_advisories
    ):
        raise ValueError("mutation resume evidence has invalid baseline resource advisories")
    from assay.process_tree import ProcessTreeEvidence

    try:
        baseline_tree = ProcessTreeEvidence.from_dict(
            previous["baseline_process_tree_evidence"]
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            "mutation resume evidence has invalid baseline process-tree proof"
        ) from exc
    expected_baseline_tree_status = "exited" if baseline_exit_code == 0 else "timeout-killed"
    if (
        baseline_tree.leader_status != expected_baseline_tree_status
        or (baseline_exit_code == 0 and baseline_tree.outliving_descendants != 0)
    ):
        raise ValueError("mutation resume evidence has an invalid baseline process-tree proof")
    source_paths = [(project_prefix / "src").as_posix()]
    test_paths = [
        (project_prefix / "tests").as_posix(),
        (project_prefix / "pyproject.toml").as_posix(),
    ]
    if not isinstance(previous_head, str):
        return [None] * len(jobs)
    from assay.errors import AssayError

    try:
        previous_head_is_ancestor = assay_git.is_ancestor(
            repo_root, previous_head, head, remaining=lambda: math.inf,
        )
    except AssayError as exc:
        raise RuntimeError(
            "could not verify whether mutation resume evidence is an ancestor of the current HEAD"
        ) from exc
    if not previous_head_is_ancestor:
        return [None] * len(jobs)
    if _changed_since(
        repo_root, previous_head, head, source_paths, assay_git=assay_git,
    ):
        return [None] * len(jobs)
    if _changed_since(
        repo_root, previous_head, head, [test_paths[-1]], assay_git=assay_git,
    ):
        return [None] * len(jobs)
    if _campaign_tree_status(repo_root, project_prefix):
        raise ValueError("mutation resume requires committed source, tests, and pytest configuration")
    if _assay_source_tree_status(assay_source_root):
        raise ValueError(
            "mutation resume requires a clean Assay source tree across every packaged root and pyproject.toml"
        )
    current_test_manifest = _test_manifest(repo_root, project_prefix)
    previous_test_manifest = previous.get("test_manifest")
    if not isinstance(previous_test_manifest, dict):
        return [None] * len(jobs)
    if not _test_manifest_matches(previous_test_manifest, current_test_manifest):
        return [None] * len(jobs)
    previous_assay_source_commit = previous.get("assay_source_commit")
    if not isinstance(previous_assay_source_commit, str):
        return [None] * len(jobs)
    if previous_assay_source_commit != assay_source_commit:
        assay_repo_root = assay_git.repo_top(assay_source_root).resolve()
        assay_paths = _assay_source_package_git_paths(
            assay_source_root, repo_top=assay_repo_root,
        )
        if _changed_since(
            assay_repo_root, previous_assay_source_commit, assay_source_commit, assay_paths,
            assay_git=assay_git,
        ):
            return [None] * len(jobs)
    if (
        previous.get("base") != base
        or previous.get("candidate_count") != len(jobs)
        or previous.get("candidate_manifest") != candidate_manifest
        or previous.get("scope") != ("whole" if shard is None else "shard")
        or previous.get("shard") != shard_document
        or previous.get("candidate_indices") != candidate_indices
        or previous.get("max_mutants") != max_mutants
        or previous.get("project_prefix") != (project_prefix.as_posix() or ".")
        or previous.get("operators") != list(OPERATORS)
        or previous.get("test_argv") != list(test_argv)
    ):
        return [None] * len(jobs)
    prior_results = previous.get("results")
    if not isinstance(prior_results, list) or len(prior_results) > len(jobs):
        return [None] * len(jobs)
    reusable: list[dict[str, Any] | None] = [None] * len(jobs)
    from assay.resource_limits import ResourceLimitEvidence

    for index, prior in enumerate(prior_results):
        if prior is None:
            continue
        if index not in candidate_indices:
            return [None] * len(jobs)
        if not isinstance(prior, dict) or _result_identity(prior) != _job_identity(jobs[index]):
            continue
        try:
            _validate_silence_evidence(
                prior.get("silence_evidence"),
                source=f"mutation resume candidate {index}",
                allow_control_window=False,
            )
        except ValueError:
            continue
        candidate_bounds = previous.get("candidate_silence_bounds")
        if prior.get("outcome") != "killed" and (
            not isinstance(candidate_bounds, dict) or any(
                prior["silence_evidence"].get(field) != candidate_bounds.get(field)
                for field in (
                    "idle_window_seconds", "pressure_credit_cap_seconds",
                    "max_effective_idle_seconds",
                )
            )
        ):
            continue
        advisories = prior.get("resource_limit_advisories")
        if not isinstance(advisories, list) or any(
            not isinstance(item, str) or not item for item in advisories
        ):
            continue
        try:
            resource_evidence = ResourceLimitEvidence.from_dict(
                prior["resource_limit_evidence"]
            )
            process_tree_evidence = ProcessTreeEvidence.from_dict(
                prior["process_tree_evidence"]
            )
        except (KeyError, TypeError, ValueError):
            continue
        if prior.get("outcome") == "killed":
            if (
                prior.get("termination") != "exit"
                or prior.get("exit_code") != 1
                or resource_evidence.limit_hit
                or process_tree_evidence.leader_status != "exited"
                or process_tree_evidence.outliving_descendants != 0
            ):
                continue
            reusable[index] = prior
        elif prior.get("outcome") == "survived" and _clean_survivor_evidence(
            prior, resource_evidence, process_tree_evidence,
        ):
            reusable[index] = prior
    if baseline_exit_code != 0 and any(result is not None for result in reusable):
        return [None] * len(jobs)
    return reusable


def _relative_project_path(path: str, *, repo_root: Path, project_root: Path) -> Path:
    source = (repo_root / PurePosixPath(path)).resolve()
    try:
        return source.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(f"mutation target {path!r} is outside project root") from exc


def run(argv: Sequence[str] | None = None) -> int:
    """Run with private fixture and bytecode roots that outlive each candidate."""
    with tempfile.TemporaryDirectory(prefix="cmru-mutation-campaign-") as temporary:
        old_pycache_prefix = sys.pycache_prefix
        sys.pycache_prefix = str(Path(temporary) / "controller-pycache")
        try:
            return _run_campaign(argv, template_root=Path(temporary) / "fixture-template")
        finally:
            sys.pycache_prefix = old_pycache_prefix


def _judged_base(repo_root: Path, base: str, assay_git) -> str:
    """The commit this campaign judges the candidate against.

    ``base`` is the caller's (the lane's ``--base``), never a base this script
    declares, so Assay's resolution is DELEGATED (B552): an undeligated
    ``resolve_base`` answers a merge ``HEAD`` with its FIRST PARENT and
    discards the requested comparison, which narrowed a real R2 lane to the
    merge's own payload (run ``rgw-r2-20261125T202359-r1002``). Delegated,
    it answers ``merge-base(base, HEAD)``; the caller has already proven
    ``base`` is in HEAD's ancestry (``check_assay_baseline.py``), so the
    answer IS ``base`` and the diff below is ``base..HEAD`` -- every changed
    source, including what a second parent brought in (KI-211).
    """
    return assay_git.resolve_base(repo_root, base, delegated=True)


def _run_campaign(
    argv: Sequence[str] | None = None, *, template_root: Path,
) -> int:
    args = _parser().parse_args(argv)
    if args.merge_output is not None:
        _prepare_merge_output(args.shard_evidence, args.merge_output)
    if args.merge_shards is not None:
        if args.shard is not None:
            raise ValueError("--merge-shards cannot be combined with --shard")
        if args.merge_output is None:
            raise ValueError("--merge-shards requires --merge-output PATH")
        if args.evidence is not None:
            raise ValueError("use --merge-output for a shard merge, not --evidence")
        if args.resume or args.test_argv:
            raise ValueError("--merge-shards cannot be combined with --resume or test argv")
        campaign_options = [
            flag for flag, value in (
                ("--assay-source", args.assay_source),
                ("--repo-root", args.repo_root),
                ("--project-root", args.project_root),
                ("--base", args.base),
                ("--max-mutants", args.max_mutants),
                ("--evidence", args.evidence),
                ("--progress", args.progress),
            ) if value is not None
        ]
        if args.require_candidates:
            campaign_options.append("--require-candidates")
        if campaign_options:
            raise ValueError(
                "--merge-shards cannot be combined with campaign option(s): "
                + ", ".join(campaign_options)
            )
        merged = merge_shard_evidence(
            shard_count=args.merge_shards,
            evidence_paths=args.shard_evidence,
            output_path=args.merge_output,
        )
        if merged["status"] == "failed":
            non_killed = [
                result for result in merged["results"]
                if result["outcome"] != "killed"
            ]
            print(
                "mutation: merged complete shards; whole-campaign status=failed; "
                f"non-killed={len(non_killed)}; evidence={args.merge_output}",
                flush=True,
            )
            return 1
        print(
            "mutation: merged complete shards; whole-campaign status=passed; "
            f"head={merged['head']} base={merged['base']} evidence={args.merge_output}",
            flush=True,
        )
        return 0
    if args.shard_evidence or args.merge_output is not None:
        raise ValueError("--shard-evidence and --merge-output require --merge-shards")
    missing = [
        flag for flag, value in (
            ("--repo-root", args.repo_root),
            ("--project-root", args.project_root),
            ("--base", args.base),
            ("--max-mutants", args.max_mutants),
            ("--evidence", args.evidence),
            ("--progress", args.progress),
        ) if value is None
    ]
    if missing:
        raise ValueError("mutation run requires " + ", ".join(missing))
    test_argv = list(args.test_argv)
    if test_argv[:1] == ["--"]:
        test_argv = test_argv[1:]
    if not test_argv:
        raise ValueError("test argv is required after '--'")
    if args.max_mutants < 1:
        raise ValueError("--max-mutants must be positive")
    repo_root = _require_directory(args.repo_root, "--repo-root")
    project_root = _require_directory(args.project_root, "--project-root")
    assay_source = _require_directory(
        args.assay_source or repo_root / "assay", "--assay-source"
    )
    if not (assay_source / "pyproject.toml").is_file():
        raise ValueError(f"--assay-source has no pyproject.toml: {assay_source}")
    assay_source_paths_relative = _assay_source_package_paths(assay_source)
    if _assay_source_tree_status(assay_source):
        raise ValueError(
            "mutation campaign requires a clean Assay source tree across every packaged root and pyproject.toml"
        )
    try:
        project_prefix = project_root.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError("--project-root must be inside --repo-root") from exc
    if _campaign_tree_status(repo_root, project_prefix):
        raise ValueError("mutation campaign requires committed source, tests, and pytest configuration")

    assay_source_paths = [
        assay_source / relative
        for relative in assay_source_paths_relative
        if relative != "pyproject.toml"
    ]
    sys.path[:0] = [str(path) for path in assay_source_paths]
    import assay

    from assay import diff, git, mutation
    from assay.adapters.python import PythonAdapter

    shard = None
    if args.shard is not None:
        shard = _parse_shard_spec(args.shard)
        try:
            mutation.select_mutation_shard((), index=shard[0], count=shard[1])
        except ValueError as exc:
            raise ValueError(f"--shard {args.shard!r}: {exc}") from exc

    if not _assay_import_is_bound_to_source(assay_source, assay.__file__):
        raise ValueError(
            "mutation campaign imported Assay outside its configured package source roots"
        )
    if _assay_source_tree_status(assay_source):
        raise ValueError(
            "mutation campaign requires a clean Assay source tree across every packaged root and pyproject.toml"
        )
    assay_source_commit = _git_head(assay_source)
    base = _judged_base(repo_root, args.base, git)
    head = _git_head(repo_root)
    diff_text = git.run(repo_root, "diff", "--unified=0", base, head)
    added = diff.parse_added_lines(diff_text)
    adapter = PythonAdapter()
    targets = mutation.resolve_mutation_targets(
        added,
        repo_top=repo_root,
        source_root_paths=(project_root / "src" / "cmru",),
        adapter=adapter,
        read_source_text=lambda path: (repo_root / path).read_text(encoding="utf-8"),
    )
    jobs = mutation.collect_mutation_sites(
        targets, adapter=adapter, operators=OPERATORS, limit=args.max_mutants + 1
    )
    if jobs == "UNSUPPORTED":
        raise RuntimeError("the selected Assay Python adapter does not support mutation")
    if len(jobs) > args.max_mutants:
        raise RuntimeError(
            f"observed {len(jobs)} mutation candidates, above declared maximum "
            f"{args.max_mutants}; refusing a partial sample"
        )
    if args.require_candidates and not jobs:
        raise RuntimeError("the declared source diff produced no mutation candidates")
    candidate_manifest = _candidate_manifest(jobs)
    candidate_indices = _shard_candidate_indices(len(jobs), shard)
    shard_document = None if shard is None else {"index": shard[0], "count": shard[1]}
    shard_text = "whole campaign" if shard is None else f"shard {shard[0]}/{shard[1]}"
    print(
        f"mutation: candidate inventory ready ({len(jobs)} candidates); "
        f"{shard_text} has {len(candidate_indices)} assigned",
        flush=True,
    )

    results = _resume_results(
        evidence_path=args.evidence,
        repo_root=repo_root,
        resume=args.resume,
        base=base,
        head=head,
        project_prefix=project_prefix,
        assay_source_commit=assay_source_commit,
        assay_source_root=assay_source,
        assay_git=git,
        test_argv=test_argv,
        jobs=jobs,
        max_mutants=args.max_mutants,
        silence_policy=_IDLE_BOUND_POLICY,
        shard=shard,
        candidate_manifest=candidate_manifest,
    )

    test_manifest = _test_manifest(repo_root, project_prefix)
    copy_project_fixture(
        repo_root=repo_root,
        project_root=project_root,
        workspace=template_root,
    )
    if not _fixture_matches_manifest(
        template_root=template_root,
        project_prefix=project_prefix,
        manifest=test_manifest,
    ):
        raise RuntimeError("frozen test fixture does not match its tracked manifest")
    if _test_manifest(repo_root, project_prefix) != test_manifest:
        raise RuntimeError("campaign inputs changed while creating the frozen test fixture")
    if _campaign_tree_status(repo_root, project_prefix):
        raise RuntimeError("mutation campaign inputs changed while creating the frozen test fixture")
    if _git_head(repo_root) != head or _git_head(assay_source) != assay_source_commit:
        raise RuntimeError("campaign or Assay HEAD changed while creating the frozen test fixture")

    started = time.monotonic()
    control_log = tempfile.TemporaryFile(mode="w+b")
    control_seconds = 0.0
    control_idle_timeout: NoOutputGrowthExpired | None = None
    print("mutation: preparing known-good control", flush=True)
    try:
        with tempfile.TemporaryDirectory(prefix="cmru-mutation-baseline-") as temporary:
            baseline_root = _copy_frozen_fixture(
                template_root=template_root,
                project_prefix=project_prefix,
                workspace=Path(temporary),
            )
            print("mutation: known-good control fixture ready", flush=True)
            # Refuse before the campaign if exact cgroup-v2 counters or contract-2
            # observer access are unavailable. A mutation result without this
            # evidence cannot support a kill claim.
            baseline_resource_before = _read_resource_limit_counters()
            control_started = time.monotonic()
            try:
                try:
                    baseline = _run(
                        test_argv, cwd=baseline_root,
                        idle_window_seconds=_CONTROL_IDLE_WINDOW_SECONDS,
                        pressure_credit_cap_seconds=_pressure_credit_cap(
                            _CONTROL_IDLE_WINDOW_SECONDS,
                        ),
                        output_dir=Path(temporary),
                        full_output_log=control_log,
                        progress_label="known-good control",
                    )
                except NoOutputGrowthExpired as exc:
                    control_idle_timeout = exc
                    baseline = None
            finally:
                control_seconds = time.monotonic() - control_started
            baseline_resource_after = _read_resource_limit_counters()
            baseline_resource_evidence, baseline_resource_advisories = _resource_limit_evidence(
                baseline_resource_before, baseline_resource_after
            )
    except CandidateIsolationError as exc:
        raise RuntimeError(
            f"could not isolate the known-good mutation control: {exc}"
        ) from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise RuntimeError(
            f"could not verify cgroup resource counters for the known-good control: {exc}"
        ) from exc
    if control_idle_timeout is not None:
        if shard is not None:
            control_scope = {"index": shard[0], "count": shard[1]}
        else:
            control_scope = None
        inconclusive = {
            "schema_version": EVIDENCE_SCHEMA_VERSION,
            "candidate_isolation": "process-tree/1",
            "tool": "cmru mutation campaign using worktree Assay mutation sites",
            "assay_distribution_version": assay.__version__,
            "assay_source": str(assay_source),
            "assay_source_commit": assay_source_commit,
            "base": base,
            "head": head,
            "project_prefix": project_prefix.as_posix() or ".",
            "max_mutants": args.max_mutants,
            "silence_policy": _IDLE_BOUND_POLICY,
            "control_seconds": round(control_seconds, 3),
            "candidate_silence_bounds": None,
            "operators": list(OPERATORS),
            "test_argv": test_argv,
            "test_manifest": test_manifest,
            "candidate_count": len(jobs),
            "candidate_manifest": candidate_manifest,
            "candidate_indices": candidate_indices,
            "scope": "whole" if shard is None else "shard",
            "shard": control_scope,
            "baseline_exit_code": 124,
            "baseline_termination": "no-output",
            "baseline_resource_limit_evidence": baseline_resource_evidence.to_dict(),
            "baseline_resource_limit_advisories": list(baseline_resource_advisories),
            "baseline_process_tree_evidence": control_idle_timeout.process_tree_evidence,
            "baseline_silence_evidence": control_idle_timeout.silence_evidence,
            "status": "inconclusive",
            "inconclusive_reason": "known-good control stopped after no output growth",
            "results": [None] * len(jobs),
        }
        if shard is not None:
            inconclusive["shard_complete"] = False
            inconclusive["shard_outcome"] = None
        _write_evidence(args.evidence, inconclusive)
        _append_progress(args.progress, {
            "event": "complete",
            "status": "inconclusive",
            "reason": inconclusive["inconclusive_reason"],
            "baseline_silence_evidence": control_idle_timeout.silence_evidence,
            "campaign_elapsed_seconds": round(time.monotonic() - started, 3),
        })
        _stream_control_output(control_log)
        control_log.close()
        print(
            "mutation: INCONCLUSIVE known-good control stopped after no output growth; "
            f"evidence={args.evidence}; exit=2 (retry; no candidates judged)",
            flush=True,
        )
        return 2
    assert baseline is not None
    if baseline_resource_evidence.limit_hit:
        raise RuntimeError(
            "a cgroup resource-limit event occurred during the known-good mutation control"
        )
    if baseline.descendants_killed:
        raise RuntimeError(
            "the known-good mutation control left candidate descendants; "
            "refusing to start the mutation campaign"
        )
    if baseline.returncode != 0:
        _stream_control_output(control_log)
        raise RuntimeError(
            f"the known-good mutation control failed with exit {baseline.returncode}; "
            "its complete output is above in the lane log: "
            f"{project_fixture.failure_excerpt(baseline.stdout, 1000)}"
        )
    control_log.close()
    try:
        candidate_idle_window = candidate_idle_window_seconds(
            baseline.silence_evidence["longest_output_gap_upper_bound_seconds"]
        )
    except ControlGapTooWide as exc:
        # No evidence write: a resumed run keeps its earlier file and its kills.
        _append_progress(args.progress, {
            "event": "complete",
            "status": "inconclusive",
            "reason": str(exc),
            "baseline_silence_evidence": baseline.silence_evidence,
            "campaign_elapsed_seconds": round(time.monotonic() - started, 3),
        })
        print(
            f"mutation: INCONCLUSIVE {exc}; exit=2 (retry; no candidates judged)",
            flush=True,
        )
        return 2
    candidate_pressure_credit_cap = _pressure_credit_cap(candidate_idle_window)
    candidate_silence_bounds = {
        "idle_window_seconds": round(candidate_idle_window, 3),
        "pressure_credit_cap_seconds": round(candidate_pressure_credit_cap, 3),
        "max_effective_idle_seconds": round(
            candidate_idle_window + candidate_pressure_credit_cap, 3,
        ),
    }
    if _campaign_tree_status(repo_root, project_prefix):
        raise RuntimeError("mutation campaign inputs changed while the known-good control ran")
    if _assay_source_tree_status(assay_source):
        raise RuntimeError("Assay source changed while the known-good control ran")
    if _git_head(repo_root) != head or _git_head(assay_source) != assay_source_commit:
        raise RuntimeError("campaign or Assay HEAD changed while the known-good control ran")
    if _test_manifest(repo_root, project_prefix) != test_manifest:
        raise RuntimeError("campaign test suite or fixture closure changed while the known-good control ran")
    if not _fixture_matches_manifest(
        template_root=template_root,
        project_prefix=project_prefix,
        manifest=test_manifest,
    ):
        raise RuntimeError("frozen test fixture changed while the known-good control ran")

    document: dict[str, Any] = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "candidate_isolation": "process-tree/1",
        "tool": "cmru mutation campaign using worktree Assay mutation sites",
        "assay_distribution_version": assay.__version__,
        "assay_source": str(assay_source),
        "assay_source_commit": assay_source_commit,
        "base": base,
        "head": head,
        "project_prefix": project_prefix.as_posix() or ".",
        "max_mutants": args.max_mutants,
        "silence_policy": _IDLE_BOUND_POLICY,
        "control_seconds": round(control_seconds, 3),
        "baseline_silence_evidence": baseline.silence_evidence,
        "candidate_silence_bounds": candidate_silence_bounds,
        "operators": list(OPERATORS),
        "test_argv": test_argv,
        "test_manifest": test_manifest,
        "candidate_count": len(jobs),
        "candidate_manifest": candidate_manifest,
        "candidate_indices": candidate_indices,
        "scope": "whole" if shard is None else "shard",
        "shard": shard_document,
        "baseline_exit_code": baseline.returncode,
        "baseline_termination": "exit",
        "baseline_resource_limit_evidence": baseline_resource_evidence.to_dict(),
        "baseline_resource_limit_advisories": list(baseline_resource_advisories),
        "baseline_process_tree_evidence": baseline.process_tree_evidence,
        "status": "running" if shard is None else "partial",
        "results": results,
    }
    if shard is not None:
        document["shard_complete"] = False
        document["shard_outcome"] = None
    _write_evidence(args.evidence, document)
    _append_progress(args.progress, {
        "event": "start",
        "base": base,
        "head": head,
        "candidate_total": len(jobs),
        "candidate_indices": candidate_indices,
        "shard": shard_document,
        "resumed_total": sum(item is not None for item in results),
        "candidate_silence_bounds": candidate_silence_bounds,
    })

    def fail_if_assay_source_changed(context: str) -> None:
        try:
            source_status = _assay_source_tree_status(assay_source)
            source_head = _git_head(assay_source)
        except (OSError, RuntimeError, ValueError) as exc:
            message = f"could not verify Assay source {context}: {exc}"
        else:
            message = ""
            if source_status or source_head != assay_source_commit:
                message = (
                    f"Assay source changed {context}; mutation evidence is bound to "
                    f"{assay_source_commit}"
                )
        if message:
            document["status"] = "infrastructure-error"
            document["infrastructure_error"] = message
            _write_evidence(args.evidence, document)
            _append_progress(args.progress, {
                "event": "complete",
                "status": document["status"],
                "infrastructure_error": message,
            })
            raise RuntimeError(message)

    for index, job in enumerate(jobs):
        if index not in candidate_indices:
            continue
        fail_if_assay_source_changed(f"before candidate {index}")
        if not _fixture_matches_manifest(
            template_root=template_root,
            project_prefix=project_prefix,
            manifest=test_manifest,
        ):
            document["status"] = "infrastructure-error"
            document["infrastructure_error"] = (
                f"frozen test fixture changed before candidate {index}"
            )
            _write_evidence(args.evidence, document)
            _append_progress(args.progress, {
                "event": "complete",
                "status": document["status"],
                "infrastructure_error": document["infrastructure_error"],
            })
            raise RuntimeError(document["infrastructure_error"])
        existing = results[index]
        if existing is not None:
            print(
                f"mutation: candidate {index + 1}/{len(jobs)} reused "
                f"(previously {existing.get('outcome')})",
                flush=True,
            )
            _append_progress(args.progress, {
                "event": "candidate",
                "candidate_index": index,
                "candidate_total": len(jobs),
                "path": job.path,
                "line": job.site.lineno,
                "operator": job.site.operator,
                "outcome": existing.get("outcome"),
                "reused": True,
                "elapsed_seconds": time.monotonic() - started,
            })
            continue
        relative = _relative_project_path(
            job.path, repo_root=repo_root, project_root=project_root
        )
        progress_label = f"candidate {index + 1}/{len(jobs)}"
        print(f"mutation: {progress_label} preparing", flush=True)
        with tempfile.TemporaryDirectory(prefix="cmru-mutation-") as temporary:
            candidate_root = _copy_frozen_fixture(
                template_root=template_root,
                project_prefix=project_prefix,
                workspace=Path(temporary),
            )
            target = candidate_root / relative
            original = target.read_text(encoding="utf-8")
            if original != job.original_text:
                raise RuntimeError(f"copied mutation target differs from pinned source: {job.path}")
            target.write_bytes(job.site.apply(original.encode("utf-8")))
            candidate_started = time.monotonic()
            try:
                resource_before = _read_resource_limit_counters()
            except (OSError, RuntimeError, ValueError) as exc:
                document["status"] = "infrastructure-error"
                document["infrastructure_error"] = (
                    f"could not read cgroup resource counters before candidate {index}: {exc}"
                )
                _write_evidence(args.evidence, document)
                _append_progress(args.progress, {
                    "event": "complete",
                    "status": document["status"],
                    "infrastructure_error": document["infrastructure_error"],
                })
                raise RuntimeError(document["infrastructure_error"]) from exc
            try:
                completed = _run(
                    test_argv, cwd=candidate_root,
                    idle_window_seconds=candidate_idle_window,
                    pressure_credit_cap_seconds=candidate_pressure_credit_cap,
                    output_dir=Path(temporary),
                    progress_label=progress_label,
                )
            except NoOutputGrowthExpired as exc:
                idle_stopped = True
                returncode = None
                descendants_killed = exc.descendants_killed
                process_tree_evidence = exc.process_tree_evidence
                silence_evidence = exc.silence_evidence
            except (CandidateIsolationError, OSError) as exc:
                document["status"] = "infrastructure-error"
                document["infrastructure_error"] = (
                    f"could not isolate candidate {index}: {exc}"
                )
                _write_evidence(args.evidence, document)
                _append_progress(args.progress, {
                    "event": "complete",
                    "status": document["status"],
                    "infrastructure_error": document["infrastructure_error"],
                })
                raise RuntimeError(document["infrastructure_error"]) from exc
            else:
                idle_stopped = False
                returncode = completed.returncode
                descendants_killed = completed.descendants_killed
                process_tree_evidence = completed.process_tree_evidence
                silence_evidence = completed.silence_evidence
            try:
                resource_after = _read_resource_limit_counters()
                limit_evidence, limit_advisories = _resource_limit_evidence(
                    resource_before, resource_after,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                document["status"] = "infrastructure-error"
                document["infrastructure_error"] = (
                    f"could not attribute cgroup resource events around candidate {index}: {exc}"
                )
                _write_evidence(args.evidence, document)
                _append_progress(args.progress, {
                    "event": "complete",
                    "status": document["status"],
                    "infrastructure_error": document["infrastructure_error"],
                })
                raise RuntimeError(document["infrastructure_error"]) from exc
            if idle_stopped:
                result = _candidate_result(
                    job, returncode=None,
                    elapsed_seconds=time.monotonic() - candidate_started,
                    idle_stopped=True,
                    descendants_killed=descendants_killed,
                    resource_limit_evidence=limit_evidence,
                    resource_limit_advisories=limit_advisories,
                    process_tree_evidence=process_tree_evidence,
                    silence_evidence=silence_evidence,
                )
            else:
                result = _candidate_result(
                    job, returncode=completed.returncode,
                    elapsed_seconds=time.monotonic() - candidate_started,
                    idle_stopped=False,
                    descendants_killed=descendants_killed,
                    resource_limit_evidence=limit_evidence,
                    resource_limit_advisories=limit_advisories,
                    process_tree_evidence=process_tree_evidence,
                    silence_evidence=silence_evidence,
                )
        fail_if_assay_source_changed(f"during candidate {index}")
        if not _fixture_matches_manifest(
            template_root=template_root,
            project_prefix=project_prefix,
            manifest=test_manifest,
        ):
            document["status"] = "infrastructure-error"
            document["infrastructure_error"] = (
                f"frozen test fixture changed during candidate {index}"
            )
            _write_evidence(args.evidence, document)
            _append_progress(args.progress, {
                "event": "complete",
                "status": document["status"],
                "infrastructure_error": document["infrastructure_error"],
            })
            raise RuntimeError(document["infrastructure_error"])
        results[index] = asdict(result)
        document["results"] = results
        _write_evidence(args.evidence, document)
        _append_progress(args.progress, {
            "event": "candidate",
            "candidate_index": index,
            "candidate_total": len(jobs),
            "path": result.path,
            "line": result.line,
            "operator": result.operator,
            "description": result.description,
            "outcome": result.outcome,
            "termination": result.termination,
            "descendants_killed": result.descendants_killed,
            "resource_limit_evidence": result.resource_limit_evidence,
            "resource_limit_advisories": list(result.resource_limit_advisories),
            "process_tree_evidence": result.process_tree_evidence,
            "silence_evidence": result.silence_evidence,
            "elapsed_seconds": result.elapsed_seconds,
            "campaign_elapsed_seconds": round(time.monotonic() - started, 3),
        })
        print(
            f"mutation: {progress_label} recorded outcome={result.outcome}",
            flush=True,
        )
        if limit_evidence.limit_hit:
            document["status"] = "infrastructure-error"
            document["infrastructure_error"] = (
                f"cgroup resource-limit event occurred during candidate {index}; "
                "the candidate cannot count as killed"
            )
            _write_evidence(args.evidence, document)
            _append_progress(args.progress, {
                "event": "complete",
                "status": document["status"],
                "infrastructure_error": document["infrastructure_error"],
            })
            raise RuntimeError(document["infrastructure_error"])

    fail_if_assay_source_changed("before campaign completion")
    if not _fixture_matches_manifest(
        template_root=template_root,
        project_prefix=project_prefix,
        manifest=test_manifest,
    ):
        document["status"] = "infrastructure-error"
        document["infrastructure_error"] = "frozen test fixture changed before campaign completion"
        _write_evidence(args.evidence, document)
        _append_progress(args.progress, {
            "event": "complete",
            "status": document["status"],
            "infrastructure_error": document["infrastructure_error"],
        })
        raise RuntimeError(document["infrastructure_error"])
    not_killed = [
        result for result in results
        if result is not None and result["outcome"] != "killed"
    ]
    survivors = [result for result in not_killed if result["outcome"] == "survived"]
    timeouts = [result for result in not_killed if result["outcome"] == "timeout"]
    if shard is None:
        document["status"] = "failed" if not_killed else "passed"
    else:
        document["status"] = "partial"
        document["shard_complete"] = True
        document["shard_outcome"] = "failed" if not_killed else "passed"
    _write_evidence(args.evidence, document)
    _append_progress(args.progress, {
        "event": "complete",
        "status": document["status"],
        "shard": shard_document,
        "shard_outcome": document.get("shard_outcome"),
        "candidate_total": len(jobs),
        "survivor_total": len(survivors),
        "timeout_total": len(timeouts),
        "not_killed_total": len(not_killed),
        "campaign_elapsed_seconds": round(time.monotonic() - started, 3),
    })
    if shard is not None:
        print(
            f"mutation: PARTIAL shard {shard[0]}/{shard[1]} complete; "
            f"shard_outcome={document['shard_outcome']}; "
            "merge all shard evidence for a whole-campaign verdict",
            flush=True,
        )
    if not_killed:
        raise RuntimeError(
            "mutation campaign did not kill every candidate (TIMEOUT remains a separate outcome): "
            + ", ".join(
                f"{item['path']}:{item['line']}:{item['operator']}:{item['outcome']}"
                for item in not_killed
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
