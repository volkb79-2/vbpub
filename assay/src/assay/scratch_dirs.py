"""Owned temporary directories for a judge, and removal of abandoned ones (B571).

Every judge temporary directory carries an owner marker on which the owning
process holds an exclusive ``flock`` for as long as the directory is in use. The
kernel drops that lock when the process ends, however it ends. At judge start
:func:`judge_start` removes the directories directly under the temporary root
that carry an owned prefix and a marker, are not locked, and are older than the
budget their owner recorded. Everything else is left in place.
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import stat
import sys
import tempfile
import time
import weakref
from contextlib import suppress
from pathlib import Path

from .guards import is_finite_positive

OWNED_PREFIXES: tuple[str, ...] = (
    "assay-ff-preflight-",
    "assay-liveness-",
    "assay-mutation-witness-",
    "assay-p23-",
    "assay-plan-seed-",
    "assay-stmtpos-",
    "assay-witness-",
)
MARKER_NAME = ".assay-owner.json"
MARKER_SCHEMA = "assay-scratch-owner/1"
_MARKER_MAX_BYTES = 4096
_BOOT_ID_PATH = "/proc/sys/kernel/random/boot_id"
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC

#: A sweep starts no new removal after this long; a later run continues.
SWEEP_SECONDS = 30.0

#: Module-wide, not a ``ContextVar``: a worker thread must record it too.
_lane_budget: float | None = None


class OwnedTemporaryDirectory:
    """``tempfile.TemporaryDirectory`` plus a locked owner marker."""

    def __init__(self, prefix: str) -> None:
        if prefix not in OWNED_PREFIXES:
            raise ValueError(f"{prefix!r} is not an owned scratch prefix")
        self._directory = tempfile.TemporaryDirectory(prefix=prefix)
        self.name = self._directory.name
        descriptor = _claim(Path(self.name), prefix, _lane_budget)
        self._release = (
            None if descriptor is None else weakref.finalize(self, os.close, descriptor)
        )

    def cleanup(self) -> None:
        # The directory goes first, while the lock is still held.
        try:
            self._directory.cleanup()
        finally:
            if self._release is not None:
                self._release()

    def __enter__(self) -> str:
        return self.name

    def __exit__(self, *_exc: object) -> None:
        self.cleanup()


def _boot_id() -> str | None:
    try:
        return Path(_BOOT_ID_PATH).read_text(encoding="ascii").strip()
    except OSError:
        return None


def _claim(directory: Path, prefix: str, budget: float | None) -> int | None:
    """Write and lock the marker; ``None`` leaves the directory unmarked.

    The marker is locked under a temporary name and only then renamed, so a
    concurrent sweep never sees an unlocked marker of a live owner.
    """
    payload = json.dumps(
        {
            "schema": MARKER_SCHEMA,
            "prefix": prefix,
            "pid": os.getpid(),
            "boot_id": _boot_id(),
            "created_unix": time.time(),
            "budget_seconds": budget,
        },
        sort_keys=True,
    ).encode("utf-8")
    staged = directory / (MARKER_NAME + ".new")
    descriptor = None
    try:
        descriptor = os.open(
            staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600
        )
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.write(descriptor, payload)
        os.rename(staged, directory / MARKER_NAME)
    except OSError as exc:
        if descriptor is not None:
            os.close(descriptor)
        _report(
            f"could not mark scratch directory {directory}: {exc}; "
            "no later run will remove it if this one is killed"
        )
        return None
    return descriptor


def _report(message: str) -> None:
    """One advisory line on stderr; reporting must never fail a run."""
    with suppress(OSError, ValueError):
        print(f"assay: {message}", file=sys.stderr, flush=True)


def judge_start(budget_seconds: float | None) -> None:
    """Record this judge's lane budget and remove abandoned scratch directories."""
    global _lane_budget
    _lane_budget = budget_seconds
    try:
        removed, failed = sweep(Path(tempfile.gettempdir()), now=time.time())
    except OSError as exc:
        _report(f"scratch sweep skipped: {exc}")
        return
    if removed or failed:
        _report(
            f"scratch sweep removed {removed} abandoned temporary "
            f"directories; {failed} could not be removed"
        )


def sweep(root: Path, *, now: float) -> tuple[int, int]:
    """Remove abandoned owned directories directly under *root*.

    Returns ``(removed, failed)``.
    """
    removed = failed = 0
    deadline = time.monotonic() + SWEEP_SECONDS
    root_fd = os.open(root, _DIRECTORY_FLAGS)
    try:
        for name in os.listdir(root_fd):
            prefix = next((p for p in OWNED_PREFIXES if name.startswith(p)), None)
            if prefix is None:
                continue
            if time.monotonic() >= deadline:
                _report("scratch sweep stopped at its time limit; a later run continues")
                break
            try:
                removed += _remove_if_abandoned(root_fd, name, prefix, now)
            except FileNotFoundError:
                continue  # another sweep removed it first
            except (OSError, RecursionError):
                failed += 1
    finally:
        os.close(root_fd)
    return removed, failed


def _remove_if_abandoned(root_fd: int, name: str, prefix: str, now: float) -> bool:
    try:
        directory_fd = os.open(name, _DIRECTORY_FLAGS | os.O_NOFOLLOW, dir_fd=root_fd)
    except OSError:
        return False  # a symbolic link, not a directory, unreadable, or gone
    try:
        if os.fstat(directory_fd).st_uid != os.geteuid():
            return False
        try:
            marker_fd = os.open(
                MARKER_NAME,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                dir_fd=directory_fd,
            )
        except OSError:
            return False  # unmarked, or the marker is a symbolic link
        try:
            if not stat.S_ISREG(os.fstat(marker_fd).st_mode):
                return False
            try:
                fcntl.flock(marker_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False  # a live owner holds it
            if not _expired(os.read(marker_fd, _MARKER_MAX_BYTES), prefix, now):
                return False
            _remove_contents(directory_fd)
            os.rmdir(name, dir_fd=root_fd)
            return True
        finally:
            os.close(marker_fd)
    finally:
        os.close(directory_fd)


def _expired(raw: bytes, prefix: str, now: float) -> bool:
    try:
        marker = json.loads(raw)
        if not isinstance(marker, dict):
            return False
        if marker.get("schema") != MARKER_SCHEMA or marker.get("prefix") != prefix:
            return False
        budget = marker.get("budget_seconds")
        created = marker.get("created_unix")
        if not is_finite_positive(budget) or not is_finite_positive(created):
            return False
        return now - created > budget
    except (ValueError, RecursionError, OverflowError):
        return False


def _remove_contents(directory_fd: int) -> None:
    """Empty the directory, the marker last, so a failure leaves it marked."""
    for entry in os.listdir(directory_fd):
        if entry == MARKER_NAME:
            continue
        mode = os.stat(entry, dir_fd=directory_fd, follow_symlinks=False).st_mode
        if stat.S_ISDIR(mode):
            shutil.rmtree(entry, dir_fd=directory_fd)
        else:
            os.unlink(entry, dir_fd=directory_fd)
    os.unlink(MARKER_NAME, dir_fd=directory_fd)
