"""Where the controller's sessions actually live, and how to resume one (AGC-23).

The problem this answers, measured on the cockpit 2026-12-15: `h-pi-job.sh` writes
sessions to the FLAT directory `$HOME/.pi/agent/sessions/`, while pi's own `/resume`
lists the PER-PROJECT directory `$HOME/.pi/agent/sessions/--<cwd-mangled>--/`. The
cockpit held **790** flat session files and **10** project-scoped directories, so a
role session existed, was intact, and was invisible to the one command an operator
would use to continue it. The operator had to reconstruct an identity by hand from
`ps` and file inspection.

This module is the READ half: it answers "which sessions exist, which store they are
in, and how would I resume this one" without moving a single file. Moving the store
is the other half of the decision, and it is not made here — a default change needs
a migration story, and this module is what makes that migration measurable first.

Design constraints, all from the backlog entry:

* **Read-only.** Nothing here creates, moves or repairs a session. An unreadable
  directory is reported with its error, not skipped.
* **Both stores, labelled.** A row says which store it came from (`flat` or
  `project`), because "the session exists" is not the operator's question --
  "will `/resume` find it" is, and only one of the two answers yes.
* **The resume spelling is derived, not guessed.** For a project session the answer
  is the harness's own `/resume`; for a flat one it is the id `h-pi-job.sh --resume`
  takes. Those are different mechanisms, so the row names which one applies rather
  than printing a single "resume this" that would be wrong half the time.
* **Unknown is loud.** A missing directory is a stated fact, never an empty list
  that reads like "no sessions".
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from .controller import transcripts

SESSION_ROOT = Path("~/.pi/agent/sessions")
FLAT_STORE = "flat"
PROJECT_STORE = "project"
SESSION_SUFFIX = ".jsonl"
# `<UTC timestamp>_<uuid>.jsonl` is the harness's own name shape. A name that does
# not match is REPORTED (it lives in the store, so it is real) but its id cannot be
# derived, so it is marked rather than given a made-up one.
SESSION_ID_KEYS = ("id", "sessionId", "session_id")
# The filename-id parser lives ONCE in the shared transcript resolver (AGC-84, review row 4);
# the old private name stays an alias for callers that import it directly.
_session_id_from_name = transcripts.session_id_from_name


@dataclass(frozen=True)
class Session:
    """One session file, with the store it was found in and how to resume it."""

    path: Path
    store: str
    size: int
    mtime: float
    session_id: str | None
    detail: str

    def resume_hint(self) -> str:
        """How an operator actually continues this session -- or why they cannot."""
        if self.store == PROJECT_STORE:
            return "pi /resume (lists this project's directory)"
        if not self.session_id:
            return "unavailable: the file name does not carry a derivable session id"
        # `--resume` is the spelling `h-pi-job.sh` accepts, so a flat session IS
        # resumable -- through the controller, not through `/resume`. Saying both
        # is the point: the operator's complaint was not that it was impossible,
        # it was that nothing told them which mechanism applied.
        return f"ctl job -H pi … resume {self.session_id} (flat store: /resume will not list it)"

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "store": self.store,
            "size": self.size,
            "mtime": self.mtime,
            "session_id": self.session_id,
            "resume": self.resume_hint(),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class Store:
    """One directory of session files, or the reason it could not be read."""

    path: Path
    kind: str
    sessions: tuple[Session, ...]
    error: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "kind": self.kind,
            "count": len(self.sessions),
            "error": self.error,
        }


def _head_session_id(path: Path, limit: int = 4096) -> str | None:
    """A second source for the id: the session's own first line, bounded.

    Some harness versions record the id INSIDE the file as well as in the name. This
    reads only a bounded head, so a 5.8 MB session costs a few KB, and it never
    reads the whole stream to answer a naming question.
    """
    try:
        with path.open("rb") as handle:
            head = handle.read(limit)
    except OSError:
        return None
    for line in head.split(b"\n"):
        line = line.strip()
        if not line:
            continue
        try:
            body = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        if not isinstance(body, Mapping):
            return None
        for key in SESSION_ID_KEYS:
            value = body.get(key)
            if isinstance(value, str) and value:
                return value
        return None
    return None


def _read_store(path: Path, kind: str) -> Store:
    """Every session file in one directory, or the reason the directory is unreadable."""
    if not path.exists():
        return Store(path=path, kind=kind, sessions=(), error=f"{path}: does not exist")
    if not path.is_dir():
        return Store(path=path, kind=kind, sessions=(), error=f"{path}: is not a directory")
    entries: list[Session] = []
    try:
        listing = sorted(path.iterdir())
    except OSError as error:
        return Store(path=path, kind=kind, sessions=(), error=f"{path}: cannot be listed ({error})")
    for entry in listing:
        if not entry.is_file() or entry.suffix != SESSION_SUFFIX:
            continue
        try:
            stat = entry.stat()
        except OSError as error:
            entries.append(
                Session(
                    path=entry,
                    store=kind,
                    size=0,
                    mtime=0.0,
                    session_id=None,
                    detail=f"cannot be stat-ed ({error})",
                )
            )
            continue
        name_id = _session_id_from_name(entry)
        body_id = None if name_id else _head_session_id(entry)
        entries.append(
            Session(
                path=entry,
                store=kind,
                size=stat.st_size,
                mtime=stat.st_mtime,
                session_id=name_id or body_id,
                detail=(
                    "id read from the file name"
                    if name_id
                    else ("id read from the session head" if body_id else "no derivable session id")
                ),
            )
        )
    return Store(path=path, kind=kind, sessions=tuple(entries), error=None)


def _home_stores(base: Path) -> list[Store]:
    """The flat store at `base` plus each `--<mangled-cwd>--` project directory under it."""
    stores: list[Store] = [_read_store(base, FLAT_STORE)]
    try:
        children = sorted(base.iterdir())
    except OSError:
        children = []
    for child in children:
        # The project directories are the ones named `--<mangled-cwd>--`; the flat
        # store is the files, so a child directory that is not one of these is
        # reported as unreadable script rather than silently folded into the list.
        if child.is_dir() and child.name.startswith("--") and child.name.endswith("--"):
            stores.append(_read_store(child, PROJECT_STORE))
    return stores


def discover(
    root: Path | None = None, *, home: str | None = None, accounts: bool = False
) -> tuple[Store, ...]:
    """Both stores under the harness session root, plus each project directory.

    `root` exists as an argument for a test and for an operator pointing at another
    home; the default is the harness's own `~/.pi/agent/sessions`, which the
    controller's launcher also writes to (that is the whole defect). `accounts=True`
    (only with no explicit `root`) additionally lists the pi transcript stores the
    account registry's `auth_home` directories declare (AGC-84, review row 4): the
    shared resolver probes each home's layout, so a codex- or claude-shaped home is
    classified by its files, not by the registry's provider harness field.
    """
    if root is not None:
        base = Path(root)
    else:
        # `home` is the CALLER's HOME when one was threaded in (a test, or an
        # operator pointing at another home). It is not itself a path -- expanding
        # `~/.pi/...` against it is the whole job, which `expanduser` cannot do for
        # a caller-supplied home because it reads the PROCESS environment.
        base = Path(home).expanduser() if home else Path(os.path.expanduser("~"))
        base = base / ".pi/agent/sessions"
    stores: list[Store] = _home_stores(base)
    if root is None and accounts:
        environment = os.environ if home is None else {**os.environ, "HOME": str(home)}
        for alternate in transcripts.alternate_stores(home=home, env=environment):
            if alternate.kind != transcripts.PI_KIND:
                continue
            stores.extend(_home_stores(Path(alternate.root)))
    return tuple(stores)


def _human_size(size: int) -> str:
    value = float(size)
    # B keeps its integer spelling; the scaled units carry one decimal. The loop
    # stops at MiB so the GiB tail is a plain statement rather than a branch no
    # size can reach -- a defensive return after a loop that always returns is a
    # line no test can cover and no reader can trust.
    for unit in ("B", "KiB", "MiB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GiB"


def render(stores: Iterable[Store], *, limit: int | None = None) -> str:
    """One block per store, then its sessions newest first.

    Newest first because the question that brings an operator here is almost always
    "the session I just lost", and an alphabetical 790-row list would bury it.
    """
    lines: list[str] = []
    for store in stores:
        label = "flat (controller-written; /resume does NOT list this)" if store.kind == FLAT_STORE else "project (what /resume lists)"
        lines.append(f"{store.path} [{store.kind}: {label}] {len(store.sessions)} session(s)")
        if store.error is not None:
            lines.append(f"  UNKNOWN: {store.error}")
            continue
        ordered = sorted(store.sessions, key=lambda s: s.mtime, reverse=True)
        shown = ordered if limit is None else ordered[:limit]
        for session in shown:
            ident = session.session_id or "<no derivable id>"
            lines.append(
                f"  {ident}  {_human_size(session.size):>9}  {session.detail}"
            )
        # Only when something was actually hidden: printing "0 older not shown"
        # would make a limit that fit everything read as a truncation.
        if limit is not None and ordered and len(ordered) > len(shown):
            lines.append(f"  … {len(ordered) - len(shown)} older session(s) not shown (--limit)")
    return "\n".join(lines)


def payload(stores: Iterable[Store]) -> dict[str, Any]:
    """The machine view: stores with their counts and every session row."""
    ordered = tuple(stores)
    return {
        "schema": "agctl-sessions/1",
        "stores": [store.as_dict() for store in ordered],
        "sessions": [
            session.as_dict() for store in ordered for session in store.sessions
        ],
    }
