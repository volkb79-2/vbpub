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
import time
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
    temporary = path.with_suffix(".json.tmp")
    with open(temporary, "w", encoding="utf-8") as target:
        json.dump(record, target, sort_keys=True, indent=2)
        target.write("\n")
    os.replace(temporary, path)


def _append_event(path: Path, event: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
    with open(path, "a", encoding="utf-8") as target:
        fcntl.flock(target.fileno(), fcntl.LOCK_EX)
        target.write(encoded)
        target.flush()
        fcntl.flock(target.fileno(), fcntl.LOCK_UN)


def register(
    home: str | Path,
    job_id: str,
    *,
    run: str | None = None,
    pane: str | None = None,
    pid: int | None = None,
    source: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    job_id = _validate_id(job_id)
    record_path, event_path = _paths(home, job_id)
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
    }
    for key, value in (("run", run), ("pane", pane), ("pid", pid), ("source", source), ("note", note)):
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
    _, event_path = _paths(home, job_id)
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
    poll_seconds: float = 0.2,
) -> tuple[list[dict[str, Any]], bool]:
    """Print existing events now and keep reading until a terminal one appears.

    Returns (events, terminal_seen). The reader never closes over the producer's
    process: another session's completion is visible because the log is a file.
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
            with open(event_path, encoding="utf-8") as source:
                source.seek(base)
                chunk = source.read()
        except FileNotFoundError:
            chunk = ""
        # Only COMPLETE lines advance the offset: a reader that catches a
        # half-written line must not skip it, or the event is lost for good.
        complete = chunk[: chunk.rfind("\n") + 1] if "\n" in chunk else ""
        offset = base + len(complete)
        for line in complete.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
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
