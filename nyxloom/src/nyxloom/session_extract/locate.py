"""Bare session-ref resolution: turn a pasted session id into the file (or
SQLite store + session id) the adapters already know how to read.

The problem this closes: every harness picks its own on-disk path for a
session, and none of them is something a human remembers -- Claude Code
buries it under an escaped-cwd project directory, Codex under a
YYYY/MM/DD tree with a timestamp in the filename, opencode inside one
machine-wide SQLite store. What DOES survive a terminal restart, a
scrollback copy, or a chat message is the session's own id. This module
maps that id back to the path, so `nyxloom extract <id>` works without
hand-constructing anything.

Four recognized ref shapes, each verified against this machine's own real
session history rather than assumed:

  - **Claude Code / Codex session UUID** -- the canonical 8-4-4-4-12 form.
    A Claude Code top-level session file is `<uuid>.jsonl` inside a project
    directory; a Codex rollout is `rollout-<timestamp>-<uuid>.jsonl` (real
    example: `rollout-2026-06-27T10-11-40-019f0890-43a2-75c2-9143-
    3f8d10ad4484.jsonl`), so the uuid is matched as a filename SUFFIX
    there, which also covers Codex sub-agent rollouts for free (sibling
    files in the same tree -- see adapters/codex.py's "Sub-agent targeting"
    note).
  - **Claude Code sub-agent agentId** -- 17 lowercase hex characters, NOT a
    uuid. This is a real-data correction to this feature's own design,
    which assumed a sub-agent id would fit the uuid shape: all 1117
    `subagents/agent-<id>.jsonl` files present on this machine have a
    17-hex-char id (e.g. `a36c6ff1d3cc69767`), zero exceptions, so a
    uuid-only trigger would have rejected every pasted sub-agent id
    outright. Searched only under Claude Code project dirs -- no other
    harness mints ids of this shape.
  - **opencode session id** -- `ses_` followed by alphanumerics. A second
    real-data correction: adapters/opencode.py's own docstring shows this id
    only TRUNCATED (`ses_0a6bb813bffe...`), which reads as hex, and a
    hex-only pattern was this feature's first design. Against the real
    935MB local store every one of the 72 session ids is `ses_` + 26 MIXED-
    CASE alphanumerics (real example: `ses_04bd4e9b4ffeBJm48T6v130DS6` --
    a hex-looking prefix, then base62), and NONE is pure hex, so a hex-only
    trigger would have rejected every real opencode id there is. opencode
    keeps one machine-wide store, not a per-project tree, so this is a
    short fixed candidate list of DB paths, not a walk.
  - **pi session uuid** -- a plain uuid again, but under pi's OWN tree: every
    session is one file `<ISO-time>_<uuid>.jsonl` in a per-cwd directory
    under `<pi home>/sessions/`, so the uuid is matched as a filename
    SUFFIX (`_<uuid>.jsonl`) there. The tree is `$PI_CODING_AGENT_SESSION_DIR`
    when pi was given that, else `$PI_CODING_AGENT_DIR/sessions`, else
    `~/.pi/agent/sessions` (pi's own resolution, read from the installed
    package rather than guessed). A controller's `pi --mode json` run
    streams live elsewhere (the controller's own run directory) and are
    never discovered here -- pass their path.
  - **Reasonix session id** -- a timestamp/model filename stem such as
    `20260724-001821.579557040-deepseek-v4-flash`, or a `sa_...` subagent
    filename stem. Reasonix keeps primary files directly under
    `~/.reasonix/projects/<escaped-cwd>/sessions/` and subagents under its
    `sessions/subagents/` directory; the exact filename is matched across
    all escaped-cwd project directories.

Resolution rules, deliberately strict:

  - a ref that already EXISTS as a path is returned unchanged (so every
    call site can route its positional through here unconditionally);
  - exactly one match resolves transparently;
  - zero matches raise LocateError -- never a guess, never a "closest"
    match;
  - more than one match raises LocateError listing every candidate, so the
    caller can re-run with the full path they actually meant. Silently
    picking (newest, first found, ...) is exactly the failure mode that
    makes a resume land in the wrong session.

Codex homes are namespaces. The default is ``~/.codex``; ``CODEX_HOME`` can
point Codex at another home, and this resolver also checks sibling
``~/.codex*`` homes so a UUID copied between local profiles cannot silently
select whichever profile happens to be the default. Every matching rollout
is a candidate, and more than one candidate is an error. A full path remains
the disambiguation mechanism.

Claude Code's project directories are keyed by an escaped form of the cwd
the session ran in (`/workspaces/vbpub` -> `-workspaces-vbpub`), so the
directory matching the CURRENT cwd is searched first. That ordering is a
speed optimization only: correctness comes from the full scan, which is
always performed so a preferred hit cannot hide another Claude Code or Codex
match. The full scan also covers any cwd whose escaping this module gets
wrong (the rule below -- `/` and `.` both to `-` -- is a best-effort mirror of
Claude Code's own, checked against all 26 real project dirs on this machine,
but it is the harness's rule, not ours, and it is free to change).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .contracts import Client, FamilyStatus, IssueCode, IssueDisposition


class LocateError(Exception):
    """A bare ref was absent, ambiguous, or could not be resolved."""


@dataclass
class SessionRef:
    """A located session: the path an adapter reads, plus -- for opencode
    only -- which session inside that store was meant. `session_id` is None
    for the file-per-session harnesses (Claude Code, Codex), where the path
    alone identifies the session; callers pass it straight through to
    extract()'s own `session_id` parameter (cli.py's --opencode-session).
    """

    path: Path
    session_id: str | None = None


@dataclass(frozen=True)
class FamilyIssue:
    """One named gap in the evidence collected for a session family."""

    code: IssueCode
    path: Path
    detail: str
    disposition: IssueDisposition
    client: Client | None = None


@dataclass(frozen=True)
class FamilyMember:
    """A transcript in one resolved parent/child family."""

    client: str
    session_id: str
    path: Path
    role: Literal["primary", "subagent", "session"]
    parent_id: str | None = None
    subagent_id: str | None = None
    spawn_depth: int | None = None
    agent_type: str | None = None
    description: str | None = None
    cwd: str | None = None


@dataclass(frozen=True)
class SessionFamily:
    """Typed transcript family with explicit metadata and completeness."""

    client: str
    root_session_id: str | None
    requested_path: Path
    primary: FamilyMember | None
    members: tuple[FamilyMember, ...]
    sidecars: tuple[Path, ...] = ()
    run_logs: tuple[Path, ...] = ()
    issues: tuple[FamilyIssue, ...] = ()

    @property
    def status(self) -> FamilyStatus:
        if any(issue.disposition == IssueDisposition.INDETERMINATE for issue in self.issues):
            return FamilyStatus.INDETERMINATE
        return FamilyStatus.PARTIAL if self.issues else FamilyStatus.COMPLETE


@dataclass(frozen=True)
class ProjectScope:
    """Families with at least one member whose source metadata names a project.

    The selected unit is the whole family. A parent or sibling can therefore
    have a different recorded cwd from the member that matched the project;
    consumers retain each member's own provenance when reporting its records.
    """

    project_dir: Path
    families: tuple[SessionFamily, ...]
    issues: tuple[FamilyIssue, ...] = ()

    @property
    def status(self) -> FamilyStatus:
        dispositions = [issue.disposition for issue in self.issues]
        dispositions.extend(issue.disposition for family in self.families for issue in family.issues)
        if IssueDisposition.INDETERMINATE in dispositions:
            return FamilyStatus.INDETERMINATE
        return FamilyStatus.PARTIAL if dispositions else FamilyStatus.COMPLETE


def _family_issue_client(issue: FamilyIssue) -> str:
    """Return the affected client for project-scope diagnostics."""
    if issue.client:
        return issue.client
    for client in ("claude", "codex", "opencode", "pi", "reasonix", "controller"):
        if client in issue.code:
            return client
    return "unknown"


_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)
# See the module docstring: real Claude Code sub-agent agentIds are 17 hex
# chars, not uuids (1117/1117 files on this machine).
_SUBAGENT_ID_RE = re.compile(r"^[0-9a-f]{17}$", re.IGNORECASE)
# Case-SENSITIVE on purpose: the suffix is base62 in real data, so an id's
# own case is meaningful and must be passed through to the DB lookup
# verbatim (see the module docstring's real-data note).
_OPENCODE_SESSION_RE = re.compile(r"^ses_[0-9A-Za-z]+$")
_REASONIX_SESSION_RE = re.compile(
    r"^(?:\d{8}-\d{6}(?:\.\d+)?-[A-Za-z0-9][A-Za-z0-9._-]*|sa_[A-Za-z0-9_]+)$"
)


def _claude_projects_root() -> Path:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    home = Path(configured).expanduser() if configured else Path.home() / ".claude"
    return home / "projects"


def _codex_sessions_root() -> Path:
    configured = os.environ.get("CODEX_HOME")
    home = Path(configured).expanduser() if configured else Path.home() / ".codex"
    return home / "sessions"


def _codex_sessions_roots() -> list[Path]:
    """Return every locally discoverable Codex session namespace.

    ``CODEX_HOME`` is the active Codex home, while ``~/.codex`` is the
    default home. Both remain relevant to a bare UUID lookup: the same UUID
    can exist in two profiles, and choosing one would violate the resolver's
    strict exactly-one-match contract. Sibling hidden directories named
    ``.codex*`` cover locally named profiles such as ``.codex2`` when the
    lookup itself is launched without the one-shot ``CODEX_HOME=...``
    assignment that created the session.

    The public test seam is ``_codex_sessions_root``; retain it as the first
    root so callers and older tests that replace that function continue to
    exercise the same scan.
    """
    roots: list[Path] = []
    seen_paths: set[Path] = set()
    seen_directories: set[tuple[int, int]] = set()

    def add(root: Path) -> None:
        if root in seen_paths:
            return
        seen_paths.add(root)
        try:
            metadata = root.stat()
        except FileNotFoundError:
            # Keep missing configured roots in the result; the scanner treats
            # an absent profile as a genuine negative.
            roots.append(root)
            return
        except OSError as exc:
            raise _scan_indeterminate(root, "inspect", exc) from exc
        identity = (metadata.st_dev, metadata.st_ino)
        if identity in seen_directories:
            return
        seen_directories.add(identity)
        roots.append(root)

    add(_codex_sessions_root())
    add(Path.home() / ".codex" / "sessions")

    # Do not use Path.glob here: on Python versions where directory
    # enumeration errors are softened by glob, an inaccessible profile could
    # disappear from the ambiguity check and make a wrong answer look valid.
    for candidate in _scan_directory(Path.home(), missing_ok=True):
        candidate_mode = _entry_mode_if_present(candidate)
        if (candidate_mode is not None and candidate.name.startswith(".codex")
                and stat.S_ISDIR(candidate_mode)):
            add(candidate / "sessions")
    return roots


def _pi_sessions_roots() -> list[Path]:
    """pi's session store, resolved the way pi itself resolves it.

    pi reads ``PI_CODING_AGENT_SESSION_DIR`` first, then
    ``PI_CODING_AGENT_DIR`` + ``sessions``, then ``~/.pi/agent/sessions``
    (verified against the installed package's ``config.js``/
    ``main.js``). All three are checked so a session recorded before an
    environment override still resolves; a genuinely absent root is a
    negative, not an error.
    """
    roots: list[Path] = []
    configured = os.environ.get("PI_CODING_AGENT_SESSION_DIR")
    if configured:
        roots.append(Path(configured).expanduser())
    agent_dir = os.environ.get("PI_CODING_AGENT_DIR")
    if agent_dir:
        roots.append(Path(agent_dir).expanduser() / "sessions")
    roots.append(Path.home() / ".pi" / "agent" / "sessions")
    return _unique_physical_paths(roots) if roots else roots


def _pi_matches(ref: str) -> list[Path]:
    """pi session files whose name ends ``_<uuid>.jsonl``.

    One directory level is enough for pi's own layout
    (``sessions/<encoded-cwd>/<file>.jsonl``), but the walk is recursive
    because that is the harness's layout, not a promise: a nested
    subdirectory pi starts writing must not silently become invisible.
    """
    suffix = f"_{ref.lower()}.jsonl"
    matches: list[Path] = []
    visited: set[tuple[int, int]] = set()
    seen_files: set[tuple[int, int]] = set()

    def visit(directory: Path) -> None:
        try:
            metadata = directory.stat()
        except FileNotFoundError:
            return
        except OSError as exc:
            raise _scan_indeterminate(directory, "inspect", exc) from exc
        if not stat.S_ISDIR(metadata.st_mode):
            return
        identity = (metadata.st_dev, metadata.st_ino)
        if identity in visited:
            return
        visited.add(identity)
        for path in _scan_directory(directory, missing_ok=True):
            mode = _entry_mode_if_present(path)
            if mode is None:
                continue
            if stat.S_ISDIR(mode):
                visit(path)
            elif stat.S_ISREG(mode) and path.name.lower().endswith(suffix):
                try:
                    file_stat = path.stat()
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    raise _scan_indeterminate(path, "inspect", exc) from exc
                file_identity = (file_stat.st_dev, file_stat.st_ino)
                if file_identity not in seen_files:
                    seen_files.add(file_identity)
                    matches.append(path)

    for root in _pi_sessions_roots():
        visit(root)
    return sorted(_unique_physical_paths(matches, missing_ok=True))


def _reasonix_projects_root() -> Path:
    return Path.home() / ".reasonix" / "projects"


def _opencode_db_candidates() -> list[Path]:
    """The configured OPENCODE_DB, XDG override, and canonical default store.
    Fixed, short list: opencode's storage is one machine-wide DB, so there
    is no tree to walk here."""
    candidates: list[Path] = []

    def add(candidate: Path) -> None:
        if candidate not in candidates:
            candidates.append(candidate)

    configured_db = os.environ.get("OPENCODE_DB")
    if configured_db:
        add(Path(configured_db).expanduser())
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        add(Path(xdg) / "opencode" / "opencode.db")
    default = Path.home() / ".local" / "share" / "opencode" / "opencode.db"
    add(default)
    return candidates


def escape_cwd(cwd: Path) -> str:
    """Claude Code's own project-directory naming for a cwd -- see the
    module docstring on why a wrong answer here costs speed, not
    correctness."""
    return str(cwd).replace("/", "-").replace(".", "-")


def _scan_indeterminate(path: Path, operation: str, exc: OSError) -> LocateError:
    return LocateError(
        f"session lookup is indeterminate; could not {operation} {path}: "
        f"{type(exc).__name__}: {exc}"
    )


def _scan_directory(path: Path, *, missing_ok: bool = False) -> list[Path]:
    """List one directory without hiding traversal or metadata failures.

    ``Path.glob`` can turn an unreadable directory into an empty iterator on
    newer Python versions. An empty result is a valid negative only when the
    directory is absent (or genuinely empty); a failed scan must refuse to
    resolve a session from a partial view.
    """
    try:
        path_stat = path.stat()
    except FileNotFoundError as exc:
        if missing_ok:
            return []
        raise _scan_indeterminate(path, "inspect", exc) from exc
    except OSError as exc:
        raise _scan_indeterminate(path, "inspect", exc) from exc
    if not stat.S_ISDIR(path_stat.st_mode):
        return []

    try:
        return sorted(path.iterdir())
    except FileNotFoundError as exc:
        if missing_ok:
            return []
        raise _scan_indeterminate(path, "scan", exc) from exc
    except OSError as exc:
        raise _scan_indeterminate(path, "scan", exc) from exc


def _entry_mode_if_present(path: Path) -> int | None:
    """Inspect a listed candidate, skipping entries that vanished or dangle.

    Filesystem listings are snapshots. A stale alias or entry removed between
    enumeration and inspection is no longer a candidate; other inspection
    failures still refuse the lookup.
    """
    try:
        return path.stat().st_mode
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise _scan_indeterminate(path, "inspect", exc) from exc


def _unique_physical_paths(
    paths: list[Path], *, missing_ok: bool = False
) -> list[Path]:
    """Collapse lexical aliases, preserving first-seen order.

    Missing paths are retained by default so callers can report the roots they
    searched. Candidate discovery passes ``missing_ok=True`` because a match
    can disappear between enumeration and de-duplication.
    """
    seen: set[tuple[int, int] | Path] = set()
    unique: list[Path] = []
    for path in paths:
        try:
            metadata = path.stat()
        except FileNotFoundError:
            if missing_ok:
                continue
            key: tuple[int, int] | Path = path
        except OSError as exc:
            raise _scan_indeterminate(path, "inspect", exc) from exc
        else:
            key = (metadata.st_dev, metadata.st_ino)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def _claude_matches_in(project_dir: Path, ref: str) -> list[Path]:
    """Both file layouts one Claude Code project directory can hold a
    session under: `<uuid>.jsonl` for the interactive session itself, and
    `<uuid>/subagents/agent-<agentId>.jsonl` for each dispatched sub-agent
    (the verified layout adapters/claude_code.py's own docstring documents).
    """
    wanted = ref.lower()
    matches: list[Path] = []
    for path in _scan_directory(project_dir, missing_ok=True):
        mode = _entry_mode_if_present(path)
        if mode is None:
            continue
        if stat.S_ISREG(mode) and path.name.endswith(".jsonl"):
            if path.stem.lower() == wanted:
                matches.append(path)
            continue
        if not stat.S_ISDIR(mode):
            continue
        subagents = path / "subagents"
        for nested_path in _scan_directory(subagents, missing_ok=True):
            if not (
                nested_path.name.startswith("agent-")
                and nested_path.name.endswith(".jsonl")
                and nested_path.stem.lower() == f"agent-{wanted}"
            ):
                continue
            nested_mode = _entry_mode_if_present(nested_path)
            if (
                nested_mode is not None
                and stat.S_ISREG(nested_mode)
            ):
                matches.append(nested_path)
    return _unique_physical_paths(matches, missing_ok=True)


def _codex_matches(ref: str) -> list[Path]:
    suffix = f"-{ref.lower()}"
    matches: list[Path] = []
    visited_directories: set[tuple[int, int]] = set()
    seen_files: set[tuple[int, int]] = set()

    def visit(directory: Path) -> None:
        try:
            directory_stat = directory.stat()
        except FileNotFoundError:
            return
        except OSError as exc:
            raise _scan_indeterminate(directory, "inspect", exc) from exc
        if not stat.S_ISDIR(directory_stat.st_mode):
            return
        directory_identity = (directory_stat.st_dev, directory_stat.st_ino)
        if directory_identity in visited_directories:
            return
        visited_directories.add(directory_identity)
        for path in _scan_directory(directory, missing_ok=True):
            mode = _entry_mode_if_present(path)
            if mode is None:
                continue
            if stat.S_ISDIR(mode):
                visit(path)
            elif (
                stat.S_ISREG(mode)
                and path.name.startswith("rollout-")
                and path.name.endswith(".jsonl")
                and path.stem.lower().endswith(suffix)
            ):
                try:
                    file_stat = path.stat()
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    raise _scan_indeterminate(path, "inspect", exc) from exc
                file_identity = (file_stat.st_dev, file_stat.st_ino)
                if file_identity not in seen_files:
                    seen_files.add(file_identity)
                    matches.append(path)

    for root in _codex_sessions_roots():
        visit(root)
    return sorted(_unique_physical_paths(matches, missing_ok=True))


def _reasonix_matches(ref: str) -> list[Path]:
    """Find an exact primary or subagent Reasonix filename.

    The events companion suffix is intentionally not a candidate: matching
    only ``<id>.jsonl`` keeps replace-snapshot logs out of extraction even
    when a companion exists beside the primary file.
    """
    root = _reasonix_projects_root()
    matches: list[Path] = []
    wanted_name = f"{ref}.jsonl"

    for project_dir in _scan_directory(root, missing_ok=True):
        project_mode = _entry_mode_if_present(project_dir)
        if project_mode is None or not stat.S_ISDIR(project_mode):
            continue
        sessions = project_dir / "sessions"
        for session_path in _scan_directory(sessions, missing_ok=True):
            mode = _entry_mode_if_present(session_path)
            if mode is None:
                continue
            if stat.S_ISREG(mode) and session_path.name == wanted_name:
                matches.append(session_path)
                continue
            if not stat.S_ISDIR(mode) or session_path.name != "subagents":
                continue
            for subagent_path in _scan_directory(session_path, missing_ok=True):
                subagent_mode = _entry_mode_if_present(subagent_path)
                if (subagent_mode is not None and stat.S_ISREG(subagent_mode)
                        and subagent_path.name == wanted_name):
                    matches.append(subagent_path)
    return sorted(_unique_physical_paths(matches, missing_ok=True))


def _opencode_matches(ref: str) -> list[Path]:
    from .adapters import opencode as opencode_adapter

    found: list[Path] = []
    failures: list[str] = []
    seen_stores: set[tuple[int, int]] = set()
    for db in _opencode_db_candidates():
        try:
            db_stat = db.stat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            failures.append(f"{db}: path lookup failed: {type(exc).__name__}: {exc}")
            continue
        if not stat.S_ISREG(db_stat.st_mode):
            continue
        identity = (db_stat.st_dev, db_stat.st_ino)
        if identity in seen_stores:
            continue
        seen_stores.add(identity)

        try:
            sniffed = opencode_adapter.sniff(db)
        except Exception as exc:  # census: process-boundary translation (nyxloom-P112)
            failures.append(f"{db}: sniff failed: {type(exc).__name__}: {exc}")
            continue

        if not sniffed:
            # opencode.sniff() deliberately exposes a boolean API and handles
            # its own SQLite errors as False. Re-open the candidate just
            # enough to tell a readable, non-opencode SQLite database (a
            # genuine negative) from a failed sniff (indeterminate).
            probe_error = _sqlite_read_probe_error(db)
            if probe_error is not None:
                failures.append(f"{db}: sniff failed: {probe_error}")
            continue

        try:
            conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        except Exception as exc:  # census: process-boundary translation (nyxloom-P112)
            failures.append(f"{db}: query failed: {type(exc).__name__}: {exc}")
            continue

        try:
            row = conn.execute("SELECT 1 FROM session WHERE id = ?", (ref,)).fetchone()
        except Exception as exc:  # census: process-boundary translation (nyxloom-P112)
            failures.append(f"{db}: query failed: {type(exc).__name__}: {exc}")
            continue
        finally:
            try:
                conn.close()
            except Exception as exc:  # census: process-boundary translation (nyxloom-P112)
                failures.append(f"{db}: query cleanup failed: {type(exc).__name__}: {exc}")
        if row is not None:
            found.append(db)

    if failures:
        details = "\n".join(f"  {failure}" for failure in failures)
        raise LocateError(
            f"opencode lookup for session {ref!r} is indeterminate; a known store "
            f"could not be inspected:\n{details}"
        )
    return _unique_physical_paths(found, missing_ok=True)


def _sqlite_read_probe_error(db: Path) -> str | None:
    """Return a sniff failure, or None when ``db`` is a genuine negative.

    ``opencode.sniff`` returns False for both a readable database with the
    wrong schema and SQLite/open failures. The former is a genuine negative;
    the latter is indeterminate and must not become a "session not found"
    answer. This small probe separates those two outcomes without changing
    the adapter's public sniff contract.
    """
    conn: sqlite3.Connection | None = None
    failure: str | None = None
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if {"session", "message", "part"}.issubset(tables):
            failure = "sniff returned False for a database with the expected opencode tables"
    except Exception as exc:  # census: process-boundary translation (nyxloom-P112)
        failure = f"{type(exc).__name__}: {exc}"
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception as exc:  # census: process-boundary translation (nyxloom-P112)
                failure = f"{type(exc).__name__}: {exc}"
    return failure


def _ambiguous(ref: str, candidates: list[str]) -> LocateError:
    listing = "\n".join(f"  {c}" for c in candidates)
    return LocateError(
        f"session ref {ref!r} matches {len(candidates)} sessions -- pass the full "
        f"path (or --opencode-session) for the one you mean:\n{listing}"
    )


def resolve_session_ref(ref: str, cwd: Path | None = None) -> SessionRef:
    """Resolve a SESSION_LOG positional that may be a path OR a bare
    session id. See the module docstring for the recognized shapes and the
    0/1/>1 rules. Raises LocateError for anything that neither exists as a
    path nor resolves to exactly one session."""
    path = Path(ref).expanduser()
    if path.exists():
        return SessionRef(path=path)

    if _OPENCODE_SESSION_RE.match(ref):
        dbs = _opencode_matches(ref)
        if len(dbs) == 1:
            return SessionRef(path=dbs[0], session_id=ref)
        if not dbs:
            searched = ", ".join(str(p) for p in _opencode_db_candidates())
            raise LocateError(
                f"opencode session {ref!r} not found in any known store (searched: "
                f"{searched}) -- pass the store's path plus --opencode-session if it "
                f"lives somewhere else"
            )
        raise _ambiguous(ref, [f"{db} --opencode-session {ref}" for db in dbs])

    if _REASONIX_SESSION_RE.match(ref):
        candidates = _unique_physical_paths(
            _reasonix_matches(ref), missing_ok=True
        )
        if len(candidates) == 1:
            return SessionRef(path=candidates[0])
        if not candidates:
            raise LocateError(
                f"Reasonix session {ref!r} not found under {_reasonix_projects_root()} "
                f"-- pass the primary session file's full path, or see "
                f"`nyxloom extract-sessions <directory>` to list what exists"
            )
        raise _ambiguous(ref, [str(c) for c in candidates])

    if _UUID_RE.match(ref) or _SUBAGENT_ID_RE.match(ref):
        projects_root = _claude_projects_root()
        candidates: list[Path] = []
        project_dirs: list[Path] = []
        for project_dir in _scan_directory(projects_root, missing_ok=True):
            project_mode = _entry_mode_if_present(project_dir)
            if project_mode is not None and stat.S_ISDIR(project_mode):
                project_dirs.append(project_dir)
        preferred = projects_root / escape_cwd(cwd or Path.cwd())
        ordered_project_dirs = []
        if preferred in project_dirs:
            ordered_project_dirs.append(preferred)
        ordered_project_dirs.extend(
            project_dir for project_dir in project_dirs if project_dir != preferred
        )
        for project_dir in ordered_project_dirs:
            candidates += _claude_matches_in(project_dir, ref)
        if _UUID_RE.match(ref):
            candidates += _codex_matches(ref)
            candidates += _pi_matches(ref)

        unique = _unique_physical_paths(candidates, missing_ok=True)
        if len(unique) == 1:
            return SessionRef(path=unique[0])
        if not unique:
            codex_roots = ", ".join(str(root) for root in _codex_sessions_roots())
            pi_roots = ", ".join(str(root) for root in _pi_sessions_roots())
            raise LocateError(
                f"session {ref!r} not found under {projects_root}, {codex_roots} or "
                f"pi's {pi_roots} -- pass the session log's full path, or see "
                f"`nyxloom extract-sessions <directory>` to list what exists"
            )
        raise _ambiguous(ref, [str(c) for c in unique])

    raise LocateError(
        f"{ref!r} is neither an existing path nor a recognized session id "
        f"(a Claude Code/Codex/pi uuid, a 17-hex-char Claude Code sub-agent agentId, "
        f"a Reasonix timestamp/model or `sa_...` sub-agent id, or an opencode "
        f"`ses_...` id)"
    )


def resolve_session_family(
    ref: str, cwd: Path | None = None, *, session_id: str | None = None,
    client: str | None = None,
) -> SessionFamily:
    """Resolve one path or bare id to its complete discoverable family.

    Claude's file-per-agent layout is read here with strict sidecar handling;
    the other adapters provide their declared family members through
    ``extract-sessions`` discovery.  A malformed or missing sidecar is a
    named partial family; an unreadable sidecar or directory makes the family
    indeterminate.  No metadata values are inferred from filenames except the
    stable transcript ids needed to identify the files themselves.
    """
    target = (
        _resolve_session_ref_for_client(ref, client, cwd)
        if client is not None else resolve_session_ref(ref, cwd)
    )
    if session_id is not None and target.session_id is None:
        target.session_id = session_id
    path = target.path.expanduser()
    if not path.is_file():
        raise LocateError(
            f"session family requires a transcript file or an adapter session id; "
            f"{path} is not a file"
        )
    try:
        from .adapters import detect

        adapter = detect(path)
    except (OSError, ValueError) as exc:
        raise LocateError(f"cannot detect session family for {path}: {exc}") from exc

    if adapter.name == "claude-code":
        return _claude_session_family(path)
    return _adapter_session_family(target, adapter.name)


def _resolve_session_ref_for_client(
    ref: str, client: str, cwd: Path | None,
) -> SessionRef:
    """Resolve an exported client-scoped ID without cross-client ambiguity."""
    explicit = Path(ref).expanduser()
    if explicit.exists():
        target = SessionRef(explicit)
    elif client == "claude":
        root = _claude_projects_root()
        project_dirs = [
            path for path in _scan_directory(root, missing_ok=True)
            if (mode := _entry_mode_if_present(path)) is not None and stat.S_ISDIR(mode)
        ]
        preferred = root / escape_cwd(cwd or Path.cwd())
        ordered = ([preferred] if preferred in project_dirs else []) + [
            path for path in project_dirs if path != preferred
        ]
        paths = _unique_physical_paths(
            [path for project in ordered for path in _claude_matches_in(project, ref)],
            missing_ok=True,
        )
        target = SessionRef(paths[0]) if len(paths) == 1 else None
        if target is None:
            raise LocateError(
                f"Claude session {ref!r} resolved to {len(paths)} transcripts; "
                "pass its exact transcript path"
            )
    elif client == "codex":
        paths = _unique_physical_paths(_codex_matches(ref), missing_ok=True)
        if len(paths) != 1:
            raise LocateError(
                f"Codex session {ref!r} resolved to {len(paths)} transcripts; "
                "pass its exact transcript path"
            )
        target = SessionRef(paths[0])
    elif client == "pi":
        paths = _unique_physical_paths(_pi_matches(ref), missing_ok=True)
        if len(paths) != 1:
            raise LocateError(
                f"Pi session {ref!r} resolved to {len(paths)} transcripts; "
                "pass its exact transcript path"
            )
        target = SessionRef(paths[0])
    elif client == "opencode":
        stores = _opencode_matches(ref)
        if len(stores) != 1:
            raise LocateError(
                f"OpenCode session {ref!r} resolved to {len(stores)} databases; "
                "pass its database path and session id"
            )
        target = SessionRef(stores[0], ref)
    else:
        raise LocateError(f"client-scoped session lookup is unsupported for {client!r}")
    expected = {
        "claude": "claude-code", "codex": "codex", "pi": "pi", "opencode": "opencode",
    }[client]
    from .adapters import detect

    try:
        detected = detect(target.path).name
    except (OSError, ValueError) as exc:
        raise LocateError(f"could not detect {client} session {target.path}: {exc}") from exc
    if detected != expected:
        raise LocateError(
            f"{client} session {ref!r} resolved to {detected!r} source {target.path}"
        )
    return target


def resolve_project_families(
    project_dir: str | Path,
    *,
    clients: tuple[str, ...] = ("claude", "codex", "opencode", "pi"),
) -> ProjectScope:
    """Find complete source families whose recorded cwd resolves to project_dir.

    Claude's escaped project directory is only a traversal location. A family
    is selected only by source metadata in its transcript; the escaped name is
    used solely to report a missing-metadata candidate that cannot be matched
    safely. Codex roots are walked once, and the other clients expose their
    source metadata during their ordinary session discovery.
    """
    requested = Path(project_dir).expanduser()
    try:
        identity = requested.resolve(strict=True)
    except FileNotFoundError as exc:
        raise LocateError(f"project directory does not exist: {requested}") from exc
    except (OSError, RuntimeError) as exc:
        raise _scan_indeterminate(requested, "resolve project", exc) from exc
    if not identity.is_dir():
        raise LocateError(f"project scope must be a directory: {identity}")
    supported = {"claude", "codex", "opencode", "pi"}
    unknown = [client for client in clients if client not in supported]
    if unknown:
        raise LocateError(
            f"unknown project session client {unknown[0]!r}; expected: "
            + ", ".join(sorted(supported))
        )

    families: list[SessionFamily] = []
    issues: list[FamilyIssue] = []
    if "claude" in clients:
        _project_claude_families(identity, families, issues)
    if "codex" in clients:
        _project_codex_families(identity, families, issues)
    if "opencode" in clients:
        _project_opencode_families(identity, families, issues)
    if "pi" in clients:
        _project_pi_families(identity, families, issues)
    families.sort(key=lambda family: (
        family.client, family.root_session_id or "", str(family.requested_path),
    ))
    issues.sort(key=lambda issue: (str(issue.path), issue.code, issue.detail))
    return ProjectScope(identity, tuple(families), tuple(issues))


def _cwd_matches(raw: str | None, project: Path) -> bool:
    if not isinstance(raw, str) or not raw.strip():
        return False
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        return False
    try:
        return candidate.resolve(strict=False) == project
    except (OSError, RuntimeError):
        return False


def _project_families_from_nodes(
    client: str,
    nodes: list[object],
    requested_path: Path,
) -> list[SessionFamily]:
    """Build deterministic parent families from adapter-declared SessionNodes."""
    by_id = {str(node.id): node for node in nodes if isinstance(getattr(node, "id", None), str)}
    children: dict[str, list[str]] = {}
    for session_id, node in by_id.items():
        parent_id = getattr(node, "parent_id", None)
        if isinstance(parent_id, str) and parent_id in by_id:
            children.setdefault(parent_id, []).append(session_id)
    for members in children.values():
        members.sort()

    roots: dict[str, str] = {}
    issues_by_root: dict[str, list[FamilyIssue]] = {}
    for session_id in sorted(by_id):
        current = session_id
        chain: set[str] = set()
        while True:
            if current in chain:
                roots[session_id] = session_id
                issues_by_root.setdefault(session_id, []).append(FamilyIssue(
                    IssueCode.PARENT_CYCLE, requested_path,
                    f"{client} parent links contain a cycle at {current!r}",
                    IssueDisposition.INDETERMINATE, client,
                ))
                break
            chain.add(current)
            parent_id = getattr(by_id[current], "parent_id", None)
            if not isinstance(parent_id, str) or not parent_id:
                roots[session_id] = current
                break
            if parent_id not in by_id:
                roots[session_id] = current
                issues_by_root.setdefault(current, []).append(FamilyIssue(
                    IssueCode.MISSING_PARENT, Path(getattr(by_id[current], "path", requested_path)),
                    f"parent session {parent_id!r} is not present in the discovered store",
                    IssueDisposition.PARTIAL, client,
                ))
                break
            current = parent_id

    grouped: dict[str, list[str]] = {}
    for session_id, root_id in roots.items():
        grouped.setdefault(root_id, []).append(session_id)

    families: list[SessionFamily] = []
    for root_id, session_ids in sorted(grouped.items()):
        member_nodes = [by_id[session_id] for session_id in sorted(session_ids)]
        members = tuple(FamilyMember(
            client=client,
            session_id=str(node.id),
            path=Path(str(node.path)).resolve(strict=False),
            role="primary" if str(node.id) == root_id else "subagent",
            parent_id=getattr(node, "parent_id", None),
            spawn_depth=getattr(node, "depth", None),
            description=getattr(node, "label", None),
            cwd=getattr(node, "cwd", None),
        ) for node in member_nodes)
        root_member = next((member for member in members if member.session_id == root_id), None)
        families.append(SessionFamily(
            client=client,
            root_session_id=root_id,
            requested_path=requested_path,
            primary=root_member,
            members=members,
            issues=tuple(issues_by_root.get(root_id, ())),
        ))
    return families


def _select_project_families(
    project: Path,
    discovered: list[SessionFamily],
    families: list[SessionFamily],
    issues: list[FamilyIssue],
) -> None:
    for family in discovered:
        matching = [member for member in family.members if _cwd_matches(member.cwd, project)]
        if not matching:
            continue
        missing = [member for member in family.members if not member.cwd]
        if missing:
            extra = tuple(FamilyIssue(
                IssueCode.MISSING_MEMBER_CWD, member.path,
                f"{member.client} session {member.session_id!r} has no source-declared cwd; "
                "project membership for this family member is unresolved",
                IssueDisposition.PARTIAL, member.client,
            ) for member in missing)
            family = SessionFamily(
                family.client, family.root_session_id, family.requested_path,
                family.primary, family.members, family.sidecars, family.run_logs,
                family.issues + extra,
            )
        issues.extend(family.issues)
        families.append(family)


def _project_claude_families(
    project: Path, families: list[SessionFamily], issues: list[FamilyIssue],
) -> None:
    from .adapters import claude_code

    root = _claude_projects_root()
    try:
        project_dirs = _scan_directory(root, missing_ok=True)
    except LocateError as exc:
        issues.append(FamilyIssue(IssueCode.UNREADABLE_CLAUDE_STORE, root, str(exc), IssueDisposition.INDETERMINATE))
        return
    escaped_target = escape_cwd(project)
    for project_store in project_dirs:
        try:
            mode = _entry_mode_if_present(project_store)
        except LocateError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_CLAUDE_STORE_ENTRY, project_store, str(exc), IssueDisposition.INDETERMINATE,
            ))
            continue
        if mode is None or not stat.S_ISDIR(mode):
            continue
        try:
            entries = _scan_directory(project_store, missing_ok=True)
        except LocateError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_CLAUDE_PROJECT_STORE, project_store, str(exc), IssueDisposition.INDETERMINATE,
            ))
            continue
        for candidate in entries:
            if candidate.suffix != ".jsonl":
                continue
            try:
                candidate_mode = _entry_mode_if_present(candidate)
                if candidate_mode is None or not stat.S_ISREG(candidate_mode):
                    continue
                metadata = claude_code.session_metadata(candidate)
                has_conversation = (
                    metadata is None and claude_code.has_conversation_records(candidate)
                )
            except (OSError, LocateError) as exc:
                issues.append(FamilyIssue(
                    IssueCode.UNREADABLE_CLAUDE_TRANSCRIPT, candidate,
                    f"could not inspect source metadata: {type(exc).__name__}: {exc}",
                    IssueDisposition.INDETERMINATE,
                ))
                continue
            if metadata is None:
                if project_store.name == escaped_target and has_conversation:
                    issues.append(FamilyIssue(
                        IssueCode.MISSING_PROJECT_METADATA, candidate,
                        "Claude transcript has no source-declared cwd; escaped directory "
                        "name alone is not enough to assign it to this project",
                        IssueDisposition.PARTIAL, Client.CLAUDE,
                    ))
                continue
            try:
                family = _claude_session_family(candidate)
            except LocateError as exc:
                issues.append(FamilyIssue(
                    IssueCode.INCOMPLETE_CLAUDE_FAMILY, candidate, str(exc), IssueDisposition.INDETERMINATE,
                ))
                continue
            _select_project_families(project, [family], families, issues)


def _codex_source_metadata(path: Path) -> dict[str, object] | None:
    """Read the source-declared first Codex session_meta without hiding errors."""
    first_payload: dict[str, object] | None = None
    supported = False
    try:
        with path.open("r", encoding="utf-8", errors="replace") as source:
            for index, line in enumerate(source):
                if index >= 10:
                    break
                if '"session_meta"' not in line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(record, dict) or record.get("type") != "session_meta":
                    continue
                payload = record.get("payload")
                if first_payload is None and isinstance(payload, dict):
                    first_payload = payload
                if isinstance(payload, dict) and "cli_version" in payload:
                    supported = True
                if first_payload is not None and supported:
                    break
    except OSError:
        raise
    return first_payload if supported else None


def _project_codex_families(
    project: Path, families: list[SessionFamily], issues: list[FamilyIssue],
) -> None:
    roots = _codex_sessions_roots()
    nodes = []
    seen_files: set[tuple[int, int]] = set()
    from .sessions import SessionNode

    for path in _walk_session_store_files(roots):
        if not path.name.startswith("rollout-") or not path.name.endswith(".jsonl"):
            continue
        try:
            metadata = _codex_source_metadata(path)
        except OSError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_CODEX_TRANSCRIPT, path,
                f"could not read source metadata: {type(exc).__name__}: {exc}",
                IssueDisposition.INDETERMINATE,
            ))
            continue
        if metadata is None:
            continue
        session_id = metadata.get("id")
        if not isinstance(session_id, str) or not session_id:
            issues.append(FamilyIssue(
                IssueCode.MISSING_SESSION_ID, path,
                "Codex session_meta has no stable session id", IssueDisposition.PARTIAL, Client.CODEX,
            ))
            continue
        try:
            identity_stat = path.stat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_CODEX_TRANSCRIPT, path,
                f"could not inspect transcript identity: {type(exc).__name__}: {exc}",
                IssueDisposition.INDETERMINATE,
            ))
            continue
        identity = (identity_stat.st_dev, identity_stat.st_ino)
        if identity in seen_files:
            continue
        seen_files.add(identity)
        raw_source = metadata.get("source")
        subagent = raw_source.get("subagent") if isinstance(raw_source, dict) else None
        spawn = subagent.get("thread_spawn") if isinstance(subagent, dict) else None
        spawn = spawn if isinstance(spawn, dict) else {}
        parent_id = metadata.get("forked_from_id") or spawn.get("parent_thread_id")
        depth = spawn.get("depth", 1) if metadata.get("thread_source") == "subagent" else 0
        nodes.append(SessionNode(
            id=session_id,
            parent_id=parent_id if isinstance(parent_id, str) else None,
            depth=depth if isinstance(depth, int) and not isinstance(depth, bool) else 0,
            label=(str(spawn.get("agent_nickname")) if spawn.get("agent_nickname") else "Codex session"),
            path=str(path),
            cwd=metadata.get("cwd") if isinstance(metadata.get("cwd"), str) else None,
        ))
    discovered = _project_families_from_nodes("codex", nodes, roots[0] if roots else project)
    _select_project_families(project, discovered, families, issues)


def _project_opencode_families(
    project: Path, families: list[SessionFamily], issues: list[FamilyIssue],
) -> None:
    from .adapters import opencode

    stores: list[Path] = []
    for candidate in _opencode_db_candidates():
        if candidate not in stores:
            stores.append(candidate)
    seen_stores: set[tuple[int, int]] = set()
    for store in stores:
        try:
            store_stat = store.stat()
            if not stat.S_ISREG(store_stat.st_mode):
                continue
            if not opencode.sniff(store):
                probe_error = _sqlite_read_probe_error(store)
                if probe_error is not None:
                    issues.append(FamilyIssue(
                        IssueCode.UNREADABLE_OPENCODE_STORE, store,
                        f"could not inspect database schema: {probe_error}",
                        IssueDisposition.INDETERMINATE, Client.OPENCODE,
                    ))
                continue
            resolved = store.resolve(strict=True)
            metadata = resolved.stat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_OPENCODE_STORE, store,
                f"could not inspect database: {type(exc).__name__}: {exc}",
                IssueDisposition.INDETERMINATE, Client.OPENCODE,
            ))
            continue
        identity = (metadata.st_dev, metadata.st_ino)
        if identity in seen_stores:
            continue
        seen_stores.add(identity)
        try:
            nodes = opencode.list_agents(resolved)
        except (OSError, ValueError, sqlite3.Error) as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_OPENCODE_STORE, resolved,
                f"could not list session metadata: {type(exc).__name__}: {exc}",
                IssueDisposition.INDETERMINATE, Client.OPENCODE,
            ))
            continue
        discovered = _project_families_from_nodes("opencode", nodes, resolved)
        _select_project_families(project, discovered, families, issues)


def _project_pi_families(
    project: Path, families: list[SessionFamily], issues: list[FamilyIssue],
) -> None:
    from .sessions import list_pi_session_headers_from_roots

    roots = _pi_sessions_roots()
    try:
        headers = list_pi_session_headers_from_roots(roots)
    except (OSError, ValueError) as exc:
        issues.append(FamilyIssue(
            IssueCode.UNREADABLE_PI_STORE, roots[0] if roots else project,
            f"could not list Pi session headers: {type(exc).__name__}: {exc}",
            IssueDisposition.INDETERMINATE,
        ))
        return
    found = []
    seen_families: set[tuple[str, str, tuple[int, int]]] = set()
    for header in headers:
        if not _cwd_matches(header.cwd, project):
            continue
        path = Path(header.path).resolve(strict=False)
        try:
            metadata = path.stat()
        except FileNotFoundError:
            issues.append(FamilyIssue(
                IssueCode.MISSING_PI_SESSION, path,
                f"Pi session {header.id!r} disappeared after its header was discovered",
                IssueDisposition.PARTIAL, Client.PI,
            ))
            continue
        except OSError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_PI_SESSION, path,
                f"could not inspect Pi session identity: {type(exc).__name__}: {exc}",
                IssueDisposition.INDETERMINATE, Client.PI,
            ))
            continue
        identity = ("pi", header.id, (metadata.st_dev, metadata.st_ino))
        if identity in seen_families:
            continue
        seen_families.add(identity)
        member = FamilyMember("pi", header.id, path, "session", cwd=header.cwd)
        found.append(SessionFamily("pi", header.id, path, member, (member,)))
    _select_project_families(project, found, families, issues)


def _walk_session_store_files(roots: list[Path]) -> list[Path]:
    """Walk selected session roots with explicit traversal failures and aliases."""
    files: list[Path] = []
    visited_directories: set[tuple[int, int]] = set()
    for root in roots:
        pending = [root]
        while pending:
            directory = pending.pop()
            try:
                metadata = directory.stat()
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise _scan_indeterminate(directory, "inspect", exc) from exc
            if not stat.S_ISDIR(metadata.st_mode):
                continue
            identity = (metadata.st_dev, metadata.st_ino)
            if identity in visited_directories:
                continue
            visited_directories.add(identity)
            entries = _scan_directory(directory, missing_ok=True)
            child_dirs: list[Path] = []
            for entry in entries:
                mode = _entry_mode_if_present(entry)
                if mode is None:
                    continue
                if stat.S_ISDIR(mode):
                    child_dirs.append(entry)
                elif stat.S_ISREG(mode):
                    files.append(entry)
            pending.extend(reversed(child_dirs))
    return files


def _claude_session_family(requested_path: Path) -> SessionFamily:
    from .adapters import claude_code

    try:
        requested = requested_path.resolve(strict=True)
    except FileNotFoundError as exc:
        raise LocateError(f"session family transcript disappeared: {requested_path}") from exc
    except (OSError, RuntimeError) as exc:
        raise _scan_indeterminate(requested_path, "resolve", exc) from exc

    is_child = requested.parent.name == "subagents" and requested.name.startswith("agent-")
    if is_child:
        subagents_dir = requested.parent
        session_dir = subagents_dir.parent
        root_id = session_dir.name
        root_path = session_dir.parent / f"{root_id}.jsonl"
    else:
        root_path = requested
        root_id = requested.stem
        session_dir = requested.parent / root_id
        subagents_dir = session_dir / "subagents"

    issues: list[FamilyIssue] = []
    members: list[FamilyMember] = []
    primary: FamilyMember | None = None
    root_metadata = None
    try:
        if root_path.is_file():
            root_metadata = claude_code.session_metadata(root_path)
    except OSError as exc:
        issues.append(FamilyIssue(
            IssueCode.UNREADABLE_PRIMARY, root_path,
            f"could not read parent transcript metadata: {type(exc).__name__}: {exc}",
            IssueDisposition.INDETERMINATE,
        ))
    if isinstance(root_metadata, dict):
        declared_root_id = root_metadata.get("session_id")
        if isinstance(declared_root_id, str) and declared_root_id:
            if declared_root_id != root_id:
                issues.append(FamilyIssue(
                    IssueCode.PRIMARY_IDENTITY_MISMATCH, root_path,
                    f"parent path names {root_id!r}, transcript declares {declared_root_id!r}",
                    IssueDisposition.PARTIAL,
                ))
            root_id = declared_root_id
            try:
                root_real = root_path.resolve(strict=True)
            except FileNotFoundError:
                root_real = None
                issues.append(FamilyIssue(
                    IssueCode.MISSING_PRIMARY, root_path,
                    "the parent transcript disappeared during family resolution",
                    IssueDisposition.PARTIAL,
                ))
            except (OSError, RuntimeError) as exc:
                root_real = None
                issues.append(FamilyIssue(
                    IssueCode.UNREADABLE_PRIMARY, root_path,
                    f"could not resolve parent transcript: {type(exc).__name__}: {exc}",
                    IssueDisposition.INDETERMINATE,
                ))
            if root_real is not None:
                root_cwd = root_metadata.get("cwd")
                primary = FamilyMember(
                    "claude", root_id, root_real, "primary",
                    cwd=root_cwd if isinstance(root_cwd, str) else None,
                )
                members.append(primary)
        else:
            issues.append(FamilyIssue(
                IssueCode.MISSING_PRIMARY_ID, root_path,
                "parent transcript does not declare a non-empty session id",
                IssueDisposition.PARTIAL,
            ))
    elif is_child and not any(issue.code == IssueCode.UNREADABLE_PRIMARY for issue in issues):
        issues.append(FamilyIssue(
            IssueCode.MISSING_PRIMARY, root_path,
            "the child transcript's parent session file is absent or not a Claude transcript",
            IssueDisposition.PARTIAL,
        ))
    elif not is_child and not any(issue.code == IssueCode.UNREADABLE_PRIMARY for issue in issues):
        # A caller explicitly supplied a Claude transcript that disappeared
        # after detection; retain a named issue instead of silently returning
        # an empty complete family.
        issues.append(FamilyIssue(
            IssueCode.UNREADABLE_PRIMARY, requested,
            "the requested transcript is no longer available as a Claude session",
            IssueDisposition.INDETERMINATE,
        ))

    try:
        entries = _scan_directory(subagents_dir, missing_ok=True)
    except LocateError as exc:
        entries = []
        issues.append(FamilyIssue(
            IssueCode.UNREADABLE_SUBAGENT_DIRECTORY, subagents_dir, str(exc), IssueDisposition.INDETERMINATE,
        ))

    transcripts_by_id: dict[str, list[Path]] = {}
    sidecars_by_id: dict[str, list[Path]] = {}
    transcript_paths: list[Path] = []
    sidecar_paths: list[Path] = []
    seen_transcripts: set[tuple[int, int]] = set()
    seen_sidecars: set[tuple[int, int]] = set()
    for entry in entries:
        if entry.name.startswith("agent-") and entry.name.endswith(".jsonl"):
            agent_id = entry.name[len("agent-"):-len(".jsonl")]
            bucket = transcripts_by_id
            paths = transcript_paths
            entry_kind = "transcript"
        elif entry.name.startswith("agent-") and entry.name.endswith(".meta.json"):
            agent_id = entry.name[len("agent-"):-len(".meta.json")]
            bucket = sidecars_by_id
            paths = sidecar_paths
            entry_kind = "sidecar"
        else:
            continue
        try:
            mode = _entry_mode_if_present(entry)
        except LocateError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_FAMILY_ENTRY, entry, str(exc), IssueDisposition.INDETERMINATE,
            ))
            continue
        if mode is None:
            issues.append(FamilyIssue(
                IssueCode.MISSING_FAMILY_ENTRY, entry,
                f"listed subagent {entry_kind} disappeared during family resolution",
                IssueDisposition.PARTIAL, Client.CLAUDE,
            ))
            continue
        if not stat.S_ISREG(mode):
            continue
        try:
            metadata = entry.stat()
        except FileNotFoundError:
            issues.append(FamilyIssue(
                IssueCode.MISSING_FAMILY_ENTRY, entry,
                f"listed subagent {entry_kind} disappeared during family resolution",
                IssueDisposition.PARTIAL, Client.CLAUDE,
            ))
            continue
        except OSError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_FAMILY_ENTRY, entry,
                f"could not inspect family entry: {type(exc).__name__}: {exc}",
                IssueDisposition.INDETERMINATE,
            ))
            continue
        identity = (metadata.st_dev, metadata.st_ino)
        seen_paths = seen_transcripts if paths is transcript_paths else seen_sidecars
        if identity in seen_paths:
            issues.append(FamilyIssue(
                IssueCode.DUPLICATE_FILE_ALIAS, entry,
                "this family entry aliases an earlier file with the same physical identity; counted once",
                IssueDisposition.PARTIAL,
            ))
            continue
        seen_paths.add(identity)
        bucket.setdefault(agent_id, []).append(entry)
        paths.append(entry)

    for agent_id, paths in sorted(transcripts_by_id.items()):
        if len(paths) > 1:
            issues.append(FamilyIssue(
                IssueCode.DUPLICATE_SUBAGENT_ID, paths[0],
                f"multiple transcript files claim the exact subagent id {agent_id!r}",
                IssueDisposition.PARTIAL,
            ))
        transcript = paths[0]
        try:
            transcript_metadata = claude_code.session_metadata(transcript)
        except OSError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_SUBAGENT_TRANSCRIPT, transcript,
                f"could not read transcript metadata: {type(exc).__name__}: {exc}",
                IssueDisposition.INDETERMINATE,
            ))
            continue
        if transcript_metadata is None:
            issues.append(FamilyIssue(
                IssueCode.INVALID_SUBAGENT_TRANSCRIPT, transcript,
                "the side-file is not a recognized Claude transcript",
                IssueDisposition.PARTIAL,
            ))
            continue
        paired = sidecars_by_id.get(agent_id, [])
        if not paired:
            issues.append(FamilyIssue(
                IssueCode.MISSING_SIDECAR, transcript,
                f"no exact agent-{agent_id}.meta.json sidecar exists",
                IssueDisposition.PARTIAL,
            ))
            metadata = None
        elif len(paired) > 1:
            issues.append(FamilyIssue(
                IssueCode.DUPLICATE_SIDECAR_ID, paired[0],
                f"multiple sidecars claim the exact subagent id {agent_id!r}",
                IssueDisposition.PARTIAL,
            ))
            metadata = None
        else:
            sidecar = paired[0]
            try:
                value = json.loads(sidecar.read_text(encoding="utf-8"))
            except OSError as exc:
                issues.append(FamilyIssue(
                    IssueCode.UNREADABLE_SIDECAR, sidecar,
                    f"could not read sidecar: {type(exc).__name__}: {exc}",
                    IssueDisposition.INDETERMINATE,
                ))
                metadata = None
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                issues.append(FamilyIssue(
                    IssueCode.MALFORMED_SIDECAR, sidecar,
                    f"sidecar is not valid UTF-8 JSON: {exc}", IssueDisposition.PARTIAL,
                ))
                metadata = None
            else:
                if not isinstance(value, dict):
                    issues.append(FamilyIssue(
                        IssueCode.MALFORMED_SIDECAR, sidecar,
                        "sidecar JSON must be an object", IssueDisposition.PARTIAL,
                    ))
                    metadata = None
                else:
                    metadata = value

        depth = metadata.get("spawnDepth") if metadata is not None else None
        if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
            depth = None
        agent_type = metadata.get("agentType") if metadata is not None else None
        description = metadata.get("description") if metadata is not None else None
        parent_agent_id = metadata.get("parentAgentId") if metadata is not None else None
        parent_id = parent_agent_id if isinstance(parent_agent_id, str) else None
        try:
            physical_transcript = transcript.resolve(strict=True)
        except FileNotFoundError:
            issues.append(FamilyIssue(
                IssueCode.MISSING_SUBAGENT_TRANSCRIPT, transcript,
                "the discovered subagent transcript disappeared during family resolution",
                IssueDisposition.PARTIAL, Client.CLAUDE,
            ))
            continue
        except (OSError, RuntimeError) as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_SUBAGENT_TRANSCRIPT, transcript,
                f"could not resolve transcript: {type(exc).__name__}: {exc}",
                IssueDisposition.INDETERMINATE,
            ))
            continue
        members.append(FamilyMember(
            "claude", agent_id, physical_transcript, "subagent",
            parent_id=parent_id, subagent_id=agent_id,
            spawn_depth=depth,
            agent_type=agent_type if isinstance(agent_type, str) else None,
            description=description if isinstance(description, str) else None,
            cwd=(
                transcript_metadata.get("cwd")
                if isinstance(transcript_metadata.get("cwd"), str) else None
            ),
        ))

    transcript_ids = set(transcripts_by_id)
    for agent_id, paths in sorted(sidecars_by_id.items()):
        if agent_id not in transcript_ids:
            issues.append(FamilyIssue(
                IssueCode.ORPHAN_SIDECAR, paths[0],
                f"sidecar has no exact agent-{agent_id}.jsonl transcript",
                IssueDisposition.PARTIAL,
            ))

    run_logs: list[Path] = []
    run_log_identities: set[tuple[int, int] | Path] = set()
    for member in members:
        try:
            references = claude_code.launch_run_references(member.path)
        except OSError as exc:
            issues.append(FamilyIssue(
                IssueCode.UNREADABLE_LAUNCH_TRANSCRIPT, member.path,
                f"could not inspect controller launch references: {type(exc).__name__}: {exc}",
                IssueDisposition.INDETERMINATE,
            ))
            continue
        for run_id, referenced_path in references:
            if not referenced_path.is_absolute():
                issues.append(FamilyIssue(
                    IssueCode.UNRESOLVED_RUN_PATH, member.path,
                    f"controller run {run_id!r} has no absolute source cwd; "
                    f"the derived path is {referenced_path}",
                    IssueDisposition.PARTIAL,
                ))
                continue
            run_path = referenced_path.resolve(strict=False)
            try:
                metadata = run_path.stat()
            except FileNotFoundError:
                identity: tuple[int, int] | Path = run_path
                issues.append(FamilyIssue(
                    IssueCode.MISSING_RUN_LOG, run_path,
                    f"controller launch {run_id!r} names a run log that is not present",
                    IssueDisposition.PARTIAL,
                ))
            except OSError as exc:
                issues.append(FamilyIssue(
                    IssueCode.UNREADABLE_RUN_LOG, run_path,
                    f"could not inspect controller run log: {type(exc).__name__}: {exc}",
                    IssueDisposition.INDETERMINATE,
                ))
                continue
            else:
                identity = (metadata.st_dev, metadata.st_ino)
            if identity not in run_log_identities:
                run_log_identities.add(identity)
                run_logs.append(run_path)

    if is_child and not any(member.path == requested for member in members):
        issues.append(FamilyIssue(
            IssueCode.UNLISTED_REQUESTED_SUBAGENT, requested,
            "the requested child could not be included in the resolved family",
            IssueDisposition.INDETERMINATE,
        ))
    return SessionFamily(
        client=Client.CLAUDE,
        root_session_id=root_id,
        requested_path=requested,
        primary=primary,
        members=tuple(members),
        sidecars=tuple(sorted(_unique_physical_paths(sidecar_paths, missing_ok=True))),
        run_logs=tuple(run_logs),
        issues=tuple(issues),
    )


def _adapter_session_family(target: SessionRef, client: str) -> SessionFamily:
    from .sessions import list_agents
    from .adapters import get_adapter, pi

    path = target.path.resolve(strict=False)
    target_id = target.session_id
    if client == "opencode" and target_id is None:
        raise LocateError(
            "an OpenCode database path names a store, not one session; pass a bare "
            "OpenCode session id or its --opencode-session value"
        )
    if client == "pi":
        try:
            header = pi.session_header(path, strict=True)
        except OSError as exc:
            raise LocateError(
                f"could not read Pi session identity from {path}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        if header is None or not isinstance(header.get("id"), str) or not header["id"]:
            raise LocateError(f"Pi session {path} has no valid native session id")
        target_id = header["id"]
    elif client == "reasonix" and target_id is None:
        target_id = path.stem
    if not hasattr(get_adapter(client), "list_agents"):
        member = FamilyMember(client, target_id or path.stem, path, "session")
        return SessionFamily(client, member.session_id, path, member, (member,))
    try:
        nodes = list_agents(target.path, fmt=client)
    except (OSError, ValueError) as exc:
        raise LocateError(f"could not resolve {client} session family for {path}: {exc}") from exc
    if not nodes:
        node_path = path
        member = FamilyMember(client, target_id or path.stem, node_path, "session")
        return SessionFamily(client, member.session_id, path, member, (member,))

    selected = next((node for node in nodes if (
        (target_id is not None and node.id == target_id)
        or (target_id is None and Path(node.path).resolve(strict=False) == path)
    )), None)
    if selected is None:
        # Some store adapters report the session's native id but one shared
        # database path. The explicit id still disambiguates that row.
        selected = next((node for node in nodes if target_id is not None and node.id == target_id), None)
    if selected is None:
        raise LocateError(
            f"{client} adapter did not return the selected session {target_id or path}"
        )

    by_id = {node.id: node for node in nodes}
    root = selected
    seen_ids: set[str] = set()
    cycle = False
    while root.parent_id is not None and root.parent_id in by_id and root.id not in seen_ids:
        seen_ids.add(root.id)
        root = by_id[root.parent_id]
    if root.id in seen_ids:
        cycle = True
        root = selected
    if client == "opencode":
        family_ids = {root.id}
        changed = True
        while changed:
            changed = False
            for node in nodes:
                if node.id not in family_ids and node.parent_id in family_ids:
                    family_ids.add(node.id)
                    changed = True
        family_nodes = [node for node in nodes if node.id in family_ids]
    else:
        # Claude and Codex adapters return the family for the selected file;
        # Pi and extraction-only adapters return a single flat session.
        family_nodes = nodes
    members: list[FamilyMember] = []
    seen_paths: set[tuple[int, int] | tuple[tuple[int, int], str] | Path] = set()
    for node in family_nodes:
        node_path = Path(node.path).resolve(strict=False)
        try:
            metadata = node_path.stat()
        except FileNotFoundError:
            physical: tuple[int, int] | Path = node_path
        except OSError as exc:
            raise LocateError(
                f"session lookup is indeterminate; could not inspect {node_path}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        else:
            physical = (metadata.st_dev, metadata.st_ino)
        identity = (physical, node.id) if client == "opencode" and isinstance(
            physical, tuple,
        ) else physical
        if identity in seen_paths:
            continue
        seen_paths.add(identity)
        role: Literal["primary", "subagent", "session"] = (
            "primary" if node.id == root.id else "subagent"
        ) if node.parent_id is not None or node.id == root.id else "session"
        members.append(FamilyMember(
            client=client,
            session_id=node.id,
            path=node_path,
            role=role,
            parent_id=node.parent_id,
            spawn_depth=node.depth,
            description=node.label,
            cwd=node.cwd,
        ))
    primary = next((member for member in members if member.session_id == root.id), None)
    issues: list[FamilyIssue] = []
    if selected.parent_id is not None and selected.parent_id not in by_id:
        issues.append(FamilyIssue(
            IssueCode.MISSING_PARENT, path, f"parent session {selected.parent_id!r} is not discoverable",
            IssueDisposition.PARTIAL,
        ))
    if cycle:
        issues.append(FamilyIssue(
            IssueCode.PARENT_CYCLE, path,
            "adapter lineage contains a cycle; the requested session is used as the family root",
            IssueDisposition.INDETERMINATE,
        ))
    return SessionFamily(
        client=client,
        root_session_id=root.id,
        requested_path=path,
        primary=primary,
        members=tuple(members),
        issues=tuple(issues),
    )
