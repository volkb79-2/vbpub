"""CIU-249 carve (b) — the per-stack MODE record, a ``.ciu`` STATE fact.

Carve (a) made a mode *which files get rendered*. This module answers the next
question a lifecycle needs: **what did this stack last COMPLETE, and may the
mode it is asked for run again?**

The record is a FILE, never a container: ``<stack>/.ciu/mode-record.json``.
``.ciu`` is already required to be gitignored (S1.7) and is where carve (a)
publishes a stack's rendered overlays, so the fact sits beside the artifacts it
describes and no Docker mutation is needed to read it.

Scope is ONE STACK (the file lives in the stack's own directory), not the CIU
root: one root may deploy several stacks, each with its own mode history, and
two stacks of the same root never share a file to race over.

WHAT IS RECORDED
    ``last``       the most recent mode whose run SUCCEEDED, with its timestamp.
    ``completed``  every mode whose run SUCCEEDED, by name.

Only successes are written. A FAILED run records nothing and never erases an
earlier completion: "`--mode init` failed at step 9" must leave a retry
possible, while "`--mode configure` failed" must not forget that ``init``
already installed the stack. Presence in ``completed`` IS the completion fact;
there is no boolean to get out of sync with it.

WHY THE RECORD IS NOT THE POLICY
A mode's ``repeat`` is declared in the consumer's config and validated by
:func:`ciu.config_model.validate_modes`. The record holds FACTS, the declaration
holds POLICY, and the refusal is the conjunction (see :func:`repeat_refusal`),
so a consumer that relaxes ``repeat`` to ``allow`` stops being refused
immediately, and a mode that completed while it was ``allow`` is refused once
the current declaration says ``refuse``.

LIFETIME
* ``ciu down`` does not touch it — a down stops containers, it does not
  uninstall the stack, so the completion fact survives (that is the difference
  between "stopped" and "never installed").
* ``ciu clean`` and ``ciu up --reset`` remove it: both wipe the stack's volumes
  and rendered configuration, so the install the fact describes is gone. Leaving
  it would refuse a legitimate re-install of a stack that no longer exists
  (the "superset refusal" anti-pattern: a remedy that blocks the ordinary
  state it was written for).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import config_model

#: Where the fact lives, relative to the STACK directory (not the CIU root).
RECORD_RELPATH = Path(".ciu") / "mode-record.json"
RECORD_API = "ciu/mode-record"
RECORD_API_VERSION = 1


def record_path(stack_dir: Path | str) -> Path:
    """The record file for ONE stack."""
    return Path(stack_dir) / RECORD_RELPATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _malformed(path: Path, why: str) -> ValueError:
    return ValueError(
        f"[CIU-249] cannot read this stack's mode record {path}: {why}; remove "
        "the file (or run `ciu clean`) to reset this stack's mode memory — CIU "
        "records only modes whose run SUCCEEDED, so nothing is uninstalled by "
        "removing it."
    )


def _read(stack_dir: Path | str) -> Optional[dict]:
    """The record document, or ``None`` when this stack has never completed a mode.

    A present but unreadable record raises ``ValueError`` (S10.3 exit 2):
    "the file is there and I cannot read it" is INDETERMINATE and must never
    fold into "no mode ever completed", which would silently re-enable a
    one-time install (the absence-for-emptiness anti-pattern).
    """
    path = record_path(stack_dir)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise _malformed(path, str(exc)) from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _malformed(path, f"not valid JSON ({exc})") from exc
    if not isinstance(document, dict):
        raise _malformed(path, f"expected a JSON object, got {type(document).__name__}")
    if document.get("api") != RECORD_API:
        raise _malformed(path, f"api is {document.get('api')!r}, expected {RECORD_API!r}")
    if document.get("api_version") != RECORD_API_VERSION:
        raise _malformed(
            path,
            f"api_version is {document.get('api_version')!r}, expected "
            f"{RECORD_API_VERSION}",
        )
    last = document.get("last")
    completed = document.get("completed")
    if not isinstance(completed, dict) or not all(
        isinstance(name, str) and isinstance(at, str) for name, at in completed.items()
    ):
        raise _malformed(path, "completed must map mode name to a completion timestamp")
    if not isinstance(last, dict) or not all(
        isinstance(last.get(key), str) for key in ("mode", "repeat", "at")
    ):
        raise _malformed(path, "last must carry mode, repeat and at as strings")
    return document


def last_mode(stack_dir: Path | str) -> Optional[dict]:
    """The most recent SUCCEEDED mode (``{"mode", "repeat", "at"}``), or None."""
    document = _read(stack_dir)
    return None if document is None else dict(document["last"])


def repeat_refusal(
    stack_dir: Path | str, mode_name: str, repeat: str
) -> Optional[str]:
    """Why re-entering *mode_name* is refused, or ``None`` when it may run.

    The refusal is the conjunction of the consumer's CURRENT declaration
    (``repeat = "refuse"``) and this stack's own completion fact, so:
    a ``repeat = "allow"`` mode is never refused, and a mode that never
    SUCCEEDED on this stack is never refused either (the negative both ways).
    The remedy named is ``ciu down`` because a down removes the containers the
    one-time install left behind without deleting the volumes it created.
    """
    if repeat != config_model.MODE_REFUSE:
        return None
    document = _read(stack_dir)
    if document is None:
        return None
    completed_at = document["completed"].get(mode_name)
    if completed_at is None:
        return None
    return (
        f"[CIU-249] mode '{mode_name}' already COMPLETED on this stack at "
        f"{completed_at} (repeat = \"refuse\"; record {record_path(stack_dir)}). "
        f"A mode declared repeat = \"refuse\" is a one-time operation and is "
        f"never re-run: this stack is already installed. Continue with the mode "
        f"that follows it, or run `ciu down` in this checkout to remove the "
        f"stack's containers before installing it again."
    )


def record_success(
    stack_dir: Path | str, *, mode: str, repeat: str
) -> Path:
    """Record that a run of *mode* SUCCEEDED on this stack; return the record path.

    Read-modify-write of one whole file, published with a tmp sibling +
    ``os.replace`` so a concurrent reader never sees a partial record (the same
    write discipline carve (a) uses for a stack's rendered overlays). The
    record's scope is one stack, so the only writer sharing this file is another
    invocation of the SAME stack — which ``ciu up`` already serializes per stack.
    """
    document = _read(stack_dir) or {
        "api": RECORD_API,
        "api_version": RECORD_API_VERSION,
        "last": None,
        "completed": {},
    }
    stamp = _utc_now()
    document["last"] = {"mode": mode, "repeat": repeat, "at": stamp}
    document["completed"] = {**document["completed"], mode: stamp}
    path = record_path(stack_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(document, indent=2, sort_keys=True) + "\n"
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
    return path


def clear(stack_dir: Path | str) -> bool:
    """Remove this stack's record; True when one was removed."""
    try:
        record_path(stack_dir).unlink()
    except FileNotFoundError:
        return False
    return True
