"""A session's monitor subscriptions: one record per session, one entry per subscription.

A controller's monitors used to be prose. They died with the context window, a successor read
none of them, and every event had to be POLLED for. This registry makes a watch a property of
the SESSION: the session declares what it cares about once, the record survives it, and a
successor (or the estate header / digest) reads the declaration instead of re-deriving it.

The shape is the job registry's, deliberately (`jobs.py`): the same home, one JSON record per
owner, atomic replace, one flock per record. The owner key here is the SESSION id, because the
lifecycle that matters is a session's, not a job's.

READ-ONLY EXCEPT ``add`` / ``remove``, which rewrite the CALLER's own record and nothing else
(DEC-007's rule for every writing verb in this tool). Nothing here reaches a host or the
network; the collector that reads this registry is a reader.

``batch_seconds`` is optional ON PURPOSE: an absent value means "the session's configured
bucket" (the typed controller configuration's ``context.controller.estate_batch_seconds``), which the delivering
hook derives. This module carries no literal default for it.
"""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "agctl-watch/1"
# The four triggers the operator named, and nothing else: a subscription that names no
# collectable class would be stored and never reported, which is a silent watch.
KINDS = ("gate", "run", "lease", "launch")
SESSION_ENV = ("CTL_SESSION_ID", "CLAUDE_CODE_SESSION_ID")


class WatchError(Exception):
    """A registry refusal; the CLI maps it to exit 2."""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def validate_session(session: str) -> str:
    if not session or any(ch in session for ch in "/\\") or session.startswith("."):
        raise WatchError(f"invalid session id {session!r}: use a plain name, not a path")
    return session


def default_session(environment: Any = None) -> str:
    """The caller's session id, resolved exactly as ``estate.py::_own_phase`` does.

    A subscription keyed by a guessed session would be reported to nobody, so an id neither
    variable supplies is a REFUSAL that says what to set -- not an empty record.
    """

    env = os.environ if environment is None else environment
    for name in SESSION_ENV:
        value = (env.get(name) or "").strip()
        if value:
            return validate_session(value)
    raise WatchError(
        "no session id: set CTL_SESSION_ID or CLAUDE_CODE_SESSION_ID, or pass --session; "
        "a watch keyed by a guessed session would be reported to nobody"
    )


def subscription_id(kind: str, selector: str) -> str:
    """The stable name of one subscription: ``<kind>:<selector>``.

    Deterministic, so adding the same watch twice MERGES it instead of stacking a duplicate,
    and a reader (or ``remove``) can name it without a second lookup table.
    """

    return f"{kind}:{selector}"


def registry_dir(home: str | Path) -> Path:
    return Path(home) / "watches"


def _path(home: str | Path, session: str) -> Path:
    return registry_dir(home) / f"{validate_session(session)}.json"


def _read_optional(path: Path) -> dict[str, Any] | None:
    """The record, or None when the session has never subscribed. A corrupt one still raises."""

    try:
        with open(path, encoding="utf-8") as source:
            record = json.load(source)
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as error:
        raise WatchError(f"cannot read {path}: {error}") from None
    return record


def _read_record(path: Path) -> dict[str, Any]:
    record = _read_optional(path)
    if record is None:
        raise WatchError(f"no watch subscriptions for this session at {path}")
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
def _session_lock(path: Path):
    """One writer at a time per session record: a second session's add must not be lost."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _new_record(session: str) -> dict[str, Any]:
    return {"schema": SCHEMA, "session": session, "updated": _now(), "subscriptions": []}


def _entry(kind: str, selector: str, batch_seconds: int | None) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": subscription_id(kind, selector),
        "kind": kind,
        "selector": selector,
        "added": _now(),
    }
    if batch_seconds is not None:
        entry["batch_seconds"] = batch_seconds
    return entry


def add(
    home: str | Path,
    *,
    session: str,
    kind: str,
    selector: str,
    batch_seconds: int | None = None,
) -> dict[str, Any]:
    """Add one subscription to this session's record, MERGING with what is already there.

    A second ``add`` for the same session adds a subscription instead of replacing the
    others; re-adding the same ``kind:selector`` updates it in place (and keeps its
    ``added`` time), so a duplicate is not a second watch.
    """

    session = validate_session(session)
    kind = kind.strip()
    if kind not in KINDS:
        raise WatchError(f"unknown watch kind {kind!r}; expected one of: {', '.join(KINDS)}")
    selector = selector.strip()
    if not selector:
        raise WatchError("a watch needs a selector: the gate, run, lease or launch text it names")
    if batch_seconds is not None and (isinstance(batch_seconds, bool) or batch_seconds <= 0):
        raise WatchError(f"batch seconds must be a positive integer, not {batch_seconds!r}")
    path = _path(home, session)
    with _session_lock(path.with_suffix(".json.lock")):
        record = _read_optional(path) or _new_record(session)
        wanted = subscription_id(kind, selector)
        entries = [entry for entry in record.get("subscriptions", ()) if entry.get("id") != wanted]
        existing = next(
            (entry for entry in record.get("subscriptions", ()) if entry.get("id") == wanted), None
        )
        entry = _entry(kind, selector, batch_seconds)
        if existing is not None and batch_seconds is None and "batch_seconds" in existing:
            # Omitting the override on a re-add must not silently drop the one already chosen.
            entry["batch_seconds"] = existing["batch_seconds"]
        if existing is not None:
            entry["added"] = existing.get("added", entry["added"])
        entries.append(entry)
        record["schema"] = SCHEMA
        record["session"] = session
        record["updated"] = _now()
        record["subscriptions"] = sorted(entries, key=lambda row: str(row.get("id", "")))
        _write_record(path, record)
        return record


def read(home: str | Path, session: str) -> dict[str, Any] | None:
    """This session's record, or None when it never subscribed."""

    return _read_optional(_path(home, session))


def list_watches(home: str | Path) -> list[dict[str, Any]]:
    """Every session's record, in a stable order. An absent registry is EMPTY, not an error."""

    base = registry_dir(home)
    if not base.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(base.glob("*.json")):
        try:
            records.append(_read_record(path))
        except WatchError:
            # A corrupt record must not hide every other session's watches; the caller
            # reports it as its own row, never by silently dropping the file.
            records.append(
                {"schema": SCHEMA, "session": path.stem, "state": "unreadable", "path": str(path)}
            )
    records.sort(key=lambda row: str(row.get("session", "")))
    return records


def remove(home: str | Path, *, session: str, subscription: str) -> dict[str, Any]:
    """Remove one subscription by its id; an unknown id is a refusal naming the known ones."""

    session = validate_session(session)
    subscription = subscription.strip()
    path = _path(home, session)
    with _session_lock(path.with_suffix(".json.lock")):
        record = _read_record(path)
        entries = list(record.get("subscriptions", ()))
        kept = [entry for entry in entries if entry.get("id") != subscription]
        if len(kept) == len(entries):
            known = ", ".join(str(entry.get("id")) for entry in entries) or "none"
            raise WatchError(
                f"no subscription {subscription!r} in session {session!r}; known: {known}"
            )
        record["updated"] = _now()
        record["subscriptions"] = kept
        if kept:
            _write_record(path, record)
        else:
            # The last subscription removed leaves no empty record behind: an empty record
            # would make "this session watches nothing" look like a decision instead of absent.
            path.unlink(missing_ok=True)
        return record
