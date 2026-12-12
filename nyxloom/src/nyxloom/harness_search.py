"""Rank sessions by the words in their locally stored transcripts."""

from __future__ import annotations

import ast
import dataclasses
import json
import math
import multiprocessing
import os
import re
import select
import shlex
import shutil
import sqlite3
import stat
import subprocess
import sys
import sysconfig
import tempfile
from threading import Lock
import time
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import (
    FIRST_COMPLETED, Future, ProcessPoolExecutor, ThreadPoolExecutor, wait,
)
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from itertools import product
from pathlib import Path
from typing import Any

from .harness_errors import SearchError, SearchUsageError
from .harness_index import METADATA_KIND, IndexedSession
from .session_extract.adapters import claude_code, codex, opencode, pi
from .session_extract.layout import strip_system_reminders
from .session_extract.locate import (
    LocateError,
    _claude_projects_root,
    _codex_sessions_roots,
    _opencode_db_candidates,
    _pi_sessions_roots,
    _scan_directory,
)
from .session_extract.record_projection import (
    CONTENT_SEARCHABLE_METADATA_FIELDS,
    RECORD_TYPES,
    SEARCHABLE_METADATA_FIELDS,
    project_controller_run_record,
    project_persisted_text,
)

CLIENTS = ("codex", "claude", "opencode", "pi")
SORT_ORDERS = ("best", "date")
WORD_MATCHES = ("any", "all")
TERM_MATCHES = ("exact", "prefix")
# Results are available, but at least one requested source or scope was incomplete.
SEARCH_PARTIAL_EXIT = 3
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_NONASCII_BYTES = re.compile(rb"[\x80-\xff]")
_JSONL_CHUNK_SIZE = 8 * 1024 * 1024
_ACTIVITY_CHUNK_SIZE = 1024 * 1024
_PROGRESS_FILE_THRESHOLD = 64 * 1024 * 1024
_PROGRESS_BYTE_STEP = 16 * 1024 * 1024
_RG_ARGV_PATH_BUDGET = 128 * 1024
_TERM_FREQUENCY_CAP = 64
_RECORD_FREQUENCY_CAP = 2_000
_BM25_K1 = 1.2
_BM25_B = 0.75
_CURRENT_SESSION_ENV_BY_CLIENT = {
    "claude": ("CLAUDE_CODE_SESSION_ID",),
    "codex": ("CODEX_THREAD_ID",),
    "opencode": ("OPENCODE_SESSION_ID",),
    "pi": ("PI_SESSION_ID",),
}
_CURRENT_SESSION_ENV = tuple(
    name for names in _CURRENT_SESSION_ENV_BY_CLIENT.values() for name in names
)
_CURRENT_SESSION_HEURISTIC_SECONDS = 300
_RIPGREP_PARALLEL_AFTER_CANDIDATES = 512
_RIPGREP_MAX_WORKERS = 4
_RIPGREP_MAX_PENDING_PER_WORKER = 2
_RIPGREP_BATCH_RECORD_LIMIT = 128
_RIPGREP_BATCH_BYTE_LIMIT = 1024 * 1024
_METADATA_KEYS = {
    "agent",
    "cli_version",
    "cwd",
    "created_at",
    "createdat",
    "event_id",
    "eventid",
    "git_branch",
    "gitbranch",
    "id",
    "message_id",
    "messageid",
    "model",
    "model_name",
    "model_provider",
    "modelname",
    "ordinal",
    "originator",
    "parent_id",
    "parentid",
    "parentuuid",
    "provider_id",
    "providerid",
    "request_id",
    "requestid",
    "role",
    "sessionid",
    "session_id",
    "subtype",
    "source",
    "thread_id",
    "threadid",
    "thread_source",
    "time",
    "time_created",
    "timecreated",
    "time_updated",
    "timeupdated",
    "timestamp",
    "turn_id",
    "turnid",
    "type",
    "updated_at",
    "updatedat",
    "user_hash",
    "uuid",
    "version",
}


@dataclass(frozen=True)
class SearchResult:
    client: str
    session_id: str
    source: str
    last_activity: str | None
    matched_terms: tuple[str, ...]
    score: float
    title: str | None = None
    cwd: str | None = None
    first_activity: str | None = None
    first_prompt: str | None = None
    last_assistant: str | None = None
    operator_turns: int = 0
    assistant_turns: int = 0
    matching_records: int = 0
    matching_operator_turns: int = 0
    matched_snippet: str | None = None
    snippet_role: str | None = None
    parent_id: str | None = None
    subagent_count: int = 0
    current: bool = False
    resume_command: str | None = None
    extract_command: str | None = None
    matched_sessions: tuple[str, ...] = ()
    field_breakdown: dict[str, dict[str, int]] | None = None
    snippet_synthetic: bool = False
    pasted_content: bool = False
    active_on_date: str | None = None
    active_on_records: int = 0
    active_on_first: str | None = None
    active_on_last: str | None = None


@dataclass(frozen=True)
class SkippedStore:
    client: str
    reason: str


@dataclass(frozen=True)
class ScopeDiagnostic:
    client: str
    code: str
    path: str
    disposition: str
    detail: str


class SearchResults(list[SearchResult]):
    """List-compatible search hits plus stores that could not be searched."""

    def __init__(
        self,
        results: Sequence[SearchResult] = (),
        *,
        skipped: Sequence[SkippedStore] = (),
        scope_diagnostics: Sequence[ScopeDiagnostic] = (),
        searched_clients: Sequence[str] = (),
        current_session_ambiguity: int = 0,
        total_hits: int | None = None,
        index_updated: int = 0,
        index_reused: int = 0,
    ) -> None:
        super().__init__(results)
        self.skipped = tuple(skipped)
        self.scope_diagnostics = tuple(scope_diagnostics)
        self.searched_clients = tuple(searched_clients)
        self.current_session_ambiguity = current_session_ambiguity
        self.total_hits = len(results) if total_hits is None else total_hits
        self.index_updated = index_updated
        self.index_reused = index_reused


@dataclass(frozen=True)
class RecordSearchContext:
    timestamp: str | None
    role: str
    record_type: str
    text: str
    synthetic: bool


@dataclass(frozen=True)
class RecordSearchHit:
    client: str
    session_id: str
    source: str
    source_kind: str
    timestamp: str | None
    project: str | None
    parent_session_id: str | None
    subagent_id: str | None
    role: str
    record_type: str
    text: str
    matched_fields: tuple[str, ...]
    context_before: tuple[RecordSearchContext, ...] = ()
    context_after: tuple[RecordSearchContext, ...] = ()
    synthetic: bool = False


class RecordSearchResults(list[RecordSearchHit]):
    """Record hits and aggregate counts from one scoped projection scan."""

    def __init__(
        self,
        results: Sequence[RecordSearchHit] = (),
        *,
        skipped: Sequence[SkippedStore] = (),
        scope_diagnostics: Sequence[ScopeDiagnostic] = (),
        searched_clients: Sequence[str] = (),
        total_hits: int | None = None,
        counts_by_source_kind: Mapping[str, int] | None = None,
        counts_by_role: Mapping[str, int] | None = None,
        counts_by_record_type: Mapping[str, int] | None = None,
        index_updated: int = 0,
        index_reused: int = 0,
    ) -> None:
        super().__init__(results)
        self.skipped = tuple(skipped)
        self.scope_diagnostics = tuple(scope_diagnostics)
        self.searched_clients = tuple(searched_clients)
        self.total_hits = len(results) if total_hits is None else total_hits
        self.counts_by_source_kind = dict(counts_by_source_kind or {})
        self.counts_by_role = dict(counts_by_role or {})
        self.counts_by_record_type = dict(counts_by_record_type or {})
        self.index_updated = index_updated
        self.index_reused = index_reused


@dataclass(frozen=True)
class _Document:
    client: str
    session_id: str
    source: str
    last_activity: str | None
    term_counts: Counter[str]
    record_count: int = 1
    current_search_invocation: bool = False
    modified_epoch: float | None = None


@dataclass
class _SearchRecordFilter:
    """Record-level state for removing this search call and its result."""

    query_terms: tuple[str, ...]
    tool_call_ids: set[str]
    current_invocation_seen: bool = False


_SEARCH_RESULT_MARKERS = (
    "tool_result", "function_call_output", "tool_output", "toolResult", "toolresult",
)
_SEARCH_COMMAND_MARKER = re.compile("nyxloom-harness", re.IGNORECASE)


@dataclass(frozen=True)
class _DiscoveredSession:
    client: str
    session_id: str
    source: str
    last_activity: str | None = None
    parent_id: str | None = None
    title: str | None = None
    cwd: str | None = None
    subagent_id: str | None = None
    spawn_depth: int | None = None
    agent_type: str | None = None
    description: str | None = None


def _terms(text: str) -> tuple[str, ...]:
    terms = tuple(dict.fromkeys(token.casefold() for token in _WORD.findall(text)))
    if not terms:
        raise SearchUsageError("search query must contain at least one word")
    return terms


def _current_session_ids() -> frozenset[str]:
    return frozenset(
        session_id
        for values in _current_session_ids_by_client().values()
        for session_id in values
    )


def _is_current_session_id(
    client: str, session_id: str, current_ids: Sequence[str] | frozenset[str],
) -> bool:
    """Respect OpenCode's case-sensitive ID namespace; UUID clients are folded."""
    if client == "opencode":
        return session_id in current_ids
    folded = session_id.casefold()
    return any(value.casefold() == folded for value in current_ids)


def _current_session_ids_by_client() -> dict[str, frozenset[str]]:
    """Return verified invoking-session IDs in their owning client namespace."""
    return {
        client: frozenset(
            value
            for name in names
            if (value := os.environ.get(name, "").strip())
        )
        for client, names in _CURRENT_SESSION_ENV_BY_CLIENT.items()
    }


