"""Behavioral coverage for Nyxloom's private incremental harness index."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from nyxloom.cli import _render_search_card
from nyxloom.cli_registry import harness_cli
from nyxloom.harness_index import (
    _SCHEMA_VERSION,
    HarnessSearchIndex,
    IndexedRecord,
    _indexed_record,
    default_index_path,
)
from nyxloom.session_extract.record_projection import PROJECTION_VERSION

from nyxloom import harness_search as search


def _record(text: str, *, role: str = "user", timestamp: str = "2026-12-01T10:00:00Z"):
    return {
        "role": role,
        "timestamp": timestamp,
        "text": text,
        "synthetic": False,
    }


def _source(path: Path, text: str) -> tuple[int, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    metadata = path.stat()
    return metadata.st_size, metadata.st_mtime_ns


def test_index_is_private_incremental_and_replaces_changed_source(tmp_path):
    cache = tmp_path / "private-cache"
    index_path = cache / "harness.db"
    source = tmp_path / "sessions" / "one.jsonl"
    size, mtime_ns = _source(source, "first")
    index = HarnessSearchIndex(index_path)
    assert cache.stat().st_mode & 0o777 == 0o700
    assert index_path.stat().st_mode & 0o777 == 0o600

    consumed = []

    def records():
        consumed.append(True)
        yield "s1", _record("needle old")

    assert index.refresh_source(
        client="claude", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"s1": {"title": "Old title", "cwd": "/repo"}},
        records=records(),
    )
    assert consumed == [True]
    needle_rows = index.search_records('"needle"', clients=("claude",))
    assert [(row.session_id, row.kind) for row in needle_rows if row.kind == "record"] == [
        ("s1", "record"),
    ]

    def must_not_read():
        pytest.fail("an unchanged source must reuse the index without parsing records")
        yield "unreachable", {}

    assert not index.refresh_source(
        client="claude", source=source, size=size, mtime_ns=mtime_ns,
        sessions={}, records=must_not_read(),
    )

    size, mtime_ns = _source(source, "rewritten with a new size")
    assert index.refresh_source(
        client="claude", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"s1": {"title": "New title"}},
        records=(("s1", _record("fresh token")),),
    )
    assert index.search_records('"needle"', clients=("claude",)) == []
    fresh = index.search_records('"fresh"', clients=("claude",))
    assert [row.text for row in fresh if row.kind == "record"] == ["fresh token"]
    [session] = index.get_sessions(clients=("claude",))
    assert session.title == "New title"


def test_index_transactions_close_connections_after_commit_and_rollback(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")
    opened = []
    connect = index._connect

    def track_connection():
        connection = connect()
        opened.append(connection)
        return connection

    index._connect = track_connection
    index.source_fingerprints("codex")
    with pytest.raises(ValueError, match="rollback sentinel"), index._transaction():
        raise ValueError("rollback sentinel")

    assert len(opened) == 2
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            connection.execute("SELECT 1")


def test_search_iteration_reports_a_connection_failure_before_acquisition(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")

    def fail_connect():
        raise sqlite3.OperationalError("index connection refused")

    index._connect = fail_connect
    with pytest.raises(RuntimeError, match="index connection refused"):
        list(index.iter_search_records('"needle"', clients=("codex",)))


def test_corrupt_index_initialization_reports_fts5_recovery(tmp_path):
    index_path = tmp_path / "cache" / "broken.db"
    index_path.parent.mkdir()
    index_path.write_bytes(b"not a SQLite database")

    with pytest.raises(RuntimeError, match="SQLite FTS5 is required"):
        HarnessSearchIndex(index_path)


def test_sqlite_journal_sidecar_is_private_during_a_write(tmp_path):
    index = HarnessSearchIndex(tmp_path / "private-cache" / "harness.db")
    connection = index._connect()
    try:
        connection.execute("BEGIN")
        connection.execute(
            "INSERT INTO last_search(id,query,saved_at,mode) VALUES(1,?,?,?)",
            ("needle", "2026-12-01T10:00:00Z", "indexed"),
        )
        journal = index.path.with_name(index.path.name + "-journal")
        assert journal.exists()
        assert journal.stat().st_mode & 0o777 == 0o600
    finally:
        connection.rollback()
        connection.close()


def test_last_search_metadata_is_saved_with_result_handles(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "harness.db")
    index.save_last_results(
        [("codex", "session-1", "/store/session.jsonl", 2.5)],
        query="needle phrase", mode="indexed",
    )

    assert index.last_result(1) == (
        "codex", "session-1", "/store/session.jsonl", 2.5,
    )
    info = index.last_search_info()
    assert info is not None
    assert info[0] == "needle phrase"
    assert info[2] == "indexed"
    assert info[1].endswith("Z")


@pytest.mark.parametrize("old_version", range(1, _SCHEMA_VERSION))
def test_incompatible_index_schema_reclaims_obsolete_transcript_pages(tmp_path, old_version):
    index_path = tmp_path / "cache" / "harness.db"
    index_path.parent.mkdir()
    connection = sqlite3.connect(index_path)
    connection.execute("CREATE TABLE indexed_docs(rowid INTEGER PRIMARY KEY, text TEXT)")
    connection.execute(
        "INSERT INTO indexed_docs(text) VALUES(?)", ("legacy transcript " * 250_000,),
    )
    connection.execute(f"PRAGMA user_version={old_version}")
    connection.commit()
    connection.close()
    old_size = index_path.stat().st_size

    index = HarnessSearchIndex(index_path)

    assert index_path.stat().st_size < old_size
    assert index.get_sessions() == []
    with sqlite3.connect(index_path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == _SCHEMA_VERSION


def test_read_only_index_reports_sqlite_open_errors(tmp_path, monkeypatch):
    index_path = tmp_path / "cache" / "harness.db"
    HarnessSearchIndex(index_path)
    original_connect = sqlite3.connect

    def reject_read_only(database, *args, **kwargs):
        if kwargs.get("uri"):
            raise sqlite3.OperationalError("read-only open denied")
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", reject_read_only)

    with pytest.raises(RuntimeError) as error:
        HarnessSearchIndex(index_path, read_only=True)

    assert "could not inspect local harness search index" in str(error.value)
    assert "could not open harness search index" in str(error.value)
    assert "read-only open denied" in str(error.value)


def test_read_only_index_reports_malformed_projection_version_cleanly(tmp_path):
    index_path = tmp_path / "cache" / "harness.db"
    HarnessSearchIndex(index_path)
    with sqlite3.connect(index_path) as connection:
        connection.execute(
            "UPDATE index_meta SET value='not-a-version' WHERE key='projection_version'",
        )

    with pytest.raises(RuntimeError, match="has projection version not-a-version"):
        HarnessSearchIndex(index_path, read_only=True)


def test_writable_index_rebuilds_for_a_different_valid_projection_version(tmp_path):
    index_path = tmp_path / "cache" / "harness.db"
    index = HarnessSearchIndex(index_path)
    source = tmp_path / "sessions" / "one.jsonl"
    size, mtime_ns = _source(source, "source")
    index.refresh_source(
        client="pi", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"pi-session": {}},
        records=(("pi-session", _record("old projection row")),),
    )
    with sqlite3.connect(index_path) as connection:
        connection.execute(
            "UPDATE index_meta SET value=? WHERE key='projection_version'",
            (str(PROJECTION_VERSION - 1),),
        )

    rebuilt = HarnessSearchIndex(index_path)

    assert rebuilt.get_sessions() == []
    with sqlite3.connect(index_path) as connection:
        assert connection.execute(
            "SELECT value FROM index_meta WHERE key='projection_version'",
        ).fetchone()[0] == str(PROJECTION_VERSION)


def test_writable_index_rebuilds_when_projection_version_is_not_an_integer(tmp_path):
    index_path = tmp_path / "cache" / "index.db"
    HarnessSearchIndex(index_path)
    with sqlite3.connect(index_path) as connection:
        connection.execute(
            "UPDATE index_meta SET value='not-an-integer' WHERE key='projection_version'",
        )

    rebuilt = HarnessSearchIndex(index_path)

    assert rebuilt.get_sessions() == []
    with sqlite3.connect(index_path) as connection:
        assert connection.execute(
            "SELECT value FROM index_meta WHERE key='projection_version'",
        ).fetchone()[0] == str(PROJECTION_VERSION)


def test_read_only_index_names_a_missing_projection_metadata_table(tmp_path):
    index_path = tmp_path / "cache" / "index.db"
    index_path.parent.mkdir()
    with sqlite3.connect(index_path) as connection:
        connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    with pytest.raises(RuntimeError, match="could not inspect projection version"):
        HarnessSearchIndex(index_path, read_only=True)


def test_projection_record_iteration_maps_connection_and_query_failures(tmp_path, monkeypatch):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")
    connect = index._connect

    def reject_connection():
        raise sqlite3.OperationalError("connection denied")

    monkeypatch.setattr(index, "_connect", reject_connection)
    with pytest.raises(RuntimeError, match="could not read harness projection index.*connection denied"):
        list(index.iter_projection_records((("pi", "session", "/session.jsonl"),)))

    monkeypatch.setattr(index, "_connect", connect)
    with sqlite3.connect(index.path) as connection:
        connection.execute("DROP TABLE indexed_docs")
    with pytest.raises(RuntimeError, match="could not read harness projection index.*indexed_docs"):
        list(index.iter_projection_records((("pi", "session", "/session.jsonl"),)))


def test_projection_index_filters_metadata_fields_and_recovers_invalid_json(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")
    source = tmp_path / "session.jsonl"
    size, mtime_ns = _source(source, "source")
    index.refresh_source(
        client="pi", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"pi-1": {}},
        records=(("pi-1", {
            **_record("needle"),
            "metadata_fields": {"cwd": "/repo", "empty": "", "bad": 7, 3: "ignored"},
        }),),
        force=True,
    )
    records = list(index.iter_projection_records((
        ("pi", "pi-1", str(source.resolve())),
    )))
    projection_record = next(record for record in records if record.ordinal >= 0)
    metadata_record = next(record for record in records if record.ordinal < 0)
    assert projection_record.metadata_fields == {"cwd": "/repo"}
    assert metadata_record.projection_kind == "metadata"
    assert metadata_record.metadata_fields == {"cwd": "/repo"}

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    row = connection.execute(
        "SELECT 'pi' AS client, 'pi-1' AS session_id, '/session.jsonl' AS source, "
        "1 AS ordinal, 'other' AS role, NULL AS timestamp, '' AS text, "
        "0 AS synthetic, 'record' AS kind, '' AS title, '' AS prompt, "
        "0 AS self_search, '' AS search_command, 'conversation' AS projection_kind, "
        "'assistant_prose' AS record_type, 'pi-stored-session' AS source_kind, "
        "'not-json' AS metadata_json",
    ).fetchone()
    recovered = _indexed_record(row)
    assert recovered.metadata_fields == {}
    assert recovered.projection_role == "unknown"
    user_row = connection.execute(
        "SELECT 'pi' AS client, 'pi-1' AS session_id, '/session.jsonl' AS source, "
        "1 AS ordinal, 'user' AS role, NULL AS timestamp, '' AS text, "
        "0 AS synthetic, 'record' AS kind, '' AS title, '' AS prompt, "
        "0 AS self_search, '' AS search_command, 'conversation' AS projection_kind, "
        "'operator_text' AS record_type, 'pi-stored-session' AS source_kind, "
        "'not-json' AS metadata_json",
    ).fetchone()
    assert _indexed_record(user_row).projection_role == "operator"
    connection.close()


def test_pruning_removes_only_entries_inside_the_declared_source_scope(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")
    scoped = tmp_path / "store" / "current.jsonl"
    stale = tmp_path / "store" / "removed.jsonl"
    outside = tmp_path / "other" / "kept.jsonl"
    sources = []
    for path in (scoped, stale, outside):
        size, mtime_ns = _source(path, "source")
        index.refresh_source(
            client="codex", source=path, size=size, mtime_ns=mtime_ns,
            sessions={path.stem: {}}, records=((path.stem, _record("source")),),
        )
        sources.append(str(path.resolve()))

    index.prune_scope(
        client="codex", active_sources={sources[0]}, roots=(scoped.parent,),
    )
    records = index.search_records('"source"', clients=("codex",))
    assert {row.source for row in records} == {sources[0], sources[2]}


def test_index_search_streams_records_and_filters_sources_before_returning_text(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")
    sources = []
    for session_id in ("one", "two"):
        path = tmp_path / "sessions" / f"{session_id}.jsonl"
        size, mtime_ns = _source(path, session_id)
        sources.append(str(path.resolve()))
        index.refresh_source(
            client="codex", source=path, size=size, mtime_ns=mtime_ns,
            sessions={session_id: {}},
            records=((session_id, _record("needle " + "x" * 50_000)),),
        )

    rows = index.iter_search_records(
        '"needle"', clients=("codex",), sources={("codex", sources[1])},
    )
    assert iter(rows) is rows
    rows = list(rows)
    assert {row.source for row in rows} == {sources[1]}
    [hit] = [row for row in rows if row.kind == "record"]
    assert hit.session_id == "two"
    assert len(hit.text) == 50_007


def test_index_query_filters_roles_before_streaming_transcript_text(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")
    source = tmp_path / "sessions" / "roles.jsonl"
    size, mtime_ns = _source(source, "source")
    index.refresh_source(
        client="codex", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"roles": {}},
        records=(
            ("roles", _record("needle from operator", role="user")),
            ("roles", _record("needle from assistant", role="assistant")),
            ("roles", _record("needle from tool", role="tool")),
            ("roles", {
                **_record("nyxloom-harness search needle", role="assistant"),
                "self_search": True,
                "search_command": "nyxloom-harness search needle",
            }),
        ),
    )

    hits = list(index.iter_search_records(
        '"needle"', clients=("codex",), roles=("user",),
    ))

    transcript_hits = [hit for hit in hits if hit.kind == "record"]
    assert [hit.text for hit in transcript_hits] == ["needle from operator"]
    assert all(hit.role == "user" for hit in transcript_hits)
    assert any(
        hit.kind == "metadata" and hit.prompt_text == "needle from operator"
        for hit in hits
    )
    self_hits = list(index.iter_search_records(
        '"needle"', clients=("codex",), exclude_self=False, only_self=True,
    ))
    assert [hit.search_command for hit in self_hits] == [
        "nyxloom-harness search needle",
    ]


def test_self_search_records_remain_indexed_but_do_not_inflate_session_counts(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")
    source = tmp_path / "sessions" / "self-search.jsonl"
    size, mtime_ns = _source(source, "self-search")
    index.refresh_source(
        client="codex", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"self-search": {}},
        records=(
            ("self-search", _record("real operator prompt", role="user", timestamp="2026-12-01T10:00:00Z")),
            ("self-search", _record("real assistant answer", role="assistant", timestamp="2026-12-01T10:10:00Z")),
            ("self-search", {
                **_record("nyxloom-harness search needle", role="assistant", timestamp="2026-12-01T10:20:00Z"),
                "self_search": True, "search_command": "nyxloom-harness search needle",
            }),
            ("self-search", {
                **_record("search result tool output", role="tool", timestamp="2026-12-01T10:21:00Z"),
                "self_search": True, "search_command": "nyxloom-harness search needle",
            }),
        ),
    )

    [session] = index.get_sessions(clients=("codex",))
    self_rows = list(index.iter_search_records(
        '"needle"', clients=("codex",), exclude_self=False, only_self=True,
    ))

    assert (session.operator_turns, session.assistant_turns, session.record_count) == (1, 1, 2)
    assert session.first_prompt == "real operator prompt"
    assert session.last_assistant == "real assistant answer"
    assert session.last_activity == "2026-12-01T10:21:00Z"
    assert [row.search_command for row in self_rows if row.kind == "record"] == [
        "nyxloom-harness search needle",
    ]


def test_index_query_handles_empty_filters_exclusive_until_and_self_modes(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")
    source = tmp_path / "sessions" / "query.jsonl"
    size, mtime_ns = _source(source, "source")
    index.refresh_source(
        client="codex", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"query": {}},
        records=(
            ("query", _record("needle first", timestamp="2026-12-01T10:00:00Z")),
            ("query", {
                **_record("needle self", role="assistant", timestamp="2026-12-01T10:30:00Z"),
                "self_search": True,
                "search_command": "nyxloom-harness search needle",
            }),
            ("query", _record("needle last", timestamp="2026-12-01T11:00:00Z")),
        ),
    )

    assert index.search_records('"needle"', clients=()) == []
    assert index.search_records('"needle"', clients=("codex",), roles=()) == []
    before_half_past = list(index.iter_search_records(
        '"needle"', clients=("codex",), until="2026-12-01T10:30:00Z",
    ))
    assert [(row.text, row.kind) for row in before_half_past if row.kind == "record"] == [
        ("needle first", "record"),
    ]
    including_self = list(index.iter_search_records(
        '"needle"', clients=("codex",), exclude_self=False,
    ))
    assert {row.text for row in including_self if row.kind == "record"} == {
        "needle first", "needle self", "needle last",
    }
    only_self = list(index.iter_search_records(
        '"needle"', clients=("codex",), only_self=True,
    ))
    assert [row.text for row in only_self if row.kind == "record"] == ["needle self"]
    sessions = index.get_sessions(keys=(
        ("codex", "missing", str(source.resolve())),
        ("codex", "query", str(source.resolve())),
    ))
    assert [session.session_id for session in sessions] == ["query"]


@pytest.mark.parametrize(
    ("table", "operation", "message"),
    [
        ("indexed_sources", "fingerprints", "could not inspect harness search index"),
        ("indexed_sources", "refresh", "could not update harness search index"),
        ("search_fts", "query", "could not query harness search index"),
        ("sessions", "sessions", "could not read harness search index"),
        ("indexed_docs", "records", "could not read indexed session"),
        ("last_results", "save", "could not save last harness search results"),
        ("last_search", "search-info", "could not load last harness search metadata"),
        ("last_results", "result", "could not load last harness search results"),
        ("indexed_sources", "prune", "could not prune stale harness search index rows"),
    ],
)
def test_index_sqlite_failures_are_reported_with_the_operation(
    tmp_path, table, operation, message,
):
    index = HarnessSearchIndex(tmp_path / operation / "index.db")
    connection = sqlite3.connect(index.path)
    try:
        connection.execute(f"DROP TABLE {table}")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError, match=message):
        if operation == "fingerprints":
            index.source_fingerprints("codex")
        elif operation == "refresh":
            index.refresh_source(
                client="codex", source=tmp_path / "source.jsonl", size=1,
                mtime_ns=1, sessions={}, records=(),
            )
        elif operation == "query":
            list(index.iter_search_records('"needle"', clients=("codex",)))
        elif operation == "sessions":
            index.get_sessions()
        elif operation == "records":
            index.records_for_session("codex", "missing", "/missing")
        elif operation == "save":
            index.save_last_results([])
        elif operation == "search-info":
            index.last_search_info()
        elif operation == "result":
            index.last_result(1)
        else:
            index.prune_scope(client="codex", active_sources=set(), roots=None)


def test_unwritable_index_error_explains_the_no_index_escape(tmp_path):
    occupied = tmp_path / "not-a-directory"
    occupied.write_text("occupied", encoding="utf-8")

    with pytest.raises(RuntimeError, match="search --no-index"):
        HarnessSearchIndex(occupied / "harness.db")


def test_index_refresh_failure_isolated_per_client_unless_explicit(
    tmp_path, monkeypatch,
):
    claude_source = tmp_path / "claude.jsonl"
    codex_source = tmp_path / "codex.jsonl"
    _source(claude_source, "claude")
    _source(codex_source, "codex")
    discovered = {
        "claude": [search._DiscoveredSession("claude", "c1", str(claude_source))],
        "codex": [search._DiscoveredSession("codex", "x1", str(codex_source))],
    }
    original = HarnessSearchIndex.refresh_source

    def fail_claude(self, *, client, **kwargs):
        if client == "claude":
            raise RuntimeError("forced Claude index refresh failure")
        return original(self, client=client, **kwargs)

    monkeypatch.setattr(HarnessSearchIndex, "refresh_source", fail_claude)
    _index, _updated, _reused, active, failed, skipped = search._refresh_search_index(
        ("claude", "codex"), discovered, source_roots=None,
        index_path=tmp_path / "cache" / "index.db", reindex=False,
        strict_clients=False, progress=None,
    )

    assert failed == {"claude"}
    assert [(item.client, item.reason) for item in skipped] == [
        ("claude", "forced Claude index refresh failure"),
    ]
    assert active == {("codex", str(codex_source.resolve()))}
    with pytest.raises(search.SearchError, match="forced Claude index refresh failure"):
        search._refresh_search_index(
            ("claude", "codex"), discovered, source_roots=None,
            index_path=tmp_path / "cache" / "strict-index.db", reindex=False,
            strict_clients=True, progress=None,
        )


def _write_codex_session(
    source: Path,
    session_id: str,
    turns: list[tuple[str, str, str, bool]],
    *,
    parent_id: str | None = None,
    title: str | None = None,
) -> search._DiscoveredSession:
    records: list[dict[str, object]] = [{
        "type": "session_meta",
        "payload": {
            "id": session_id,
            "session_id": session_id,
            "cli_version": "test",
            "cwd": "/repo/project",
            "title": title,
            "parent_thread_id": parent_id,
        },
    }]
    for role, text, timestamp, synthetic in turns:
        if role == "tool":
            payload = {"type": "function_call", "name": "inspect", "arguments": text}
            record = {"type": "response_item", "payload": payload, "timestamp": timestamp}
        else:
            record = {
                "type": "event_msg",
                "payload": {
                    "type": "user_message" if role == "user" else "agent_message",
                    "message": text,
                },
                "timestamp": timestamp,
            }
        if synthetic:
            record["subtype"] = "compact_summary"
        records.append(record)
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8",
    )
    return search._DiscoveredSession(
        "codex", session_id, str(source), turns[-1][2] if turns else None,
        parent_id=parent_id, title=title, cwd="/repo/project",
    )


def _indexed_search(tmp_path, monkeypatch, sessions, query, *, current_env=None, **options):
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    for name, value in (current_env or {}).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, None))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: list(sessions))
    return search.search_sessions(
        query,
        client="codex",
        index_path=tmp_path / "index" / "harness.db",
        **options,
    )


def test_indexed_search_all_filter_ranking_and_date_order_share_session_records(
    tmp_path, monkeypatch,
):
    same_record = _write_codex_session(
        tmp_path / "same.jsonl", "same-record",
        [("user", "needle rollback together", "2026-12-03T10:00:00Z", False)],
    )
    split_records = _write_codex_session(
        tmp_path / "split.jsonl", "split-records",
        [
            ("user", "needle on one turn", "2026-12-02T10:00:00Z", False),
            ("user", "rollback on another", "2026-12-02T11:00:00Z", False),
        ],
    )
    partial_match = _write_codex_session(
        tmp_path / "partial.jsonl", "partial-match",
        [("user", "needle only", "2026-12-04T10:00:00Z", False)],
    )
    sessions = [same_record, split_records, partial_match]

    any_matches = _indexed_search(
        tmp_path, monkeypatch, sessions, "needle rollback", sort_by="date",
    )
    assert [row.session_id for row in any_matches] == [
        "partial-match", "same-record", "split-records",
    ]

    all_matches = _indexed_search(
        tmp_path, monkeypatch, sessions, "needle rollback", word_match="all",
    )
    by_id = {row.session_id: row for row in all_matches}
    assert set(by_id) == {"same-record", "split-records"}
    assert by_id["same-record"].score > by_id["split-records"].score


def test_indexed_result_snippet_at_end_of_record_has_no_trailing_ellipsis(
    tmp_path, monkeypatch,
):
    session = _write_codex_session(
        tmp_path / "end-match.jsonl", "end-match",
        [("user", "background detail " * 20 + "needle", "2026-12-01T10:00:00Z", False)],
    )
    results = _indexed_search(tmp_path, monkeypatch, [session], "needle")

    assert len(results) == 1
    assert results[0].matched_snippet.endswith("needle")
    assert not results[0].matched_snippet.endswith("…")


def test_unchanged_source_is_reused_by_the_incremental_search_index(tmp_path, monkeypatch):
    session = _write_codex_session(
        tmp_path / "stable.jsonl", "stable",
        [("user", "needle in a stable session", "2026-12-01T10:00:00Z", False)],
    )

    first = _indexed_search(tmp_path, monkeypatch, [session], "needle")
    second = _indexed_search(tmp_path, monkeypatch, [session], "needle")

    assert [row.session_id for row in first] == ["stable"]
    assert [row.session_id for row in second] == ["stable"]
    assert first.index_updated == 1
    assert second.index_updated == 0
    assert second.index_reused == 1


def test_incremental_search_counts_a_concurrent_index_refresh_as_reused(
    tmp_path, monkeypatch,
):
    session = _write_codex_session(
        tmp_path / "racing.jsonl", "racing",
        [("user", "needle from a session indexed by another writer", "2026-12-01T10:00:00Z", False)],
    )
    source = Path(session.source)
    source_stat = source.stat()
    original_fingerprints = HarnessSearchIndex.source_fingerprints
    original_refresh = HarnessSearchIndex.refresh_source
    seeded = False

    def stale_snapshot(index, client):
        nonlocal seeded
        snapshot = original_fingerprints(index, client)
        if client == "codex" and not seeded:
            seeded = True
            original_refresh(
                index, client="codex", source=source, size=source_stat.st_size,
                mtime_ns=source_stat.st_mtime_ns,
                sessions={"racing": {"cwd": "/repo/project"}},
                records=search._iter_jsonl_index_records("codex", [session]),
            )
        return snapshot

    monkeypatch.setattr(HarnessSearchIndex, "source_fingerprints", stale_snapshot)
    results = _indexed_search(tmp_path, monkeypatch, [session], "needle")

    assert [row.session_id for row in results] == ["racing"]
    assert results.index_updated == 0
    assert results.index_reused == 1


def test_current_session_fallback_uses_recent_activity_and_keeps_stale_or_future_sessions(
    tmp_path, monkeypatch,
):
    sessions = []
    for session_id, epoch in (("recent", 990), ("stale", 0), ("future", 1_010)):
        session = _write_codex_session(
            tmp_path / f"{session_id}.jsonl", session_id,
            [
                ("user", "needle from this session", "1970-01-01T00:00:00Z", False),
                ("tool", "nyxloom-harness search needle", "1970-01-01T00:00:00Z", False),
            ],
        )
        os.utime(session.source, (epoch, epoch))
        sessions.append(session)
    monkeypatch.setattr(search.time, "time", lambda: 1_000)

    results = _indexed_search(tmp_path, monkeypatch, sessions, "needle")

    assert {row.session_id for row in results} == {"stale", "future"}
    assert results.current_session_ambiguity == 0


def test_current_session_fallback_keeps_multiple_recent_invocations_ambiguous(
    tmp_path, monkeypatch,
):
    sessions = []
    for session_id, epoch in (("recent-one", 990), ("recent-two", 995)):
        session = _write_codex_session(
            tmp_path / f"{session_id}.jsonl", session_id,
            [
                ("user", "needle from this session", "1970-01-01T00:00:00Z", False),
                ("tool", "nyxloom-harness search needle", "1970-01-01T00:00:00Z", False),
            ],
        )
        os.utime(session.source, (epoch, epoch))
        sessions.append(session)
    monkeypatch.setattr(search.time, "time", lambda: 1_000)

    results = _indexed_search(tmp_path, monkeypatch, sessions, "needle")

    assert {row.session_id for row in results} == {"recent-one", "recent-two"}
    assert results.current_session_ambiguity == 2


def test_current_session_fallback_ignores_search_records_without_a_session_row(
    tmp_path, monkeypatch,
):
    session = _write_codex_session(
        tmp_path / "searchable.jsonl", "searchable",
        [("user", "needle in a real session", "2026-12-01T10:00:00Z", False)],
    )
    original_iter = HarnessSearchIndex.iter_search_records

    def include_orphan(index, *args, **kwargs):
        yield from original_iter(index, *args, **kwargs)
        if kwargs.get("only_self"):
            yield IndexedRecord(
                "codex", "orphan", "/missing/orphan.jsonl", 1, "tool", None,
                "nyxloom-harness search needle", True, "record", "", "", True,
                "nyxloom-harness search needle",
            )

    monkeypatch.setattr(HarnessSearchIndex, "iter_search_records", include_orphan)
    results = _indexed_search(tmp_path, monkeypatch, [session], "needle")

    assert [row.session_id for row in results] == ["searchable"]
    assert results.current_session_ambiguity == 0


def test_search_ranks_operator_evidence_over_assistant_and_tool(tmp_path, monkeypatch):
    day = "2026-12-01T10:00:00Z"
    sessions = [
        _write_codex_session(tmp_path / "operator.jsonl", "operator", [
            ("user", "ordinary opening", day, False),
            ("user", "needle from the operator", day, False),
        ]),
        _write_codex_session(tmp_path / "assistant.jsonl", "assistant", [
            ("user", "ordinary opening", day, False),
            ("assistant", "needle from the assistant", day, False),
        ]),
        _write_codex_session(tmp_path / "tool.jsonl", "tool", [
            ("user", "ordinary opening", day, False),
            ("tool", "needle from a tool call", day, False),
        ]),
    ]

    results = _indexed_search(
        tmp_path, monkeypatch, sessions, "needle", role="any", explain=True,
    )

    assert [result.session_id for result in results] == ["operator", "assistant", "tool"]
    assert results[0].field_breakdown == {"needle": {"operator": 1}}
    assert results[1].field_breakdown == {"needle": {"assistant": 1}}
    assert results[2].field_breakdown == {"needle": {"tool": 1}}
    assert results[0].matched_snippet == "needle from the operator"


def test_one_operator_match_outranks_five_assistant_matches(tmp_path, monkeypatch):
    day = "2026-12-01T10:00:00Z"
    operator = _write_codex_session(tmp_path / "operator.jsonl", "operator", [
        ("user", "ordinary opening", day, False),
        ("user", "needle from the operator", day, False),
    ])
    assistant_records = [("user", "ordinary opening", day, False)]
    assistant_records.extend(
        ("assistant", f"needle assistant detail {index}", day, False)
        for index in range(5)
    )
    assistant = _write_codex_session(
        tmp_path / "assistant.jsonl", "assistant", assistant_records,
    )

    results = _indexed_search(
        tmp_path, monkeypatch, [assistant, operator], "needle", role="any",
    )

    assert [result.session_id for result in results] == ["operator", "assistant"]


def test_search_phrase_role_date_and_synthetic_filters_are_record_scoped(tmp_path, monkeypatch):
    sessions = [
        _write_codex_session(tmp_path / "source.jsonl", "source", [
            ("user", "cedar cloud" + "\n backup", "2026-12-02T10:00:00Z", False),
            ("assistant", "cedar cloud backup", "2026-12-03T10:00:00Z", False),
            ("user", "cedar cloud backup", "2026-12-03T11:00:00Z", True),
        ]),
        _write_codex_session(tmp_path / "near-miss.jsonl", "near-miss", [
            ("user", "cedar cloudbackup", "2026-12-02T12:00:00Z", False),
        ]),
        _write_codex_session(tmp_path / "phrase-only.jsonl", "phrase-only", [
            ("user", "cloud backup without the query word", "2026-12-02T13:00:00Z", False),
        ]),
    ]

    phrase_hits = _indexed_search(
        tmp_path, monkeypatch, sessions, "cedar", phrase="cloud backup",
        role="user", on_date="2026-12-02",
    )
    assert [result.session_id for result in phrase_hits] == ["source"]

    user_hits = _indexed_search(
        tmp_path, monkeypatch, sessions, "cedar", role="user", on_date="2026-12-03",
    )
    assert user_hits == []

    included_synthetic = _indexed_search(
        tmp_path, monkeypatch, sessions, "cedar", role="user",
        on_date="2026-12-03", include_synthetic=True,
    )
    assert [result.session_id for result in included_synthetic] == ["source"]


def test_included_synthetic_user_record_is_not_counted_as_operator_turn(
    tmp_path, monkeypatch,
):
    day = "2026-12-03T11:00:00Z"
    synthetic_only = _write_codex_session(
        tmp_path / "synthetic-only.jsonl", "synthetic-only",
        [("user", "needle from a compaction summary", day, True)],
    )

    [result] = _indexed_search(
        tmp_path, monkeypatch, [synthetic_only], "needle", role="user",
        include_synthetic=True,
    )

    assert result.matching_records == 1
    assert result.operator_turns == 0
    assert result.matching_operator_turns == 0


def test_from_to_filters_include_both_calendar_date_boundaries(tmp_path, monkeypatch):
    sessions = [
        _write_codex_session(tmp_path / "before.jsonl", "before", [
            ("user", "needle before range", "2026-11-30T23:59:59Z", False),
        ]),
        _write_codex_session(tmp_path / "from.jsonl", "from", [
            ("user", "needle at start boundary", "2026-12-01T00:00:00Z", False),
        ]),
        _write_codex_session(tmp_path / "inside.jsonl", "inside", [
            ("user", "needle inside range", "2026-12-02T12:00:00Z", False),
        ]),
        _write_codex_session(tmp_path / "to.jsonl", "to", [
            ("user", "needle at end boundary", "2026-12-03T23:59:59Z", False),
        ]),
        _write_codex_session(tmp_path / "after.jsonl", "after", [
            ("user", "needle after range", "2026-12-04T00:00:00Z", False),
        ]),
    ]

    results = _indexed_search(
        tmp_path, monkeypatch, sessions, "needle", role="user",
        from_date="2026-12-01", to_date="2026-12-03",
    )

    assert {result.session_id for result in results} == {"from", "inside", "to"}


def test_calendar_date_filter_uses_utc_for_offset_timestamps(tmp_path, monkeypatch):
    offset = _write_codex_session(tmp_path / "offset.jsonl", "offset", [
        ("user", "needle near UTC midnight", "2026-12-02T00:30:00+02:00", False),
    ])

    utc_previous_day = _indexed_search(
        tmp_path, monkeypatch, [offset], "needle", role="user", on_date="2026-12-01",
    )
    utc_local_day = _indexed_search(
        tmp_path, monkeypatch, [offset], "needle", role="user", on_date="2026-12-02",
    )

    assert [result.session_id for result in utc_previous_day] == ["offset"]
    assert utc_local_day == []


def test_active_on_card_reports_operator_match_count_and_daily_bounds(tmp_path, monkeypatch):
    day = "2026-12-02"
    session = _write_codex_session(tmp_path / "active.jsonl", "active", [
        ("user", "needle at start of discussion", f"{day}T08:00:00Z", False),
        ("assistant", "needle assistant response", f"{day}T08:30:00Z", False),
        ("user", "needle at end of discussion", f"{day}T09:00:00Z", False),
    ])

    [result] = _indexed_search(
        tmp_path, monkeypatch, [session], "needle", role="any", active_on=day,
    )

    assert result.active_on_date == day
    assert result.active_on_records == 2
    assert result.active_on_first == f"{day}T08:00:00.000Z"
    assert result.active_on_last == f"{day}T09:00:00.000Z"
    card = _render_search_card(1, result)
    assert f"Activity on {day}: 2 matching operator records" in card


def test_active_on_orders_sessions_by_matching_operator_breadth(tmp_path, monkeypatch):
    day = "2026-12-02"
    broad_records = [
        ("user", f"needle operator turn {index}", f"{day}T08:{index:02d}:00Z", False)
        for index in range(3)
    ]
    broad_records.extend(
        ("assistant", "needle assistant detail", f"{day}T09:{index:02d}:00Z", False)
        for index in range(8)
    )
    broad = _write_codex_session(
        tmp_path / "broad.jsonl", "broad", broad_records,
    )
    narrow_records = [
        ("user", "needle operator turn", f"{day}T08:30:00Z", False),
    ]
    narrow_records.extend(
        ("assistant", "needle assistant detail", f"{day}T09:{index:02d}:00Z", False)
        for index in range(8)
    )
    narrow = _write_codex_session(
        tmp_path / "narrow.jsonl", "narrow", narrow_records,
    )

    results = _indexed_search(
        tmp_path, monkeypatch, [narrow, broad], "needle", role="any", active_on=day,
    )

    assert [result.session_id for result in results] == ["broad", "narrow"]
    assert [result.active_on_records for result in results] == [3, 1]


def test_active_on_honors_date_sort_for_equal_breadth(tmp_path, monkeypatch):
    day = "2026-12-02"
    older_high_score = _write_codex_session(
        tmp_path / "older.jsonl", "older", [
            ("user", "context before the query", f"{day}T07:00:00Z", False),
            ("user", "needle operator question", f"{day}T08:00:00Z", False),
            ("assistant", "needle answer one", f"{day}T09:00:00Z", False),
            ("assistant", "needle answer two", f"{day}T10:00:00Z", False),
        ],
    )
    newer = _write_codex_session(
        tmp_path / "newer.jsonl", "newer", [
            ("user", "context before the query", f"{day}T14:00:00Z", False),
            ("user", "needle operator question", f"{day}T15:00:00Z", False),
        ],
    )

    date_ordered = _indexed_search(
        tmp_path, monkeypatch, [older_high_score, newer], "needle", role="any",
        active_on=day, sort_by="date",
    )
    best_ordered = _indexed_search(
        tmp_path, monkeypatch, [older_high_score, newer], "needle", role="any",
        active_on=day, sort_by="best",
    )

    assert [item.session_id for item in date_ordered] == ["newer", "older"]
    assert [item.matching_operator_turns for item in date_ordered] == [1, 1]
    assert [item.session_id for item in best_ordered] == ["older", "newer"]


def test_active_on_operator_breadth_beats_many_assistant_matches(tmp_path, monkeypatch):
    day = "2026-12-02"
    operator_records = [
        ("user", f"needle operator turn {index}", f"{day}T08:{index:02d}:00Z", False)
        for index in range(2)
    ]
    operator_led = _write_codex_session(
        tmp_path / "operator-led.jsonl", "operator-led", operator_records,
    )
    assistant_records = [
        ("user", "needle one operator turn", f"{day}T08:30:00Z", False),
    ]
    assistant_records.extend(
        ("assistant", f"needle assistant detail {index}", f"{day}T09:{index:02d}:00Z", False)
        for index in range(12)
    )
    assistant_led = _write_codex_session(
        tmp_path / "assistant-led.jsonl", "assistant-led", assistant_records,
    )

    results = _indexed_search(
        tmp_path, monkeypatch, [assistant_led, operator_led], "needle",
        role="any", active_on=day,
    )

    assert [result.session_id for result in results] == ["operator-led", "assistant-led"]
    assert [result.active_on_records for result in results] == [2, 1]


def test_active_on_any_requires_matching_operator_discussion(tmp_path, monkeypatch):
    assistant_only = _write_codex_session(
        tmp_path / "assistant-only.jsonl", "assistant-only", [
            ("user", "ordinary question", "2026-12-02T08:00:00Z", False),
            ("assistant", "needle appears only in the answer", "2026-12-02T08:01:00Z", False),
        ],
    )

    results = _indexed_search(
        tmp_path, monkeypatch, [assistant_only], "needle", role="any",
        active_on="2026-12-02",
    )

    assert results == []


def test_search_groups_subagent_hits_and_can_return_separate_cards(tmp_path, monkeypatch):
    day = "2026-12-01T10:00:00Z"
    root = _write_codex_session(
        tmp_path / "root.jsonl", "root", [("user", "ordinary parent", day, False)],
    )
    child = _write_codex_session(
        tmp_path / "child.jsonl", "child", [("assistant", "needle in subagent", day, False)],
        parent_id="root",
    )

    grouped = _indexed_search(tmp_path, monkeypatch, [root, child], "needle", role="any")
    assert len(grouped) == 1
    assert grouped[0].session_id == "root"
    assert grouped[0].matched_sessions == ("child",)
    assert grouped[0].subagent_count == 1
    assert grouped[0].matched_snippet == "needle in subagent"

    separate = _indexed_search(
        tmp_path, monkeypatch, [root, child], "needle", role="any", include_subagents=True,
    )
    assert [result.session_id for result in separate] == ["child"]
    assert separate[0].parent_id == "root"


def test_search_deduplicates_copied_session_sources_before_family_counts(
    tmp_path, monkeypatch,
):
    day = "2026-12-01T10:00:00Z"
    root = _write_codex_session(
        tmp_path / "root.jsonl", "root", [("user", "ordinary parent", day, False)],
    )
    copy_a = _write_codex_session(
        tmp_path / "copy-a.jsonl", "child", [("assistant", "needle in child", day, False)],
        parent_id="root", title="needle child copy",
    )
    copy_b = _write_codex_session(
        tmp_path / "copy-b.jsonl", "child", [("assistant", "needle in child", day, False)],
        parent_id="root",
    )

    grouped = _indexed_search(tmp_path, monkeypatch, [root, copy_a, copy_b], "needle", role="any")
    separate = _indexed_search(
        tmp_path, monkeypatch, [root, copy_a, copy_b], "needle", role="any",
        include_subagents=True,
    )

    assert len(grouped) == 1
    assert grouped[0].session_id == "root"
    assert grouped[0].matched_sessions == ("child",)
    assert grouped[0].matching_records == 1
    assert grouped[0].subagent_count == 1
    assert [item.session_id for item in separate] == ["child"]
    assert separate[0].title == "needle child copy"
    assert separate[0].matching_records == 1


def test_excluding_current_child_does_not_exclude_its_sibling(tmp_path, monkeypatch):
    day = "2026-12-01T10:00:00Z"
    root = _write_codex_session(
        tmp_path / "root.jsonl", "root", [("user", "ordinary parent", day, False)],
    )
    current_child = _write_codex_session(
        tmp_path / "current-child.jsonl", "current-child",
        [("assistant", "needle from current child", day, False)], parent_id="root",
    )
    sibling = _write_codex_session(
        tmp_path / "sibling.jsonl", "sibling",
        [("assistant", "needle from sibling", day, False)], parent_id="root",
    )

    results = _indexed_search(
        tmp_path, monkeypatch, [root, current_child, sibling], "needle",
        role="any", include_subagents=True,
        current_env={"CODEX_THREAD_ID": "current-child"},
    )

    assert [result.session_id for result in results] == ["sibling"]


def test_excluding_current_root_does_not_reintroduce_it_from_a_child_hit(
    tmp_path, monkeypatch,
):
    day = "2026-12-01T10:00:00Z"
    root = _write_codex_session(
        tmp_path / "root.jsonl", "root", [("user", "ordinary root prompt", day, False)],
    )
    child = _write_codex_session(
        tmp_path / "child.jsonl", "child", [("assistant", "needle in subagent", day, False)],
        parent_id="root",
    )
    grandchild = _write_codex_session(
        tmp_path / "grandchild.jsonl", "grandchild",
        [("assistant", "needle in nested subagent", day, False)], parent_id="child",
    )

    results = _indexed_search(
        tmp_path, monkeypatch, [root, child, grandchild], "needle", role="any",
        current_env={"CODEX_THREAD_ID": "root"},
    )

    assert results == []


def test_excluding_current_child_preserves_grouped_sibling_evidence(tmp_path, monkeypatch):
    day = "2026-12-01T10:00:00Z"
    root = _write_codex_session(
        tmp_path / "root.jsonl", "root", [("user", "ordinary root prompt", day, False)],
    )
    current_child = _write_codex_session(
        tmp_path / "current-child.jsonl", "current-child",
        [("assistant", "needle from current child", day, False)], parent_id="root",
    )
    sibling = _write_codex_session(
        tmp_path / "sibling.jsonl", "sibling",
        [("assistant", "needle from sibling", day, False)], parent_id="root",
    )

    results = _indexed_search(
        tmp_path, monkeypatch, [root, current_child, sibling], "needle", role="any",
        current_env={"CODEX_THREAD_ID": "current-child"},
    )

    assert len(results) == 1
    assert results[0].session_id == "root"
    assert results[0].matched_sessions == ("sibling",)
    assert results[0].matched_snippet == "needle from sibling"


def test_user_and_assistant_roles_keep_metadata_searchable_without_counting_turns(
    tmp_path, monkeypatch,
):
    day = "2026-12-01T10:00:00Z"
    title_only = _write_codex_session(
        tmp_path / "title.jsonl", "title-only",
        [("user", "an unrelated request", day, False)], title="needle in title",
    )

    user_hits = _indexed_search(
        tmp_path, monkeypatch, [title_only], "needle", role="user", explain=True,
    )
    assistant_hits = _indexed_search(
        tmp_path, monkeypatch, [title_only], "needle", role="assistant",
    )
    any_hits = _indexed_search(tmp_path, monkeypatch, [title_only], "needle", role="any")

    assert [result.session_id for result in user_hits] == ["title-only"]
    assert user_hits[0].matching_records == 0
    assert user_hits[0].matching_operator_turns == 0
    assert user_hits[0].field_breakdown == {"needle": {"title": 1}}
    card = _render_search_card(1, user_hits[0])
    assert "metadata match in title" in card
    assert "0 matching records" not in card
    assert "title match" in card
    assert [result.session_id for result in assistant_hits] == ["title-only"]
    assert [result.session_id for result in any_hits] == ["title-only"]


def test_title_metadata_is_excluded_from_record_date_filters(tmp_path, monkeypatch):
    offset = "2026-12-02T00:30:00+02:00"
    title_only = _write_codex_session(
        tmp_path / "offset-title.jsonl", "offset-title",
        [("user", "unrelated request", offset, False)], title="needle in title",
    )

    bounded = _indexed_search(
        tmp_path, monkeypatch, [title_only], "needle", role="user", on_date="2026-12-01",
    )
    active_day = _indexed_search(
        tmp_path, monkeypatch, [title_only], "needle", role="user", active_on="2026-12-01",
    )

    assert bounded == []
    assert active_day == []


def test_opencode_current_fallback_uses_session_activity_not_store_mtime(tmp_path, monkeypatch):
    source = tmp_path / "opencode.db"
    source.touch()
    store_mtime = search._activity_epoch("2026-12-10T12:00:00Z")
    assert store_mtime is not None
    os.utime(source, (store_mtime, store_mtime))
    activity = "2026-12-09T20:00:00+02:00"
    discovered = search._DiscoveredSession(
        "opencode", "recent", str(source), last_activity=activity,
    )
    monkeypatch.setattr(
        search, "_opencode_index_input",
        lambda _source: ({"recent": {"last_activity": activity}}, iter(())),
    )

    index, *_ = search._refresh_search_index(
        ("opencode",), {"opencode": [discovered]}, source_roots=None,
        index_path=tmp_path / "cache" / "harness.db", reindex=False,
        strict_clients=True, progress=None,
    )
    [stored] = index.get_sessions()

    assert stored.modified_epoch == source.stat().st_mtime
    assert search._current_fallback_epoch(stored) == search._activity_epoch(activity)
    assert search._current_fallback_epoch(stored) != stored.modified_epoch


def test_current_session_fallback_is_query_specific_when_the_index_is_reused(
    tmp_path, monkeypatch,
):
    day = "2026-12-01T10:00:00Z"
    current = _write_codex_session(tmp_path / "current.jsonl", "current", [
        ("user", "needle from the current session", day, False),
        ("tool", "nyxloom-harness search needle", day, False),
    ])
    other = _write_codex_session(tmp_path / "other.jsonl", "other", [
        ("user", "needle in another session", day, False),
    ])

    first = _indexed_search(tmp_path, monkeypatch, [current, other], "needle")
    assert [result.session_id for result in first] == ["other"]

    second = _indexed_search(tmp_path, monkeypatch, [current, other], "from")
    assert [result.session_id for result in second] == ["current"]


def test_current_session_fallback_is_scoped_to_clients_without_an_id(
    tmp_path, monkeypatch,
):
    day = "2026-12-01T10:00:00Z"
    current = _write_codex_session(tmp_path / "current.jsonl", "current", [
        ("user", "needle from the current session", day, False),
        ("tool", "nyxloom-harness search needle", day, False),
    ])
    results = _indexed_search(
        tmp_path, monkeypatch, [current], "needle",
        current_env={"CLAUDE_CODE_SESSION_ID": "different-client-session"},
    )

    assert results == []


def test_current_fallback_matches_query_terms_in_the_command_only(tmp_path, monkeypatch):
    day = "2026-12-01T10:00:00Z"
    current = _write_codex_session(tmp_path / "current.jsonl", "current", [
        ("user", "needle from the current session", day, False),
    ])
    source = Path(current.source)
    with source.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({
            "type": "response_item",
            "timestamp": day,
            "payload": {
                "type": "function_call",
                "name": "bash",
                "arguments": json.dumps({
                    "command": "nyxloom-harness search garden",
                    "description": "this adjacent field mentions needle",
                }),
            },
        }) + "\n")

    results = _indexed_search(tmp_path, monkeypatch, [current], "needle")

    assert [result.session_id for result in results] == ["current"]


def test_opencode_environment_id_and_durable_tool_part_shape_exclude_current_session(
    tmp_path, monkeypatch, capsys,
):
    database = tmp_path / "opencode.db"
    now_ms = int(time.time() * 1_000)
    timestamp = "2026-12-09T20:00:00Z"
    connection = sqlite3.connect(database)
    connection.executescript(
        "CREATE TABLE session (id TEXT, parent_id TEXT, title TEXT, agent TEXT, "
        "directory TEXT, time_created INTEGER, time_updated INTEGER);"
        "CREATE TABLE message (id TEXT, session_id TEXT, data TEXT);"
        "CREATE TABLE part (id TEXT, message_id TEXT, session_id TEXT, data TEXT);"
    )
    connection.executemany(
        "INSERT INTO session VALUES (?,NULL,?,?,?, ?, ?)",
        [
            ("current", "Current", "build", "/repo", now_ms, now_ms),
            ("other", "Other", "build", "/repo", now_ms, now_ms),
        ],
    )
    connection.executemany(
        "INSERT INTO message VALUES (?,?,?)",
        [
            ("call-message", "current", json.dumps({
                "role": "assistant", "time": {"created": timestamp},
            })),
            ("current-user", "current", json.dumps({
                "role": "user", "time": {"created": timestamp},
            })),
            ("other-user", "other", json.dumps({
                "role": "user", "time": {"created": timestamp},
            })),
        ],
    )
    connection.executemany(
        "INSERT INTO part VALUES (?,?,?,?)",
        [
            ("call-part", "call-message", "current", json.dumps({
                "type": "tool", "callID": "call-current", "tool": "bash",
                "state": {"status": "completed", "input": {
                    "command": "nyxloom-harness search needle",
                }, "output": "needle results"},
            })),
            ("current-text", "current-user", "current", json.dumps({
                "type": "text", "text": "needle in the current session",
            })),
            ("other-text", "other-user", "other", json.dumps({
                "type": "text", "text": "needle in another session",
            })),
        ],
    )
    connection.commit()
    connection.close()

    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENCODE_DB", str(database))
    monkeypatch.setenv("OPENCODE_SESSION_ID", "current")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "index-cache"))
    index_path = default_index_path()
    with_id = search.search_sessions(
        "needle", client="opencode", index_path=index_path,
    )
    assert [result.session_id for result in with_id] == ["other"]

    monkeypatch.delenv("OPENCODE_SESSION_ID", raising=False)
    activity_epoch = search._activity_epoch(timestamp)
    assert activity_epoch is not None
    monkeypatch.setattr(search.time, "time", lambda: activity_epoch + 60)
    without_id = search.search_sessions(
        "needle", client="opencode", index_path=index_path,
    )
    assert [result.session_id for result in without_id] == ["other"]
    status = harness_cli().run(argv=["show", str(database)])
    assert status == 2
    assert "select one by session ID" in capsys.readouterr().err


def test_show_drills_into_last_search_result_handle(tmp_path, monkeypatch, capsys):
    day = "2026-12-01T10:00:00Z"
    session = _write_codex_session(tmp_path / "show.jsonl", "show-me", [
        ("user", "opening request", day, False),
        ("user", "needle details for the session", day, False),
        ("assistant", "the final answer", day, False),
    ], title="Session card")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index_path = default_index_path()
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, None))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    results = search.search_sessions("needle", client="codex", index_path=index_path)
    assert results
    assert default_index_path() == index_path
    index_path.chmod(0o400)
    mode_before = index_path.stat().st_mode & 0o777

    status = harness_cli().run(argv=["show", "#1"])

    output = capsys.readouterr().out
    assert status == 0
    assert "codex session show-me" in output
    assert "Search result from 'needle' at " in output
    assert "Title: Session card" in output
    assert "Resume: cd -- /repo/project && codex resume show-me" in output
    assert "Last assistant reply: the final answer" in output
    assert "nyxloom-harness extract" in output
    assert index_path.stat().st_mode & 0o777 == mode_before

    json_status = harness_cli().run(argv=["show", "#1", "--json"])
    assert json_status == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["session"]["session_id"] == "show-me"
    assert payload["last_assistant"] == "the final answer"
    assert payload["search"]["query"] == "needle"
    assert payload["search"]["mode"] == "indexed"


def test_show_rejects_bad_and_missing_result_handles(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    assert harness_cli().run(argv=["show", "#x"]) == 2
    assert "invalid result handle" in capsys.readouterr().err
    assert harness_cli().run(argv=["show", "#0"]) == 2
    assert "start at #1" in capsys.readouterr().err
    assert harness_cli().run(argv=["show", "#1"]) == 1
    assert "run search first" in capsys.readouterr().err
    index_path = default_index_path()
    assert not index_path.exists()
    assert not index_path.parent.exists()


def test_show_on_empty_index_reports_missing_saved_result(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    HarnessSearchIndex(default_index_path())

    assert harness_cli().run(argv=["show", "#1"]) == 1
    assert "no saved search result #1; run search first" in capsys.readouterr().err


def test_show_refuses_old_cache_without_migrating_it(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache\n\u202e"))
    index_path = default_index_path()
    index = HarnessSearchIndex(index_path)
    source = tmp_path / "old-cache.jsonl"
    size, mtime_ns = _source(source, "session")
    index.refresh_source(
        client="pi", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"pi-session": {"title": "existing session"}},
        records=[("pi-session", _record("operator prompt"))],
    )
    index.save_last_results(
        [("pi", "pi-session", str(source), 1.0)], query="prompt", mode="indexed",
    )
    with sqlite3.connect(index_path) as connection:
        connection.execute("PRAGMA user_version=5")
    index_path.chmod(0o400)
    before = index_path.read_bytes()

    assert harness_cli().run(argv=["show", "#1"]) == 1
    error = capsys.readouterr().err
    assert "schema version 5" in error
    assert "run search first to rebuild it" in error
    assert "\u202e" not in error
    assert error.count("\n") == 1
    assert "�" in error
    assert index_path.read_bytes() == before
    assert index_path.stat().st_mode & 0o777 == 0o400


def test_show_collapses_multiline_title(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    source = tmp_path / "multiline-title.jsonl"
    size, mtime_ns = _source(source, "session")
    index.refresh_source(
        client="codex", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"multiline": {"title": "first line\nsecond line"}},
        records=[("user", _record("operator prompt"))],
    )

    assert harness_cli().run(argv=["show", "multiline"]) == 0
    output = capsys.readouterr().out
    assert "Title: first line second line" in output
    assert "Title: first line\nsecond line" not in output


def test_show_by_session_id_reports_long_prompt_outline_and_parent(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    source = tmp_path / "subagents" / "agent-one.jsonl"
    size, mtime_ns = _source(source, "session")
    prompts = [("child", _record(f"prompt {position} " + "x" * 220)) for position in range(52)]
    prompts.append(("child", _record("a completed answer " + "y" * 550, role="assistant")))
    index.refresh_source(
        client="codex", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"child": {"parent_id": "parent", "cwd": "/repo/project"}},
        records=prompts,
    )

    assert harness_cli().run(argv=["show", "child"]) == 0
    output = capsys.readouterr().out
    assert "Title: prompt 0" in output
    assert "Subagent of: parent" in output
    assert "… 2 more prompts" in output
    assert "Last assistant reply: a completed answer" in output
    assert "Search result from" not in output


def test_show_handles_sessions_without_prompts_assistant_text_or_working_directory(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    source = tmp_path / "empty-turns.jsonl"
    size, mtime_ns = _source(source, "session")
    index.refresh_source(
        client="codex", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"empty-turns": {}},
        records=(("empty-turns", _record("   ", role="assistant")),),
    )

    assert harness_cli().run(argv=["show", "empty-turns"]) == 0
    output = capsys.readouterr().out
    assert "Resume: codex resume empty-turns" in output
    assert "Operator prompts:" not in output
    assert "Last assistant reply:" not in output


def test_show_reports_duplicate_ids_and_corrupt_index_errors(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    source_one = tmp_path / "one\n\u202e.jsonl"
    source_two = tmp_path / "two\n\u202e.jsonl"
    for source in (source_one, source_two):
        size, mtime_ns = _source(source, "same session id")
        index.refresh_source(
            client="codex", source=source, size=size, mtime_ns=mtime_ns,
            sessions={"duplicate": {}},
            records=(("duplicate", _record("needle")),),
        )

    assert harness_cli().run(argv=["show", "duplicate"]) == 2
    error = capsys.readouterr().err
    assert "matches multiple indexed sessions" in error
    assert "one �.jsonl" in error
    assert "two �.jsonl" in error
    assert "\u202e" not in error

    corrupt_source = tmp_path / "corrupt.jsonl"
    size, mtime_ns = _source(corrupt_source, "one session")
    index.refresh_source(
        client="codex", source=corrupt_source, size=size, mtime_ns=mtime_ns,
        sessions={"corrupt": {}},
        records=(("corrupt", _record("needle")),),
    )
    connection = sqlite3.connect(default_index_path())
    try:
        connection.execute("DROP TABLE indexed_docs")
        connection.execute("CREATE TABLE indexed_docs (broken INTEGER)")
        connection.commit()
    finally:
        connection.close()
    assert harness_cli().run(argv=["show", "corrupt"]) == 1
    assert "no such column: client" in capsys.readouterr().err


def test_search_cli_json_limit_and_index_reuse_summary(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    results = search.SearchResults(
        [
            search.SearchResult("codex", "top", "/store/top.jsonl", None, ("needle",), 2.0),
            search.SearchResult("claude", "second", "/store/second.jsonl", None, ("needle",), 1.0),
        ],
        searched_clients=("codex", "claude"), index_updated=1, index_reused=2,
    )
    monkeypatch.setattr(search, "search_sessions", lambda *_args, **_kwargs: results)

    assert harness_cli().run(argv=["search", "needle", "--limit", "1", "--json"]) == 0
    limited = json.loads(capsys.readouterr().out)
    assert limited["total_hits"] == 2
    assert limited["showing"] == 1
    assert [row["session_id"] for row in limited["results"]] == ["top"]

    assert harness_cli().run(argv=["search", "needle", "--all"]) == 0
    all_output = capsys.readouterr().out
    assert "showing 2 of 2" not in all_output
    assert "top" in all_output and "second" in all_output

    assert harness_cli().run(argv=["search", "needle", "--no-index"]) == 0
    no_index_output = capsys.readouterr().out
    assert "index bypassed (basic word search)" in no_index_output
    assert "SESSION ID" in no_index_output


def test_search_cli_invalidates_handles_after_internal_usage_error_and_warns_on_failure(
    tmp_path, monkeypatch, capsys,
):
    from nyxloom.cli import cmd_search
    from nyxloom.harness_errors import SearchUsageError

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    index.save_last_results(
        [("codex", "old", "/store/old.jsonl", 1.0)],
        query="old query", mode="indexed",
    )
    monkeypatch.setattr(
        search, "search_sessions",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(SearchUsageError("bad usage")),
    )
    monkeypatch.setattr(
        HarnessSearchIndex, "save_last_results",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("read-only cache")),
    )
    args = SimpleNamespace(
        words=["needle"], client=None, sort_by="best", source_root=None,
        word_match="any", term_match="exact", fast=False, include_current=False,
        runtime=None,
    )

    with pytest.raises(SearchUsageError, match="bad usage"):
        cmd_search(args)
    output = capsys.readouterr()
    assert "could not invalidate saved search handles" in output.err
    assert "read-only cache" in output.err


def test_search_cli_no_store_warns_when_old_handles_cannot_be_cleared(
    tmp_path, monkeypatch, capsys,
):
    from nyxloom.cli import cmd_search

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    HarnessSearchIndex(default_index_path())
    monkeypatch.setattr(
        search, "search_sessions",
        lambda *_args, **_kwargs: search.SearchResults(
            skipped=(search.SkippedStore("codex", "offline"),),
        ),
    )
    monkeypatch.setattr(
        HarnessSearchIndex, "save_last_results",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("read-only cache")),
    )
    args = SimpleNamespace(
        words=["needle"], client=None, sort_by="best", source_root=None,
        word_match="any", term_match="exact", fast=False, include_current=False,
        runtime=None,
    )

    assert cmd_search(args) == 1
    output = capsys.readouterr()
    assert "saved result handles may still refer to a previous search" in output.out
    assert "could not invalidate saved search handles" in output.err


def test_no_index_search_with_no_stores_does_not_retry_failed_handle_cleanup(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    HarnessSearchIndex(default_index_path())
    monkeypatch.setattr(
        search, "search_sessions",
        lambda *_args, **_kwargs: search.SearchResults(
            skipped=(search.SkippedStore("pi", "store unavailable"),),
        ),
    )
    save_calls = []

    def fail_save(*_args, **_kwargs):
        save_calls.append(True)
        raise RuntimeError("read-only cache")

    monkeypatch.setattr(HarnessSearchIndex, "save_last_results", fail_save)

    assert harness_cli().run(argv=["search", "needle", "--no-index"]) == 1
    output = capsys.readouterr()
    assert len(save_calls) == 1
    assert "saved result handles may still refer to a previous search" in output.out
    assert "could not invalidate saved search handles" in output.err


def test_partial_json_search_keeps_skipped_store_details(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    HarnessSearchIndex(default_index_path())
    monkeypatch.setattr(
        search, "search_sessions",
        lambda *_args, **_kwargs: search.SearchResults(
            [search.SearchResult("codex", "hit", "/store/hit.jsonl", None, ("needle",), 1.0)],
            skipped=(search.SkippedStore("pi", "not readable"),),
            searched_clients=("codex",),
        ),
    )

    assert harness_cli().run(argv=["search", "needle", "--json"]) == search.SEARCH_PARTIAL_EXIT
    output = capsys.readouterr()
    assert "skipped pi: not readable" in output.err
    payload = json.loads(output.out)
    assert payload["searched_clients"] == ["codex"]
    assert payload["skipped_stores"] == [{"client": "pi", "reason": "not readable"}]


def test_session_card_renders_metadata_match_and_family_details():
    result = search.SearchResult(
        client="pi", session_id="current", source="/sessions/current.jsonl",
        last_activity="2026-12-01T10:00:00Z", matched_terms=("needle",), score=2.5,
        title="Pi title", first_activity="2026-12-01T09:00:00Z", cwd="/repo",
        first_prompt="first prompt", matched_snippet="needle in title",
        snippet_role="title", pasted_content=True, matching_records=0,
        operator_turns=3, assistant_turns=2, subagent_count=4,
        parent_id="parent-session", current=True, resume_command="pi --resume current",
        extract_command="nyxloom-harness extract current", active_on_date="2026-12-01",
        active_on_records=2, active_on_first="2026-12-01T09:10:00Z",
        active_on_last="2026-12-01T09:50:00Z",
        field_breakdown={"title": {"needle": 1}},
        matched_sessions=("current", "child-1", "child-2"),
    )

    card = _render_search_card(3, result)

    assert "3. pi — Pi title" in card
    assert "metadata match in title" in card
    assert "Activity on 2026-12-01: 2 matching operator records" in card
    assert "title match (pasted content): needle in title" in card
    assert "Subagents: 4" in card
    assert "Matched members (3): current, child-1, child-2" in card
    assert "Subagent of: parent-session" in card
    assert "Current session" in card
    assert "Rank evidence: {'title': {'needle': 1}}" in card


def test_session_card_labels_synthetic_snippet_evidence():
    result = search.SearchResult(
        client="pi", session_id="session", source="/sessions/session.jsonl",
        last_activity=None, matched_terms=("needle",), score=1.0,
        matched_snippet="needle in a compaction summary", snippet_role="user",
        snippet_synthetic=True,
    )

    assert "synthetic user match: needle in a compaction summary" in _render_search_card(1, result)


def test_family_card_bounds_matched_member_ids():
    result = search.SearchResult(
        client="pi", session_id="root", source="/sessions/root.jsonl",
        last_activity=None, matched_terms=("needle",), score=1.0,
        matched_sessions=tuple(f"member-{index}" for index in range(10)),
    )

    card = _render_search_card(1, result)

    assert (
        "Matched members (10): member-0, member-1, member-2, member-3, "
        "member-4, member-5, member-6, member-7, +2 more (use --json for all)"
    ) in card
    assert "member-8" not in card


@pytest.mark.parametrize(
    ("client", "resume", "extract"),
    [
        (
            "claude", "cd -- /repo/project && claude --resume session-id",
            "nyxloom-harness extract /sessions/session-id.jsonl --format claude-code",
        ),
        (
            "codex", "cd -- /repo/project && codex resume session-id",
            "nyxloom-harness extract /sessions/session-id.jsonl --format codex",
        ),
        (
            "opencode", "cd -- /repo/project && opencode --session session-id",
            ("nyxloom-harness extract /sessions/session-id.jsonl --format opencode "
             "--opencode-session session-id"),
        ),
        (
            "pi", "cd -- /repo/project && pi --session session-id",
            "nyxloom-harness extract /sessions/session-id.jsonl --format pi",
        ),
    ],
)
def test_session_card_renders_each_clients_resume_and_extract_commands(
    client, resume, extract,
):
    result = search.SearchResult(
        client=client, session_id="session-id", source="/sessions/session-id.jsonl",
        last_activity=None, matched_terms=("needle",), score=1.0, cwd="/repo/project",
        resume_command=search._resume_command(client, "session-id", "/repo/project"),
        extract_command=search._extract_command(
            client, "session-id", "/sessions/session-id.jsonl",
        ),
    )

    card = _render_search_card(1, result)

    assert f"Resume: {resume}" in card
    assert f"Extract: {extract}" in card


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--limit", "-1"), "--limit must be zero or a positive integer"),
        (("--no-index", "--fast"), "--no-index cannot be combined with --fast"),
        (("--all", "--limit", "1"), "--all cannot be combined with --limit"),
        (("--json", "--table"), "--json cannot be combined with --table"),
    ],
)
def test_search_rejects_incompatible_output_options(args, message, capsys):
    assert harness_cli().run(argv=["search", "needle", *args]) == 2
    assert message in capsys.readouterr().err


def test_empty_index_has_no_saved_search_handles(tmp_path):
    index = HarnessSearchIndex(tmp_path / "cache" / "index.db")

    assert index.last_search_info() is None
    assert index.last_result(1) is None
    index.save_last_results([], query="unmatched", mode="indexed")
    assert index.last_search_info()[0] == "unmatched"
    assert index.last_result(1) is None


def test_nonindexed_search_invalidates_saved_result_handles(
    tmp_path, monkeypatch, capsys,
):
    cache_home = tmp_path / "cache-home"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache_home))
    day = "2026-12-01T10:00:00Z"
    session = _write_codex_session(
        tmp_path / "indexed.jsonl", "indexed",
        [("user", "needle in indexed session", day, False)],
    )
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, None))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])
    indexed = search.search_sessions(
        "needle", client="codex", index_path=default_index_path(),
    )
    assert indexed

    monkeypatch.setattr(
        search,
        "search_sessions",
        lambda *_args, **_kwargs: search.SearchResults(
            [search.SearchResult("codex", "fast", "fast.jsonl", None, ("needle",), 1.0)],
            searched_clients=("codex",),
        ),
    )
    status = harness_cli().run(argv=["search", "needle", "--fast", "--client", "codex"])
    assert status == 0
    capsys.readouterr()
    assert harness_cli().run(argv=["show", "#1"]) == 1
    assert "used fast mode" in capsys.readouterr().err


def test_failed_indexed_search_clears_handles_and_labels_failed_query(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    index.save_last_results(
        [("codex", "old-session", "/store/old.jsonl", 1.0)],
        query="previous query", mode="indexed",
    )

    assert harness_cli().run(argv=["search", "new-query", "--on", "2026-02-30"]) == 2
    assert "invalid date" in capsys.readouterr().err
    assert harness_cli().run(argv=["show", "#1"]) == 1
    error = capsys.readouterr().err
    assert "new-query" in error
    assert "failed-usage mode" in error


def test_search_guard_clears_handles_before_rejecting_invalid_options(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    for name in search._CURRENT_SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    session = _write_codex_session(
        tmp_path / "old-session.jsonl", "old-session",
        [("user", "needle from the previous search", "2026-12-01T10:00:00Z", False)],
    )
    monkeypatch.setattr(search, "_probe_store", lambda *_args, **_kwargs: (True, None))
    monkeypatch.setattr(search, "_store_sessions", lambda *_args, **_kwargs: [session])

    assert harness_cli().run(argv=["search", "needle", "--client", "codex"]) == 0
    assert "old-session" in capsys.readouterr().out
    assert harness_cli().run(argv=["show", "#1"]) == 0
    assert "Search result from 'needle'" in capsys.readouterr().out

    assert harness_cli().run(
        argv=["search", "new-query", "--client", "codex", "--limit", "-1"],
    ) == 2
    assert "--limit must be zero or a positive integer" in capsys.readouterr().err
    assert harness_cli().run(argv=["show", "#1"]) == 1
    error = capsys.readouterr().err
    assert "no saved search result #1" in error
    assert "new-query" in error
    assert "failed-usage mode" in error

    assert harness_cli().run(argv=["search", "needle", "--client", "codex"]) == 0
    capsys.readouterr()

    def fail_save(_index, *_args, **_kwargs):
        raise RuntimeError("index write refused")

    monkeypatch.setattr(HarnessSearchIndex, "save_last_results", fail_save)
    assert harness_cli().run(
        argv=["search", "new-query", "--client", "codex", "--limit", "-1"],
    ) == 2
    warning = capsys.readouterr().err
    assert "--limit must be zero or a positive integer" in warning
    assert "could not invalidate saved search handles" in warning
    assert "index write refused" in warning


def test_fast_search_warns_when_stale_handles_cannot_be_invalidated(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    source = tmp_path / "old-session.jsonl"
    _write_codex_session(
        source, "old-session",
        [("user", "previous query details", "2026-12-01T10:00:00Z", False)],
    )
    metadata = source.stat()
    index.refresh_source(
        client="codex", source=source, size=metadata.st_size,
        mtime_ns=metadata.st_mtime_ns,
        sessions={"old-session": {"title": "Old session", "cwd": "/repo/project"}},
        records=(("old-session", _record("previous query details")),),
    )
    index.save_last_results(
        [("codex", "old-session", str(source), 1.0)],
        query="previous query", mode="indexed",
    )

    def fail_save(*_args, **_kwargs):
        raise RuntimeError("forced read-only cache")

    monkeypatch.setattr(HarnessSearchIndex, "save_last_results", fail_save)
    monkeypatch.setattr(
        search, "search_sessions",
        lambda *_args, **_kwargs: search.SearchResults(
            [search.SearchResult("codex", "fast", "fast.jsonl", None, ("needle",), 1.0)],
            searched_clients=("codex",),
        ),
    )
    assert harness_cli().run(
        argv=["search", "needle", "--fast", "--client", "codex"],
    ) == 0
    output = capsys.readouterr()
    assert "saved result handles may still refer to a previous search" in output.out
    assert "could not invalidate saved search handles" in output.err
    assert "earlier query" in output.err
    assert harness_cli().run(argv=["show", "#1"]) == 0
    assert "previous query" in capsys.readouterr().out


def test_terminal_cards_replace_transcript_control_characters():
    result = search.SearchResult(
        client="codex", session_id="session\x1b[2J", source="/tmp/source\x9b2J",
        last_activity="2026-12-01\x07", matched_terms=("needle",), score=1.0,
        title="title\x1b[2J\nnext line\u202e", cwd="/project\x1b[2J",
        first_prompt="prompt\x1b[2J", matched_snippet="needle\x1b[2J",
        resume_command="resume\x1b[2J", extract_command="extract\x1b[2J",
    )

    card = _render_search_card(1, result)

    assert "\x1b" not in card
    assert "\x9b" not in card
    assert "\x07" not in card
    assert "�" in card
    assert "1. codex — title�[2J next line�" in card


def test_terminal_sanitizer_removes_bidi_controls_and_preserves_unicode():
    from nyxloom.cli import _terminal_safe

    text = "café 東京 👩‍💻 می‌روم\u202eabc\u200b"

    safe = _terminal_safe(text)

    assert "café 東京 👩‍💻 می‌روم" in safe
    assert "\u202e" not in safe
    assert "\u200b" not in safe
    assert safe.endswith("�abc�")


def test_fast_search_rejects_filters_it_cannot_apply_before_discovery(
    capsys, monkeypatch, tmp_path,
):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "home").mkdir()

    status = harness_cli().run(
        argv=["search", "needle", "--fast", "--phrase", "needle"],
    )

    assert status == 2
    assert "--fast cannot be combined with --phrase" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["search", "needle", "--all", "--limit", "1"], "--all cannot be combined with --limit"),
        (["search", "needle", "--no-index", "--phrase", "needle"], "--no-index supports basic word search only"),
        (["search", "needle", "--no-index", "--reindex"], "--no-index cannot be combined with --reindex"),
    ],
)
def test_search_rejects_ambiguous_or_unsupported_index_modes_before_dispatch(
    argv, message, capsys, monkeypatch, tmp_path,
):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "home").mkdir()

    status = harness_cli().run(argv=argv)

    assert status == 2
    assert message in capsys.readouterr().err


def test_search_sessions_refuses_unindexed_filters_before_store_discovery(tmp_path):
    with pytest.raises(search.SearchUsageError, match="basic word search only"):
        search.search_sessions(
            "needle", client="codex", index_path=None, role="user",
            phrase="needle in a phrase", on_date="2026-12-01",
            source_roots=(tmp_path / "missing-store",),
        )


def test_search_cli_resolves_default_role_and_maps_usage_errors_to_exit_two(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "home").mkdir()
    parsed = harness_cli().parse_args(["search", "needle"])
    assert parsed.role is None
    original_search = search.search_sessions
    calls = []

    def fake_search(query, **kwargs):
        calls.append((query, kwargs))
        return search.SearchResults([], searched_clients=("codex",))

    monkeypatch.setattr(search, "search_sessions", fake_search)
    assert harness_cli().run(argv=["search", "needle"]) == 0
    assert calls[0][1]["role"] == "user"
    assert calls[0][1]["index_path"] == default_index_path()
    capsys.readouterr()

    monkeypatch.setattr(search, "search_sessions", original_search)
    for args, message in (
        (("--on", "2026-02-30"), "invalid date"),
        (("--phrase=---",), "--phrase must contain at least one searchable word"),
        (("--active-on", "2026-12-01", "--role", "assistant"), "cannot be combined with --role assistant"),
    ):
        status = harness_cli().run(argv=["search", "needle", *args])
        assert status == 2
        assert message in capsys.readouterr().err


def test_search_with_no_stores_clears_and_labels_previous_handles(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    index.save_last_results(
        [("codex", "old-session", "/store/old.jsonl", 1.0)],
        query="previous query", mode="indexed",
    )
    monkeypatch.setattr(
        search, "search_sessions",
        lambda *_args, **_kwargs: search.SearchResults(
            skipped=(search.SkippedStore("codex", "store unavailable"),),
        ),
    )

    assert harness_cli().run(argv=["search", "missing-query"]) == 1
    capsys.readouterr()
    assert harness_cli().run(argv=["show", "#1"]) == 1
    error = capsys.readouterr().err
    assert "missing-query" in error
    assert "no-stores mode" in error


def test_show_emits_json_for_session_id_and_resolves_source_path(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    source = tmp_path / "sessions" / "session.jsonl"
    size, mtime_ns = _source(source, "source")
    index.refresh_source(
        client="codex", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"session-id": {"title": "Indexed title", "cwd": "/repo/project"}},
        records=(
            ("session-id", _record("operator prompt", timestamp="2026-12-01T10:00:00Z")),
            ("session-id", _record("assistant answer", role="assistant")),
        ),
    )
    index.save_last_results(
        [("codex", "session-id", str(source.resolve()), 2.0)],
        query="operator", mode="indexed",
    )

    assert harness_cli().run(argv=["show", "#1", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["session"]["title"] == "Indexed title"
    assert payload["resume_command"].endswith("codex resume session-id")
    assert payload["search"]["query"] == "operator"
    assert [prompt["text"] for prompt in payload["operator_prompts"]] == ["operator prompt"]

    assert harness_cli().run(argv=["show", str(source)]) == 0
    output = capsys.readouterr().out
    assert "codex session session-id" in output
    assert "Search result from" not in output


def test_show_reports_opencode_source_path_and_index_read_failures(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    database = tmp_path / "opencode.db"
    size, mtime_ns = _source(database, "database")
    index.refresh_source(
        client="opencode", source=database, size=size, mtime_ns=mtime_ns,
        sessions={"opencode-session": {}}, records=(),
    )
    assert harness_cli().run(argv=["show", str(database)]) == 2
    assert "database containing sessions" in capsys.readouterr().err

    assert harness_cli().run(argv=["show", "unknown-session"]) == 1
    assert "no indexed session matches" in capsys.readouterr().err

    original_get = HarnessSearchIndex.get_sessions
    monkeypatch.setattr(
        HarnessSearchIndex, "get_sessions",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("index read failed")),
    )
    assert harness_cli().run(argv=["show", "unknown-session"]) == 1
    assert "index read failed" in capsys.readouterr().err
    monkeypatch.setattr(HarnessSearchIndex, "get_sessions", original_get)


def test_show_maps_index_creation_and_record_read_failures_to_exit_one(
    tmp_path, monkeypatch, capsys,
):
    from nyxloom import harness_index

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(
        harness_index.HarnessSearchIndex, "__init__",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("cannot initialize index")),
    )
    assert harness_cli().run(argv=["show", "session"]) == 1
    assert "cannot initialize index" in capsys.readouterr().err

    monkeypatch.undo()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    index = HarnessSearchIndex(default_index_path())
    source = tmp_path / "sessions" / "session.jsonl"
    size, mtime_ns = _source(source, "source")
    index.refresh_source(
        client="codex", source=source, size=size, mtime_ns=mtime_ns,
        sessions={"session": {}}, records=(),
    )
    monkeypatch.setattr(
        HarnessSearchIndex, "records_for_session",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("record read failed")),
    )
    assert harness_cli().run(argv=["show", "session"]) == 1
    assert "record read failed" in capsys.readouterr().err


def test_indexed_search_discards_stale_documents_without_session_metadata(
    tmp_path, monkeypatch,
):
    day = "2026-12-01T10:00:00Z"
    session = _write_codex_session(
        tmp_path / "stale.jsonl", "stale", [("user", "needle from stale row", day, False)],
    )
    monkeypatch.setattr(HarnessSearchIndex, "get_sessions", lambda *_args, **_kwargs: [])

    results = _indexed_search(
        tmp_path, monkeypatch, [session], "needle",
        current_env={"CODEX_THREAD_ID": "different-current-session"},
    )

    assert results == []


def test_indexed_search_filters_a_role_mismatch_even_if_the_index_returns_it(
    tmp_path, monkeypatch,
):
    day = "2026-12-01T10:00:00Z"
    session = _write_codex_session(
        tmp_path / "role.jsonl", "role", [("user", "ordinary prompt", day, False)],
    )
    monkeypatch.setattr(
        HarnessSearchIndex, "iter_search_records",
        lambda self, *_args, **_kwargs: iter((IndexedRecord(
            "codex", "role", session.source, 1, "assistant", day, "needle in answer",
            False,
        ),)),
    )

    assert _indexed_search(
        tmp_path, monkeypatch, [session], "needle", role="user",
        current_env={"CODEX_THREAD_ID": "different-current-session"},
    ) == []


def test_indexed_search_reports_session_lookup_and_current_call_query_failures(
    tmp_path, monkeypatch,
):
    day = "2026-12-01T10:00:00Z"
    session = _write_codex_session(
        tmp_path / "lookup.jsonl", "lookup", [("user", "needle prompt", day, False)],
    )
    monkeypatch.setattr(
        HarnessSearchIndex, "get_sessions",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("session lookup failed")),
    )
    with pytest.raises(search.SearchError, match="session lookup failed"):
        _indexed_search(
            tmp_path, monkeypatch, [session], "needle",
            current_env={"CODEX_THREAD_ID": "different-current-session"},
        )

    monkeypatch.undo()
    monkeypatch.setenv("CODEX_THREAD_ID", "")
    original = HarnessSearchIndex.iter_search_records

    def fail_self_lookup(self, *args, **kwargs):
        if kwargs.get("only_self"):
            raise RuntimeError("current-call lookup failed")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(HarnessSearchIndex, "iter_search_records", fail_self_lookup)
    with pytest.raises(search.SearchError, match="current-call lookup failed"):
        _indexed_search(tmp_path, monkeypatch, [session], "needle")
