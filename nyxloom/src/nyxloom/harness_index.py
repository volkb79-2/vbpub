"""Private incremental FTS index for local harness session records.

The source transcripts remain authoritative. This cache is disposable and is
reconciled against their size and modification time before every indexed
search. Transcript text is sensitive, so the cache directory and database are
private to the invoking user.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .session_extract.record_projection import (
    PROJECTION_ROLES,
    PROJECTION_VERSION,
    SEARCHABLE_METADATA_FIELDS,
)

_SCHEMA_VERSION = 10
METADATA_KIND = "metadata"


@dataclass(frozen=True)
class IndexedRecord:
    client: str
    session_id: str
    source: str
    ordinal: int
    role: str
    timestamp: str | None
    text: str
    synthetic: bool
    kind: str = "record"
    title_text: str = ""
    prompt_text: str = ""
    self_search: bool = False
    search_command: str = ""
    projection_kind: str = "conversation"
    record_type: str = "unknown"
    source_kind: str = ""
    metadata_fields: Mapping[str, str] | None = None
    projection_role: str = "unknown"


@dataclass(frozen=True)
class IndexedSession:
    client: str
    session_id: str
    source: str
    parent_id: str | None
    title: str | None
    cwd: str | None
    first_activity: str | None
    last_activity: str | None
    first_prompt: str | None
    last_assistant: str | None
    operator_turns: int
    assistant_turns: int
    record_count: int
    size_bytes: int
    modified_epoch: float | None = None


def default_index_path() -> Path:
    """Return the XDG cache location, deriving the conventional fallback."""
    cache_home = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(cache_home).expanduser() if cache_home else Path.home() / ".cache"
    return base / "nyxloom" / "harness-index.db"


class HarnessSearchIndex:
    """A rebuildable SQLite FTS5 cache of local transcript records."""

    def __init__(self, path: str | Path | None = None, *, read_only: bool = False) -> None:
        self.path = Path(path) if path is not None else default_index_path()
        self.path = self.path.expanduser()
        self.read_only = read_only
        if self.read_only:
            if not self.path.is_file():
                raise RuntimeError(
                    f"local harness search index {self.path} does not exist; run search first"
                )
            try:
                with self._transaction() as connection:
                    version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            except (sqlite3.Error, RuntimeError) as exc:
                raise RuntimeError(
                    f"could not inspect local harness search index {self.path}: {exc}"
                ) from exc
            if version != _SCHEMA_VERSION:
                raise RuntimeError(
                    f"local harness search index {self.path} has schema version {version}; "
                    f"expected {_SCHEMA_VERSION}; run search first to rebuild it"
                )
            try:
                with self._transaction() as connection:
                    row = connection.execute(
                        "SELECT value FROM index_meta WHERE key='projection_version'",
                    ).fetchone()
            except sqlite3.Error as exc:
                raise RuntimeError(
                    f"could not inspect projection version in harness search index "
                    f"{self.path}: {exc}"
                ) from exc
            if row is None or str(row["value"]) != str(PROJECTION_VERSION):
                actual = row["value"] if row is not None else "missing"
                raise RuntimeError(
                    f"local harness search index {self.path} has projection version "
                    f"{actual}; expected {PROJECTION_VERSION}; run search first to rebuild it"
                )
        else:
            try:
                self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                self.path.parent.chmod(0o700)
                if not self.path.exists():
                    self.path.touch(mode=0o600)
                self.path.chmod(0o600)
            except OSError as exc:
                raise RuntimeError(
                    f"could not create or secure harness search index {self.path}: {exc}; "
                    "set XDG_CACHE_HOME to a private writable directory or use `search --no-index`"
                ) from exc
            self._initialize()

    def _connect(self) -> sqlite3.Connection:
        try:
            if self.read_only:
                uri = self.path.absolute().as_uri() + "?mode=ro"
                connection = sqlite3.connect(uri, timeout=30.0, uri=True)
            else:
                connection = sqlite3.connect(self.path, timeout=30.0)
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not open harness search index {self.path}: {exc}") from exc
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("PRAGMA foreign_keys = ON")
        if not self.read_only:
            connection.execute("PRAGMA secure_delete = ON")
        return connection

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """Commit or roll back one operation, then always close its connection."""
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        try:
            with self._transaction() as connection:
                version = int(connection.execute("PRAGMA user_version").fetchone()[0])
                projection_version = None
                if version == _SCHEMA_VERSION:
                    has_meta = connection.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='index_meta'",
                    ).fetchone()
                    if has_meta:
                        try:
                            row = connection.execute(
                                "SELECT value FROM index_meta WHERE key='projection_version'",
                            ).fetchone()
                            projection_version = int(row[0]) if row is not None else None
                        except (sqlite3.Error, TypeError, ValueError):
                            projection_version = None
                if version not in (0, _SCHEMA_VERSION) or projection_version != PROJECTION_VERSION:
                    connection.executescript(
                        "DROP TRIGGER IF EXISTS indexed_docs_ai;"
                        "DROP TRIGGER IF EXISTS indexed_docs_ad;"
                        "DROP TABLE IF EXISTS search_fts;"
                        "DROP TABLE IF EXISTS indexed_docs;"
                        "DROP TABLE IF EXISTS sessions;"
                        "DROP TABLE IF EXISTS indexed_sources;"
                        "DROP TABLE IF EXISTS last_results;"
                        "DROP TABLE IF EXISTS last_search;"
                        "DROP TABLE IF EXISTS index_meta;"
                    )
                    # Incompatible indexes are disposable; reclaim old
                    # transcript pages before rebuilding the smaller schema.
                    connection.execute("VACUUM")
                    version = 0
                connection.executescript(
                    "CREATE TABLE IF NOT EXISTS indexed_sources ("
                    " client TEXT NOT NULL, source TEXT NOT NULL, size INTEGER NOT NULL,"
                    " mtime_ns INTEGER NOT NULL, PRIMARY KEY(client, source));"
                    "CREATE TABLE IF NOT EXISTS sessions ("
                    " client TEXT NOT NULL, session_id TEXT NOT NULL, source TEXT NOT NULL,"
                    " parent_id TEXT, title TEXT, cwd TEXT, first_activity TEXT,"
                    " last_activity TEXT, first_prompt TEXT, last_assistant TEXT,"
                    " operator_turns INTEGER NOT NULL, assistant_turns INTEGER NOT NULL,"
                    " record_count INTEGER NOT NULL, size_bytes INTEGER NOT NULL,"
                    " modified_epoch REAL,"
                    " PRIMARY KEY(client, session_id, source));"
                    "CREATE TABLE IF NOT EXISTS indexed_docs ("
                    " rowid INTEGER PRIMARY KEY, client TEXT NOT NULL,"
                    " session_id TEXT NOT NULL, source TEXT NOT NULL,"
                    " ordinal INTEGER NOT NULL, kind TEXT NOT NULL, role TEXT NOT NULL,"
                    " timestamp TEXT, synthetic INTEGER NOT NULL, self_search INTEGER NOT NULL,"
                    " search_command TEXT NOT NULL,"
                    " title TEXT NOT NULL, prompt TEXT NOT NULL, operator TEXT NOT NULL,"
                    " assistant TEXT NOT NULL, tool TEXT NOT NULL, other TEXT NOT NULL,"
                    " projection_kind TEXT NOT NULL, record_type TEXT NOT NULL,"
                    " source_kind TEXT NOT NULL, metadata_json TEXT NOT NULL,"
                    " projection_metadata TEXT NOT NULL);"
                    "CREATE INDEX IF NOT EXISTS indexed_docs_session"
                    " ON indexed_docs(client, session_id, source);"
                    "CREATE INDEX IF NOT EXISTS indexed_docs_time"
                    " ON indexed_docs(timestamp);"
                    "CREATE TABLE IF NOT EXISTS last_results ("
                    " position INTEGER PRIMARY KEY, client TEXT NOT NULL,"
                    " session_id TEXT NOT NULL, source TEXT NOT NULL, score REAL NOT NULL);"
                    "CREATE TABLE IF NOT EXISTS last_search ("
                    " id INTEGER PRIMARY KEY CHECK(id=1), query TEXT NOT NULL,"
                    " saved_at TEXT NOT NULL, mode TEXT NOT NULL);"
                    "CREATE TABLE IF NOT EXISTS index_meta ("
                    " key TEXT PRIMARY KEY, value TEXT NOT NULL);"
                    "CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5("
                    " title, prompt, operator, assistant, tool, other, projection_metadata,"
                    " content='indexed_docs', content_rowid='rowid', tokenize='unicode61');"
                    "CREATE TRIGGER IF NOT EXISTS indexed_docs_ai AFTER INSERT ON indexed_docs BEGIN"
                    " INSERT INTO search_fts(rowid,title,prompt,operator,assistant,tool,other,projection_metadata)"
                    " VALUES(new.rowid,new.title,new.prompt,new.operator,new.assistant,new.tool,new.other,new.projection_metadata);"
                    "END;"
                    "CREATE TRIGGER IF NOT EXISTS indexed_docs_ad AFTER DELETE ON indexed_docs BEGIN"
                    " INSERT INTO search_fts(search_fts,rowid,title,prompt,operator,assistant,tool,other,projection_metadata)"
                    " VALUES('delete',old.rowid,old.title,old.prompt,old.operator,old.assistant,old.tool,old.other,old.projection_metadata);"
                    "END;"
                )
                connection.execute(
                    "INSERT INTO index_meta(key,value) VALUES('projection_version',?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(PROJECTION_VERSION),),
                )
                connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
        except sqlite3.Error as exc:
            raise RuntimeError(
                f"could not initialize harness search index {self.path}: {exc}; "
                "SQLite FTS5 is required, or use `search --no-index`"
            ) from exc

    def source_fingerprints(
        self, client: str,
    ) -> dict[str, tuple[int, int]]:
        """Read cached source fingerprints for one client in a single query."""
        try:
            with self._transaction() as connection:
                rows = connection.execute(
                    "SELECT source,size,mtime_ns FROM indexed_sources WHERE client=?",
                    (client,),
                ).fetchall()
        except sqlite3.Error as exc:
            raise RuntimeError(
                f"could not inspect harness search index {self.path}: {exc}"
            ) from exc
        return {
            str(row["source"]): (int(row["size"]), int(row["mtime_ns"]))
            for row in rows
        }

    def refresh_source(
        self,
        *,
        client: str,
        source: str | Path,
        size: int,
        mtime_ns: int,
        sessions: Mapping[str, Mapping[str, object]],
        records: Iterable[tuple[str, Mapping[str, object]]],
        force: bool = False,
    ) -> bool:
        """Replace one changed transcript/database source; skip unchanged input.

        ``records`` yields ``(session_id, normalized_record)``. Each normalized
        record has role, timestamp, text, synthetic, and optional session
        metadata fields. Its optional kind may be metadata for a source row
        whose fields update the session but are not conversation evidence. It
        is not consumed when the cached source is current.
        """
        source_text = str(Path(source).expanduser().resolve())
        try:
            with self._transaction() as connection:
                existing = connection.execute(
                    "SELECT size,mtime_ns FROM indexed_sources WHERE client=? AND source=?",
                    (client, source_text),
                ).fetchone()
                if (
                    not force
                    and existing is not None
                    and int(existing["size"]) == size
                    and int(existing["mtime_ns"]) == mtime_ns
                ):
                    return False
                self._delete_source(connection, client, source_text)
                current = {
                    session_id: {
                        "parent_id": values.get("parent_id"),
                        "title": values.get("title"),
                        "title_priority": int(values.get("title_priority") or 0),
                        "cwd": values.get("cwd"),
                        "metadata_fields": dict(values.get("metadata_fields") or {}),
                        "modified_epoch": values.get("modified_epoch"),
                        "first_activity": None,
                        "last_activity": values.get("last_activity"),
                        "first_prompt": None,
                        "last_assistant": None,
                        "operator_turns": 0,
                        "assistant_turns": 0,
                        "record_count": 0,
                    }
                    for session_id, values in sessions.items()
                }
                for ordinal, (session_id, item) in enumerate(records, 1):
                    row = current.setdefault(session_id, {
                        "parent_id": None, "title": None, "title_priority": 0,
                        "cwd": None, "metadata_fields": {},
                        "modified_epoch": None,
                        "first_activity": None, "last_activity": None,
                        "first_prompt": None, "last_assistant": None,
                        "operator_turns": 0, "assistant_turns": 0,
                        "record_count": 0,
                    })
                    role = str(item.get("role") or "other")
                    kind = str(item.get("kind") or "record")
                    timestamp = _optional_text(item.get("timestamp"))
                    content = str(item.get("text") or "")
                    synthetic = bool(item.get("synthetic", False))
                    self_search = bool(item.get("self_search", False))
                    record_type = str(item.get("record_type") or "unknown")
                    row["parent_id"] = _optional_text(item.get("parent_id")) or row["parent_id"]
                    incoming_fields = item.get("metadata_fields")
                    if isinstance(incoming_fields, Mapping):
                        fields = row["metadata_fields"]
                        for field_name, field_value in incoming_fields.items():
                            if isinstance(field_name, str) and isinstance(field_value, str) and field_value:
                                fields[field_name] = field_value
                    title = _optional_text(item.get("title"))
                    cwd = _optional_text(item.get("cwd"))
                    title_priority = int(item.get("title_priority") or 0)
                    if title and title_priority >= int(row.get("title_priority") or 0):
                        row["title"] = title
                        row["title_priority"] = title_priority
                    if cwd:
                        row["cwd"] = cwd
                    if timestamp:
                        row["first_activity"] = row["first_activity"] or timestamp
                        row["last_activity"] = timestamp
                    if kind == "record":
                        if role == "user" and not synthetic and not self_search:
                            row["operator_turns"] = int(row["operator_turns"]) + 1
                            if content.strip() and row["first_prompt"] is None:
                                row["first_prompt"] = content
                        elif (role == "assistant" and record_type != "assistant_thinking"
                              and not synthetic and not self_search):
                            row["assistant_turns"] = int(row["assistant_turns"]) + 1
                            if content.strip():
                                row["last_assistant"] = content
                        if not self_search and record_type != "assistant_thinking":
                            row["record_count"] = int(row["record_count"]) + 1
                    self._insert_record(
                        connection,
                        client=client,
                        session_id=session_id,
                        source=source_text,
                        ordinal=ordinal,
                        role=role,
                        timestamp=timestamp,
                        text=content,
                        synthetic=synthetic,
                        self_search=self_search,
                        search_command=str(item.get("search_command") or ""),
                        kind=kind,
                        projection_kind=str(item.get("projection_kind") or "conversation"),
                        record_type=str(item.get("record_type") or "unknown"),
                        source_kind=str(item.get("source_kind") or ""),
                        projection_role=str(item.get("projection_role") or role),
                        metadata_fields=(
                            incoming_fields if isinstance(incoming_fields, Mapping) else {}
                        ),
                    )

                for session_id, row in current.items():
                    parent_id = _optional_text(row.get("parent_id"))
                    title = _optional_text(row.get("title"))
                    cwd = _optional_text(row.get("cwd"))
                    first_activity = _optional_text(row.get("first_activity"))
                    last_activity = _optional_text(row.get("last_activity"))
                    first_prompt = _optional_text(row.get("first_prompt"))
                    last_assistant = _optional_text(row.get("last_assistant"))
                    metadata_fields = row.get("metadata_fields")
                    stored_title = title[:1_000] if title else None
                    stored_prompt = first_prompt[:4_000] if first_prompt else None
                    stored_last_assistant = last_assistant[:4_000] if last_assistant else None
                    connection.execute(
                        "INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            client, session_id, source_text, parent_id, stored_title, cwd,
                            first_activity, last_activity, stored_prompt,
                            stored_last_assistant, int(row["operator_turns"]),
                            int(row["assistant_turns"]), int(row["record_count"]), size,
                            row["modified_epoch"],
                        ),
                    )
                    self._insert_record(
                        connection,
                        client=client,
                        session_id=session_id,
                        source=source_text,
                        ordinal=-1,
                        role="meta",
                        timestamp=last_activity,
                        text=first_prompt or "",
                        synthetic=False,
                        kind=METADATA_KIND,
                        title=title or "",
                        prompt=first_prompt or "",
                        projection_kind="metadata",
                        record_type="client_metadata",
                        source_kind=(metadata_fields.get("source_kind", "")
                                     if isinstance(metadata_fields, Mapping) else ""),
                        projection_role="metadata",
                        metadata_fields=(
                            metadata_fields if isinstance(metadata_fields, Mapping) else {}
                        ),
                    )
                connection.execute(
                    "INSERT INTO indexed_sources(client,source,size,mtime_ns) VALUES(?,?,?,?)",
                    (client, source_text, size, mtime_ns),
                )
            return True
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not update harness search index from {source_text}: {exc}") from exc

    @staticmethod
    def _insert_record(
        connection: sqlite3.Connection,
        *,
        client: str,
        session_id: str,
        source: str,
        ordinal: int,
        role: str,
        timestamp: str | None,
        text: str,
        synthetic: bool,
        self_search: bool = False,
        search_command: str = "",
        kind: str = "record",
        title: str = "",
        prompt: str = "",
        projection_kind: str = "conversation",
        record_type: str = "unknown",
        source_kind: str = "",
        projection_role: str = "unknown",
        metadata_fields: Mapping[str, str] | None = None,
    ) -> None:
        field = {
            "user": "operator", "assistant": "assistant", "tool": "tool",
            "meta": "other",
        }.get(role, "other")
        values = {"title": "", "prompt": "", "operator": "", "assistant": "", "tool": "", "other": ""}
        values["title"] = title
        values["prompt"] = prompt
        if kind == "record":
            values[field] = text
        fields = {
            key: value for key, value in (metadata_fields or {}).items()
            if isinstance(key, str) and isinstance(value, str) and value
        }
        fields["_projection_role"] = projection_role
        projection_metadata = "\n".join(
            f"{name}: {fields[name]}"
            for name in sorted(SEARCHABLE_METADATA_FIELDS)
            if fields.get(name)
        )
        metadata_json = json.dumps(fields, ensure_ascii=False, sort_keys=True)
        connection.execute(
            "INSERT INTO indexed_docs(client,session_id,source,ordinal,kind,role,"
            "timestamp,synthetic,self_search,search_command,title,prompt,operator,assistant,tool,other,"
            "projection_kind,record_type,source_kind,metadata_json,projection_metadata)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                client, session_id, source, ordinal, kind, role, timestamp,
                int(synthetic), int(self_search), search_command,
                values["title"], values["prompt"],
                values["operator"], values["assistant"], values["tool"],
                values["other"], projection_kind, record_type, source_kind,
                metadata_json, projection_metadata,
            ),
        )

    @staticmethod
    def _delete_source(connection: sqlite3.Connection, client: str, source: str) -> None:
        connection.execute(
            "DELETE FROM indexed_docs WHERE client=? AND source=?", (client, source),
        )
        connection.execute(
            "DELETE FROM sessions WHERE client=? AND source=?", (client, source),
        )
        connection.execute(
            "DELETE FROM indexed_sources WHERE client=? AND source=?", (client, source),
        )

    def search_records(
        self,
        expression: str,
        *,
        clients: Sequence[str],
        sources: set[tuple[str, str]] | None = None,
        roles: Sequence[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        include_synthetic: bool = False,
        exclude_self: bool = True,
        only_self: bool = False,
    ) -> list[IndexedRecord]:
        """Return matching records; use the streaming form for large searches."""
        return list(self.iter_search_records(
            expression,
            clients=clients,
            sources=sources,
            roles=roles,
            since=since,
            until=until,
            include_synthetic=include_synthetic,
            exclude_self=exclude_self,
            only_self=only_self,
        ))

    def iter_search_records(
        self,
        expression: str,
        *,
        clients: Sequence[str],
        sources: set[tuple[str, str]] | None = None,
        roles: Sequence[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        include_synthetic: bool = False,
        exclude_self: bool = True,
        only_self: bool = False,
    ) -> Iterator[IndexedRecord]:
        """Stream matching records without materializing transcript text rows."""
        if not clients or (roles is not None and not roles):
            return
        placeholders = ",".join("?" for _ in clients)
        clauses = [f"d.client IN ({placeholders})", "search_fts MATCH ?"]
        parameters: list[object] = list(clients) + [expression]
        if roles is not None:
            role_placeholders = ",".join("?" for _ in roles)
            clauses.append(f"(d.role IN ({role_placeholders}) OR d.kind=?)")
            parameters.extend(roles)
            parameters.append(METADATA_KIND)
        if since is not None:
            clauses.extend(("d.kind='record'", "d.timestamp IS NOT NULL", "d.timestamp >= ?"))
            parameters.append(since)
        if until is not None:
            if since is None:
                clauses.extend(("d.kind='record'", "d.timestamp IS NOT NULL"))
            clauses.append("d.timestamp < ?")
            parameters.append(until)
        if not include_synthetic:
            clauses.append("d.synthetic=0")
        if only_self:
            clauses.append("d.self_search=1")
        elif exclude_self:
            clauses.append("d.self_search=0")
        if sources is not None:
            clauses.append(
                "EXISTS (SELECT 1 FROM selected_sources AS ss "
                "WHERE ss.client=d.client AND ss.source=d.source)"
            )
        query = (
            "SELECT d.client,d.session_id,d.source,d.ordinal,d.role,d.timestamp,"
            "CASE d.role WHEN 'user' THEN d.operator WHEN 'assistant' THEN d.assistant "
            "WHEN 'tool' THEN d.tool ELSE d.other END AS text,"
            "d.synthetic,d.kind,d.title,d.prompt,d.self_search,d.search_command,"
            "d.projection_kind,d.record_type,d.source_kind,d.metadata_json "
            "FROM search_fts CROSS JOIN indexed_docs AS d "
            "WHERE d.rowid=search_fts.rowid AND " + " AND ".join(clauses)
        )
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not query harness search index {self.path}: {exc}") from exc
        try:
            if sources is not None:
                connection.execute(
                    "CREATE TEMP TABLE selected_sources ("
                    "client TEXT NOT NULL, source TEXT NOT NULL, "
                    "PRIMARY KEY(client,source)) WITHOUT ROWID"
                )
                connection.executemany(
                    "INSERT INTO selected_sources(client,source) VALUES(?,?)",
                    sorted(sources),
                )
            cursor = connection.execute(query, parameters)
            for row in cursor:
                yield _indexed_record(row)
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not query harness search index {self.path}: {exc}") from exc
        finally:
            connection.close()

    def iter_projection_records(
        self,
        keys: Sequence[tuple[str, str, str]],
    ) -> Iterator[IndexedRecord]:
        """Stream every normalized projection row for selected sessions."""
        if not keys:
            return
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not read harness projection index {self.path}: {exc}") from exc
        try:
            connection.execute(
                "CREATE TEMP TABLE selected_sessions ("
                "client TEXT NOT NULL, session_id TEXT NOT NULL, source TEXT NOT NULL, "
                "PRIMARY KEY(client,session_id,source)) WITHOUT ROWID"
            )
            connection.executemany(
                "INSERT OR IGNORE INTO selected_sessions(client,session_id,source) "
                "VALUES(?,?,?)",
                keys,
            )
            query = (
                "SELECT d.client,d.session_id,d.source,d.ordinal,d.role,d.timestamp,"
                "CASE d.role WHEN 'user' THEN d.operator WHEN 'assistant' THEN d.assistant "
                "WHEN 'tool' THEN d.tool ELSE d.other END AS text,"
                "d.synthetic,d.kind,d.title,d.prompt,d.self_search,d.search_command,"
                "d.projection_kind,d.record_type,d.source_kind,d.metadata_json "
                "FROM indexed_docs AS d JOIN selected_sessions AS s "
                "ON s.client=d.client AND s.session_id=d.session_id AND s.source=d.source "
                "WHERE d.ordinal >= 0 OR (d.ordinal = -1 AND NOT EXISTS ("
                "SELECT 1 FROM indexed_docs AS metadata "
                "WHERE metadata.client=d.client AND metadata.session_id=d.session_id "
                "AND metadata.source=d.source AND metadata.ordinal >= 0 "
                "AND metadata.projection_kind='metadata')) "
                "ORDER BY d.source,d.session_id,d.ordinal"
            )
            for row in connection.execute(query):
                yield _indexed_record(row)
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not read harness projection index {self.path}: {exc}") from exc
        finally:
            connection.close()

    def get_sessions(
        self,
        keys: Sequence[tuple[str, str, str]] | None = None,
        *,
        clients: Sequence[str] | None = None,
    ) -> list[IndexedSession]:
        try:
            with self._transaction() as connection:
                if keys is not None:
                    rows = []
                    for key in keys:
                        row = connection.execute(
                            "SELECT * FROM sessions WHERE client=? AND session_id=? AND source=?",
                            key,
                        ).fetchone()
                        if row is not None:
                            rows.append(row)
                elif clients:
                    placeholders = ",".join("?" for _ in clients)
                    rows = connection.execute(
                        f"SELECT * FROM sessions WHERE client IN ({placeholders})",
                        tuple(clients),
                    ).fetchall()
                else:
                    rows = connection.execute("SELECT * FROM sessions").fetchall()
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not read harness search index {self.path}: {exc}") from exc
        return [_session_from_row(row) for row in rows]

    def records_for_session(
        self,
        client: str,
        session_id: str,
        source: str,
        *,
        max_chars: int = 2_000,
        limit: int = 120,
    ) -> list[IndexedRecord]:
        try:
            with self._transaction() as connection:
                rows = connection.execute(
                    "SELECT client,session_id,source,ordinal,role,timestamp,"
                    "substr(CASE role WHEN 'user' THEN operator WHEN 'assistant' THEN assistant "
                    "WHEN 'tool' THEN tool ELSE other END,1,?) AS text,"
                    "synthetic,kind,title,prompt,self_search,search_command,"
                    "projection_kind,record_type,source_kind,metadata_json "
                    "FROM indexed_docs WHERE client=? AND session_id=? AND source=? "
                    "AND kind='record' ORDER BY ordinal LIMIT ?",
                    (max_chars, client, session_id, source, limit),
                ).fetchall()
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not read indexed session {session_id}: {exc}") from exc
        return [_indexed_record(row) for row in rows]

    def save_last_results(
        self, results: Sequence[tuple[str, str, str, float]],
        *, query: str = "", mode: str = "indexed",
    ) -> None:
        saved_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        try:
            with self._transaction() as connection:
                connection.execute("DELETE FROM last_results")
                connection.executemany(
                    "INSERT INTO last_results(position,client,session_id,source,score) "
                    "VALUES(?,?,?,?,?)",
                    [
                        (position, client, session_id, source, score)
                        for position, (client, session_id, source, score)
                        in enumerate(results, 1)
                    ],
                )
                connection.execute(
                    "INSERT INTO last_search(id,query,saved_at,mode) VALUES(1,?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET query=excluded.query,"
                    "saved_at=excluded.saved_at,mode=excluded.mode",
                    (query, saved_at, mode),
                )
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not save last harness search results: {exc}") from exc

    def last_search_info(self) -> tuple[str, str, str] | None:
        """Return the query, UTC save time, and mode associated with ``#N``."""
        try:
            with self._transaction() as connection:
                row = connection.execute(
                    "SELECT query,saved_at,mode FROM last_search WHERE id=1",
                ).fetchone()
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not load last harness search metadata: {exc}") from exc
        if row is None:
            return None
        return str(row["query"]), str(row["saved_at"]), str(row["mode"])

    def last_result(self, position: int) -> tuple[str, str, str, float] | None:
        try:
            with self._transaction() as connection:
                row = connection.execute(
                    "SELECT client,session_id,source,score FROM last_results WHERE position=?",
                    (position,),
                ).fetchone()
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not load last harness search results: {exc}") from exc
        if row is None:
            return None
        return str(row["client"]), str(row["session_id"]), str(row["source"]), float(row["score"])

    def prune_scope(
        self,
        *,
        client: str,
        active_sources: set[str],
        roots: Sequence[str | Path] | None,
    ) -> None:
        """Drop stale entries only under the caller's selected source roots."""
        if roots is None:
            scope_roots: tuple[Path, ...] | None = None
        else:
            scope_roots = tuple(Path(root).expanduser().resolve() for root in roots)
        try:
            with self._transaction() as connection:
                existing = connection.execute(
                    "SELECT source FROM indexed_sources WHERE client=?", (client,),
                ).fetchall()
                for item in existing:
                    source = str(item["source"])
                    path = Path(source)
                    if scope_roots is not None and not any(
                        path == root or root in path.parents for root in scope_roots
                    ):
                        continue
                    if source not in active_sources:
                        self._delete_source(connection, client, source)
        except sqlite3.Error as exc:
            raise RuntimeError(f"could not prune stale harness search index rows: {exc}") from exc


