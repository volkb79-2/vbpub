"""A cross-session job registry: one record, one append-only event log per job.

A background job is registered by the session that starts it; any session can
subscribe to its events (state change, output match, completion) as NDJSON, and
the record survives the producer's exit. The registry is a directory under
``$CONTROLLER_HOME`` so it is the same file for every harness and every pane;
``agctl`` never discovers jobs by itself, every mutation names its id.
"""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "agctl-job/1"
EVENT_SCHEMA = "agctl-job-event/1"
STATES = ("registered", "started", "output", "completed", "failed", "aborted")
TERMINAL = ("completed", "failed", "aborted")


class JobError(Exception):
    """A registry refusal; the CLI maps it to exit 2."""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _validate_id(job_id: str) -> str:
    if not job_id or any(ch in job_id for ch in "/\\") or job_id.startswith("."):
        raise JobError(f"invalid job id {job_id!r}: use a plain name, not a path")
    return job_id


def registry_dir(home: str | Path) -> Path:
    return Path(home) / "jobs"


def _paths(home: str | Path, job_id: str) -> tuple[Path, Path]:
    base = registry_dir(home)
    return base / f"{job_id}.json", base / f"{job_id}.events.jsonl"


def _read_record(path: Path) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as source:
            record = json.load(source)
    except FileNotFoundError:
        raise JobError(f"no registered job at {path}") from None
    except (OSError, json.JSONDecodeError) as error:
        raise JobError(f"cannot read {path}: {error}") from None
    return record