def _walk_mappings(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_mappings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_mappings(child)


def _command_values(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
        if value.lstrip().startswith(("{", "[")):
            try:
                nested = json.loads(value)
            except json.JSONDecodeError:
                return
            yield from _command_values(nested)
        return
    if isinstance(value, list):
        for child in value:
            if isinstance(child, str):
                yield child
            else:
                yield from _command_values(child)
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if key.casefold() in {"command", "cmd", "script", "argv"}:
                if isinstance(child, list):
                    yield " ".join(str(part) for part in child)
                elif isinstance(child, str):
                    yield child
            elif key.casefold() in {"input", "arguments", "args", "state"}:
                yield from _command_values(child)


def _search_tool_command(record: Any) -> str:
    """Keep the command text that identifies a stored harness search call."""
    if not isinstance(record, dict):
        return ""
    commands: list[str] = []
    for item in _walk_mappings(record):
        item_type = item.get("type")
        if not isinstance(item_type, str) or item_type not in {
            "tool_use", "function_call", "tool_call", "toolCall", "tool",
        }:
            continue
        for value in _command_values(item):
            candidates = [value]
            if value.lstrip().startswith(("{", "[")):
                try:
                    nested = json.loads(value)
                except json.JSONDecodeError:
                    pass
                else:
                    parsed_commands = list(_command_values(nested))
                    if parsed_commands:
                        candidates = parsed_commands
            commands.extend(
                command for command in candidates
                if re.search(r"nyxloom-harness\s+search\b", command, re.IGNORECASE)
            )
    return next(iter(dict.fromkeys(commands)), "")


def _search_record_is_self(
    record: Any,
    state: _SearchRecordFilter,
) -> bool:
    """Exclude the nyxloom-harness search tool call and its paired result."""
    if not isinstance(record, dict):
        return False
    call_ids: set[str] = set()
    result_ids: set[str] = set()
    is_search_call = False
    current_invocation = False
    for item in _walk_mappings(record):
        if item.get("role") == "toolResult":
            identifier = item.get("toolCallId")
            if isinstance(identifier, str) and identifier:
                result_ids.add(identifier)
        item_type = item.get("type")
        if not isinstance(item_type, str):
            continue
        if item_type in {"tool_use", "function_call", "tool_call", "toolCall", "tool"}:
            commands = tuple(_command_values(item))
            matching_commands = tuple(
                command for command in commands
                if re.search(r"nyxloom-harness\s+search\b", command, re.IGNORECASE)
            )
            if matching_commands:
                is_search_call = True
                identifier = item.get("id") or item.get("call_id") or item.get("callID")
                if isinstance(identifier, str) and identifier:
                    call_ids.add(identifier)
                for command in matching_commands:
                    command_terms = {
                        token.casefold() for token in _WORD.findall(command)
                    }
                    if all(term in command_terms for term in state.query_terms):
                        current_invocation = True
        elif item_type in {"tool_result", "function_call_output", "tool_output", "toolResult"}:
            identifier = (
                item.get("tool_use_id") or item.get("call_id")
                or item.get("callID") or item.get("id")
            )
            if isinstance(identifier, str) and identifier:
                result_ids.add(identifier)

    if call_ids:
        state.tool_call_ids.update(call_ids)
    if current_invocation:
        state.current_invocation_seen = True
    matched_results = result_ids & state.tool_call_ids
    if is_search_call or matched_results:
        return True
    return False


def _add_record_text(
    counts: Counter[str],
    value: Any,
    terms: tuple[str, ...],
    term_match: str,
) -> None:
    """Add at most one hit per query term for this source record."""
    within_record: Counter[str] = Counter()
    _add_text(
        within_record,
        value,
        terms,
        term_match,
        term_frequency_cap=_TERM_FREQUENCY_CAP,
    )
    for term in terms:
        if within_record.get(term, 0) and counts[term] < _RECORD_FREQUENCY_CAP:
            counts[term] += 1


Progress = Callable[[str, int | None, int | None], None]


def _report(progress: Progress | None, message: str, current=None, total=None) -> None:
    if progress is not None:
        progress(message, current, total)


def _path_identity(path: Path) -> tuple[int, int] | None:
    """Return the physical file identity, preserving indeterminate errors."""
    try:
        result = path.stat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SearchError(
            f"session search is indeterminate; could not inspect {path}: "
            f"{type(exc).__name__}: {exc}"
        ) from exc
    return result.st_dev, result.st_ino


def _path_modified_utc(path: Path) -> str:
    """Return filesystem mtime for fast-mode date ranking, labeled as a proxy."""
    try:
        modified = path.stat().st_mtime
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise SearchError(
            f"session search is indeterminate; could not read file metadata for {path}: "
            f"{type(exc).__name__}: {exc}"
        ) from exc
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(modified))
    except (OverflowError, OSError, ValueError) as exc:
        raise SearchError(
            f"session search is indeterminate; invalid file modification time for {path}: {exc}"
        ) from exc


def _path_modified_epoch(path: Path) -> float | None:
    """Return mtime for the current-session heuristic when metadata is readable."""
    try:
        return path.stat().st_mtime
    except OSError:
        # Mtime is only a best-effort fallback when a client exposes no session
        # ID. A metadata race must not make transcript search fail.
        return None


def _dedupe_paths(paths: Sequence[Path]) -> tuple[Path, ...]:
    seen: set[tuple[int, int]] = set()
    lexical: set[Path] = set()
    result: list[Path] = []
    for path in paths:
        if path in lexical:
            continue
        lexical.add(path)
        identity = _path_identity(path)
        if identity is not None:
            if identity in seen:
                continue
            seen.add(identity)
        result.append(path)
    return tuple(result)


def _source_roots(paths: Sequence[str | Path] | None) -> tuple[Path, ...] | None:
    if paths is None:
        return None
    roots: list[Path] = []
    for value in paths:
        path = Path(value).expanduser()
        try:
            result = path.stat()
        except OSError as exc:
            raise SearchError(
                f"could not inspect explicit source root {path}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        if not (stat.S_ISDIR(result.st_mode) or stat.S_ISREG(result.st_mode)):
            raise SearchError(f"source root is not a regular file or directory: {path}")
        roots.append(path)
    if not roots:
        raise SearchError("at least one --source-root is required when source roots are supplied")
    # Keep physical aliases until each client has interpreted the path. An
    # OpenCode database is selected partly by its spelling (the `.db` suffix),
    # so inode-deduping `store.sqlite` before an alias `store.db` is filtered
    # can discard the only compatible root.
    return tuple(dict.fromkeys(roots))


def _directory_roots(
    source_roots: tuple[Path, ...], client: str, *, required: bool,
) -> tuple[Path, ...]:
    directories = []
    for root in source_roots:
        try:
            if stat.S_ISDIR(root.stat().st_mode):
                directories.append(root)
        except OSError as exc:
            raise SearchError(f"could not inspect explicit source root {root}: {exc}") from exc
    if not directories and required:
        raise SearchError(
            f"{client} requires at least one directory --source-root"
        )
    return _dedupe_paths(directories)


def _root_is_available(root: Path) -> bool:
    try:
        mode = root.stat().st_mode
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise SearchError(
            f"session search is indeterminate; could not inspect {root}: "
            f"{type(exc).__name__}: {exc}"
        ) from exc
    if not stat.S_ISDIR(mode):
        raise SearchError(f"session store root is not a directory: {root}")
    try:
        _scan_directory(root)
    except LocateError as exc:
        raise SearchError(str(exc)) from exc
    return True


def _opencode_stores(source_roots: tuple[Path, ...] | None) -> tuple[Path, ...]:
    if source_roots is None:
        candidates = _opencode_db_candidates()
    else:
        candidates = []
        for root in source_roots:
            try:
                mode = root.stat().st_mode
            except OSError as exc:
                raise SearchError(f"could not inspect explicit source root {root}: {exc}") from exc
            if stat.S_ISREG(mode):
                if root.suffix == ".db":
                    candidates.append(root)
            elif stat.S_ISDIR(mode):
                candidates.append(root / "opencode.db")
    return _dedupe_paths(candidates)


def _probe_store(
    client: str,
    source_roots: tuple[Path, ...] | None,
    *,
    require_compatible_roots: bool,
) -> tuple[bool, list[_DiscoveredSession] | None]:
    """Check that a selected store exists and is cheaply searchable.

    This runs for every selected client before transcript ranking begins.
    Directory roots get a shallow readability check. OpenCode's adapter does
    its schema-checking list query here, and those discovered sessions are
    returned for reuse so the database is not opened twice.
    """

    def explicit_directories() -> tuple[Path, ...]:
        assert source_roots is not None
        directories: list[Path] = []
        for root in source_roots:
            try:
                mode = root.stat().st_mode
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise SearchError(
                    f"could not inspect explicit source root {root}: {exc}"
                ) from exc
            if stat.S_ISDIR(mode):
                directories.append(root)
        return tuple(directories)

    if client == "claude":
        if source_roots is None:
            candidates = (_claude_projects_root(),)
        else:
            candidates = explicit_directories()
            if not candidates and require_compatible_roots:
                raise SearchError("claude requires at least one directory --source-root")
    elif client == "codex":
        if source_roots is None:
            try:
                candidates = tuple(_codex_sessions_roots())
            except LocateError as exc:
                raise SearchError(str(exc)) from exc
        else:
            candidates = explicit_directories()
            if not candidates and require_compatible_roots:
                raise SearchError("codex requires at least one directory --source-root")
    elif client == "pi":
        if source_roots is None:
            try:
                candidates = tuple(_pi_sessions_roots())
            except LocateError as exc:
                raise SearchError(str(exc)) from exc
        else:
            candidates = explicit_directories()
            if not candidates and require_compatible_roots:
                raise SearchError("pi requires at least one directory --source-root")
    else:
        candidates = _opencode_stores(source_roots)
        if source_roots is not None and not candidates and require_compatible_roots:
            raise SearchError(
                "no OpenCode database found at an explicit --source-root; pass an "
                "opencode.db file or a directory containing opencode.db"
            )

    present = False
    opencode_sessions: list[_DiscoveredSession] | None = None
    for candidate in candidates:
        try:
            mode = candidate.stat().st_mode
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise SearchError(
                f"session search is indeterminate; could not inspect {candidate}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc

        if client != "opencode":
            if not stat.S_ISDIR(mode):
                if source_roots is None:
                    raise SearchError(f"session store root is not a directory: {candidate}")
                continue
            try:
                _scan_directory(candidate)
            except LocateError as exc:
                raise SearchError(str(exc)) from exc
            present = True
            continue

        database = opencode._db_path(candidate)
        if database is None:
            raise SearchError(f"could not search OpenCode store {candidate}: not a database file")
        try:
            resolved = database.resolve(strict=True)
        except FileNotFoundError:
            continue
        except (OSError, RuntimeError) as exc:
            raise SearchError(
                f"session search is indeterminate; could not inspect {database}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        try:
            nodes = opencode.list_agents(resolved)
        except (OSError, sqlite3.Error, ValueError) as exc:
            raise SearchError(f"could not search OpenCode store {resolved}: {exc}") from exc
        discovered = [
            _DiscoveredSession(
                "opencode", node.id, node.path, node.last_ts,
                parent_id=getattr(node, "parent_id", None),
            )
            for node in nodes
        ]
        present = True
        if opencode_sessions is None:
            opencode_sessions = []
        opencode_sessions.extend(discovered)
    if (
        client == "opencode"
        and source_roots is not None
        and require_compatible_roots
        and not present
    ):
        raise SearchError(
            "no OpenCode database found at an explicit --source-root; pass an "
            "opencode.db file or a directory containing opencode.db"
        )
    return present, opencode_sessions


def _store_sessions(
    client: str,
    *,
    source_roots: tuple[Path, ...] | None = None,
    progress: Progress | None = None,
    require_compatible_roots: bool = False,
) -> list[_DiscoveredSession]:
    if client == "claude":
        roots = (
            (_claude_projects_root(),)
            if source_roots is None
            else _directory_roots(
                source_roots, client, required=require_compatible_roots,
            )
        )
        found = []
        indexes: dict[tuple[int, int] | Path, int] = {}
        priorities: dict[tuple[int, int] | Path, int] = {}
        for index, root in enumerate(roots, 1):
            try:
                if not stat.S_ISDIR(root.stat().st_mode):
                    continue
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise SearchError(f"could not inspect Claude Code session root {root}: {exc}") from exc
            _report(progress, f"Discovering Claude Code sessions under {root}", index, len(roots))
            for session in _claude_sessions(root, progress=progress):
                _merge_claude_session(found, indexes, priorities, session)
        return found
    if client == "codex":
        if source_roots is None:
            try:
                roots = tuple(_codex_sessions_roots())
            except LocateError as exc:
                raise SearchError(str(exc)) from exc
        else:
            roots = _directory_roots(
                source_roots, client, required=require_compatible_roots,
            )
        if not roots:
            return []
        return _codex_sessions(roots, progress=progress)

    if client == "pi":
        from .session_extract.sessions import list_pi_session_headers_from_roots

        roots = (
            _pi_sessions_roots()
            if source_roots is None
            else list(_directory_roots(
                source_roots, client, required=require_compatible_roots,
            ))
        )
        try:
            nodes = list_pi_session_headers_from_roots(roots)
        except ValueError as exc:
            raise SearchError(str(exc)) from exc
        return [
            _DiscoveredSession("pi", node.id, node.path, cwd=node.cwd)
            for node in nodes
        ]

    seen_stores: set[tuple[int, int] | Path] = set()
    found: list[_DiscoveredSession] = []
    stores = _opencode_stores(source_roots)
    if source_roots is not None and not any(
        _path_identity(store) is not None for store in stores
    ):
        if require_compatible_roots:
            raise SearchError(
                "no OpenCode database found at an explicit --source-root; pass an "
                "opencode.db file or a directory containing opencode.db"
            )
        return []
    for index, store in enumerate(stores, 1):
        _report(progress, f"Discovering OpenCode sessions in {store}", index, len(stores))
        try:
            resolved = store.resolve(strict=True)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise SearchError(
                f"session search is indeterminate; could not inspect {store}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        identity = _path_identity(resolved)
        key: tuple[int, int] | Path = identity if identity is not None else resolved
        if key in seen_stores:
            continue
        seen_stores.add(key)
        try:
            nodes = opencode.list_agents(resolved)
        except (OSError, sqlite3.Error, ValueError) as exc:
            raise SearchError(f"could not search OpenCode store {resolved}: {exc}") from exc
        found.extend(
            _DiscoveredSession(
                "opencode", node.id, node.path, node.last_ts,
                parent_id=getattr(node, "parent_id", None),
            )
            for node in nodes
        )
    return found


def _walk_files(root: Path, *, progress: Progress | None = None) -> Iterator[Path]:
    """Walk a session root without hiding unreadable directories or entries."""
    pending = [root]
    visited_directories: set[tuple[int, int]] = set()
    entries_seen = 0
    while pending:
        directory = pending.pop()
        identity = _path_identity(directory)
        if identity is not None:
            if identity in visited_directories:
                continue
            visited_directories.add(identity)
        try:
            entries = _scan_directory(directory)
        except LocateError as exc:
            raise SearchError(str(exc)) from exc
        for path in entries:
            entries_seen += 1
            if entries_seen == 1 or entries_seen % 500 == 0:
                _report(progress, f"Walking {root}: {entries_seen:,} entries")
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                # A candidate may disappear after its directory was scanned.
                continue
            except OSError as exc:
                raise SearchError(
                    f"session search is indeterminate; could not inspect {path}: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc
            if stat.S_ISDIR(mode):
                pending.append(path)
            elif stat.S_ISLNK(mode):
                try:
                    target_mode = path.stat().st_mode
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    raise SearchError(
                        f"session search is indeterminate; could not inspect {path}: "
                        f"{type(exc).__name__}: {exc}"
                    ) from exc
                if stat.S_ISREG(target_mode):
                    yield path
            elif stat.S_ISREG(mode):
                yield path


def _claude_session_priority(session: _DiscoveredSession) -> int:
    source = Path(session.source)
    if source.parent.name == "subagents" and source.stem.startswith("agent-"):
        return 3
    if source.stem.casefold() == session.session_id.casefold():
        return 2
    return 1


def _merge_claude_session(
    found: list[_DiscoveredSession],
    indexes: dict[tuple[int, int] | Path, int],
    priorities: dict[tuple[int, int] | Path, int],
    candidate: _DiscoveredSession,
) -> None:
    source = Path(candidate.source)
    identity = _path_identity(source)
    key: tuple[int, int] | Path = identity if identity is not None else source
    priority = _claude_session_priority(candidate)
    if key not in indexes:
        indexes[key] = len(found)
        priorities[key] = priority
        found.append(candidate)
        return

    current_index = indexes[key]
    current = found[current_index]
    current_priority = priorities[key]
    if (
        priority == current_priority
        and candidate.session_id.casefold() != current.session_id.casefold()
    ):
        raise SearchError(
            "session search is indeterminate; hard-linked Claude Code "
            f"transcript {source} has conflicting session IDs "
            f"{current.session_id!r} and {candidate.session_id!r}"
        )
    if priority > current_priority:
        found[current_index] = candidate
        priorities[key] = priority


def _claude_sessions(
    root: Path, *, progress: Progress | None = None,
) -> list[_DiscoveredSession]:
    if not _root_is_available(root):
        return []
    found: list[_DiscoveredSession] = []
    indexes: dict[tuple[int, int] | Path, int] = {}
    priorities: dict[tuple[int, int] | Path, int] = {}
    for path in _walk_files(root, progress=progress):
        if path.suffix != ".jsonl":
            continue
        try:
            is_transcript, transcript_session_id = _claude_transcript_metadata(path)
        except FileNotFoundError:
            continue
        if not is_transcript:
            continue
        try:
            # Report the target's real filename and ID when discovery first
            # encounters a symlink alias (including a symlinked parent root).
            source = path.resolve(strict=True)
        except FileNotFoundError:
            continue
        except (OSError, RuntimeError) as exc:
            raise SearchError(
                f"session search is indeterminate; could not resolve Claude Code "
                f"session {path}: {type(exc).__name__}: {exc}"
            ) from exc
        if source.parent.name == "subagents" and source.stem.startswith("agent-"):
            session_id = source.stem.removeprefix("agent-")
        elif transcript_session_id:
            session_id = transcript_session_id
        else:
            session_id = source.stem
        candidate = _DiscoveredSession("claude", session_id, str(source))
        _merge_claude_session(found, indexes, priorities, candidate)
    return found


def _claude_transcript_metadata(path: Path) -> tuple[bool, str | None]:
    """Return the Claude discriminator and source-declared session ID."""
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as source:
            for index, line in enumerate(source):
                if index >= 50:
                    break
                if r"\u" not in line and not (
                    '"sessionId"' in line and '"parentUuid"' in line
                ):
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (
                    isinstance(record, dict)
                    and "sessionId" in record
                    and "parentUuid" in record
                ):
                    session_id = record["sessionId"]
                    return True, session_id if isinstance(session_id, str) else None
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise SearchError(f"could not inspect Claude Code session {path}: {exc}") from exc
    return False, None


def _is_claude_transcript(path: Path) -> bool:
    """Use the adapter's record discriminator while preserving read errors."""
    return _claude_transcript_metadata(path)[0]


def _codex_sessions(
    roots: tuple[Path, ...], *, progress: Progress | None = None,
) -> list[_DiscoveredSession]:
    """List Codex rollouts in one filesystem pass.

    ``sessions.list_agents(directory)`` resolves each rollout's whole family
    by rescanning the sessions tree. Search needs every individual session,
    so calling it once per root thread makes discovery quadratic in the
    number of rollouts. Reuse its verified session metadata discriminator
    while walking each root only once; the transcript pass below gathers
    content and source timestamps together.
    """
    found: list[_DiscoveredSession] = []
    visited_roots: set[tuple[int, int] | Path] = set()
    seen_files: set[tuple[int, int]] = set()
    for index, root in enumerate(_dedupe_paths(roots), 1):
        _report(progress, f"Discovering Codex sessions under {root}", index, len(roots))
        try:
            if not stat.S_ISDIR(root.stat().st_mode):
                continue
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise SearchError(f"could not inspect Codex session root {root}: {exc}") from exc
        identity = _path_identity(root)
        root_key: tuple[int, int] | Path = identity if identity is not None else root
        if root_key in visited_roots or not _root_is_available(root):
            continue
        visited_roots.add(root_key)
        for path in _walk_files(root, progress=progress):
            if not path.name.startswith("rollout-") or not path.name.endswith(".jsonl"):
                continue
            file_identity = _path_identity(path)
            if file_identity is not None and file_identity in seen_files:
                continue
            try:
                metadata = _codex_metadata(path)
            except FileNotFoundError:
                continue
            if file_identity is not None:
                seen_files.add(file_identity)
            if metadata is None or not isinstance(metadata.get("session_id"), str):
                continue
            session_id = metadata.get("id") or str(path)
            found.append(_DiscoveredSession(
                "codex", str(session_id), str(path),
                parent_id=(
                    str(metadata["forked_from_id"])
                    if isinstance(metadata.get("forked_from_id"), str)
                    else None
                ),
                cwd=(str(metadata["cwd"]) if isinstance(metadata.get("cwd"), str) else None),
            ))
    return found


def _codex_metadata(path: Path) -> dict[str, Any] | None:
    """Read Codex's first session metadata without hiding I/O failures."""
    first_payload: dict[str, Any] | None = None
    seen_session_meta = False
    supported = False
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as source:
            for index, line in enumerate(source):
                if index >= codex._SNIFF_SCAN_LINES:
                    break
                if r"\u" not in line and '"session_meta"' not in line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(record, dict) or record.get("type") != "session_meta":
                    continue
                payload = record.get("payload")
                if not seen_session_meta:
                    seen_session_meta = True
                    first_payload = payload if isinstance(payload, dict) else None
                if isinstance(payload, dict) and "cli_version" in payload:
                    supported = True
                if seen_session_meta and supported:
                    break
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise SearchError(f"could not inspect Codex session {path}: {exc}") from exc
    return first_payload if supported else None


def _text_values(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, child in value.items():
            if str(key).casefold() in _METADATA_KEYS:
                continue
            yield from _text_values(child)
    elif isinstance(value, list):
        for child in value:
            yield from _text_values(child)


@lru_cache(maxsize=64)
def _query_pattern(terms: tuple[str, ...], term_match: str) -> re.Pattern[str]:
    alternatives = "|".join(re.escape(term) for term in terms)
    suffix = "" if term_match == "prefix" else r"(?![A-Za-z0-9])"
    return re.compile(
        r"(?<![A-Za-z0-9])(?:" + alternatives + ")" + suffix,
        re.IGNORECASE | re.ASCII,
    )


@lru_cache(maxsize=64)
def _query_text_pattern(
    terms: tuple[str, ...], term_match: str,
) -> re.Pattern[str] | None:
    if not all(term.isascii() for term in terms):
        return None
    suffix = "" if term_match == "prefix" else r"(?![A-Za-z0-9])"
    alternatives = "|".join(
        re.escape(term) for term in sorted(terms, key=len, reverse=True)
    )
    return re.compile(
        r"(?<![A-Za-z0-9])(?:" + alternatives + ")" + suffix,
        re.IGNORECASE | re.ASCII,
    )


@lru_cache(maxsize=64)
def _query_bytes_pattern(
    terms: tuple[str, ...], term_match: str,
) -> re.Pattern[bytes] | None:
    if not all(term.isascii() for term in terms):
        return None
    alternatives = b"|".join(re.escape(term.encode("ascii")) for term in terms)
    suffix = b"" if term_match == "prefix" else rb"(?![A-Za-z0-9])"
    return re.compile(
        rb"(?<![A-Za-z0-9])(?:" + alternatives + b")" + suffix,
        re.IGNORECASE | re.ASCII,
    )


@lru_cache(maxsize=64)
def _candidate_bytes_pattern(
    terms: tuple[str, ...], term_match: str,
) -> re.Pattern[bytes] | None:
    query_pattern = _query_bytes_pattern(terms, term_match)
    if query_pattern is None:
        return None
    return re.compile(
        b"(?:" + query_pattern.pattern + rb")|[\x80-\xff]|\\u",
        re.IGNORECASE | re.ASCII,
    )


def _raw_may_match(text: str, terms: tuple[str, ...], term_match: str) -> bool:
    """Cheap candidate filter; return True whenever parsing is required.

    JSON escaping and Unicode case-fold expansions make a raw miss unsafe, so
    those lines deliberately bypass the filter. A raw hit is only a candidate:
    JSON parsing and text-field filtering still decide whether it matches.
    """
    if not text.isascii() or r"\u" in text:
        return True
    return _query_pattern(terms, term_match).search(text) is not None


def _raw_bytes_may_match(raw_line: bytes, terms: tuple[str, ...], term_match: str) -> bool:
    pattern = _query_bytes_pattern(terms, term_match)
    if pattern is None:
        return True
    if pattern.search(raw_line) is not None:
        return True
    casefold_pattern = _query_casefold_bytes_pattern(terms)
    if casefold_pattern is not None and casefold_pattern.search(raw_line) is not None:
        return True
    escape_pattern = _query_escape_bytes_pattern(terms)
    return escape_pattern is not None and escape_pattern.search(raw_line) is not None


def _filtered_jsonl_counts(
    path: Path,
    terms: tuple[str, ...],
    term_match: str,
    *,
    progress: Progress | None = None,
    client: str | None = None,
    index: int | None = None,
    total: int | None = None,
    search_filter: _SearchRecordFilter | None = None,
) -> Counter[str] | None:
    """Parse only matching or Unicode/escaped records from a JSONL file.

    A native regex finds query candidates and records that need JSON decoding
    to resolve Unicode case-folding or JSON escapes. All other lines can be
    skipped safely. Fixed-size reads bound memory to a chunk plus the largest
    record that crosses a chunk boundary.
    """
    pattern = _candidate_bytes_pattern(terms, term_match)
    if pattern is None:
        return None
    counts: Counter[str] = Counter()
    search_filter = search_filter or _SearchRecordFilter(terms, set())

    def report_candidate_progress() -> None:
        if progress is not None and matched_lines % 4096 == 0:
            _report(
                progress,
                f"Checking {client or 'session'} transcript {path.name}: "
                f"{matched_lines:,} candidate records",
                matched_lines,
                None,
            )

    def count_record(
        buffer: bytes | bytearray, start: int, end: int,
    ) -> None:
        nonlocal matched_lines
        if pattern.search(buffer, start, end) is None:
            return
        matched_lines += 1
        raw_line = bytes(buffer[start:end])
        inspect_for_self = b"nyxloom-harness" in raw_line.lower()
        active_terms = _active_query_terms(
            counts, terms, _RECORD_FREQUENCY_CAP,
        )
        if not active_terms and not inspect_for_self:
            report_candidate_progress()
            return
        if active_terms and len(active_terms) != len(terms):
            active_pattern = _candidate_bytes_pattern(active_terms, term_match)
            if active_pattern is None or active_pattern.search(buffer, start, end) is None:
                report_candidate_progress()
                return
        try:
            record = json.loads(raw_line.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            report_candidate_progress()
            return
        if _search_record_is_self(record, search_filter):
            report_candidate_progress()
            return
        if active_terms:
            _add_record_text(counts, record, active_terms, term_match)
        report_candidate_progress()

    try:
        with path.open("rb") as source:
            file_size = source.seek(0, 2)
            source.seek(0)
            if file_size == 0:
                return counts
            if progress is not None and file_size >= _PROGRESS_FILE_THRESHOLD:
                _report(
                    progress,
                    f"Searching {client or 'session'} transcript {path.name}",
                    0,
                    file_size,
                )
            pending = bytearray()
            bytes_read = 0
            last_progress = 0
            matched_lines = 0
            while True:
                block = source.read(_JSONL_CHUNK_SIZE)
                eof = not block
                cursor = 0
                while (line_end := block.find(b"\n", cursor)) >= 0:
                    if pending:
                        pending.extend(block[cursor:line_end])
                        count_record(pending, 0, len(pending))
                        pending.clear()
                    else:
                        count_record(block, cursor, line_end)
                    cursor = line_end + 1
                if cursor < len(block):
                    pending.extend(block[cursor:])
                bytes_read += len(block)
                if (
                    progress is not None
                    and file_size >= _PROGRESS_FILE_THRESHOLD
                    and bytes_read - last_progress >= _PROGRESS_BYTE_STEP
                ):
                    _report(
                        progress,
                        f"Searching {client or 'session'} transcript {path.name}",
                        bytes_read,
                        file_size,
                    )
                    last_progress = bytes_read
                if eof:
                    if pending:
                        count_record(pending, 0, len(pending))
                    break
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise SearchError(f"could not scan session transcript {path}: {exc}") from exc
    return counts


@lru_cache(maxsize=64)
def _ripgrep_casefold_chars(terms: tuple[str, ...]) -> tuple[str, ...]:
    """Return non-ASCII characters whose casefold can contribute to a term."""
    query_characters = set("".join(terms))
    candidates = []
    for codepoint in range(128, 0x110000):
        character = chr(codepoint)
        folded = character.casefold()
        if folded != character and query_characters.intersection(folded):
            candidates.append(character)
    return tuple(candidates)


@lru_cache(maxsize=64)
def _ripgrep_escape_literals(terms: tuple[str, ...]) -> tuple[str, ...]:
    query_characters = set("".join(terms))
    characters = query_characters | set(_ripgrep_casefold_chars(terms))
    candidates = set()
    for character in characters:
        for variant in {character, *character.upper()}:
            if not query_characters.intersection(variant.casefold()):
                continue
            encoded = variant.encode("utf-16-be")
            code_units = tuple(
                (encoded[index] << 8) | encoded[index + 1]
                for index in range(0, len(encoded), 2)
            )
            for escape_case in product((str.lower, str.upper), repeat=len(code_units)):
                candidates.add("".join(
                    r"\u" + escape_case[index](f"{codepoint:04x}")
                    for index, codepoint in enumerate(code_units)
                ))
    return tuple(sorted(candidates))


def _ripgrep_pattern(terms: tuple[str, ...], term_match: str) -> str | None:
    """Build a safe regex filter without making Unicode candidates case-blind."""
    if not all(term.isascii() for term in terms):
        return None
    left = r"(?:^|[^A-Za-z0-9])"
    right = r"(?:$|[^A-Za-z0-9])" if term_match == "exact" else ""
    query = f"(?i:{'|'.join(re.escape(term) for term in terms)})"
    candidates = [left + query + right]
    candidates.extend(re.escape(character) for character in _ripgrep_casefold_chars(terms))
    candidates.extend(re.escape(literal) for literal in _ripgrep_escape_literals(terms))
    return "(?:" + "|".join(candidates) + ")"


def _ripgrep_raw_token_pattern(terms: tuple[str, ...]) -> str | None:
    """Match complete serialized-text tokens containing an ASCII query word."""
    if not all(term.isascii() for term in terms):
        return None
    token_char = r"[\p{L}\p{N}]"
    alternatives = "|".join(
        re.escape(term) for term in sorted(terms, key=len, reverse=True)
    )
    return rf"(?i:{token_char}*(?:{alternatives}){token_char}*)"


@lru_cache(maxsize=64)
def _query_casefold_bytes_pattern(terms: tuple[str, ...]) -> re.Pattern[bytes] | None:
    chars = _ripgrep_casefold_chars(terms)
    if not chars:
        return None
    alternatives = b"|".join(re.escape(char.encode("utf-8")) for char in chars)
    return re.compile(b"(?:" + alternatives + b")")


@lru_cache(maxsize=64)
def _query_escape_bytes_pattern(terms: tuple[str, ...]) -> re.Pattern[bytes] | None:
    literals = _ripgrep_escape_literals(terms)
    if not literals:
        return None
    alternatives = b"|".join(re.escape(literal.encode("ascii")) for literal in literals)
    return re.compile(b"(?:" + alternatives + b")", re.IGNORECASE | re.ASCII)


def _ripgrep_path_batches(paths: Sequence[Path]) -> Iterator[tuple[Path, ...]]:
    batch: list[Path] = []
    size = 0
    for path in paths:
        path_size = len(os.fsencode(path)) + 1
        if batch and size + path_size > _RG_ARGV_PATH_BUDGET:
            yield tuple(batch)
            batch = []
            size = 0
        batch.append(path)
        size += path_size
    if batch:
        yield tuple(batch)


def _ripgrep_stdout_ready(stream, timeout: float) -> bool:
    """Wait briefly for scanner output, with a compatibility path for test streams."""
    try:
        descriptor = stream.fileno()
    except (AttributeError, OSError, ValueError):
        return True
    readable, _, _ = select.select((descriptor,), (), (), timeout)
    return bool(readable)


def _ripgrep_records(stream, *, progress: Progress | None, client: str):
    """Yield (path, output line) frames without confusing newlines in paths."""
    buffer = bytearray()
    path_bytes: bytes | None = None
    started = time.monotonic()
    while True:
        if progress is not None and not _ripgrep_stdout_ready(stream, 1.0):
            elapsed = int(time.monotonic() - started)
            _report(
                progress,
                f"Ripgrep is still searching {client} transcripts ({elapsed}s elapsed)",
            )
            continue
        read = getattr(stream, "read1", stream.read)
        chunk = read(64 * 1024)
        if not chunk:
            if path_bytes is not None and len(buffer):
                yield path_bytes, bytes(buffer)
            elif path_bytes is not None or buffer:
                raise SearchError(
                    f"ripgrep returned a malformed candidate record for {client}"
                )
            return
        buffer.extend(chunk)
        cursor = 0
        while True:
            if path_bytes is None:
                separator = buffer.find(b"\0", cursor)
                if separator < 0:
                    break
                path_bytes = bytes(buffer[cursor:separator])
                cursor = separator + 1
            line_end = buffer.find(b"\n", cursor)
            if line_end < 0:
                break
            raw_record = bytes(buffer[cursor:line_end])
            cursor = line_end + 1
            yield path_bytes, raw_record
            path_bytes = None
        if cursor:
            del buffer[:cursor]


def _ripgrep_raw_counts(
    paths: Sequence[Path],
    terms: tuple[str, ...],
    term_match: str,
    *,
    client: str,
    progress: Progress | None = None,
    search_filters: dict[str, _SearchRecordFilter] | None = None,
) -> dict[str, Counter[str]]:
    """Count matching records from raw serialized-text tokens."""
    binary = shutil.which("rg")
    if binary is None:
        raise SearchError("--fast requires ripgrep (rg), but it is not installed")
    pattern = _ripgrep_raw_token_pattern(terms)
    if pattern is None:
        raise SearchError("--fast currently supports ASCII query words only")

    counts: dict[str, Counter[str]] = {}
    frequency_cap = _RECORD_FREQUENCY_CAP
    records_seen = 0
    for batch in _ripgrep_path_batches(paths):
        _report(
            progress,
            f"Searching {client} transcripts with ripgrep fast mode ({len(batch):,} files)",
        )
        with tempfile.TemporaryFile() as stderr_file:
            try:
                process = subprocess.Popen(
                    [
                        binary,
                        "--no-config",
                        "--no-ignore",
                        "--hidden",
                        "--text",
                        "--null",
                        "--with-filename",
                        "--no-heading",
                        "--no-line-number",
                        "--regexp",
                        pattern,
                        "--",
                        *(str(path) for path in batch),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=stderr_file,
                )
            except OSError as exc:
                raise SearchError(
                    f"could not start ripgrep for {client} fast search: {exc}"
                ) from exc
            assert process.stdout is not None
            process_completed = False
            try:
                for raw_path, raw_token in _ripgrep_records(
                    process.stdout, progress=progress, client=client,
                ):
                    path_text = os.fsdecode(raw_path)
                    records_seen += 1
                    if progress is not None and records_seen % 4096 == 0:
                        _report(
                            progress,
                            f"Counting {client} fast matches: {records_seen:,} records",
                            records_seen,
                            None,
                        )
                    session_counts = counts.setdefault(path_text, Counter())
                    search_filter = (
                        search_filters.get(path_text)
                        if search_filters is not None
                        else None
                    )
                    inspect_for_self = b"nyxloom-harness" in raw_token.lower()
                    inspect_for_result = bool(
                        search_filter is not None
                        and search_filter.tool_call_ids
                        and any(
                            marker in raw_token
                            for marker in (b"tool_result", b"function_call_output", b"tool_output")
                        )
                    )
                    if search_filter is not None and (inspect_for_self or inspect_for_result):
                        try:
                            record = json.loads(raw_token.decode("utf-8", errors="replace"))
                        except json.JSONDecodeError:
                            record = None
                        if record is not None and _search_record_is_self(record, search_filter):
                            continue
                    tokens = {
                        token.casefold()
                        for token in _WORD.findall(
                            raw_token.decode("utf-8", errors="replace")
                        )
                    }
                    for term in terms:
                        if session_counts[term] >= frequency_cap:
                            continue
                        if any(
                            token == term
                            or (term_match == "prefix" and token.startswith(term))
                            for token in tokens
                        ):
                            session_counts[term] += 1
                process_completed = True
            finally:
                process.stdout.close()
                if not process_completed and process.poll() is None:
                    process.terminate()
                return_code = process.wait()
            if return_code not in (0, 1):
                stderr_file.seek(0)
                details = stderr_file.read().decode("utf-8", errors="replace").strip()
                detail_text = f": {details}" if details else ""
                raise SearchError(
                    f"ripgrep could not search {client} fast transcripts "
                    f"(exit {return_code}){detail_text}"
                )
    return counts


def _active_query_terms(
    counts: Counter[str], terms: tuple[str, ...], cap: int,
) -> tuple[str, ...]:
    return tuple(term for term in terms if counts.get(term, 0) < cap)


def _is_guarded_harness_console_entrypoint(path: Path) -> bool:
    """Recognize the installed wrapper's safe, guarded top-level shape."""
    try:
        module = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, SyntaxError):
        return False
    has_sys_import = False
    has_harness_main_import = False
    has_guarded_main_call = False
    for statement in module.body:
        if (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
            and isinstance(statement.value.value, str)
        ):
            continue
        if isinstance(statement, ast.Import):
            if len(statement.names) != 1 or not (
                statement.names[0].name == "sys"
                and statement.names[0].asname is None
            ):
                return False
            has_sys_import = True
            continue
        if isinstance(statement, ast.ImportFrom):
            if not (
                statement.level == 0
                and statement.module == "nyxloom.cli_harness"
                and len(statement.names) == 1
                and statement.names[0].name == "main"
                and statement.names[0].asname is None
            ):
                return False
            has_harness_main_import = True
            continue
        if not isinstance(statement, ast.If):
            return False
        condition = statement.test
        if not (
            isinstance(condition, ast.Compare)
            and isinstance(condition.left, ast.Name)
            and condition.left.id == "__name__"
            and len(condition.ops) == 1
            and isinstance(condition.ops[0], ast.Eq)
            and len(condition.comparators) == 1
            and isinstance(condition.comparators[0], ast.Constant)
            and condition.comparators[0].value == "__main__"
            and not statement.orelse
        ):
            return False
        has_guarded_main_call |= any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "main"
            for node in ast.walk(statement)
        )
    return has_sys_import and has_harness_main_import and has_guarded_main_call


def _search_process_worker_count() -> int:
    main_module = sys.modules.get("__main__")
    main_file = getattr(main_module, "__file__", None)
    if not main_file or not Path(main_file).is_file():
        return 1
    main_path = Path(main_file).resolve()
    module_entrypoint = Path(__file__).with_name("cli_harness.py").resolve()
    scripts_directory = sysconfig.get_path("scripts")
    console_entrypoints = (
        {
            (Path(scripts_directory) / "nyxloom-harness").resolve(),
            (Path(scripts_directory) / "nyxloom-harness-script.py").resolve(),
        }
        if scripts_directory
        else set()
    )
    is_console_entrypoint = (
        main_path in console_entrypoints
        and _is_guarded_harness_console_entrypoint(main_path)
    )
    if main_path != module_entrypoint and not is_console_entrypoint:
        return 1
    process_cpu_count = getattr(os, "process_cpu_count", None)
    available = process_cpu_count() if callable(process_cpu_count) else os.cpu_count()
    return min(_RIPGREP_MAX_WORKERS, max(1, available or 1))


def _count_ripgrep_batch(
    records: Sequence[tuple[str, bytes]],
    initial_counts: dict[str, Counter[str]],
    terms: tuple[str, ...],
    term_match: str,
    cap: int,
) -> dict[str, Counter[str]]:
    """Count a bounded batch, returning capped increments by source file."""
    counts = {
        path: Counter(initial_counts.get(path, Counter()))
        for path, _raw_record in records
    }
    for path, raw_record in records:
        path_counts = counts[path]
        active_terms = _active_query_terms(path_counts, terms, cap)
        if not active_terms:
            continue
        if (
            len(active_terms) != len(terms)
            and not _raw_bytes_may_match(raw_record, active_terms, term_match)
        ):
            continue
        try:
            record = json.loads(raw_record.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            continue
        record_counts: Counter[str] = Counter()
        _add_text(
            record_counts,
            record,
            active_terms,
            term_match,
            term_frequency_cap=_TERM_FREQUENCY_CAP,
        )
        for term in active_terms:
            if record_counts.get(term, 0):
                path_counts[term] += 1

    increments: dict[str, Counter[str]] = {}
    for path, final_counts in counts.items():
        baseline = initial_counts.get(path, Counter())
        delta = Counter({
            term: final_counts.get(term, 0) - baseline.get(term, 0)
            for term in terms
            if final_counts.get(term, 0) > baseline.get(term, 0)
        })
        if delta:
            increments[path] = delta
    return increments


def _merge_capped_count_increments(
    counts: dict[str, Counter[str]],
    increments: dict[str, Counter[str]],
    cap: int,
) -> None:
    for source, delta in increments.items():
        target = counts.setdefault(source, Counter())
        for term, amount in delta.items():
            target[term] = min(cap, target.get(term, 0) + amount)


def _collect_ripgrep_batch(
    pending: set[Future],
    counts: dict[str, Counter[str]],
    cap: int,
) -> None:
    done, _ = wait(pending, return_when=FIRST_COMPLETED)
    for future in done:
        pending.remove(future)
        _merge_capped_count_increments(counts, future.result(), cap)


def _submit_ripgrep_batch(
    executor: ProcessPoolExecutor,
    pending: set[Future],
    records: list[tuple[str, bytes]],
    counts: dict[str, Counter[str]],
    terms: tuple[str, ...],
    term_match: str,
    cap: int,
    worker_count: int,
) -> None:
    if not records:
        return
    initial = {
        source: Counter(counts.get(source, Counter()))
        for source, _raw_record in records
    }
    pending.add(executor.submit(
        _count_ripgrep_batch,
        tuple(records),
        initial,
        terms,
        term_match,
        cap,
    ))
    records.clear()
    while len(pending) >= worker_count * _RIPGREP_MAX_PENDING_PER_WORKER:
        _collect_ripgrep_batch(pending, counts, cap)


def _ripgrep_jsonl_counts(
    paths: Sequence[Path],
    terms: tuple[str, ...],
    term_match: str,
    *,
    client: str,
    progress: Progress | None = None,
    search_filters: dict[str, _SearchRecordFilter] | None = None,
) -> dict[str, Counter[str]] | None:
    """Stream query candidate records from ripgrep when it is available.

    Ripgrep's native scanner searches all transcripts in parallel. It emits
    only candidate JSONL records; Python still parses JSON and applies the
    authoritative word/field semantics. Return None when the optional binary
    is unavailable or query terms require Unicode-aware Python filtering.
    """
    binary = shutil.which("rg")
    pattern = _ripgrep_pattern(terms, term_match)
    if binary is None or pattern is None:
        return None
    counts: dict[str, Counter[str]] = {}
    candidates_seen = 0
    frequency_cap = _RECORD_FREQUENCY_CAP
    parallel_workers = _search_process_worker_count()
    executor: ProcessPoolExecutor | None = None
    pending: set[Future] = set()
    queued_records: list[tuple[str, bytes]] = []
    queued_bytes = 0
    completed = False
    try:
        for batch in _ripgrep_path_batches(paths):
            _report(
                progress,
                f"Searching {client} transcripts with ripgrep ({len(batch):,} files)",
            )
            with tempfile.TemporaryFile() as stderr_file:
                try:
                    process = subprocess.Popen(
                        [
                            binary,
                            "--no-config",
                            "--no-ignore",
                            "--hidden",
                            "--text",
                            "--null",
                            "--with-filename",
                            "--no-heading",
                            "--no-line-number",
                            "--regexp",
                            pattern,
                            "--",
                            *(str(path) for path in batch),
                        ],
                        stdout=subprocess.PIPE,
                        stderr=stderr_file,
                    )
                except OSError as exc:
                    raise SearchError(
                        f"could not start ripgrep for {client} session search: {exc}"
                    ) from exc
                assert process.stdout is not None
                process_completed = False
                try:
                    for raw_path, raw_record in _ripgrep_records(
                        process.stdout, progress=progress, client=client,
                    ):
                        path_text = os.fsdecode(raw_path)
                        search_filter = (
                            search_filters.get(path_text)
                            if search_filters is not None
                            else None
                        )
                        candidates_seen += 1
                        if progress is not None and candidates_seen % 4096 == 0:
                            _report(
                                progress,
                                f"Checking {client} transcripts: {candidates_seen:,} candidate records",
                                candidates_seen,
                                None,
                            )
                        inspect_for_self = b"nyxloom-harness" in raw_record.lower()
                        inspect_for_result = bool(
                            search_filter is not None
                            and search_filter.tool_call_ids
                            and any(
                                marker in raw_record
                                for marker in (b"tool_result", b"function_call_output", b"tool_output")
                            )
                        )
                        if search_filter is not None and (inspect_for_self or inspect_for_result):
                            try:
                                record = json.loads(raw_record.decode("utf-8", errors="replace"))
                            except json.JSONDecodeError:
                                record = None
                            if record is not None and _search_record_is_self(record, search_filter):
                                continue
                        session_counts = counts.get(path_text, Counter())
                        active_terms = _active_query_terms(
                            session_counts, terms, frequency_cap,
                        )
                        if not active_terms:
                            continue
                        if (
                            len(active_terms) != len(terms)
                            and not _raw_bytes_may_match(
                                raw_record, active_terms, term_match,
                            )
                        ):
                            continue
                        if (
                            executor is None
                            and (
                                parallel_workers <= 1
                                or candidates_seen < _RIPGREP_PARALLEL_AFTER_CANDIDATES
                            )
                        ):
                            _merge_capped_count_increments(
                                counts,
                                _count_ripgrep_batch(
                                    ((path_text, raw_record),),
                                    {path_text: Counter(counts.get(path_text, Counter()))},
                                    terms,
                                    term_match,
                                    frequency_cap,
                                ),
                                frequency_cap,
                            )
                            continue
                        if executor is None:
                            executor = ProcessPoolExecutor(
                                max_workers=parallel_workers,
                                mp_context=multiprocessing.get_context("spawn"),
                            )
                            _report(
                                progress,
                                f"Counting {client} candidates with {parallel_workers} workers",
                            )
                        record_size = len(raw_path) + len(raw_record)
                        if record_size > _RIPGREP_BATCH_BYTE_LIMIT:
                            if queued_records:
                                _submit_ripgrep_batch(
                                    executor,
                                    pending,
                                    queued_records,
                                    counts,
                                    terms,
                                    term_match,
                                    frequency_cap,
                                    parallel_workers,
                                )
                                queued_bytes = 0
                            _merge_capped_count_increments(
                                counts,
                                _count_ripgrep_batch(
                                    ((path_text, raw_record),),
                                    {path_text: Counter(counts.get(path_text, Counter()))},
                                    terms,
                                    term_match,
                                    frequency_cap,
                                ),
                                frequency_cap,
                            )
                            continue
                        if queued_records and (
                            len(queued_records) >= _RIPGREP_BATCH_RECORD_LIMIT
                            or queued_bytes + record_size > _RIPGREP_BATCH_BYTE_LIMIT
                        ):
                            _submit_ripgrep_batch(
                                executor,
                                pending,
                                queued_records,
                                counts,
                                terms,
                                term_match,
                                frequency_cap,
                                parallel_workers,
                            )
                            queued_bytes = 0
                        queued_records.append((path_text, raw_record))
                        queued_bytes += record_size
                        if (
                            len(queued_records) >= _RIPGREP_BATCH_RECORD_LIMIT
                            or queued_bytes >= _RIPGREP_BATCH_BYTE_LIMIT
                        ):
                            _submit_ripgrep_batch(
                                executor,
                                pending,
                                queued_records,
                                counts,
                                terms,
                                term_match,
                                frequency_cap,
                                parallel_workers,
                            )
                            queued_bytes = 0
                    process_completed = True
                finally:
                    process.stdout.close()
                    if not process_completed and process.poll() is None:
                        process.terminate()
                    return_code = process.wait()
                if return_code not in (0, 1):
                    stderr_file.seek(0)
                    details = stderr_file.read().decode("utf-8", errors="replace").strip()
                    detail_text = f": {details}" if details else ""
                    raise SearchError(
                        f"ripgrep could not search {client} session transcripts "
                        f"(exit {return_code}){detail_text}"
                    )
        if executor is not None:
            if queued_records:
                _submit_ripgrep_batch(
                    executor,
                    pending,
                    queued_records,
                    counts,
                    terms,
                    term_match,
                    frequency_cap,
                    parallel_workers,
                )
            while pending:
                _collect_ripgrep_batch(pending, counts, frequency_cap)
        completed = True
    finally:
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=not completed)
    return counts


def _add_text(
    counts: Counter[str],
    value: Any,
    terms: tuple[str, ...] | None = None,
    term_match: str = "exact",
    *,
    term_frequency_cap: int | None = None,
) -> None:
    if terms is not None and term_frequency_cap is None:
        term_frequency_cap = _TERM_FREQUENCY_CAP
    query_pattern = (
        _query_text_pattern(terms, term_match)
        if terms is not None
        else None
    )
    for text in _text_values(value):
        if terms is None:
            counts.update(token.casefold() for token in _WORD.findall(text))
            continue
        if query_pattern is not None and text.isascii():
            assert term_frequency_cap is not None
            active_terms = _active_query_terms(
                counts, terms, term_frequency_cap,
            )
            cursor = 0
            while active_terms:
                active_pattern = _query_text_pattern(active_terms, term_match)
                if active_pattern is None:
                    break
                restart = False
                for match in active_pattern.finditer(text, cursor):
                    token = match.group().casefold()
                    if term_match == "prefix":
                        for term in active_terms:
                            if token.startswith(term):
                                counts[term] += 1
                    else:
                        counts[token] += 1
                    remaining_terms = _active_query_terms(
                        counts, active_terms, term_frequency_cap,
                    )
                    if remaining_terms != active_terms:
                        active_terms = remaining_terms
                        cursor = match.end()
                        restart = True
                        break
                if not restart:
                    break
            continue
        assert term_frequency_cap is not None
        active_terms = _active_query_terms(
            counts, terms, term_frequency_cap,
        )
        if not active_terms:
            continue
        for match in _WORD.finditer(text):
            token = match.group().casefold()
            for term in active_terms:
                if token == term or (term_match == "prefix" and token.startswith(term)):
                    counts[term] += 1
            active_terms = _active_query_terms(
                counts, active_terms, term_frequency_cap,
            )
            if not active_terms:
                break


def _jsonl_content(
    path: Path,
    terms: tuple[str, ...] | None = None,
    *,
    term_match: str = "exact",
    progress: Progress | None = None,
    client: str | None = None,
    index: int | None = None,
    total: int | None = None,
    search_filter: _SearchRecordFilter | None = None,
) -> tuple[Counter[str], str | None]:
    counts: Counter[str] = Counter()
    last_activity: str | None = None
    if terms is not None and search_filter is None:
        search_filter = _SearchRecordFilter(terms, set())
    if terms is not None:
        filtered_counts = _filtered_jsonl_counts(
            path,
            terms,
            term_match,
            progress=progress,
            client=client,
            index=index,
            total=total,
            search_filter=search_filter,
        )
        if filtered_counts is not None:
            last_activity = (
                _jsonl_last_activity(
                    path,
                    progress=progress,
                    client=client,
                    index=index,
                    total=total,
                )
                if filtered_counts
                else None
            )
            return filtered_counts, last_activity
    try:
        with path.open("rb") as source:
            for line_number, raw_line in enumerate(source, 1):
                inspect_for_self = b"nyxloom-harness" in raw_line.lower()
                if (
                    terms is None
                    or (
                            (active_terms := _active_query_terms(
                                counts, terms, _RECORD_FREQUENCY_CAP,
                            ))
                        and _raw_bytes_may_match(raw_line, active_terms, term_match)
                    )
                    or inspect_for_self
                ):
                    line = raw_line.decode("utf-8", errors="replace")
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        record = None
                    if record is not None:
                        if terms is None:
                            _add_text(counts, record)
                        elif not _search_record_is_self(record, search_filter):
                            _add_record_text(counts, record, terms, term_match)
                        if (
                            isinstance(record, dict)
                            and isinstance(record.get("timestamp"), str)
                        ):
                            last_activity = record["timestamp"]
                if progress is not None and line_number % 4096 == 0:
                    _report(
                        progress,
                        f"Scanning {client or 'session'} transcript {path.name}: "
                        f"{line_number:,} records",
                        index,
                        total,
                    )
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise SearchError(f"could not read session transcript {path}: {exc}") from exc
    if terms is not None and counts:
        last_activity = _jsonl_last_activity(
            path,
            progress=progress,
            client=client,
            index=index,
            total=total,
        )
    return counts, last_activity


def _jsonl_last_activity(
    path: Path,
    *,
    progress: Progress | None = None,
    client: str | None = None,
    index: int | None = None,
    total: int | None = None,
) -> str | None:
    """Read the newest source-order root timestamp after a query match."""
    chunk_size = _ACTIVITY_CHUNK_SIZE
    progress_step = _PROGRESS_BYTE_STEP
    try:
        with path.open("rb") as source:
            source.seek(0, 2)
            file_size = source.tell()
            position = file_size
            # Chunks are retained as pieces until a line boundary is found.
            # Appending a growing carry buffer to every earlier chunk makes a
            # single huge final JSONL record quadratic in copied bytes.
            carry_parts: list[bytes] = []
            last_progress = 0
            while position > 0:
                read_size = min(chunk_size, position)
                position -= read_size
                source.seek(position)
                block = source.read(read_size)
                lines = block.split(b"\n")
                if len(lines) == 1:
                    carry_parts.append(block)
                else:
                    # The final segment in this chunk joins any pieces read
                    # from later chunks. Join those pieces once, at the line
                    # boundary, then continue toward older complete records.
                    raw_line = lines[-1] + b"".join(reversed(carry_parts))
                    carry_parts = [lines[0]] if lines[0] else []
                    candidates = [raw_line, *reversed(lines[1:-1])]
                    for raw_line in candidates:
                        if not raw_line:
                            continue
                        if b'"timestamp"' not in raw_line and b"\\u" not in raw_line:
                            continue
                        line = raw_line.decode("utf-8", errors="replace")
                        try:
                            record = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(record, dict) and isinstance(record.get("timestamp"), str):
                            return record["timestamp"]
                scanned = file_size - position
                if progress is not None and scanned - last_progress >= progress_step:
                    _report(
                        progress,
                        f"Reading {client or 'session'} activity from {path.name}",
                        scanned,
                        file_size,
                    )
                    last_progress = scanned
            if carry_parts:
                raw_line = b"".join(reversed(carry_parts))
                if b'"timestamp"' in raw_line or b"\\u" in raw_line:
                    line = raw_line.decode("utf-8", errors="replace")
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        return None
                    if isinstance(record, dict) and isinstance(record.get("timestamp"), str):
                        return record["timestamp"]
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise SearchError(f"could not read session activity from {path}: {exc}") from exc
    return None


def _activity_epoch(timestamp: str | None) -> float | None:
    """Convert a source activity timestamp to epoch seconds for the fallback."""
    if not isinstance(timestamp, str) or not timestamp.strip():
        return None
    try:
        parsed = datetime.fromisoformat(timestamp.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _current_fallback_epoch(session: IndexedSession) -> float | None:
    """Use transcript activity for OpenCode, whose store may be touched by other sessions."""
    if session.client == "opencode":
        return _activity_epoch(session.last_activity)
    return session.modified_epoch


def _index_timestamp(value: Any) -> str | None:
    """Normalize a source timestamp to UTC ISO text without inventing one."""
    if isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)):
            seconds = value / 1000 if abs(value) >= 100_000_000_000 else value
            parsed = datetime.fromtimestamp(seconds, tz=timezone.utc)
        elif isinstance(value, str) and value.strip():
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            parsed = parsed.astimezone(timezone.utc)
        else:
            return None
    except (OverflowError, OSError, TypeError, ValueError):
        return None
    return parsed.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _index_role(client: str, record: dict[str, Any]) -> str:
    record_type = record.get("type")
    if client == "claude":
        if record_type in ("user", "assistant"):
            if record_type == "user" and any(
                item.get("type") == "tool_result" for item in _walk_mappings(record)
            ):
                return "tool"
            return str(record_type)
        if record_type in ("tool_result", "tool_output"):
            return "tool"
        return "other"
    if client == "codex":
        payload = record.get("payload")
        if not isinstance(payload, dict):
            return "other"
        if record_type == "event_msg":
            projection = codex.message_projection(record)
            return projection[0] if projection is not None else "other"
        if record_type == "response_item":
            if payload.get("type") in ("message", "reasoning"):
                return "other"
            if payload.get("type") in ("function_call", "function_call_output"):
                return "tool"
        return "other"
    if client == "pi":
        message = record.get("message")
        if record_type == "message" and isinstance(message, dict):
            role = message.get("role")
            if role in ("user", "assistant"):
                return str(role)
            if role in ("toolResult", "bashExecution"):
                return "tool"
            if role in ("branchSummary", "compactionSummary", "custom"):
                return "user"
        if record_type in ("branch_summary", "compaction", "compaction_end", "custom_message"):
            return "user"
        return "other"
    role = record.get("role")
    if role in ("user", "assistant"):
        return str(role)
    if role in ("tool", "toolResult"):
        return "tool"
    return "other"


def _index_record(
    client: str,
    record: dict[str, Any],
    *,
    self_search: bool = False,
    search_command: str = "",
) -> dict[str, object]:
    """Return the role, content and session metadata carried by one record."""
    role = _index_role(client, record)
    if client == "codex" and record.get("type") == "event_msg":
        projection = codex.message_projection(record)
        text = projection[1] if projection is not None else ""
    elif client == "codex" and record.get("type") == "session_meta":
        # Keep title/cwd/parent metadata below, without indexing runtime fields.
        text = ""
    elif client == "claude" and record.get("type") in {"custom-title", "ai-title"}:
        # Title text is stored in the session metadata row, not as a transcript
        # record that could inflate matches or BM25 document length.
        text = ""
    elif client == "codex" and record.get("type") == "response_item" and isinstance(
        record.get("payload"), dict
    ) and record["payload"].get("type") in {"message", "reasoning"}:
        text = ""
    else:
        text = "\n".join(_text_values(record))
    if client == "claude":
        text = strip_system_reminders(text)
    lower = " ".join(text.casefold().split())
    subtype = record.get("subtype")
    record_type = record.get("type")
    synthetic = (
        lower.startswith("this session is being continued from a previous conversation")
        or "base directory for this skill:" in lower
        or bool(re.match(r"^/compact(?:\s|$)", lower))
        or (isinstance(subtype, str) and subtype in {"compact_summary", "compact_boundary"})
        or (isinstance(record_type, str) and record_type in {
            "branch_summary", "compaction", "compaction_end", "custom_message",
            "compacted",
        })
        or record.get("isCompactSummary") is True
    )
    if client == "claude":
        synthetic = synthetic or any((
            claude_code.is_framing_record(record),
            claude_code.is_interrupted_record(record),
            claude_code.is_api_error_record(record),
        )) or (bool(text.strip()) and claude_code.is_harness_tag_only(text))
    if client == "pi":
        message = record.get("message")
        message_role = message.get("role") if isinstance(message, dict) else None
        if isinstance(message_role, str) and message_role in {
            "branchSummary", "compactionSummary", "custom", "system",
        }:
            synthetic = True

    payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
    time_value = record.get("timestamp")
    if time_value is None:
        time_value = record.get("time")
    if isinstance(time_value, dict):
        time_value = time_value.get("created") or time_value.get("updated")
    timestamp = _index_timestamp(time_value)
    if timestamp is None and isinstance(payload, dict):
        timestamp = _index_timestamp(payload.get("timestamp"))

    title_value: Any = None
    title_priority = 0
    if client == "claude":
        if isinstance(record_type, str) and record_type in {"custom-title", "ai-title"}:
            title_value = (
                record.get("customTitle") or record.get("aiTitle")
                or record.get("title") or record.get("content")
            )
            title_priority = 2 if record_type == "custom-title" else 1
    elif client == "opencode":
        title_value = record.get("title")
        title_priority = 1
    elif client == "codex" and isinstance(payload, dict):
        title_value = payload.get("title")
        title_priority = 1
    cwd = record.get("cwd")
    if not isinstance(cwd, str) and isinstance(payload, dict):
        cwd = payload.get("cwd")
    parent_id = record.get("forked_from_id") or record.get("parent_id")
    if not isinstance(parent_id, str) and isinstance(payload, dict):
        parent_id = payload.get("forked_from_id") or payload.get("parent_thread_id")

    return {
        "role": role,
        "kind": (
            METADATA_KIND
            if (
                client == "codex" and record_type == "session_meta"
                or client == "claude" and record_type in {"custom-title", "ai-title"}
            )
            else "record"
        ),
        "timestamp": timestamp,
        "text": text,
        "synthetic": synthetic,
        "self_search": self_search,
        "search_command": search_command,
        "title": title_value if isinstance(title_value, str) else None,
        "title_priority": title_priority,
        "cwd": cwd if isinstance(cwd, str) else None,
        "parent_id": parent_id if isinstance(parent_id, str) else None,
    }


def _date_value(value: str, date_order: str | None) -> datetime:
    text = value.strip()
    for fmt in ("%Y-%m-%d",):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    if "." not in text:
        raise SearchUsageError(f"invalid date {value!r}; use YYYY-MM-DD or DD.MM.YYYY")
    formats = {"dmy": "%d.%m.%Y", "mdy": "%m.%d.%Y"}
    if date_order is not None:
        try:
            return datetime.strptime(text, formats[date_order]).replace(tzinfo=timezone.utc)
        except (KeyError, ValueError) as exc:
            raise SearchUsageError(
                f"invalid date {value!r} for --date-order {date_order}"
            ) from exc
    valid: dict[str, datetime] = {}
    for order, fmt in formats.items():
        try:
            valid[order] = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    if len(valid) == 1:
        return next(iter(valid.values()))
    if len(valid) == 2 and valid["dmy"] != valid["mdy"]:
        raise SearchUsageError(
            f"ambiguous date {value!r}; choose --date-order dmy or --date-order mdy"
        )
    if valid:
        return next(iter(valid.values()))
    raise SearchUsageError(f"invalid date {value!r}; use YYYY-MM-DD or DD.MM.YYYY")


def _date_window(
    *, on_date: str | None = None, from_date: str | None = None,
    to_date: str | None = None, date_order: str | None = None,
) -> tuple[str | None, str | None]:
    if on_date and (from_date or to_date):
        raise SearchUsageError("--on cannot be combined with --from or --to")
    if date_order not in (None, "dmy", "mdy"):
        raise SearchUsageError("--date-order must be dmy or mdy")
    start = _date_value(on_date, date_order) if on_date else (
        _date_value(from_date, date_order) if from_date else None
    )
    end = _date_value(to_date, date_order) if to_date else (
        _date_value(on_date, date_order) if on_date else None
    )
    if start is not None and end is not None and start > end:
        raise SearchUsageError("--from must be on or before --to")
    lower = (
        start.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        if start else None
    )
    upper = (end.replace(hour=0, minute=0, second=0, microsecond=0)
             .timestamp() + 86_400 if end else None)
    until = (
        datetime.fromtimestamp(upper, tz=timezone.utc)
        .isoformat(timespec="milliseconds").replace("+00:00", "Z")
        if upper else None
    )
    return lower, until


def _validate_search_options(
    query: str,
    terms: tuple[str, ...],
    *,
    clients: Sequence[str],
    sort_by: str,
    word_match: str,
    term_match: str,
    fast: bool,
    index_path: str | Path | None,
    reindex: bool,
    role: str,
    phrase: str | None,
    include_synthetic: bool,
    include_subagents: bool,
    on_date: str | None,
    from_date: str | None,
    to_date: str | None,
    date_order: str | None,
    active_on: str | None,
    explain: bool,
) -> tuple[str | None, str | None]:
    """Validate search semantics once, before discovery or index refresh."""
    if not terms:
        raise SearchUsageError("query must contain at least one searchable word")
    unknown_clients = [name for name in clients if name not in CLIENTS]
    if unknown_clients:
        raise SearchUsageError(
            f"unknown client {unknown_clients[0]!r}; expected one of: {', '.join(CLIENTS)}"
        )
    if sort_by not in SORT_ORDERS:
        raise SearchUsageError(
            f"unknown sort order {sort_by!r}; expected one of: {', '.join(SORT_ORDERS)}"
        )
    if word_match not in WORD_MATCHES:
        raise SearchUsageError(
            f"unknown word match mode {word_match!r}; expected one of: {', '.join(WORD_MATCHES)}"
        )
    if term_match not in TERM_MATCHES:
        raise SearchUsageError(
            f"unknown term match mode {term_match!r}; expected one of: {', '.join(TERM_MATCHES)}"
        )
    if role not in ("user", "assistant", "any"):
        raise SearchUsageError("--role must be user, assistant, or any")
    if phrase is not None and _WORD.search(phrase) is None:
        raise SearchUsageError("--phrase must contain at least one searchable word")
    if active_on and role == "assistant":
        raise SearchUsageError("--active-on ranks operator discussion and cannot be combined with --role assistant")
    if active_on and (on_date or from_date or to_date):
        raise SearchUsageError("--active-on cannot be combined with --on, --from, or --to")
    if fast and index_path is not None:
        raise SearchUsageError("--fast cannot be combined with the indexed session-card search")
    if fast and reindex:
        raise SearchUsageError("--fast cannot be combined with --reindex")
    if fast and not all(token.isascii() for token in _WORD.findall(query)):
        raise SearchUsageError("--fast currently supports ASCII query words only")

    non_indexed = fast or index_path is None
    if non_indexed:
        unsupported = [
            flag for flag, requested in (
                ("--phrase", phrase is not None),
                ("--role", role != "any"),
                ("--include-synthetic", include_synthetic),
                ("--include-subagents", include_subagents),
                ("--on", on_date is not None),
                ("--from", from_date is not None),
                ("--to", to_date is not None),
                ("--active-on", active_on is not None),
                ("--date-order", date_order is not None),
                ("--explain", explain),
            ) if requested
        ]
        if unsupported and fast:
            raise SearchUsageError(
                f"--fast cannot be combined with {', '.join(unsupported)}"
            )
        if reindex:
            mode = "--fast" if fast else "--no-index"
            raise SearchUsageError(f"{mode} cannot be combined with --reindex")
        if unsupported:
            raise SearchUsageError(
                f"--no-index supports basic word search only; remove {', '.join(unsupported)}"
            )
        if fast and (
            not clients or any(name not in ("codex", "claude") for name in clients)
        ):
            raise SearchUsageError(
                "--fast supports Codex and Claude JSONL stores only; select only "
                "--client codex and/or --client claude"
            )
        return None, None

    return _date_window(
        on_date=on_date or active_on,
        from_date=from_date,
        to_date=to_date,
        date_order=date_order,
    )


def _fts_expression(
    terms: tuple[str, ...], term_match: str, *, all_terms: bool = False,
) -> str:
    suffix = "*" if term_match == "prefix" else ""
    joiner = " AND " if all_terms else " OR "
    return joiner.join(
        f'"{term.replace(chr(34), chr(34) * 2)}"{suffix}' for term in terms
    )


def _indexed_match_terms(
    text: str, terms: tuple[str, ...], term_match: str,
) -> tuple[str, ...]:
    tokens = tuple(token.casefold() for token in _WORD.findall(text))
    return tuple(
        term for term in terms
        if any(token == term or (term_match == "prefix" and token.startswith(term)) for token in tokens)
    )


def _iter_jsonl_index_records(
    client: str,
    sessions: Sequence[_DiscoveredSession],
    *,
    source_kind: str | None = None,
) -> Iterator[tuple[str, dict[str, object]]]:
    from .session_extract.adapters import claude_code, reasonix

    if client == "controller":
        for session in sessions:
            source = Path(session.source).resolve()
            try:
                with source.open("r", encoding="utf-8", errors="replace") as stream:
                    for line in stream:
                        try:
                            raw = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(raw, dict):
                            continue
                        for projected in project_controller_run_record(
                            raw, source_path=source, run_id=session.session_id,
                            parent_session_id=session.parent_id,
                        ):
                            yield session.session_id, {
                                "role": projected.role,
                                "projection_role": projected.role,
                                "kind": METADATA_KIND if projected.kind == "metadata" else "record",
                                "timestamp": projected.timestamp,
                                "text": projected.text,
                                "synthetic": projected.synthetic,
                                "projection_kind": projected.kind,
                                "record_type": projected.record_type,
                                "source_kind": projected.source_kind,
                                "metadata_fields": dict(projected.metadata_fields or {}),
                                "parent_id": session.parent_id,
                            }
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise SearchError(f"could not read controller run log {source}: {exc}") from exc
        return

    adapters = {
        "claude": claude_code,
        "codex": codex,
        "pi": pi,
        "reasonix": reasonix,
    }
    adapter = adapters.get(client)
    if adapter is None:
        raise SearchError(f"no shared record projection is registered for {client!r}")
    by_path: dict[str, list[_DiscoveredSession]] = {}
    for session in sessions:
        by_path.setdefault(str(Path(session.source).resolve()), []).append(session)
    search_filters: dict[str, _SearchRecordFilter] = {
        path: _SearchRecordFilter((), set()) for path in by_path
    }
    for path_text, path_sessions in by_path.items():
        session_id = path_sessions[0].session_id
        source = Path(path_text)
        try:
            with source.open("r", encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    state = search_filters[path_text]
                    contains_search_command = _SEARCH_COMMAND_MARKER.search(line) is not None
                    may_contain_result = bool(state.tool_call_ids) and any(
                        marker in line for marker in _SEARCH_RESULT_MARKERS
                    )
                    self_search = (
                        _search_record_is_self(record, state)
                        if contains_search_command or may_contain_result else False
                    )
                    search_command = (
                        _search_tool_command(record)
                        if self_search and contains_search_command else ""
                    )
                    source_path = Path(path_text)
                    source_session = path_sessions[0]
                    subagent_id = None
                    parent_session_id = source_session.parent_id
                    if client == "claude" and source_path.parent.name == "subagents":
                        subagent_id = source_path.stem.removeprefix("agent-")
                        if not parent_session_id:
                            parent_session_id = source_path.parent.parent.name
                    for projected in adapter.project_record(
                        record,
                        source_path=source_path,
                        session_id=session_id,
                        parent_session_id=parent_session_id,
                        subagent_id=source_session.subagent_id or subagent_id,
                        cwd=source_session.cwd,
                        **({"source_kind": source_kind}
                           if client == "pi" and source_kind is not None else {}),
                    ):
                        fields = dict(projected.metadata_fields or {})
                        for field_name, field_value in (
                            ("spawn_depth", source_session.spawn_depth),
                            ("agent_type", source_session.agent_type),
                            ("description", source_session.description),
                        ):
                            if field_value is not None:
                                fields[field_name] = str(field_value)
                        role = {
                            "operator": "user", "assistant": "assistant",
                            "tool": "tool", "agent": "other", "system": "other",
                            "metadata": "meta", "document": "other",
                        }[projected.role]
                        projection_kind = projected.kind
                        legacy_kind = METADATA_KIND if projection_kind == "metadata" else "record"
                        title = fields.get("title")
                        title_priority = (
                            2 if client == "claude" and record.get("type") == "custom-title"
                            else 1
                        )
                        yield session_id, {
                            "role": role,
                            "projection_role": projected.role,
                            "kind": legacy_kind,
                            "timestamp": projected.timestamp,
                            "text": projected.text,
                            "synthetic": (
                                projected.synthetic
                                or projection_kind in {"synthetic", "lifecycle"}
                            ),
                            "self_search": self_search,
                            "search_command": search_command,
                            "title": title,
                            "title_priority": title_priority if title else 0,
                            "cwd": fields.get("cwd"),
                            "parent_id": fields.get("parent_session_id") or parent_session_id,
                            "projection_kind": projection_kind,
                            "record_type": projected.record_type,
                            "source_kind": projected.source_kind,
                            "metadata_fields": fields,
                        }
        except FileNotFoundError:
            return
        except OSError as exc:
            raise SearchError(f"could not read session transcript {source}: {exc}") from exc


def _iter_extra_text_index_records(
    sessions: Sequence[_DiscoveredSession],
) -> Iterator[tuple[str, dict[str, object]]]:
    """Stream explicit non-session text sources into the shared projection index."""
    for session in sessions:
        source = Path(session.source).resolve()
        try:
            with source.open("r", encoding="utf-8", errors="replace") as stream:
                for line_number, line in enumerate(stream, 1):
                    text = line.rstrip("\r\n")
                    if not text.strip():
                        continue
                    projected = project_persisted_text(
                        text, source_path=source, line=line_number,
                    )
                    yield session.session_id, {
                        "role": "document",
                        "projection_role": projected.role,
                        "kind": "record",
                        "timestamp": projected.timestamp,
                        "text": projected.text,
                        "synthetic": projected.synthetic,
                        "projection_kind": projected.kind,
                        "record_type": projected.record_type,
                        "source_kind": projected.source_kind,
                        "metadata_fields": dict(projected.metadata_fields or {}),
                    }
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise SearchError(f"could not read explicit text source {source}: {exc}") from exc


def _refresh_search_index(
    selected: Sequence[str],
    discovered: Mapping[str, Sequence[_DiscoveredSession]],
    *,
    source_roots: tuple[Path, ...] | None,
    index_path: str | Path | None,
    reindex: bool,
    strict_clients: bool,
    progress: Progress | None,
    prune_index: bool = True,
):
    from .harness_index import HarnessSearchIndex

    try:
        index = HarnessSearchIndex(index_path)
    except RuntimeError as exc:
        raise SearchError(str(exc)) from exc
    active_sources: dict[str, set[str]] = {client: set() for client in selected}
    failed_clients: set[str] = set()
    skipped: list[SkippedStore] = []
    updated = 0
    reused = 0
    for client in selected:
        try:
            sessions = list(discovered.get(client, ()))
            by_source: dict[str, list[_DiscoveredSession]] = {}
            for session in sessions:
                source = str(Path(session.source).expanduser().resolve())
                by_source.setdefault(source, []).append(session)
            fingerprints = index.source_fingerprints(client)

            for source_text, source_sessions in by_source.items():
                source = Path(source_text)
                try:
                    source_stat = source.stat()
                except FileNotFoundError:
                    # Do not keep a cached hit for a source that vanished
                    # between discovery and refresh.
                    continue
                except OSError as exc:
                    raise SearchError(
                        f"could not inspect indexed {client} source {source}: {exc}"
                    ) from exc
                source_size = source_stat.st_size
                source_mtime_ns = source_stat.st_mtime_ns
                source_modified_epoch = source_stat.st_mtime
                if client == "opencode":
                    # SQLite may keep recent writes in the WAL while the main
                    # database timestamp and size remain unchanged.
                    wal_path = source.with_name(source.name + "-wal")
                    try:
                        wal_stat = wal_path.stat()
                    except FileNotFoundError:
                        pass
                    except OSError as exc:
                        raise SearchError(
                            f"could not inspect indexed OpenCode WAL {wal_path}: {exc}"
                        ) from exc
                    else:
                        source_size += wal_stat.st_size
                        source_mtime_ns = max(source_mtime_ns, wal_stat.st_mtime_ns)
                        source_modified_epoch = max(source_modified_epoch, wal_stat.st_mtime)

                active_sources[client].add(source_text)
                if not reindex and fingerprints.get(source_text) == (
                    source_size, source_mtime_ns,
                ):
                    reused += 1
                    continue

                defaults: dict[str, dict[str, object]]
                if client == "opencode":
                    defaults, records = _opencode_index_input(source)
                    for session in source_sessions:
                        values = defaults.setdefault(session.session_id, {})
                        values["parent_id"] = values.get("parent_id") or session.parent_id
                        values["title"] = values.get("title") or session.title
                        values["cwd"] = values.get("cwd") or session.cwd
                        values["last_activity"] = values.get("last_activity") or session.last_activity
                        values["modified_epoch"] = source_modified_epoch
                        values["title_priority"] = 1 if values.get("title") else 0
                        metadata_fields = dict(values.get("metadata_fields") or {})
                        metadata_fields.update({
                            "session_id": session.session_id,
                            "parent_session_id": session.parent_id or "",
                            "title": values.get("title") or "",
                            "cwd": values.get("cwd") or "",
                            "project": values.get("cwd") or "",
                            "source_kind": "opencode-session",
                            "source_path": source_text,
                        })
                        values["metadata_fields"] = metadata_fields
                elif client == "extra":
                    defaults = {
                        session.session_id: {
                            "parent_id": None,
                            "title": None,
                            "cwd": None,
                            "last_activity": None,
                            "modified_epoch": source_stat.st_mtime,
                            "metadata_fields": {
                                "session_id": session.session_id,
                                "source_kind": "extra-text",
                                "source_path": source_text,
                            },
                        }
                        for session in source_sessions
                    }
                    records = _iter_extra_text_index_records(source_sessions)
                else:
                    source_kind = {
                        "claude": "claude-transcript",
                        "codex": "codex-rollout",
                        "pi": "pi-stored-session",
                        "reasonix": "reasonix-transcript",
                        "controller": "controller-run-log",
                    }[client]
                    if client == "pi":
                        from .session_extract.adapters import pi

                        try:
                            source_kind = pi.classify_source_kind(source)
                        except OSError as exc:
                            raise SearchError(
                                f"could not classify Pi source {source}: {exc}"
                            ) from exc
                    defaults = {}
                    for session in source_sessions:
                        parent_id = session.parent_id
                        if client == "claude" and source.parent.name == "subagents":
                            parent_id = source.parent.parent.name
                        subagent_id = (
                            session.session_id
                            if client == "claude" and source.parent.name == "subagents"
                            else None
                        )
                        defaults[session.session_id] = {
                            "parent_id": parent_id,
                            "title": session.title,
                            "cwd": session.cwd,
                            "last_activity": session.last_activity,
                            "modified_epoch": source_stat.st_mtime,
                            "metadata_fields": {
                                "session_id": session.session_id,
                                "cwd": session.cwd or "",
                                "project": session.cwd or "",
                                "parent_session_id": parent_id or "",
                                "subagent_id": subagent_id or "",
                                "source_kind": source_kind,
                                "source_path": source_text,
                                "spawn_depth": (
                                    str(session.spawn_depth)
                                    if session.spawn_depth is not None else ""
                                ),
                                "agent_type": session.agent_type or "",
                                "description": session.description or "",
                            },
                        }
                    records = _iter_jsonl_index_records(
                        client, source_sessions, source_kind=source_kind,
                    )

                changed = index.refresh_source(
                    client=client,
                    source=source,
                    size=source_size,
                    mtime_ns=source_mtime_ns,
                    sessions=defaults,
                    records=records,
                    force=reindex,
                )
                if changed:
                    updated += 1
                    _report(progress, f"Indexed {client} session source {source.name}")
                else:
                    reused += 1

            if prune_index:
                index.prune_scope(
                    client=client,
                    active_sources=active_sources[client],
                    roots=source_roots,
                )
        except (RuntimeError, SearchError) as exc:
            if strict_clients:
                raise SearchError(str(exc)) from exc
            failed_clients.add(client)
            active_sources[client].clear()
            skipped.append(SkippedStore(client, " ".join(str(exc).splitlines())))
    active = {
        (client, source)
        for client, sources in active_sources.items()
        for source in sources
    }
    return index, updated, reused, active, failed_clients, skipped


def _git_project_root(path: Path) -> Path | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--show-toplevel"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return Path(value).resolve() if value else None


def _extra_files(paths: Sequence[str | Path]) -> tuple[Path, ...]:
    """Expand explicit files/directories without following directory symlinks."""
    files: list[Path] = []
    seen_files: set[tuple[int, int] | Path] = set()
    seen_directories: set[tuple[int, int]] = set()
    pending: list[Path] = []
    for raw in paths:
        path = Path(raw).expanduser()
        try:
            resolved = path.resolve(strict=True)
            metadata = resolved.stat()
        except (OSError, RuntimeError) as exc:
            raise SearchError(f"could not inspect explicit extra source {path}: {exc}") from exc
        if stat.S_ISREG(metadata.st_mode):
            identity: tuple[int, int] | Path = (metadata.st_dev, metadata.st_ino)
            if identity not in seen_files:
                seen_files.add(identity)
                files.append(resolved)
        elif stat.S_ISDIR(metadata.st_mode):
            pending.append(resolved)
        else:
            raise SearchError(f"extra source is not a regular file or directory: {path}")

    while pending:
        directory = pending.pop()
        try:
            metadata = directory.stat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise SearchError(f"could not inspect extra source directory {directory}: {exc}") from exc
        identity = (metadata.st_dev, metadata.st_ino)
        if identity in seen_directories:
            continue
        seen_directories.add(identity)
        try:
            with os.scandir(directory) as entries:
                names = sorted(entries, key=lambda entry: entry.name)
        except OSError as exc:
            raise SearchError(f"could not read extra source directory {directory}: {exc}") from exc
        for entry in names:
            if entry.name == ".git" or entry.is_symlink():
                continue
            child = directory / entry.name
            try:
                mode = entry.stat(follow_symlinks=False).st_mode
            except OSError as exc:
                raise SearchError(f"could not inspect extra source {child}: {exc}") from exc
            if stat.S_ISDIR(mode):
                pending.append(child)
            elif stat.S_ISREG(mode):
                file_stat = entry.stat(follow_symlinks=False)
                file_identity = (file_stat.st_dev, file_stat.st_ino)
                if file_identity not in seen_files:
                    seen_files.add(file_identity)
                    files.append(child.resolve(strict=False))
    return tuple(sorted(files, key=str))


def _extra_discovered_sessions(paths: Sequence[str | Path]) -> dict[str, list[_DiscoveredSession]]:
    """Classify explicit extra sources by declared adapter schema or as text."""
    from .session_extract.adapters import (
        DetectionError, claude_code, codex, detect, opencode, pi,
    )

    discovered: dict[str, list[_DiscoveredSession]] = {}
    for source in _extra_files(paths):
        try:
            if source.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                if not opencode.sniff(source):
                    raise SearchError(f"unsupported SQLite extra source: {source}")
                for node in opencode.list_agents(source):
                    discovered.setdefault("opencode", []).append(_DiscoveredSession(
                        "opencode", node.id, node.path, node.last_ts,
                        parent_id=node.parent_id, title=node.label, cwd=node.cwd,
                    ))
                continue
            try:
                adapter = detect(source)
            except DetectionError:
                adapter = None
        except (OSError, ValueError, sqlite3.Error) as exc:
            if isinstance(exc, SearchError):
                raise
            raise SearchError(f"could not classify extra source {source}: {exc}") from exc

        if adapter is None:
            client_name = "extra"
            session_id = str(source)
            cwd = None
            parent_id = None
        elif adapter.name == "claude-code":
            client_name = "claude"
            metadata = claude_code.session_metadata(source) or {}
            session_id = str(metadata.get("session_id") or source.stem)
            cwd = metadata.get("cwd") if isinstance(metadata.get("cwd"), str) else None
            parent_id = None
        elif adapter.name == "codex":
            client_name = "codex"
            metadata = codex._first_session_meta(source) or {}
            session_id = str(metadata.get("id") or source.stem)
            cwd = metadata.get("cwd") if isinstance(metadata.get("cwd"), str) else None
            parent_id = metadata.get("forked_from_id")
            parent_id = parent_id if isinstance(parent_id, str) else None
        elif adapter.name == "pi":
            client_name = "pi"
            metadata = pi.session_header(source) or {}
            session_id = str(metadata.get("id") or source.stem)
            cwd = metadata.get("cwd") if isinstance(metadata.get("cwd"), str) else None
            parent_id = metadata.get("parentId") if isinstance(metadata.get("parentId"), str) else None
        elif adapter.name == "reasonix":
            client_name, session_id, cwd, parent_id = "reasonix", source.stem, None, None
        elif adapter.name == "codex-exec":
            client_name, session_id, cwd, parent_id = "controller", source.stem, None, None
        else:
            # OpenCode's supported source is its declared SQLite database;
            # unknown JSON event streams remain explicit persisted text.
            client_name, session_id, cwd, parent_id = "extra", str(source), None, None
        discovered.setdefault(client_name, []).append(_DiscoveredSession(
            client_name, session_id, str(source), parent_id=parent_id, cwd=cwd,
        ))
    return discovered


def _append_family_sources(
    family: Any,
    discovered: dict[str, list[_DiscoveredSession]],
    scope_diagnostics: list[ScopeDiagnostic],
    *,
    include_members: bool = True,
    include_run_logs: bool = True,
) -> None:
    for issue in family.issues:
        _append_scope_diagnostic(
            scope_diagnostics, issue, default_client=family.client,
        )
    if include_members:
        for member in family.members:
            discovered.setdefault(member.client, []).append(_DiscoveredSession(
                member.client, member.session_id, str(member.path),
                parent_id=member.parent_id, cwd=member.cwd,
                subagent_id=member.subagent_id, spawn_depth=member.spawn_depth,
                agent_type=member.agent_type, description=member.description,
            ))
    if include_run_logs:
        cwd = family.primary.cwd if family.primary is not None else None
        for source in family.run_logs:
            discovered.setdefault("controller", []).append(_DiscoveredSession(
                "controller", source.stem, str(source),
                parent_id=family.root_session_id, cwd=cwd,
            ))


def _append_scope_diagnostic(
    diagnostics: list[ScopeDiagnostic], issue: Any, *, default_client: str,
) -> None:
    diagnostic = ScopeDiagnostic(
        client=getattr(issue, "client", None) or default_client,
        code=issue.code,
        path=str(issue.path),
        disposition=issue.disposition,
        detail=issue.detail,
    )
    if diagnostic not in diagnostics:
        diagnostics.append(diagnostic)


def _record_scope_sources(
    *,
    scopes: Sequence[str],
    project_dir: str | Path | None,
    session_ref: str | None,
    extra_paths: Sequence[str | Path],
    client: str | Sequence[str] | None,
    source_roots: Sequence[str | Path] | None,
    progress: Progress | None,
) -> tuple[
    tuple[str, ...], dict[str, list[_DiscoveredSession]],
    list[SkippedStore], list[ScopeDiagnostic],
]:
    from .session_extract.locate import (
        _family_issue_client,
        resolve_project_families,
        resolve_session_family,
    )

    explicit_scopes = tuple(scopes)

    allowed_scopes = {
        "current", "project", "family", "default-stores", "codex-run-logs", "extra",
    }
    invalid = [scope for scope in scopes if scope not in allowed_scopes]
    if invalid:
        raise SearchUsageError(
            f"unknown source scope {invalid[0]!r}; expected: "
            + ", ".join(sorted(allowed_scopes))
        )
    if client is None:
        clients = None
    elif isinstance(client, str):
        clients = (client,)
    else:
        clients = tuple(dict.fromkeys(client))
    if clients is not None:
        unknown = [name for name in clients if name not in CLIENTS]
        if unknown:
            raise SearchUsageError(
                f"unknown session client {unknown[0]!r}; expected: {', '.join(CLIENTS)}"
            )

    selected_scopes = list(dict.fromkeys(scopes))
    if not selected_scopes:
        if project_dir is not None:
            selected_scopes.append("project")
        if session_ref:
            selected_scopes.append("family")
        if source_roots is not None or clients is not None:
            selected_scopes.append("default-stores")
        if extra_paths:
            selected_scopes.append("extra")
        if not selected_scopes:
            # An omitted scope is intentionally narrow: infer the current Git
            # project and exact exported sessions only. Never scan every home store.
            current_project = _git_project_root(Path.cwd())
            if current_project is not None:
                try:
                    project_scope = resolve_project_families(
                        current_project,
                        clients=tuple(clients or ("claude", "codex", "opencode", "pi")),
                    )
                except LocateError as exc:
                    raise SearchError(str(exc)) from exc
                if project_scope.families or project_scope.issues:
                    selected_scopes.append("project")
                    project_dir = current_project
            if any(_current_session_ids_by_client().values()):
                selected_scopes.append("current")
            if not selected_scopes:
                raise SearchUsageError(
                    "no source scope was supplied and the current project/session "
                    "cannot be identified; pass --scope with --project-dir, "
                    "--session-ref, --source-root, or --extra"
                )

    explicit_scope_set = set(explicit_scopes)
    if project_dir is not None and explicit_scope_set and not (
        explicit_scope_set & {"project", "codex-run-logs"}
    ):
        raise SearchUsageError(
            "--project-dir requires --scope project or --scope codex-run-logs"
        )
    if session_ref and explicit_scope_set and not (
        explicit_scope_set & {"family", "codex-run-logs"}
    ):
        raise SearchUsageError(
            "--session-ref requires --scope family or --scope codex-run-logs"
        )

    if extra_paths and "extra" not in selected_scopes:
        selected_scopes.append("extra")
    if "family" in selected_scopes and not session_ref:
        raise SearchUsageError("--scope family requires --session-ref")
    if "extra" in selected_scopes and not extra_paths:
        raise SearchUsageError("--scope extra requires at least one --extra path")
    roots = _source_roots(source_roots) if source_roots is not None else None
    if roots is not None and "default-stores" not in selected_scopes:
        raise SearchUsageError("--source-root can be used only with --scope default-stores")

    discovered: dict[str, list[_DiscoveredSession]] = {}
    skipped: list[SkippedStore] = []
    scope_diagnostics: list[ScopeDiagnostic] = []
    seen_members: set[tuple[str, str, tuple[int, int] | Path]] = set()

    def add_member(member: Any) -> None:
        source_value = getattr(member, "path", None) or getattr(member, "source", None)
        if source_value is None:
            raise SearchError("session discovery returned a member without a source path")
        source = Path(source_value).expanduser().resolve(strict=False)
        identity = _path_identity(source) or source
        key = (member.client, member.session_id, identity)
        if key in seen_members:
            return
        seen_members.add(key)
        discovered.setdefault(member.client, []).append(_DiscoveredSession(
            member.client, member.session_id, str(source),
            parent_id=getattr(member, "parent_id", None),
            cwd=getattr(member, "cwd", None),
            subagent_id=getattr(member, "subagent_id", None),
            spawn_depth=getattr(member, "spawn_depth", None),
            agent_type=getattr(member, "agent_type", None),
            description=getattr(member, "description", None),
        ))

    for scope_name in selected_scopes:
        if scope_name == "current":
            current_ids = _current_session_ids_by_client()
            current_values = [
                (name, value)
                for name, values in current_ids.items()
                for value in sorted(values)
                if clients is None or name in clients
            ]
            if not current_values:
                raise SearchUsageError(
                    "--scope current requires an exported session id for a selected client"
                )
            for name, value in current_values:
                try:
                    family = resolve_session_family(value, Path.cwd(), client=name)
                except LocateError as exc:
                    raise SearchError(str(exc)) from exc
                target = next(
                    (member for member in family.members if member.session_id == value),
                    family.primary,
                )
                if target is None:
                    raise SearchError(f"current {name} session {value!r} has no transcript")
                add_member(target)
        elif scope_name == "family":
            assert session_ref is not None
            try:
                family = resolve_session_family(
                    session_ref, Path.cwd(),
                    client=clients[0] if clients is not None and len(clients) == 1 else None,
                )
            except LocateError as exc:
                raise SearchError(str(exc)) from exc
            if clients is not None and family.client not in clients:
                raise SearchUsageError(
                    f"--session-ref resolved to {family.client}, outside the selected --client set"
                )
            _append_family_sources(family, discovered, scope_diagnostics)
        elif scope_name == "project":
            if project_dir is not None:
                requested_project = Path(project_dir).expanduser()
            else:
                requested_project = _git_project_root(Path.cwd())
                if requested_project is None:
                    raise SearchUsageError(
                        "--scope project requires --project-dir when the current Git "
                        "project cannot be identified"
                    )
            try:
                project = resolve_project_families(
                    requested_project,
                    clients=tuple(clients or ("claude", "codex", "opencode", "pi")),
                )
            except LocateError as exc:
                raise SearchError(str(exc)) from exc
            for issue in project.issues:
                _append_scope_diagnostic(
                    scope_diagnostics, issue,
                    default_client=_family_issue_client(issue),
                )
            for family in project.families:
                _append_family_sources(family, discovered, scope_diagnostics)
        elif scope_name == "codex-run-logs":
            if session_ref:
                try:
                    family_values = [resolve_session_family(session_ref, Path.cwd())]
                except LocateError as exc:
                    raise SearchError(str(exc)) from exc
            elif project_dir is not None:
                try:
                    project = resolve_project_families(
                        project_dir,
                        clients=tuple(clients or ("claude", "codex", "opencode", "pi")),
                    )
                except LocateError as exc:
                    raise SearchError(str(exc)) from exc
                family_values = list(project.families)
                for issue in project.issues:
                    _append_scope_diagnostic(
                        scope_diagnostics, issue,
                        default_client=_family_issue_client(issue),
                    )
            else:
                raise SearchUsageError(
                    "--scope codex-run-logs requires --project-dir or --session-ref"
                )
            for family in family_values:
                _append_family_sources(
                    family, discovered, scope_diagnostics,
                    include_members=False, include_run_logs=True,
                )
        elif scope_name == "default-stores":
            names = tuple(clients or CLIENTS)
            for name in names:
                try:
                    present, preflight = _probe_store(
                        name, roots, require_compatible_roots=client is not None,
                    )
                    if not present:
                        # The unselected default set includes stores a user may
                        # never have created. An absent optional store contains
                        # no searchable local history and is not a partial read;
                        # an explicitly requested client remains a skipped source.
                        if client is not None:
                            skipped.append(SkippedStore(name, "store is absent"))
                        continue
                    sessions = preflight if preflight is not None else _store_sessions(
                        name, source_roots=roots, progress=progress,
                        require_compatible_roots=client is not None,
                    )
                except SearchError as exc:
                    if client is not None:
                        raise
                    skipped.append(SkippedStore(name, " ".join(str(exc).splitlines())))
                    continue
                for session in sessions:
                    add_member(session)
        else:
            for name, sessions in _extra_discovered_sessions(extra_paths).items():
                if clients is not None and name not in clients:
                    source = sessions[0].source if sessions else "<unknown>"
                    raise SearchUsageError(
                        f"extra source {source} resolved to {name}, outside the selected "
                        f"--client set ({', '.join(clients)})"
                    )
                for session in sessions:
                    add_member(session)

    selected = tuple(
        name for name in (*CLIENTS, "reasonix", "controller", "extra")
        if discovered.get(name)
    )
    # A project may legitimately contain no sessions; its explicit diagnostics
    # remain visible without claiming that a session store was skipped.
    if not selected and not skipped and not scope_diagnostics:
        raise SearchUsageError("the selected scopes contain no searchable sources")
    deduplicated: dict[str, list[_DiscoveredSession]] = {}
    physical_session_ids: dict[tuple[str, tuple[int, int] | Path], str] = {}
    sessions_by_identity: dict[
        tuple[str, str, tuple[int, int] | Path], _DiscoveredSession
    ] = {}
    for name in selected:
        for session in discovered.get(name, ()):
            path = Path(session.source).resolve(strict=False)
            identity = _path_identity(path) or path
            if name != "opencode":
                physical_key = (name, identity)
                prior_id = physical_session_ids.get(physical_key)
                if prior_id is not None and prior_id != session.session_id:
                    raise SearchError(
                        f"{name} source {path} is associated with conflicting session "
                        f"ids {prior_id!r} and {session.session_id!r}"
                    )
                physical_session_ids[physical_key] = session.session_id
            key = (name, session.session_id, identity)
            prior = sessions_by_identity.get(key)
            if prior is None:
                sessions_by_identity[key] = dataclasses.replace(
                    session, source=str(path),
                )
                continue
            # The same physical transcript can be selected by project, family,
            # default-store, and explicit-extra scopes. Keep one source row,
            # while retaining metadata discovered by any of those routes.
            sessions_by_identity[key] = dataclasses.replace(
                prior,
                last_activity=prior.last_activity or session.last_activity,
                parent_id=prior.parent_id or session.parent_id,
                title=prior.title or session.title,
                cwd=prior.cwd or session.cwd,
                subagent_id=prior.subagent_id or session.subagent_id,
                spawn_depth=prior.spawn_depth if prior.spawn_depth is not None
                else session.spawn_depth,
                agent_type=prior.agent_type or session.agent_type,
                description=prior.description or session.description,
            )
    for (name, _session_id, _identity), session in sessions_by_identity.items():
        deduplicated.setdefault(name, []).append(session)
    return selected, deduplicated, skipped, scope_diagnostics


def _opencode_index_input(
    store: Path,
) -> tuple[dict[str, dict[str, object]], Iterator[tuple[str, dict[str, object]]]]:
    """Read OpenCode session metadata and stream its message/part records."""
    database = opencode._db_path(store)
    if database is None:
        raise SearchError(f"not an OpenCode session store: {store}")
    try:
        connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise SearchError(f"could not search OpenCode store {store}: {exc}") from exc
    try:
        connection.row_factory = sqlite3.Row
        columns = {
            str(row["name"])
            for row in connection.execute("PRAGMA table_info(session)").fetchall()
        }
        if "id" not in columns:
            raise SearchError(f"could not search OpenCode store {store}: session.id is missing")
        optional = {
            name: (name if name in columns else f"NULL AS {name}")
            for name in ("parent_id", "title", "directory", "time_created", "time_updated")
        }
        session_query = (
            "SELECT id," + ",".join(optional.values()) + " FROM session"
        )
        metadata: dict[str, dict[str, object]] = {}
        for row in connection.execute(session_query):
            session_id = str(row["id"])
            created = _index_timestamp(row["time_created"])
            updated = _index_timestamp(row["time_updated"])
            metadata[session_id] = {
                "parent_id": row["parent_id"],
                "title": row["title"],
                "cwd": row["directory"],
                "last_activity": updated or created,
                "metadata_fields": {
                    "session_id": session_id,
                    "parent_session_id": row["parent_id"],
                    "title": row["title"],
                    "cwd": row["directory"],
                    "project": row["directory"],
                },
            }
        connection.close()

        def records() -> Iterator[tuple[str, dict[str, object]]]:
            record_connection = sqlite3.connect(
                f"{database.as_uri()}?mode=ro", uri=True,
            )
            message_columns = {
                str(row[1]) for row in record_connection.execute(
                    "PRAGMA table_info(message)",
                ).fetchall()
            }
            time_column = "m.time_created" if "time_created" in message_columns else "NULL"
            query = (
                f"SELECT m.id,m.session_id,{time_column},m.data,p.data FROM message AS m "
                "LEFT JOIN part AS p ON p.message_id=m.id "
                "ORDER BY m.session_id,m.id,p.id"
            )
            current_key: tuple[str, str] | None = None
            current_session = ""
            current_time_created: object = None
            raw_items: list[str] = []
            search_filters: dict[str, _SearchRecordFilter] = {}

            for session_id, values in metadata.items():
                projected = opencode.project_session_metadata(
                    source_path=database,
                    session_id=session_id,
                    fields=values.get("metadata_fields", {}),
                )
                yield session_id, {
                    "role": "meta", "projection_role": "metadata",
                    "kind": METADATA_KIND, "text": "",
                    "synthetic": False, "projection_kind": projected.kind,
                    "record_type": projected.record_type,
                    "source_kind": projected.source_kind,
                    "metadata_fields": dict(projected.metadata_fields or {}),
                    "title": values.get("title"), "title_priority": 1,
                    "cwd": values.get("cwd"), "parent_id": values.get("parent_id"),
                }

            def convert() -> list[tuple[str, dict[str, object]]]:
                if current_key is None:
                    return []
                parsed: list[Any] = []
                for raw in raw_items:
                    try:
                        parsed.append(json.loads(raw))
                    except (TypeError, json.JSONDecodeError):
                        continue
                if not parsed:
                    return []
                message = parsed[0] if isinstance(parsed[0], dict) else {}
                if current_session not in search_filters:
                    search_filters[current_session] = _SearchRecordFilter((), set())
                state = search_filters[current_session]
                wrapper = {
                    "role": message.get("role"),
                    "message": message,
                    "parts": parsed[1:],
                    "timestamp": message.get("time", {}).get("created")
                    if isinstance(message.get("time"), dict) else current_time_created,
                }
                self_search = _search_record_is_self(wrapper, state)
                source_values = metadata.get(current_session, {})
                projected_records = opencode.project_record(
                    wrapper, source_path=database, session_id=current_session,
                    parent_session_id=(
                        source_values.get("parent_id")
                        if isinstance(source_values.get("parent_id"), str) else None
                    ),
                    cwd=(
                        source_values.get("cwd")
                        if isinstance(source_values.get("cwd"), str) else None
                    ),
                )
                out = []
                for projected in projected_records:
                    fields = dict(projected.metadata_fields or {})
                    out.append((current_session, {
                        "role": "user" if projected.role == "operator" else projected.role,
                        "projection_role": projected.role,
                        "kind": METADATA_KIND if projected.kind == "metadata" else "record",
                        "timestamp": projected.timestamp,
                        "text": projected.text,
                        "synthetic": (
                            projected.synthetic
                            or projected.kind in {"synthetic", "lifecycle"}
                        ),
                        "self_search": self_search,
                        "search_command": _search_tool_command(wrapper) if self_search else "",
                        "projection_kind": projected.kind,
                        "record_type": projected.record_type,
                        "source_kind": projected.source_kind,
                        "metadata_fields": fields,
                        "title": fields.get("title"), "title_priority": 1,
                        "cwd": fields.get("cwd"),
                        "parent_id": fields.get("parent_session_id"),
                    }))
                return out

            try:
                rows = record_connection.execute(query)
                for _message_id, session_id, time_created, message_data, part_data in rows:
                    key = (str(session_id), str(_message_id))
                    if current_key is not None and key != current_key:
                        yield from convert()
                    if key != current_key:
                        current_key = key
                        current_session = str(session_id)
                        current_time_created = time_created
                        raw_items = [message_data]
                    if part_data is not None:
                        raw_items.append(part_data)
                yield from convert()
            finally:
                record_connection.close()

        return metadata, records()
    except SearchError:
        connection.close()
        raise
    except sqlite3.Error as exc:
        connection.close()
        raise SearchError(f"could not search OpenCode store {store}: {exc}") from exc


def _resume_command(client: str, session_id: str, cwd: str | None) -> str:
    executable, flag = {
        "claude": ("claude", "--resume"),
        "codex": ("codex", "resume"),
        "opencode": ("opencode", "--session"),
        "pi": ("pi", "--session"),
    }[client]
    invocation = f"{executable} {flag} {shlex.quote(session_id)}"
    if cwd:
        return f"cd -- {shlex.quote(cwd)} && {invocation}"
    return invocation


def _extract_command(client: str, session_id: str, source: str) -> str:
    fmt = {"claude": "claude-code", "codex": "codex", "opencode": "opencode", "pi": "pi"}[client]
    command = f"nyxloom-harness extract {shlex.quote(source)} --format {fmt}"
    if client == "opencode":
        command += f" --opencode-session {shlex.quote(session_id)}"
    return command


def _search_indexed_sessions(
    query: str,
    terms: tuple[str, ...],
    *,
    selected: Sequence[str],
    discovered: Mapping[str, Sequence[_DiscoveredSession]],
    searchable_clients: Sequence[str],
    skipped: Sequence[SkippedStore],
    source_roots: tuple[Path, ...] | None,
    index_path: str | Path | None,
    reindex: bool,
    strict_clients: bool,
    sort_by: str,
    word_match: str,
    term_match: str,
    include_current: bool,
    role: str,
    phrase: str | None,
    include_synthetic: bool,
    include_subagents: bool,
    date_lower: str | None,
    date_upper: str | None,
    active_on: str | None,
    explain: bool,
    progress: Progress | None,
) -> SearchResults:
    index, updated, reused, active_sources, failed_clients, index_skips = _refresh_search_index(
        selected,
        discovered,
        source_roots=source_roots,
        index_path=index_path,
        reindex=reindex,
        strict_clients=strict_clients,
        progress=progress,
    )
    selected = tuple(client for client in selected if client not in failed_clients)
    searchable_clients = tuple(client for client in searchable_clients if client not in failed_clients)
    skipped = tuple(skipped) + tuple(index_skips)
    phrase_terms = _terms(phrase) if phrase else ()
    candidate_terms = tuple(dict.fromkeys((*terms, *phrase_terms)))
    expression = _fts_expression(candidate_terms, term_match)

    def candidate_stream() -> Iterator[Any]:
        try:
            for record in index.iter_search_records(
                expression,
                clients=selected,
                sources=active_sources,
                roles=None if role == "any" else (role,),
                since=date_lower,
                until=date_upper,
                include_synthetic=include_synthetic,
            ):
                if record.record_type != "assistant_thinking":
                    yield record
        except RuntimeError as exc:
            raise SearchError(str(exc)) from exc

    try:
        candidate_records = candidate_stream()
        all_sessions = index.get_sessions(clients=selected)
    except RuntimeError as exc:
        raise SearchError(str(exc)) from exc
    all_sessions = [
        session for session in all_sessions
        if (session.client, session.source) in active_sources
    ]
    session_by_key = {
        (session.client, session.session_id, session.source): session
        for session in all_sessions
    }
    result_data: dict[tuple[str, str, str], dict[str, Any]] = {}
    active_on_label = date_lower[:10] if active_on and date_lower else None
    phrase_normalized = " ".join(phrase.casefold().split()) if phrase else None
    for record in candidate_records:
        key = (record.client, record.session_id, record.source)
        session = session_by_key.get(key)
        if session is None:
            continue
        is_metadata = record.kind == METADATA_KIND
        if is_metadata:
            fields = (("title", record.title_text), ("prompt", record.prompt_text))
        else:
            if role != "any" and record.role != role:
                continue
            field_name = {
                "user": "operator", "assistant": "assistant", "tool": "tool",
            }.get(record.role, "other")
            fields = ((field_name, record.text),)

        matching_fields: list[tuple[str, str, tuple[str, ...]]] = []
        for field_name, text in fields:
            if not text:
                continue
            if phrase_normalized is not None:
                if not _phrase_occurs(text, phrase_normalized):
                    continue
            matched_terms = _indexed_match_terms(text, terms, term_match)
            if matched_terms:
                matching_fields.append((field_name, text, matched_terms))
        if not matching_fields:
            continue
        bucket = result_data.setdefault(key, {
            "term_fields": {term: Counter() for term in terms},
            "matched_terms": set(),
            "record_ids": set(),
            "operator_ids": set(),
            "matching_records": 0,
            "snippet": None,
            "snippet_role": None,
            "snippet_synthetic": False,
            "snippet_weight": -1,
            "same_record": False,
            "pasted": False,
            "active_operator_timestamps": [],
        })
        all_record_terms: set[str] = set()
        for field_name, text, matched_terms in matching_fields:
            for term in matched_terms:
                bucket["term_fields"][term][field_name] += 1
                bucket["matched_terms"].add(term)
                all_record_terms.add(term)
        if is_metadata:
            # Metadata is a search field, not a conversation turn.
            snippet_role = matching_fields[0][0]
            snippet_text = matching_fields[0][1]
            snippet_weight = 2
            snippet_synthetic = False
        else:
            bucket["record_ids"].add(record.ordinal)
            if record.role == "user" and not record.synthetic:
                bucket["operator_ids"].add(record.ordinal)
                if active_on and record.timestamp:
                    bucket["active_operator_timestamps"].append(record.timestamp)
            bucket["matching_records"] = len(bucket["record_ids"])
            snippet_role = record.role
            snippet_text = record.text
            snippet_weight = {"user": 5, "assistant": 3, "tool": 1}.get(record.role, 0)
            snippet_synthetic = record.synthetic
            bucket["pasted"] = bucket["pasted"] or "<pasted_content>" in record.text.casefold()
        bucket["same_record"] = bucket["same_record"] or set(terms).issubset(all_record_terms)
        if snippet_weight > bucket["snippet_weight"]:
            bucket["snippet"] = _search_snippet(snippet_text, candidate_terms)
            bucket["snippet_role"] = snippet_role
            bucket["snippet_synthetic"] = snippet_synthetic
            bucket["snippet_weight"] = snippet_weight

    current_ids_by_client = _current_session_ids_by_client()
    current_keys: set[tuple[str, str, str]] = {
        (session.client, session.session_id, session.source)
        for session in all_sessions
        if _is_current_session_id(
            session.client, session.session_id,
            current_ids_by_client.get(session.client, ()),
        )
    }
    current_ambiguity = 0
    fallback_clients = tuple(
        client for client in selected if not current_ids_by_client.get(client)
    )
    if fallback_clients:
        # Derive this per invocation. A query-specific bit stored in the
        # session row becomes stale when the query changes but the source does not.
        try:
            self_terms = tuple(dict.fromkeys(("nyxloom", "harness", "search", *terms)))
            search_calls = index.iter_search_records(
                _fts_expression(self_terms, term_match, all_terms=True),
                clients=fallback_clients,
                sources=active_sources,
                include_synthetic=True,
                exclude_self=False,
                only_self=True,
            )
        except RuntimeError as exc:
            raise SearchError(str(exc)) from exc
        recent_keys = set()
        for record in search_calls:
            key = (record.client, record.session_id, record.source)
            if not record.self_search or not _is_current_search_call(
                record.search_command, terms, term_match,
            ):
                continue
            session = session_by_key.get(key)
            if session is None:
                continue
            activity_epoch = _current_fallback_epoch(session)
            if (
                activity_epoch is not None
                and 0 <= time.time() - activity_epoch <= _CURRENT_SESSION_HEURISTIC_SECONDS
            ):
                recent_keys.add(key)
        if len(recent_keys) == 1:
            current_keys.update(recent_keys)
        elif len(recent_keys) > 1:
            current_ambiguity = len(recent_keys)
    excluded_family_ids = {
        (session.client, session.session_id)
        for session in all_sessions
        if (session.client, session.session_id, session.source) in current_keys
    }
    if not include_current and excluded_family_ids:
        # Exclude the current session and its descendants. Keep its parent and
        # siblings searchable; excluding siblings was the old family-filter bug.
        pending = set(excluded_family_ids)
        while pending:
            descendants = {
                (session.client, session.session_id)
                for session in all_sessions
                if session.parent_id is not None
                and (session.client, session.parent_id) in pending
                and (session.client, session.session_id) not in excluded_family_ids
            }
            excluded_family_ids.update(descendants)
            pending = descendants
        result_data = {
            key: value for key, value in result_data.items()
            if (key[0], key[1]) not in excluded_family_ids
        }

    term_doc_frequency = Counter(
        term
        for data in result_data.values()
        for term in terms
        if sum(data["term_fields"][term].values()) > 0
    )
    average_length = (
        sum(max(session.record_count, 1) for session in all_sessions) / len(all_sessions)
        if all_sessions else 1.0
    )
    weights = {
        "title": 8.0, "prompt": 6.0, "operator": 4.0,
        "assistant": 1.5, "tool": 0.5, "other": 0.25,
    }
    scored: list[SearchResult] = []
    for key, data in result_data.items():
        session = session_by_key[key]
        if active_on and not data["active_operator_timestamps"]:
            continue
        matched = tuple(term for term in terms if term in data["matched_terms"])
        if word_match == "all" and len(matched) < len(terms):
            continue
        score = 0.0
        breakdown: dict[str, dict[str, int]] = {}
        for term in matched:
            fields = data["term_fields"][term]
            breakdown[term] = dict(fields)
            frequency = sum(fields.get(field, 0) * weight for field, weight in weights.items())
            df = term_doc_frequency[term]
            idf = math.log(1.0 + (len(all_sessions) - df + 0.5) / (df + 0.5))
            length_norm = _BM25_K1 * (
                1.0 - _BM25_B
                + _BM25_B * max(session.record_count, 1) / average_length
            )
            score += idf * frequency / (frequency + length_norm) if frequency else 0.0
        operator_breadth = len(data["operator_ids"])
        score += min(0.75, operator_breadth * 0.05)
        if data["same_record"] and len(terms) > 1:
            score += 0.35
        if phrase and phrase_normalized:
            score += 0.5
        if active_on:
            score += min(2.0, operator_breadth * 0.1)
        title = session.title or (session.first_prompt or "")[:80] or None
        resume = _resume_command(session.client, session.session_id, session.cwd)
        result = SearchResult(
            client=session.client,
            session_id=session.session_id,
            source=session.source,
            last_activity=session.last_activity,
            matched_terms=matched,
            score=score,
            title=title,
            cwd=session.cwd,
            first_activity=session.first_activity,
            first_prompt=session.first_prompt,
            last_assistant=session.last_assistant,
            operator_turns=session.operator_turns,
            assistant_turns=session.assistant_turns,
            matching_records=int(data["matching_records"]),
            matching_operator_turns=operator_breadth,
            matched_snippet=data["snippet"],
            snippet_role=data["snippet_role"],
            parent_id=session.parent_id,
            current=(key in current_keys),
            resume_command=resume,
            extract_command=_extract_command(session.client, session.session_id, session.source),
            matched_sessions=(session.session_id,),
            field_breakdown=breakdown if explain else None,
            snippet_synthetic=bool(data["snippet_synthetic"]),
            pasted_content=bool(data["pasted"]),
            active_on_date=active_on_label,
            active_on_records=len(data["active_operator_timestamps"]),
            active_on_first=min(data["active_operator_timestamps"], default=None),
            active_on_last=max(data["active_operator_timestamps"], default=None),
        )
        scored.append(result)

    # Multiple stores or copied files may expose the same logical session id.
    # Keep one deterministic representative so duplicate sources cannot create
    # duplicate cards or inflate family counts.
    unique_scored: dict[tuple[str, str], list[SearchResult]] = {}
    for result in scored:
        identity = (result.client, result.session_id)
        unique_scored.setdefault(identity, []).append(result)
    scored = [
        max(
            candidates,
            key=lambda result: (result.score, result.last_activity or "", result.source),
        )
        for candidates in unique_scored.values()
    ]

    children: dict[tuple[str, str], dict[str, IndexedSession]] = {}
    for session in all_sessions:
        if session.parent_id:
            children.setdefault((session.client, session.parent_id), {}).setdefault(
                session.session_id, session,
            )
    if include_subagents:
        scored = [
            dataclasses.replace(
                result,
                subagent_count=len(children.get((result.client, result.session_id), ())),
            )
            for result in scored
        ]
    else:
        grouped: dict[tuple[str, str], list[SearchResult]] = {}
        for result in scored:
            family_id = result.parent_id or result.session_id
            grouped.setdefault((result.client, family_id), []).append(result)
        family_results: list[SearchResult] = []
        for (client_name, family_id), members in grouped.items():
            parent_session = next(
                (session for session in all_sessions
                 if session.client == client_name and session.session_id == family_id
                 and not session.parent_id),
                None,
            )
            parent_result = next(
                (item for item in members if item.session_id == family_id), None,
            )
            child_results = [item for item in members if item.session_id != family_id]
            best_child = max(child_results, key=lambda item: item.score, default=None)
            base = parent_result or (best_child if parent_session is None else None)
            if base is None:
                assert parent_session is not None
                base = SearchResult(
                    client=parent_session.client,
                    session_id=parent_session.session_id,
                    source=parent_session.source,
                    last_activity=parent_session.last_activity,
                    matched_terms=(),
                    score=0.0,
                    title=parent_session.title or (parent_session.first_prompt or "")[:80] or None,
                    cwd=parent_session.cwd,
                    first_activity=parent_session.first_activity,
                    first_prompt=parent_session.first_prompt,
                    last_assistant=parent_session.last_assistant,
                    operator_turns=parent_session.operator_turns,
                    assistant_turns=parent_session.assistant_turns,
                    resume_command=_resume_command(
                        parent_session.client, parent_session.session_id, parent_session.cwd,
                    ),
                    extract_command=_extract_command(
                        parent_session.client, parent_session.session_id, parent_session.source,
                    ),
                )
            score = (parent_result.score if parent_result else 0.0) + (
                0.35 * best_child.score if best_child else 0.0
            )
            evidence = max(members, key=lambda item: item.score)
            family_terms = tuple(dict.fromkeys(
                term for item in members for term in item.matched_terms
            ))
            family_breakdown: dict[str, Counter[str]] = {}
            for item in members:
                for term, fields in (item.field_breakdown or {}).items():
                    family_breakdown.setdefault(term, Counter()).update(fields)
            activity_values = [item.last_activity for item in members if item.last_activity]
            first_activity_values = [item.first_activity for item in members if item.first_activity]
            family_results.append(dataclasses.replace(
                base,
                matched_terms=family_terms,
                score=score,
                last_activity=max(activity_values, default=base.last_activity),
                first_activity=min(first_activity_values, default=base.first_activity),
                matched_snippet=evidence.matched_snippet,
                snippet_role=evidence.snippet_role,
                snippet_synthetic=evidence.snippet_synthetic,
                operator_turns=sum(item.operator_turns for item in members),
                assistant_turns=sum(item.assistant_turns for item in members),
                matching_records=sum(item.matching_records for item in members),
                matching_operator_turns=sum(item.matching_operator_turns for item in members),
                subagent_count=len(children.get((client_name, family_id), ())),
                matched_sessions=tuple(item.session_id for item in members),
                field_breakdown={term: dict(fields) for term, fields in family_breakdown.items()} or None,
                current=any(item.current for item in members),
                pasted_content=any(item.pasted_content for item in members),
                active_on_date=active_on_label,
                active_on_records=sum(item.active_on_records for item in members),
                active_on_first=min(
                    (item.active_on_first for item in members if item.active_on_first),
                    default=None,
                ),
                active_on_last=max(
                    (item.active_on_last for item in members if item.active_on_last),
                    default=None,
                ),
            ))
        scored = family_results

    if active_on:
        if sort_by == "date":
            scored.sort(key=lambda result: (
                result.matching_operator_turns, result.last_activity or "",
                round(result.score, 3),
            ), reverse=True)
        else:
            scored.sort(key=lambda result: (
                result.matching_operator_turns, round(result.score, 3),
                result.last_activity or "",
            ), reverse=True)
    elif sort_by == "date":
        scored.sort(key=lambda result: (
            result.last_activity or "", round(result.score, 3),
        ), reverse=True)
    else:
        scored.sort(key=lambda result: (
            round(result.score, 3), len(result.matched_terms),
            result.matching_operator_turns, result.last_activity or "",
        ), reverse=True)
    try:
        index.save_last_results([
            (result.client, result.session_id, result.source, result.score)
            for result in scored
        ], query=query, mode="indexed")
    except RuntimeError as exc:
        raise SearchError(str(exc)) from exc
    return SearchResults(
        scored,
        skipped=skipped,
        searched_clients=searchable_clients,
        current_session_ambiguity=current_ambiguity,
        total_hits=len(scored),
        index_updated=updated,
        index_reused=reused,
    )


def _search_snippet(text: str, terms: Sequence[str], *, limit: int = 180) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    starts = [cleaned.casefold().find(term.casefold()) for term in terms]
    starts = [position for position in starts if position >= 0]
    start = max(0, min(starts) - limit // 4) if starts else 0
    end = min(len(cleaned), start + limit)
    snippet = cleaned[start:end]
    if start:
        snippet = "…" + snippet
    if end < len(cleaned):
        snippet += "…"
    return snippet


def _phrase_occurs(text: str, phrase: str) -> bool:
    normalized_text = " ".join(text.casefold().split())
    normalized_phrase = " ".join(phrase.casefold().split())
    pattern = r"(?<!\w)" + re.escape(normalized_phrase) + r"(?!\w)"
    return re.search(pattern, normalized_text) is not None


def _is_current_search_call(
    text: str, terms: tuple[str, ...], term_match: str = "exact",
) -> bool:
    """Recognize the stored command for this query without caching query state."""
    if not text or not re.search(r"\bnyxloom-harness\s+search\b", text, re.IGNORECASE):
        return False
    present = set(_terms(text))
    if term_match == "prefix":
        return all(any(token.startswith(term) for token in present) for term in terms)
    return all(term in present for term in terms)


def _opencode_term_counts(
    store: Path,
    terms: tuple[str, ...] | None = None,
    *,
    term_match: str = "exact",
    progress: Progress | None = None,
    search_filters: dict[str, _SearchRecordFilter] | None = None,
    record_counts: dict[str, int] | None = None,
) -> dict[str, Counter[str]]:
    database = opencode._db_path(store)
    if database is None:
        raise SearchError(f"not an OpenCode session store: {store}")

    counts_by_session: dict[str, Counter[str]] = {}
    try:
        connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
        with closing(connection):
            query = (
                "SELECT m.id, m.session_id, m.data, p.data "
                "FROM message AS m LEFT JOIN part AS p ON p.message_id = m.id "
                "ORDER BY m.session_id, m.id, p.id"
            )
            if search_filters:
                # SQLite does not promise a useful order for this UNION. Find
                # search-call IDs before counting so a result row returned
                # before its call is filtered just like one returned after it.
                call_query = (
                    "SELECT session_id, data FROM message "
                    "WHERE instr(lower(CAST(data AS TEXT)), 'nyxloom-harness') > 0 "
                    "UNION ALL "
                    "SELECT m.session_id, p.data FROM part AS p "
                    "JOIN message AS m ON m.id = p.message_id "
                    "WHERE instr(lower(CAST(p.data AS TEXT)), 'nyxloom-harness') > 0 "
                )
                for session_id, raw_data in connection.execute(call_query):
                    search_filter = search_filters.get(session_id)
                    if search_filter is None:
                        continue
                    try:
                        record = json.loads(raw_data)
                    except (TypeError, json.JSONDecodeError):
                        continue
                    _search_record_is_self(record, search_filter)

            rows = connection.execute(query)
            current_key: tuple[str, str] | None = None
            current_records: list[Any] = []
            current_session = ""
            message_count = 0

            def count_message() -> None:
                nonlocal message_count
                if current_key is None:
                    return
                message_count += 1
                if record_counts is not None:
                    record_counts[current_session] = (
                        record_counts.get(current_session, 0) + 1
                    )
                if progress is not None and message_count == 1:
                    _report(progress, f"Searching OpenCode messages in {store}")
                if progress is not None and message_count % 5000 == 0:
                    _report(
                        progress,
                        f"Searching OpenCode messages: {message_count:,} records",
                    )

                search_filter = (
                    search_filters.get(current_session)
                    if search_filters is not None
                    else None
                )
                session_counts = counts_by_session.get(current_session, Counter())
                active_terms = (
                    _active_query_terms(
                        session_counts, terms, _RECORD_FREQUENCY_CAP,
                    )
                    if terms is not None
                    else None
                )
                if terms is not None and not active_terms:
                    return
                records: list[Any] = []
                for raw_data in current_records:
                    if (
                        terms is not None
                        and active_terms is not None
                        and isinstance(raw_data, str)
                        and raw_data
                        and not _raw_may_match(raw_data, active_terms, term_match)
                    ):
                        continue
                    try:
                        record = json.loads(raw_data)
                    except (TypeError, json.JSONDecodeError):
                        continue
                    if search_filter is not None and _search_record_is_self(
                        record, search_filter,
                    ):
                        continue
                    records.append(record)

                if terms is None:
                    for record in records:
                        _add_text(session_counts, record)
                else:
                    message_hits: Counter[str] = Counter()
                    assert active_terms is not None
                    _add_record_text(
                        message_hits, records, active_terms, term_match,
                    )
                    for term in active_terms:
                        if (
                            message_hits.get(term, 0)
                            and session_counts[term] < _RECORD_FREQUENCY_CAP
                        ):
                            session_counts[term] += 1
                if session_counts:
                    counts_by_session[current_session] = session_counts

            for message_id, session_id, message_data, part_data in rows:
                key = (session_id, message_id)
                if current_key is not None and key != current_key:
                    count_message()
                if key != current_key:
                    current_key = key
                    current_session = session_id
                    current_records = [message_data]
                if part_data is not None:
                    current_records.append(part_data)
            count_message()
    except sqlite3.Error as exc:
        raise SearchError(f"could not search OpenCode store {store}: {exc}") from exc
    return counts_by_session


def _ripgrep_record_counts(
    paths: Sequence[Path],
    *,
    client: str,
    progress: Progress | None = None,
) -> dict[str, int]:
    """Count JSONL records without using token frequency as a rank input."""
    record_counts = {str(path): 0 for path in paths}
    if not paths:
        return record_counts
    binary = shutil.which("rg")
    if binary is None:
        for path in paths:
            try:
                with path.open("rb") as source:
                    record_counts[str(path)] = sum(1 for _line in source)
            except OSError as exc:
                raise SearchError(f"could not count transcript records in {path}: {exc}") from exc
        return record_counts

    for batch in _ripgrep_path_batches(paths):
        _report(progress, f"Counting {client} transcript records ({len(batch):,} files)")
        with tempfile.TemporaryFile() as stderr_file:
            try:
                process = subprocess.Popen(
                    [
                        binary,
                        "--no-config",
                        "--no-ignore",
                        "--hidden",
                        "--text",
                        "--null",
                        "--with-filename",
                        "--no-heading",
                        "--no-line-number",
                        "--count",
                        "--regexp",
                        "^",
                        "--",
                        *(str(path) for path in batch),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=stderr_file,
                )
            except OSError as exc:
                raise SearchError(f"could not start ripgrep to count {client} records: {exc}") from exc
            assert process.stdout is not None
            process_completed = False
            try:
                for raw_path, raw_count in _ripgrep_records(
                    process.stdout, progress=progress, client=client,
                ):
                    path_text = os.fsdecode(raw_path)
                    if path_text not in record_counts:
                        raise SearchError(
                            f"ripgrep returned an unexpected {client} transcript count: {path_text}"
                        )
                    try:
                        record_counts[path_text] = int(raw_count)
                    except (KeyError, ValueError) as exc:
                        raise SearchError(
                            f"ripgrep returned an invalid {client} record count for {path_text}"
                        ) from exc
                process_completed = True
            finally:
                process.stdout.close()
                if not process_completed and process.poll() is None:
                    process.terminate()
                return_code = process.wait()
            if return_code not in (0, 1):
                stderr_file.seek(0)
                details = stderr_file.read().decode("utf-8", errors="replace").strip()
                detail_text = f": {details}" if details else ""
                raise SearchError(
                    f"ripgrep could not count {client} transcript records "
                    f"(exit {return_code}){detail_text}"
                )
    return record_counts


def _documents(
    client: str,
    terms: tuple[str, ...] | None = None,
    *,
    term_match: str = "exact",
    source_roots: tuple[Path, ...] | None = None,
    progress: Progress | None = None,
    require_compatible_roots: bool = False,
    fast: bool = False,
    track_modified_epoch: bool = True,
    discovered_sessions: Sequence[_DiscoveredSession] | None = None,
) -> list[_Document]:
    if fast and client not in ("codex", "claude"):
        raise SearchError(
            "--fast supports Codex and Claude JSONL stores only; select only "
            "--client codex and/or --client claude"
        )
    found = (
        list(discovered_sessions)
        if discovered_sessions is not None
        else _store_sessions(
            client,
            source_roots=source_roots,
            progress=progress,
            require_compatible_roots=require_compatible_roots,
        )
    )
    docs: list[_Document] = []
    seen: set[tuple[str, tuple[int, int] | str]] = set()
    unique_sessions: list[tuple[_DiscoveredSession, tuple[int, int] | str]] = []
    files_by_identity: dict[tuple[int, int] | str, Path] = {}
    path_identities: dict[str, tuple[int, int] | str] = {}
    search_filters_by_path: dict[str, _SearchRecordFilter] = {}
    for session in found:
        source = Path(session.source)
        identity = _path_identity(source) if client != "opencode" else None
        file_identity: tuple[int, int] | str = (
            identity if identity is not None else session.source
        )
        key = (session.session_id, file_identity)
        if key in seen:
            continue
        seen.add(key)
        unique_sessions.append((session, file_identity))
        if client != "opencode":
            files_by_identity.setdefault(file_identity, source)
            path_identities[str(source)] = file_identity
            if terms is not None:
                search_filters_by_path.setdefault(
                    str(source), _SearchRecordFilter(terms, set()),
                )

    opencode_counts: dict[str, dict[str, Counter[str]]] = {}
    opencode_record_counts: dict[str, dict[str, int]] = {}
    opencode_search_filters: dict[str, dict[str, _SearchRecordFilter]] = {}
    if client == "opencode":
        for store in sorted({session.source for session in found}):
            store_sessions = [
                session for session in unique_sessions
                if session[0].source == store
            ]
            filters = (
                {
                    session.session_id: _SearchRecordFilter(terms, set())
                    for session, _identity in store_sessions
                }
                if terms is not None
                else {}
            )
            record_counts: dict[str, int] = {}
            opencode_counts[store] = _opencode_term_counts(
                Path(store),
                terms,
                term_match=term_match,
                progress=progress,
                search_filters=filters,
                record_counts=record_counts,
            )
            opencode_record_counts[store] = record_counts
            opencode_search_filters[store] = filters
    rg_counts: dict[str, Counter[str]] | None = None
    counts_by_identity: dict[tuple[int, int] | str, Counter[str]] = {}
    record_counts_by_identity: dict[tuple[int, int] | str, int] = {}
    modified_by_identity: dict[tuple[int, int] | str, float] = {}
    if client != "opencode":
        scan_progress = progress
        if progress is not None:
            progress_lock = Lock()

            def scan_progress(message: str, current=None, total=None) -> None:
                with progress_lock:
                    progress(message, current, total)

        paths = tuple(files_by_identity.values())
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="nyxloom-search-scan") as scans:
            record_future = scans.submit(
                _ripgrep_record_counts,
                paths,
                client=client,
                progress=scan_progress,
            )
            count_error: SearchError | None = None
            if terms is not None:
                count_candidates = (
                    _ripgrep_raw_counts if fast else _ripgrep_jsonl_counts
                )
                try:
                    # The JSONL counter may create a process pool after its
                    # candidate threshold. Run it on this calling thread so
                    # worker processes are never forked from a thread pool.
                    rg_counts = count_candidates(
                        paths,
                        terms,
                        term_match,
                        client=client,
                        progress=scan_progress,
                        search_filters=search_filters_by_path,
                    )
                except SearchError as exc:
                    count_error = exc
            try:
                path_record_counts = record_future.result()
            except SearchError as record_error:
                surviving_paths = tuple(path for path in paths if _path_identity(path) is not None)
                if len(surviving_paths) == len(paths):
                    raise record_error
                path_record_counts = _ripgrep_record_counts(
                    surviving_paths, client=client, progress=scan_progress,
                )
            if count_error is not None:
                surviving_paths = tuple(path for path in paths if _path_identity(path) is not None)
                if len(surviving_paths) == len(paths):
                    raise count_error
                count_candidates = _ripgrep_raw_counts if fast else _ripgrep_jsonl_counts
                rg_counts = count_candidates(
                    surviving_paths,
                    terms,
                    term_match,
                    client=client,
                    progress=scan_progress,
                    search_filters=search_filters_by_path,
                )
        for path_text, record_count in path_record_counts.items():
            file_identity = path_identities.get(path_text)
            if file_identity is None:
                identity = _path_identity(Path(path_text))
                if identity is None:
                    continue
                file_identity = identity
            record_counts_by_identity[file_identity] = record_count
        for file_identity, source in files_by_identity.items():
            if track_modified_epoch:
                modified_by_identity[file_identity] = _path_modified_epoch(source)
        if rg_counts is not None:
            for path_text, counts in rg_counts.items():
                file_identity = path_identities.get(path_text)
                if file_identity is None:
                    identity = _path_identity(Path(path_text))
                    if identity is None:
                        continue
                    file_identity = identity
                if file_identity not in files_by_identity:
                    raise SearchError(
                        f"ripgrep returned an unexpected {client} transcript: {path_text}"
                    )
                counts_by_identity[file_identity] = counts

    activity_by_identity: dict[tuple[int, int] | str, str | None] = {}
    for index, (session, file_identity) in enumerate(unique_sessions, 1):
        source = Path(session.source)
        if client != "opencode" and _path_identity(source) is None:
            continue
        if progress is not None and (index == 1 or index % 25 == 0):
            _report(
                progress,
                (
                    f"Ranking {client} fast results {index:,}/{len(unique_sessions):,}: {source.name}"
                    if fast
                    else f"Reading {client} transcript {index:,}/{len(unique_sessions):,}: {source.name}"
                ),
                index,
                len(unique_sessions),
            )
        if client == "opencode":
            counts = opencode_counts[session.source].get(session.session_id, Counter())
            last_activity = session.last_activity
            record_count = opencode_record_counts[session.source].get(session.session_id, 0)
            search_filter = opencode_search_filters[session.source].get(session.session_id)
            current_invocation = bool(
                search_filter and search_filter.current_invocation_seen
            )
            modified_epoch = (
                _activity_epoch(last_activity) if track_modified_epoch else None
            )
        elif rg_counts is not None:
            counts = counts_by_identity.get(file_identity, Counter())
            if file_identity not in activity_by_identity:
                if not counts:
                    activity_by_identity[file_identity] = None
                elif fast:
                    try:
                        activity_by_identity[file_identity] = _path_modified_utc(source)
                    except FileNotFoundError:
                        continue
                else:
                    try:
                        activity_by_identity[file_identity] = _jsonl_last_activity(
                            source,
                            progress=progress,
                            client=client,
                            index=index,
                            total=len(unique_sessions),
                        )
                    except FileNotFoundError:
                        continue
            last_activity = activity_by_identity[file_identity]
            record_count = record_counts_by_identity.get(file_identity, 0)
            search_filter = search_filters_by_path.get(str(source))
            current_invocation = bool(
                search_filter and search_filter.current_invocation_seen
            )
            modified_epoch = modified_by_identity.get(file_identity)
        else:
            try:
                counts, last_activity = _jsonl_content(
                    source,
                    terms,
                    term_match=term_match,
                    progress=progress,
                    client=client,
                    index=index,
                    total=len(found),
                    search_filter=search_filters_by_path.get(str(source)),
                )
            except FileNotFoundError:
                continue
            record_count = record_counts_by_identity.get(file_identity, 0)
            search_filter = search_filters_by_path.get(str(source))
            current_invocation = bool(
                search_filter and search_filter.current_invocation_seen
            )
            modified_epoch = modified_by_identity.get(file_identity)
        docs.append(_Document(
            client=client,
            session_id=session.session_id,
            source=session.source,
            last_activity=last_activity,
            term_counts=counts,
            record_count=record_count,
            current_search_invocation=current_invocation,
            modified_epoch=modified_epoch,
        ))
    return docs


def search_sessions(
    query: str,
    *,
    client: str | Sequence[str] | None = None,
    sort_by: str = "best",
    source_roots: Sequence[str | Path] | None = None,
    word_match: str = "any",
    term_match: str = "exact",
    fast: bool = False,
    include_current: bool = False,
    index_path: str | Path | None = None,
    reindex: bool = False,
    role: str | None = None,
    phrase: str | None = None,
    include_synthetic: bool = False,
    include_subagents: bool = False,
    on_date: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    date_order: str | None = None,
    active_on: str | None = None,
    explain: bool = False,
    progress: Progress | None = None,
) -> SearchResults:
    """Find sessions containing the requested query words and rank matches.

    Word matching is case-insensitive and punctuation-delimited. Best order
    uses distinct matching records per term with a BM25 score normalized by
    transcript record count. Date order sorts by recorded last activity,
    newest first, with relevance breaking ties. ``word_match`` selects any/all
    query words, and ``term_match`` selects exact word matches or token prefixes.
    ``fast`` decodes and tokenizes candidate serialized record lines emitted by
    ripgrep for ASCII Codex/Claude queries. It JSON-parses candidates only to
    filter search call/result pairs and makes a separate record-count pass for
    ranking; it does not read matched-file activity tails.
    The returned list also reports default-client stores that were skipped;
    explicit client selections still raise on an unusable store.

    The invoking session is excluded unless ``include_current`` is true. An
    exported session ID is authoritative for its own client. When a selected
    client has no ID, a five-minute modification-time fallback looks for
    transcripts containing this search command. It excludes a source only
    when exactly one qualifies; when several qualify, none are excluded and
    ``SearchResults.current_session_ambiguity`` reports the count.
    """
    terms = _terms(query)
    if client is None:
        selected = CLIENTS
    elif isinstance(client, str):
        selected = (client,)
    else:
        selected = tuple(dict.fromkeys(client))
    if role is None:
        role = "any" if fast or index_path is None else "user"
    date_lower, date_upper = _validate_search_options(
        query,
        terms,
        clients=selected,
        sort_by=sort_by,
        word_match=word_match,
        term_match=term_match,
        fast=fast,
        index_path=index_path,
        reindex=reindex,
        role=role,
        phrase=phrase,
        include_synthetic=include_synthetic,
        include_subagents=include_subagents,
        on_date=on_date,
        from_date=from_date,
        to_date=to_date,
        date_order=date_order,
        active_on=active_on,
        explain=explain,
    )
    roots = _source_roots(source_roots)
    current_ids_by_client = _current_session_ids_by_client()
    track_modified_epoch = not include_current and any(
        not current_ids_by_client.get(name) for name in selected
    )

    # Probe every selected store before starting the longer transcript pass.
    # Default discovery is resilient: an unavailable client is retained as a
    # partial-search diagnostic while other clients continue. Explicit client
    # selection remains strict because the caller named the store they expect.
    probe_passed: list[str] = []
    present_clients: set[str] = set()
    skipped: list[SkippedStore] = []
    discovered: dict[str, list[_DiscoveredSession]] = {}
    for name in selected:
        try:
            present, preflighted_sessions = _probe_store(
                name,
                roots,
                require_compatible_roots=client is not None,
            )
        except SearchError as exc:
            if client is not None:
                raise
            skipped.append(SkippedStore(name, " ".join(str(exc).splitlines())))
            continue
        probe_passed.append(name)
        if present:
            present_clients.add(name)
        if preflighted_sessions is not None:
            discovered[name] = preflighted_sessions

    discovery_failed: set[str] = set()
    for name in selected:
        if name not in present_clients or name in discovered:
            continue
        try:
            discovered[name] = _store_sessions(
                name,
                source_roots=roots,
                progress=progress,
                require_compatible_roots=client is not None,
            )
        except SearchError as exc:
            if client is not None:
                raise
            skipped.append(SkippedStore(name, " ".join(str(exc).splitlines())))
            discovery_failed.add(name)
            continue
        if not discovered[name]:
            try:
                still_present, _ = _probe_store(
                    name,
                    roots,
                    require_compatible_roots=client is not None,
                )
            except SearchError as exc:
                if client is not None:
                    raise
                skipped.append(SkippedStore(name, " ".join(str(exc).splitlines())))
                discovery_failed.add(name)
                continue
            if not still_present:
                reason = "session store disappeared during discovery"
                if client is not None:
                    raise SearchError(f"{name} {reason}")
                skipped.append(SkippedStore(name, reason))
                discovery_failed.add(name)
                continue

    searchable_clients: list[str] = []
    for name in probe_passed:
        if name not in discovery_failed and name in present_clients:
            searchable_clients.append(name)
    if index_path is not None:
        if not searchable_clients:
            return SearchResults(
                (), skipped=skipped, searched_clients=(), total_hits=0,
            )
        return _search_indexed_sessions(
            query,
            terms,
            selected=searchable_clients,
            discovered=discovered,
            searchable_clients=searchable_clients,
            skipped=skipped,
            source_roots=roots,
            index_path=index_path,
            reindex=reindex,
            strict_clients=client is not None,
            sort_by=sort_by,
            word_match=word_match,
            term_match=term_match,
            include_current=include_current,
            role=role,
            phrase=phrase,
            include_synthetic=include_synthetic,
            include_subagents=include_subagents,
            date_lower=date_lower,
            date_upper=date_upper,
            active_on=active_on,
            explain=explain,
            progress=progress,
        )

    documents: list[_Document] = []
    for name in probe_passed:
        if name in discovery_failed:
            continue
        try:
            documents.extend(_documents(
                name,
                terms,
                term_match=term_match,
                source_roots=roots,
                progress=progress,
                require_compatible_roots=client is not None,
                fast=fast,
                track_modified_epoch=track_modified_epoch,
                discovered_sessions=discovered.get(name, ()),
            ))
        except SearchError as exc:
            if client is not None:
                raise
            skipped.append(SkippedStore(name, " ".join(str(exc).splitlines())))
            continue

    current_session_ambiguity = 0
    if not include_current:
        documents = [
            document for document in documents
            if document.session_id.casefold()
            not in current_ids_by_client.get(document.client, ())
        ]
        fallback_documents = [
            document for document in documents
            if not current_ids_by_client.get(document.client)
        ]
        if fallback_documents:
            now = time.time()
            recent_invocations = [
                document for document in fallback_documents
                if document.current_search_invocation
                and document.modified_epoch is not None
                and 0 <= now - document.modified_epoch <= _CURRENT_SESSION_HEURISTIC_SECONDS
            ]
            if len(recent_invocations) == 1:
                current_document = recent_invocations[0]
                documents = [
                    document for document in documents
                    if document is not current_document
                ]
            elif len(recent_invocations) > 1:
                # Do not silently hide one of several plausible current
                # sessions: any choice can create a false negative.
                current_session_ambiguity = len(recent_invocations)

    document_frequency = Counter(
        term
        for doc in documents
        for term in terms
        if doc.term_counts.get(term, 0) > 0
    )
    total_documents = len(documents)
    average_length = (
        sum(max(document.record_count, 1) for document in documents) / total_documents
        if total_documents
        else 1.0
    )
    results: list[SearchResult] = []
    for doc in documents:
        matched = tuple(term for term in terms if doc.term_counts.get(term, 0) > 0)
        if not matched or (word_match == "all" and len(matched) != len(terms)):
            continue
        score = 0.0
        for term in matched:
            doc_freq = document_frequency[term]
            inverse_frequency = math.log(
                1.0 + (total_documents - doc_freq + 0.5) / (doc_freq + 0.5)
            )
            term_frequency = doc.term_counts[term]
            length_norm = _BM25_K1 * (
                1.0 - _BM25_B
                + _BM25_B * max(doc.record_count, 1) / average_length
            )
            score += inverse_frequency * (
                term_frequency / (term_frequency + length_norm)
            )
        results.append(SearchResult(
            client=doc.client,
            session_id=doc.session_id,
            source=doc.source,
            last_activity=doc.last_activity,
            matched_terms=matched,
            score=score,
        ))

    results.sort(key=lambda result: (result.client, result.session_id, result.source))
    if sort_by == "date":
        results.sort(key=lambda result: (round(result.score, 3), len(result.matched_terms)), reverse=True)
        results.sort(key=lambda result: result.last_activity or "", reverse=True)
    else:
        results.sort(key=lambda result: result.last_activity or "", reverse=True)
        results.sort(key=lambda result: len(result.matched_terms), reverse=True)
        results.sort(key=lambda result: round(result.score, 3), reverse=True)
    return SearchResults(
        results,
        skipped=skipped,
        searched_clients=searchable_clients,
        current_session_ambiguity=current_session_ambiguity,
    )


def _compile_record_pattern(
    pattern: str, *, literal: bool, case_sensitive: bool,
) -> re.Pattern[str]:
    if not pattern:
        raise SearchUsageError("record search pattern must not be empty")
    expression = re.escape(pattern) if literal else pattern
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        return re.compile(expression, flags)
    except re.error as exc:
        raise SearchUsageError(f"invalid record search regex: {exc}") from exc


def _projection_context(record: Any) -> RecordSearchContext:
    return RecordSearchContext(
        timestamp=record.timestamp,
        role=record.projection_role,
        record_type=record.record_type,
        text=record.text,
        synthetic=record.synthetic,
    )


def search_record_hits(
    pattern: str,
    *,
    scopes: Sequence[str] = (),
    project_dir: str | Path | None = None,
    session_ref: str | None = None,
    extra_paths: Sequence[str | Path] = (),
    client: str | Sequence[str] | None = None,
    source_roots: Sequence[str | Path] | None = None,
    role: str = "any",
    record_types: Sequence[str] = (),
    context: int = 0,
    literal: bool = False,
    case_sensitive: bool = False,
    include_synthetic: bool = False,
    index_path: str | Path | None = None,
    reindex: bool = False,
    progress: Progress | None = None,
) -> RecordSearchResults:
    """Find normalized record hits in explicitly bounded, indexed sources.

    The regex is compiled before any source path is inspected. Selected source
    records are refreshed through the shared projection index, then matched in
    one ordered streaming pass; context and aggregate counts use that same pass.
    """
    matcher = _compile_record_pattern(
        pattern, literal=literal, case_sensitive=case_sensitive,
    )
    if role == "user":
        role = "operator"
    if role not in {
        "any", "operator", "assistant", "tool", "agent", "system",
        "document", "metadata",
    }:
        raise SearchUsageError(
            "record --role must be operator, assistant, tool, agent, system, "
            "document, metadata, or any"
        )
    invalid_types = [name for name in record_types if name not in RECORD_TYPES]
    if invalid_types:
        raise SearchUsageError(
            f"unknown record type {invalid_types[0]!r}; expected: "
            + ", ".join(sorted(RECORD_TYPES))
        )
    if isinstance(context, bool) or not isinstance(context, int) or context < 0:
        raise SearchUsageError("--context must be a non-negative integer")
    selected, discovered, scope_skips, scope_diagnostics = _record_scope_sources(
        scopes=scopes,
        project_dir=project_dir,
        session_ref=session_ref,
        extra_paths=extra_paths,
        client=client,
        source_roots=source_roots,
        progress=progress,
    )
    try:
        index, updated, reused, _active, failed, index_skips = _refresh_search_index(
            selected,
            discovered,
            source_roots=None,
            index_path=index_path,
            reindex=reindex,
            strict_clients=True,
            progress=progress,
            prune_index=False,
        )
    except SearchError:
        raise
    except RuntimeError as exc:
        raise SearchError(str(exc)) from exc
    if failed:
        selected = tuple(name for name in selected if name not in failed)
    skipped = tuple(scope_skips) + tuple(index_skips)
    keys = tuple(
        (name, session.session_id, str(Path(session.source).expanduser().resolve()))
        for name in selected
        for session in discovered.get(name, ())
    )
    try:
        sessions = index.get_sessions(keys=keys)
        session_keys = {
            (session.client, session.session_id, session.source) for session in sessions
        }
        records = index.iter_projection_records(keys)
    except RuntimeError as exc:
        raise SearchError(str(exc)) from exc

    role_filter = None if role == "any" else role
    record_type_filter = set(record_types)
    hits: list[RecordSearchHit] = []
    counts_by_source_kind: Counter[str] = Counter()
    counts_by_role: Counter[str] = Counter()
    counts_by_record_type: Counter[str] = Counter()
    pending: list[dict[str, Any]] = []
    previous: list[RecordSearchContext] = []
    current_key: tuple[str, str, str] | None = None

    def finish_pending() -> None:
        for item in pending:
            hits.append(dataclasses.replace(
                item["hit"], context_after=tuple(item["after"]),
            ))
        pending.clear()

    def matches_record(record: Any) -> tuple[str, ...]:
        matched = ["text"] if matcher.search(record.text) else []
        fields = record.metadata_fields or {}
        searchable_fields = (
            SEARCHABLE_METADATA_FIELDS
            if record.projection_kind == "metadata"
            else CONTENT_SEARCHABLE_METADATA_FIELDS
        )
        matched.extend(
            name for name in sorted(searchable_fields)
            if isinstance(fields.get(name), str) and matcher.search(fields[name])
        )
        return tuple(matched)

    for record in records:
        key = (record.client, record.session_id, record.source)
        if key not in session_keys:
            continue
        if current_key is not None and key != current_key:
            finish_pending()
            previous.clear()
        current_key = key
        if record.self_search:
            continue
        if record.text:
            context_row = _projection_context(record)
            for item in pending:
                item["after"].append(context_row)
                item["remaining"] -= 1
            ready = [item for item in pending if item["remaining"] == 0]
            for item in ready:
                hits.append(dataclasses.replace(
                    item["hit"], context_after=tuple(item["after"]),
                ))
                pending.remove(item)

        projected_role = record.projection_role
        if role_filter is not None and projected_role != role_filter:
            if record.text and context:
                previous = (previous + [_projection_context(record)])[-context:]
            continue
        if record_type_filter and record.record_type not in record_type_filter:
            if record.text and context:
                previous = (previous + [_projection_context(record)])[-context:]
            continue
        if record.projection_kind == "synthetic" and not include_synthetic:
            if record.text and context:
                previous = (previous + [_projection_context(record)])[-context:]
            continue
        matched_fields = matches_record(record)
        if matched_fields:
            fields = record.metadata_fields or {}
            display_parts = ([record.text] if "text" in matched_fields else [])
            display_parts.extend(
                f"{name}: {fields[name]}"
                for name in matched_fields if name != "text"
            )
            display_text = "\n".join(display_parts)
            hit = RecordSearchHit(
                client=record.client,
                session_id=record.session_id,
                source=record.source,
                source_kind=record.source_kind,
                timestamp=record.timestamp,
                project=fields.get("project"),
                parent_session_id=fields.get("parent_session_id"),
                subagent_id=fields.get("subagent_id"),
                role=projected_role,
                record_type=record.record_type,
                text=display_text,
                matched_fields=matched_fields,
                context_before=tuple(previous[-context:]) if context else (),
                synthetic=record.synthetic,
            )
            counts_by_source_kind[record.source_kind] += 1
            counts_by_role[projected_role] += 1
            counts_by_record_type[record.record_type] += 1
            item = {"hit": hit, "after": [], "remaining": context}
            if context:
                pending.append(item)
            else:
                hits.append(hit)
        if record.text and context:
            previous = (previous + [_projection_context(record)])[-context:]
    finish_pending()
    return RecordSearchResults(
        hits,
        skipped=skipped,
        scope_diagnostics=scope_diagnostics,
        searched_clients=selected,
        total_hits=len(hits),
        counts_by_source_kind=counts_by_source_kind,
        counts_by_role=counts_by_role,
        counts_by_record_type=counts_by_record_type,
        index_updated=updated,
        index_reused=reused,
    )