def _optional_text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def _indexed_record(row: sqlite3.Row) -> IndexedRecord:
    try:
        value = json.loads(str(row["metadata_json"]))
    except (KeyError, TypeError, json.JSONDecodeError):
        value = {}
    raw_projection_role = (
        value.pop("_projection_role", None) if isinstance(value, dict) else None
    )
    if isinstance(raw_projection_role, str) and raw_projection_role in PROJECTION_ROLES:
        projection_role = raw_projection_role
    else:
        # Older cache rows have no projection role. Their role column stores
        # adapter-facing names (notably ``user``), so translate only the
        # supported legacy values and reject placeholders such as ``other``.
        legacy_role = str(row["role"])
        projection_role = (
            "operator" if legacy_role == "user"
            else legacy_role if legacy_role in PROJECTION_ROLES
            else "unknown"
        )
    fields = (
        {
            key: item for key, item in value.items()
            if isinstance(key, str) and isinstance(item, str)
        }
        if isinstance(value, dict) else {}
    )
    return IndexedRecord(
        str(row["client"]), str(row["session_id"]), str(row["source"]),
        int(row["ordinal"]), str(row["role"]), row["timestamp"],
        str(row["text"]), bool(row["synthetic"]), str(row["kind"]),
        str(row["title"]), str(row["prompt"]),
        bool(row["self_search"]), str(row["search_command"]),
        str(row["projection_kind"]), str(row["record_type"]),
        str(row["source_kind"]), fields, projection_role,
    )


def _session_from_row(row: sqlite3.Row) -> IndexedSession:
    return IndexedSession(
        str(row["client"]), str(row["session_id"]), str(row["source"]),
        row["parent_id"], row["title"], row["cwd"], row["first_activity"],
        row["last_activity"], row["first_prompt"], row["last_assistant"],
        int(row["operator_turns"]), int(row["assistant_turns"]),
        int(row["record_count"]), int(row["size_bytes"]),
        float(row["modified_epoch"]) if row["modified_epoch"] is not None else None,
    )