def _write_record(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # A FIXED temp name lets two writers rename each other's file; mkstemp does not.
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as target:
            json.dump(record, target, sort_keys=True, indent=2)
            target.write("\n")
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


@contextmanager
def _job_lock(path: Path):
    """One writer at a time per job: the record and its event log must agree."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _append_event(path: Path, event: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # A monotonically increasing `seq` under the same exclusive lock as the append.
    # It is what lets a subscriber say "I have seen up to N" and be handed exactly
    # what followed: a timestamp cannot, because two events may share a second
    # (the record's clock is second-resolution) and a re-read would then either
    # repeat one or silently skip its neighbour.
    with open(path, "a+", encoding="utf-8") as target:
        fcntl.flock(target.fileno(), fcntl.LOCK_EX)
        try:
            target.seek(0)
            seq = sum(1 for _ in target)
            event["seq"] = seq
            target.write(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n")
            target.flush()
        finally:
            fcntl.flock(target.fileno(), fcntl.LOCK_UN)


def register(
    home: str | Path,
    job_id: str,
    *,
    owner: str,
    watches: str | None = None,
    run: str | None = None,
    pane: str | None = None,
    pid: int | None = None,
    source: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    job_id = _validate_id(job_id)
    # OWNER is required, not optional: the record exists so a monitor "survives the
    # session that started it and is discoverable by anyone who needs it" (record
    # section 14.4). A record nobody owns is discoverable as a file and unanswerable
    # as a question -- "who started this, and may I trust its verdict?" -- so an
    # absent owner is refused rather than stored as a gap a reader has to notice.
    owner = owner.strip()
    if not owner:
        raise JobError(
            f"job {job_id!r} needs an owner: name the session, pane or controller that "
            "started it, so a later subscriber knows whom to ask"
        )
    record_path, event_path = _paths(home, job_id)
    lock_path = record_path.with_suffix(".json.lock")
    with _job_lock(lock_path):
        return _register_locked(
            job_id, record_path, event_path, owner, watches, run, pane, pid, source, note
        )


def _register_locked(
    job_id: str,
    record_path: Path,
    event_path: Path,
    owner: str,
    watches: str | None,
    run: str | None,
    pane: str | None,
    pid: int | None,
    source: str | None,
    note: str | None,
) -> dict[str, Any]:
    if record_path.exists():
        raise JobError(
            f"job {job_id!r} is already registered; use `agctl job event` to update it"
        )
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "id": job_id,
        "state": "registered",
        "created": _now(),
        "updated": _now(),
        "owner": owner,
    }
    for key, value in (
        ("watches", watches),
        ("run", run),
        ("pane", pane),
        ("pid", pid),
        ("source", source),
        ("note", note),
    ):
        if value is not None:
            record[key] = value
    _write_record(record_path, record)
    event = {
        "schema": EVENT_SCHEMA,
        "id": job_id,
        "state": "registered",
        "at": record["created"],
    }
    if note:
        event["note"] = note
    _append_event(event_path, event)
    return record


def emit(
    home: str | Path,
    job_id: str,
    state: str,
    *,
    exit_code: int | None = None,
    note: str | None = None,
    output: str | None = None,
) -> dict[str, Any]:
    job_id = _validate_id(job_id)
    if state not in STATES:
        raise JobError(f"unknown job state {state!r}; expected one of: {', '.join(STATES)}")
    record_path, event_path = _paths(home, job_id)
    lock_path = record_path.with_suffix(".json.lock")
    with _job_lock(lock_path):
        record = _read_record(record_path)
        if record.get("state") in TERMINAL:
            raise JobError(f"job {job_id!r} is already {record['state']}; refusing to reopen it")
        at = _now()
        event: dict[str, Any] = {"schema": EVENT_SCHEMA, "id": job_id, "state": state, "at": at}
        for key, value in (("exit_code", exit_code), ("note", note), ("output", output)):
            if value is not None:
                event[key] = value
        _append_event(event_path, event)
        record["state"] = state
        record["updated"] = at
        if exit_code is not None:
            record["exit_code"] = exit_code
        if note is not None:
            record["note"] = note
        _write_record(record_path, record)
        return record


def list_jobs(home: str | Path) -> list[dict[str, Any]]:
    base = registry_dir(home)
    if not base.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(base.glob("*.json")):
        try:
            records.append(_read_record(path))
        except JobError:
            # A corrupt record must not hide every other job; the caller reports
            # it separately, never by silently dropping the file.
            records.append({"schema": SCHEMA, "id": path.stem, "state": "unreadable", "path": str(path)})
    records.sort(key=lambda row: (str(row.get("updated", "")), str(row.get("id", ""))), reverse=True)
    return records


def read_events(home: str | Path, job_id: str) -> list[dict[str, Any]]:
    job_id = _validate_id(job_id)
    record_path, event_path = _paths(home, job_id)
    # An ABSENT monitor is a loud error, not an empty list (record section 14.4:
    # "a missed window and an absent monitor are loud errors"). An empty list is
    # indistinguishable from "registered, nothing yet", so a subscriber that typed
    # the wrong id would read silence as "quiet" and wait on nothing.
    _read_record(record_path)
    return _read_events_file(event_path)


def _read_events_file(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    try:
        with open(path, encoding="utf-8") as source:
            for line in source:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    print(f"jobs: skipping a malformed event line in {path}", file=sys.stderr)
                    continue
    except FileNotFoundError:
        pass
    return events


def follow(
    home: str | Path,
    job_id: str,
    *,
    wait_seconds: float,
    notify: str | None = None,
    after: int | None = None,
    poll_seconds: float = 0.2,
) -> tuple[list[dict[str, Any]], bool]:
    """Print existing events now and keep reading until a terminal one appears.

    Returns (events, terminal_seen). The reader never closes over the producer's
    process: another session's completion is visible because the log is a file.

    ``after`` names the last ``seq`` this subscriber already saw and returns only
    what followed. It is what makes the bounded wait BATCHED rather than merely
    long: two controllers, or a controller and a reviewer, each keep their own
    cursor, each spends ONE call on the window, and neither is handed the other's
    events as if they were new (record section 14.4).
    """

    job_id = _validate_id(job_id)
    record_path, event_path = _paths(home, job_id)
    _read_record(record_path)
    seen: list[dict[str, Any]] = []
    offset = 0
    deadline = time.monotonic() + wait_seconds
    terminal = False
    while True:
        base = offset
        try:
            with open(event_path, "rb") as source:
                source.seek(base)
                chunk = source.read()
        except FileNotFoundError:
            chunk = b""
        # Byte offsets on a text stream silently re-read after a non-ASCII note;
        # and only COMPLETE lines may advance the offset, or a half-written line
        # is skipped and its event lost for good.
        end = chunk.rfind(b"\n") + 1
        complete = chunk[:end] if end else b""
        offset = base + len(complete)
        for line in complete.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                print(f"jobs: skipping a malformed event line in {event_path}", file=sys.stderr)
                continue
            if after is not None and event.get("seq", -1) <= after:
                continue
            seen.append(event)
            if event.get("state") in TERMINAL:
                terminal = True
                if notify:
                    _notify(notify, job_id, event)
        if terminal or time.monotonic() >= deadline:
            return seen, terminal
        time.sleep(poll_seconds)


def _notify(command: str, job_id: str, event: dict[str, Any]) -> None:
    # The hook is explicit operator input; the event is its only payload.
    payload = json.dumps({"job": job_id, "event": event}, sort_keys=True)
    subprocess.run(
        command,
        shell=True,
        input=payload + "\n",
        text=True,
        check=False,
        stdout=sys.stderr,
    )
