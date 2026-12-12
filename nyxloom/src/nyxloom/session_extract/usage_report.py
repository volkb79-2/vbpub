"""Session-family token usage reports built from streaming source records."""

from __future__ import annotations

import sqlite3
import stat
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .locate import FamilyMember, SessionFamily
from .usage_records import UsageRecord, iter_usage_records

_TOKEN_FIELDS = {
    "input_tokens": "input_tokens",
    "output_tokens": "output_tokens",
    "cache_creation_tokens": "cache_creation_tokens",
    "cache_read_tokens": "cache_read_tokens",
    "thinking_tokens": "thinking_tokens",
}

_ClaudeMessageIndexEntry = tuple[tuple[Any, ...], tuple[Any, ...], bool] | None


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else None


def _is_naive_time(value: str | None) -> bool:
    if not value:
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is None
    except ValueError:
        return False


def _day(value: str | None) -> str:
    if not value:
        return "unknown"
    parsed = _parse_time(value)
    if parsed is not None:
        return parsed.date().isoformat()
    try:
        return datetime.fromisoformat(value).date().isoformat()
    except ValueError:
        return "unknown"


def _format_time(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def _token_dimension(value: int, missing: int, observed: int) -> dict[str, int | None]:
    return {
        "total": value if observed > 0 and missing == 0 else None,
        "recorded_total": value,
        "missing_records": missing,
    }


@dataclass
class _Totals:
    usage_records_observed: int = 0
    calls: int = 0
    turns: int = 0
    tokens: dict[str, int] = field(default_factory=lambda: {key: 0 for key in _TOKEN_FIELDS})
    missing: dict[str, int] = field(default_factory=lambda: {key: 0 for key in _TOKEN_FIELDS})
    usd_total: float = 0.0
    usd_calls: int = 0
    cost_dimensions: dict[str, int | float] = field(default_factory=dict)
    cost_dimension_calls: int = 0
    cost_dimension_observations: dict[str, int] = field(default_factory=dict)
    cost_unit: str | None = None

    def add(self, record: UsageRecord) -> None:
        if record.kind != "call":
            return
        self.usage_records_observed += 1
        self.calls += int(record.assistant_call)
        self.turns += record.turn_count
        for field_name in _TOKEN_FIELDS:
            value = getattr(record, field_name)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                self.tokens[field_name] += value
            else:
                self.missing[field_name] += 1
        if record.cost_usd is not None:
            self.usd_total += record.cost_usd
            self.usd_calls += 1
        if record.cost_dimensions:
            self.cost_dimension_calls += 1
            self.cost_unit = self.cost_unit or record.cost_unit
            for key, value in record.cost_dimensions.items():
                self.cost_dimensions[key] = self.cost_dimensions.get(key, 0) + value
                self.cost_dimension_observations[key] = self.cost_dimension_observations.get(key, 0) + 1

    def set_cumulative_snapshot(self, record: UsageRecord, *, turns: int) -> None:
        """Set totals from the latest thread-cumulative snapshot."""
        self.usage_records_observed += 1
        self.calls = 0
        self.turns = turns
        for field_name in _TOKEN_FIELDS:
            value = getattr(record, field_name)
            valid = isinstance(value, int) and not isinstance(value, bool) and value >= 0
            self.tokens[field_name] = value if valid else 0
            self.missing[field_name] = int(not valid)
        self.usd_total = record.cost_usd or 0.0
        self.usd_calls = int(record.cost_usd is not None)
        self.cost_dimensions = dict(record.cost_dimensions or {})
        self.cost_dimension_calls = int(bool(record.cost_dimensions))
        self.cost_dimension_observations = {
            key: 1 for key in (record.cost_dimensions or {})
        }
        self.cost_unit = record.cost_unit if record.cost_dimensions else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "usage_observed": self.usage_records_observed > 0,
            "usage_records_observed": self.usage_records_observed,
            "assistant_calls": self.calls,
            "turns": self.turns,
            "tokens": {
                field_name: _token_dimension(
                    self.tokens[field_name], self.missing[field_name],
                    self.usage_records_observed,
                )
                for field_name in _TOKEN_FIELDS
            },
            "recorded_cost_usd": {
                "total": round(self.usd_total, 8) if self.usd_calls else None,
                "calls_reporting_usd": self.usd_calls,
            },
            "recorded_cost_dimensions": {
                "unit": self.cost_unit,
                "calls_reporting_dimensions": self.cost_dimension_calls,
                "calls_reporting_by_dimension": dict(sorted(self.cost_dimension_observations.items())),
                "totals": {
                    key: round(value, 8) for key, value in sorted(self.cost_dimensions.items())
                },
            },
        }


@dataclass
class _ThreadTotals:
    scope_id: str
    totals: _Totals = field(default_factory=_Totals)
    turns: int = 0
    model: str | None = None
    effort: str | None = None
    last_timestamp: str | None = None

    def observe(self, snapshot: UsageRecord) -> None:
        self.turns += snapshot.turn_count
        self.totals.set_cumulative_snapshot(snapshot, turns=self.turns)
        if snapshot.model is not None:
            self.model = snapshot.model
        if snapshot.effort is not None:
            self.effort = snapshot.effort
        if snapshot.timestamp:
            self.last_timestamp = snapshot.timestamp

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope_id": self.scope_id,
            "model": self.model,
            "effort": self.effort,
            "last_timestamp": self.last_timestamp,
            **self.totals.to_dict(),
        }


@dataclass
class _Session:
    session_id: str
    role: str
    client: str
    parent_id: str | None
    source_format: str
    every: int
    source_path: str
    totals: _Totals = field(default_factory=_Totals)
    models: set[str] = field(default_factory=set)
    efforts: set[str] = field(default_factory=set)
    thread_ids: set[str] = field(default_factory=set)
    first_raw_timestamp: str | None = None
    last_raw_timestamp: str | None = None
    first_time: datetime | None = None
    last_time: datetime | None = None
    peak_context: int | None = None
    last_context: int | None = None
    last_context_timestamp: str | None = None
    last_context_call: int | None = None
    curve_points: list[dict[str, Any]] = field(default_factory=list)

    def add_call(self, record: UsageRecord, *, is_parent: bool) -> None:
        self.totals.add(record)
        if record.scope_id:
            self.thread_ids.add(record.scope_id)
        if record.model:
            self.models.add(record.model)
        if record.effort:
            self.efforts.add(record.effort)

        parsed_time = _parse_time(record.timestamp)
        if self.first_raw_timestamp is None:
            self.first_raw_timestamp = record.timestamp or None
        if record.timestamp:
            self.last_raw_timestamp = record.timestamp
        if parsed_time is not None:
            self.first_time = parsed_time if self.first_time is None else min(self.first_time, parsed_time)
            self.last_time = parsed_time if self.last_time is None else max(self.last_time, parsed_time)

        if record.scope == "thread-cumulative":
            return

        context = record.context_tokens
        if context is not None:
            self.peak_context = context if self.peak_context is None else max(self.peak_context, context)
            self.last_context = context
            self.last_context_timestamp = record.timestamp or None
            self.last_context_call = self.totals.calls
            if is_parent and self.totals.calls % self.every == 0:
                self.curve_points.append({
                    "call": self.totals.calls,
                    "timestamp": record.timestamp or None,
                    "context_tokens": context,
                    "kind": "sample",
                    "estimated": True,
                })

    def to_dict(self) -> dict[str, Any]:
        model_values = sorted(self.models)
        effort_values = sorted(self.efforts)
        return {
            "id": self.session_id,
            "role": self.role,
            "client": self.client,
            "parent_id": self.parent_id,
            "source_format": self.source_format,
            "source_path": self.source_path,
            "thread_ids": sorted(self.thread_ids),
            "model": model_values[0] if len(model_values) == 1 else ("mixed" if model_values else None),
            "models": model_values,
            "effort": effort_values[0] if len(effort_values) == 1 else ("mixed" if effort_values else None),
            "efforts": effort_values,
            "first_timestamp": _format_time(self.first_time) or self.first_raw_timestamp,
            "last_timestamp": _format_time(self.last_time) or self.last_raw_timestamp,
            "wall_seconds": (
                max(0.0, (self.last_time - self.first_time).total_seconds())
                if self.first_time is not None and self.last_time is not None else None
            ),
            **self.totals.to_dict(),
            "peak_context_tokens": self.peak_context,
            "last_context_tokens": self.last_context,
            "last_context_timestamp": self.last_context_timestamp,
        }


def _member_role(member: FamilyMember, client: str) -> str:
    if member.role == "primary":
        if client == "claude":
            return "controller"
        if client in {"codex", "codex-exec"}:
            return "codex-run"
        if client == "pi":
            from .adapters import pi

            try:
                if pi.classify_source_kind(member.path) == "pi-run-stream":
                    return "controller-run"
            except OSError:
                pass
        return "session"
    return member.role


def _read_call_records(
    session: _Session, records: Iterable[UsageRecord], *, is_parent: bool,
    by_model: dict[str, _Totals], by_day: dict[str, _Totals],
    compactions: list[dict[str, Any]],
    previous_snapshots_by_scope: dict[str, UsageRecord],
    thread_totals: dict[str, _ThreadTotals],
) -> None:
    unscoped_previous_snapshot: UsageRecord | None = None
    for record in records:
        if record.kind == "metadata":
            if record.scope_id:
                session.thread_ids.add(record.scope_id)
            continue
        if record.kind == "call" and record.assistant_call:
            session.add_call(record, is_parent=is_parent)
            model_key = record.model or "unknown"
            day_key = _day(record.timestamp)
            by_model.setdefault(model_key, _Totals()).add(record)
            by_day.setdefault(day_key, _Totals()).add(record)
            continue
        if record.kind == "call" and record.scope == "thread-cumulative":
            if record.scope_id is None:
                previous = unscoped_previous_snapshot
                delta = _cumulative_delta(
                    record, previous, allow_unidentified_scope=True,
                )
                unscoped_previous_snapshot = record
            else:
                previous = previous_snapshots_by_scope.get(record.scope_id)
                delta = _cumulative_delta(record, previous)
                previous_snapshots_by_scope[record.scope_id] = record
                thread_totals.setdefault(
                    record.scope_id, _ThreadTotals(record.scope_id),
                ).observe(record)
            session.add_call(delta, is_parent=is_parent)
            model_key = record.model or "unknown"
            day_key = _day(record.timestamp)
            by_model.setdefault(model_key, _Totals()).add(delta)
            by_day.setdefault(day_key, _Totals()).add(delta)
            continue
        if record.kind != "compaction":
            continue
        before = record.compact_pre_tokens
        estimated_context = before is None and session.last_context is not None
        point_context = before if before is not None else session.last_context
        compaction = {
            "session_id": session.session_id,
            "role": session.role,
            "timestamp": record.timestamp or None,
            "timestamp_timezone_known": _parse_time(record.timestamp) is not None,
            "trigger": record.compact_trigger,
            "before_tokens": before,
            "after_tokens": record.compact_post_tokens,
            "after_estimated": record.compact_post_estimated,
            "duration_ms": record.compact_duration_ms,
            "summary_usage": record.compact_usage,
            "summary_cost": record.compact_cost,
            "since_previous_seconds": None,
            "previous_session_id": None,
            "context_estimated": estimated_context,
            "_source_order": len(compactions),
        }
        compactions.append(compaction)
        if is_parent:
            session.curve_points.append({
                "call": session.totals.calls,
                "timestamp": record.timestamp or None,
                "context_tokens": point_context,
                "after_tokens": record.compact_post_tokens,
                "after_estimated": record.compact_post_estimated,
                "kind": "compaction",
                "estimated": estimated_context,
            })


def _cumulative_delta(
    current: UsageRecord, previous: UsageRecord | None, *,
    allow_unidentified_scope: bool = False,
) -> UsageRecord:
    """Convert one cumulative usage snapshot to nonnegative per-turn deltas."""
    same_scope = previous is not None and (
        (current.scope_id is not None and previous.scope_id == current.scope_id)
        or (
            allow_unidentified_scope
            and current.scope_id is None and previous.scope_id is None
        )
    )
    changes: dict[str, int | None] = {}
    for field_name in _TOKEN_FIELDS:
        value = getattr(current, field_name)
        prior = getattr(previous, field_name) if same_scope and previous is not None else None
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            changes[field_name] = None
        elif not same_scope:
            changes[field_name] = value
        elif (
            not isinstance(prior, int)
            or isinstance(prior, bool)
            or prior < 0
            or value < prior
        ):
            changes[field_name] = None
        else:
            changes[field_name] = value - prior
    return replace(current, **changes)


def _run_id(path: Path, source_format: str) -> str:
    if source_format == "claude-code":
        from .adapters import claude_code

        metadata = claude_code.session_metadata(path)
        if isinstance(metadata, dict):
            value = metadata.get("session_id")
            if isinstance(value, str) and value:
                return value
    if source_format == "pi":
        from .adapters import pi

        try:
            header = pi.session_header(path)
        except OSError:
            header = None
        if isinstance(header, dict) and isinstance(header.get("id"), str):
            return header["id"]
    if source_format == "codex":
        from .adapters import codex

        metadata = codex._first_session_meta(path)
        if isinstance(metadata, dict):
            value = metadata.get("id") or metadata.get("session_id")
            if isinstance(value, str) and value:
                return value
    if source_format == "codex-exec":
        # A thread can have several distinct controller invocations (for
        # example, an automatic resume). The controller run-log filename is
        # the run identity; thread_id is shared across those invocations.
        return path.stem
    return path.stem


def _run_format(path: Path) -> str | None:
    from .adapters import DetectionError, detect

    try:
        adapter = detect(path)
    except DetectionError as exc:
        if exc.ambiguous:
            # The root-session --format option does not choose the format of
            # each linked run. Do not prescribe it as a remedy here.
            detail = str(exc).split("; pass --format explicitly", 1)[0]
            raise _AmbiguousUsageSource(detail) from exc
        return None
    if adapter.name == "pi":
        from .adapters import pi

        return "pi" if pi.classify_source_kind(path) == "pi-run-stream" else None
    if adapter.name in {"claude-code", "codex", "codex-exec"}:
        return adapter.name
    return None


class _AmbiguousUsageSource(ValueError):
    """A linked source matched more than one session adapter."""


def _list_run_dir(path: Path) -> list[Path]:
    if not path.is_dir():
        raise ValueError(f"runs directory is not a directory: {path}")
    return sorted(
        entry for entry in path.iterdir()
        if entry.is_file() and entry.suffix == ".jsonl"
    )


def _append_issue(
    issues: list[dict[str, str]], seen: set[tuple[str, str]], *,
    code: str, disposition: str, path: Path, detail: str,
) -> None:
    path_text = str(path)
    key = (code, path_text)
    if key in seen:
        return
    seen.add(key)
    issues.append({
        "code": code,
        "disposition": disposition,
        "path": path_text,
        "detail": detail,
    })


def _count_phrase(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


def _index_failure_detail(
    detail: str, *, unindexed_ids: dict[str, tuple[Any, ...]], unindexed_duplicates: int,
    unindexed_conflicts: set[str], changed_ids: set[str], missing_ids: set[str],
) -> str:
    details: list[str] = []
    if unindexed_ids:
        count = len(unindexed_ids)
        details.append(
            f"{_count_phrase(count, 'message ID', 'message IDs')} absent from the "
            f"incomplete index {'was' if count == 1 else 'were'} retained once with observed usage"
        )
    if unindexed_duplicates:
        count = unindexed_duplicates
        details.append(
            f"{_count_phrase(count, 'repeated row', 'repeated rows')} for unindexed IDs "
            f"{'was' if count == 1 else 'were'} collapsed after comparing usage signatures"
        )
    if unindexed_conflicts:
        details.append(
            f"{_count_phrase(len(unindexed_conflicts), 'unindexed ID', 'unindexed IDs')} "
            "had conflicting usage signatures; first observed usage was retained"
        )
    if changed_ids:
        count = len(changed_ids)
        details.append(
            f"{_count_phrase(count, 'indexed ID', 'indexed IDs')} changed between passes "
            f"and {'was' if count == 1 else 'were'} represented once with unknown usage"
        )
    if missing_ids:
        count = len(missing_ids)
        details.append(
            f"{_count_phrase(count, 'indexed ID', 'indexed IDs')} "
            f"{'was' if count == 1 else 'were'} missing from aggregation and represented "
            "once with unknown usage"
        )
    return f"{detail}; {'; '.join(details)}" if details else detail


def _read_source(
    session: _Session, path: Path, source_format: str, *, is_parent: bool,
    by_model: dict[str, _Totals], by_day: dict[str, _Totals],
    compactions: list[dict[str, Any]], issues: list[dict[str, str]],
    seen_issues: set[tuple[str, str]], kind: str,
    previous_snapshots_by_scope: dict[str, UsageRecord],
    thread_totals: dict[str, _ThreadTotals],
) -> None:
    read_completed = False
    duplicate_claude_records = 0
    conflicting_claude_records = 0
    unidentified_claude_records = [0]
    unindexed_claude_ids: dict[str, tuple[Any, ...]] = {}
    unindexed_duplicate_records = [0]
    unindexed_conflicting_ids: set[str] = set()
    changed_claude_ids: set[str] = set()
    missing_claude_ids: set[str] = set()
    message_index: dict[str, _ClaudeMessageIndexEntry] | None = None
    index_error: OSError | sqlite3.Error | ValueError | None = None
    read_error: OSError | sqlite3.Error | ValueError | None = None
    try:
        records: Iterable[UsageRecord] = iter_usage_records(
            path,
            source_format,
            session_id=session.session_id if kind == "member" else None,
        )
        if source_format == "claude-code":
            (
                message_index,
                duplicate_claude_records,
                conflicting_claude_records,
                index_error,
            ) = (
                _index_claude_message_records(records)
            )
            assert message_index is not None
            records = _iter_unique_claude_messages(
                iter_usage_records(
                    path,
                    source_format,
                    session_id=session.session_id if kind == "member" else None,
                ),
                message_index,
                unidentified_claude_records,
                unindexed_claude_ids,
                unindexed_duplicate_records,
                unindexed_conflicting_ids,
                changed_claude_ids,
                missing_claude_ids,
            )
        _read_call_records(
            session,
            records,
            is_parent=is_parent,
            by_model=by_model,
            by_day=by_day,
            compactions=compactions,
            previous_snapshots_by_scope=previous_snapshots_by_scope,
            thread_totals=thread_totals,
        )
        read_completed = True
    except (OSError, sqlite3.Error, ValueError) as exc:
        read_error = exc
    has_read_error = isinstance(read_error, (OSError, sqlite3.Error))
    has_index_io_error = isinstance(index_error, (OSError, sqlite3.Error))
    if has_read_error or has_index_io_error:
        code = "unreadable_session" if kind == "member" else "unreadable_run_log"
        error = read_error if read_error is not None else index_error
        assert error is not None
        detail = f"{type(error).__name__}: {error}"
        if (
            read_error is not None
            and index_error is not None
            and (type(read_error), str(read_error)) != (type(index_error), str(index_error))
        ):
            detail += (
                f"; indexing pass also failed with "
                f"{type(index_error).__name__}: {index_error}"
            )
        detail = _index_failure_detail(
            detail,
            unindexed_ids=unindexed_claude_ids,
            unindexed_duplicates=unindexed_duplicate_records[0],
            unindexed_conflicts=unindexed_conflicting_ids,
            changed_ids=changed_claude_ids,
            missing_ids=missing_claude_ids,
        )
        _append_issue(
            issues, seen_issues, code=code, disposition="indeterminate", path=path,
            detail=detail,
        )
    elif index_error is not None:
        code = "unsupported_session_source" if kind == "member" else "unsupported_run_log"
        error = read_error if read_error is not None else index_error
        detail = str(error)
        if (
            read_error is not None
            and (type(read_error), str(read_error)) != (type(index_error), str(index_error))
        ):
            detail += (
                f"; indexing pass also failed with "
                f"{type(index_error).__name__}: {index_error}"
            )
        detail = _index_failure_detail(
            detail,
            unindexed_ids=unindexed_claude_ids,
            unindexed_duplicates=unindexed_duplicate_records[0],
            unindexed_conflicts=unindexed_conflicting_ids,
            changed_ids=changed_claude_ids,
            missing_ids=missing_claude_ids,
        )
        _append_issue(
            issues, seen_issues, code=code, disposition="indeterminate", path=path,
            detail=detail,
        )
    elif isinstance(read_error, ValueError):
        code = "unsupported_session_source" if kind == "member" else "unsupported_run_log"
        _append_issue(
            issues, seen_issues, code=code, disposition="partial", path=path,
            detail=str(read_error),
        )
    if read_completed and index_error is None and (
        changed_claude_ids or missing_claude_ids
    ):
        details = ["Claude usage indexing and aggregation passes disagreed"]
        if changed_claude_ids:
            count = len(changed_claude_ids)
            details.append(
                f"{_count_phrase(count, 'message ID', 'message IDs')} changed "
                f"between passes and {'was' if count == 1 else 'were'} represented "
                "once with unknown usage"
            )
        if missing_claude_ids:
            count = len(missing_claude_ids)
            details.append(
                f"{_count_phrase(count, 'indexed message ID', 'indexed message IDs')} "
                f"{'was' if count == 1 else 'were'} missing from aggregation and "
                "represented once with unknown usage"
            )
        if unindexed_claude_ids:
            count = len(unindexed_claude_ids)
            details.append(
                f"{_count_phrase(count, 'new message ID', 'new message IDs')} "
                f"{'was' if count == 1 else 'were'} seen only during aggregation "
                "and retained once with observed usage"
            )
        _append_issue(
            issues, seen_issues, code="claude_usage_index_mismatch",
            disposition="indeterminate", path=path,
            detail="; ".join(details),
        )
    if unidentified_claude_records[0]:
        _append_issue(
            issues, seen_issues, code="unidentified_claude_usage",
            disposition="indeterminate", path=path,
            detail=(
                f"{_count_phrase(unidentified_claude_records[0], 'Claude usage row', 'Claude usage rows')} lacked a safe "
                "message.id; token and cost usage are unknown because the rows "
                "cannot be reliably deduplicated"
            ),
        )
    duplicate_total = duplicate_claude_records + unindexed_duplicate_records[0]
    if read_completed and index_error is None and duplicate_total:
        _append_issue(
            issues, seen_issues, code="duplicate_claude_usage", disposition="informational",
            path=path,
            detail=(
                f"{_count_phrase(duplicate_total, 'repeated Claude message usage row', 'repeated Claude message usage rows')} "
                f"{'was' if duplicate_total == 1 else 'were'} collapsed by message ID"
            ),
        )
    if read_completed and index_error is None and (
        conflicting_claude_records or unindexed_conflicting_ids
    ):
        conflict_details: list[str] = []
        if conflicting_claude_records:
            conflict_details.append(
                f"{_count_phrase(conflicting_claude_records, 'indexed Claude message ID', 'indexed Claude message IDs')} "
                "had conflicting repeated usage metadata; token and cost values are unknown"
            )
        if unindexed_conflicting_ids:
            conflict_details.append(
                f"{_count_phrase(len(unindexed_conflicting_ids), 'new Claude message ID', 'new Claude message IDs')} "
                "had conflicting repeated usage signatures; first observed usage was retained"
            )
        _append_issue(
            issues, seen_issues, code="conflicting_claude_usage", disposition="indeterminate",
            path=path,
            detail="; ".join(conflict_details),
        )
    if read_completed and session.totals.usage_records_observed == 0:
        _append_issue(
            issues, seen_issues, code="no_usage_recorded", disposition="informational",
            path=path,
            detail="source contains no recognized token-usage records; token totals are unknown",
        )


def _claude_usage_signature(record: UsageRecord) -> tuple[Any, ...]:
    return (
        record.input_tokens,
        record.cache_creation_tokens,
        record.cache_creation_1h_tokens,
        record.cache_creation_5m_tokens,
        record.cache_read_tokens,
        record.output_tokens,
        record.thinking_tokens,
        record.cost_usd,
        record.cost_unit,
        tuple(sorted((record.cost_dimensions or {}).items())),
    )


def _claude_reporting_signature(record: UsageRecord) -> tuple[Any, ...]:
    return (
        *_claude_metadata_signature(record),
        _claude_usage_signature(record),
    )


def _claude_metadata_signature(record: UsageRecord) -> tuple[Any, ...]:
    return (
        record.timestamp,
        record.model,
        record.effort,
        record.context_tokens_override,
        record.turn_count,
    )


def _unknown_claude_message(record: UsageRecord) -> UsageRecord:
    return replace(
        record,
        timestamp="",
        model=None,
        effort=None,
        input_tokens=None,
        cache_creation_tokens=None,
        cache_creation_1h_tokens=None,
        cache_creation_5m_tokens=None,
        cache_read_tokens=None,
        output_tokens=None,
        thinking_tokens=None,
        context_tokens_override=None,
        cost_usd=None,
        cost_dimensions=None,
        cost_unit=None,
    )


def _unknown_claude_usage(record: UsageRecord) -> UsageRecord:
    """Keep row metadata but avoid presenting possibly duplicated usage as total."""
    return replace(
        record,
        input_tokens=None,
        cache_creation_tokens=None,
        cache_creation_1h_tokens=None,
        cache_creation_5m_tokens=None,
        cache_read_tokens=None,
        output_tokens=None,
        thinking_tokens=None,
        cost_usd=None,
        cost_dimensions=None,
        cost_unit=None,
    )


def _index_claude_message_records(
    records: Iterable[UsageRecord],
) -> tuple[
    dict[str, _ClaudeMessageIndexEntry],
    int, int, Exception | None,
]:
    """Index compact metadata needed to deduplicate Claude rows by message ID.

    Claude Code may persist one assistant message once per content block while
    repeating the same usage payload on each row. A first pass keeps only safe
    usage and report-metadata signatures, not transcript rows. Conflicting
    indexed copies become one unknown-usage record in the second pass; conflicts
    among IDs absent from the index are detected during aggregation and reported
    while retaining the first observed usage.
    """
    signatures: dict[str, _ClaudeMessageIndexEntry] = {}
    duplicates = 0
    conflicts = 0
    error: Exception | None = None
    try:
        for record in records:
            message_id = _claude_message_id(record)
            if message_id is None:
                continue
            signature = _claude_usage_signature(record)
            reporting_signature = _claude_reporting_signature(record)
            previous = signatures.get(message_id)
            if previous is None:
                signatures[message_id] = (signature, reporting_signature, False)
                continue
            duplicates += 1
            if previous[0] != signature and not previous[2]:
                signatures[message_id] = (previous[0], previous[1], True)
                conflicts += 1
    except (OSError, ValueError) as exc:
        # A failed indexing pass must not discard usage readable on the report
        # pass. IDs missing from the partial index are deduplicated there and
        # retained from their first observed row; _read_source marks coverage
        # indeterminate because the index could not be completed. Claude's
        # reader is JSONL, so SQLite errors are handled only by other adapters.
        error = exc
    return signatures, duplicates, conflicts, error


def _claude_message_id(record: UsageRecord) -> str | None:
    if (
        record.source_format == "claude-code"
        and record.kind == "call"
        and record.assistant_call
    ):
        return record.message_id
    return None


def _iter_unique_claude_messages(
    records: Iterable[UsageRecord],
    message_index: dict[str, _ClaudeMessageIndexEntry],
    unidentified_count: list[int],
    unindexed_ids: dict[str, tuple[Any, ...]],
    unindexed_duplicate_records: list[int],
    unindexed_conflicting_ids: set[str],
    changed_ids: set[str],
    missing_ids: set[str],
) -> Iterable[UsageRecord]:
    """Stream one Claude usage row per ID; consumes entries from ``message_index``."""
    for record in records:
        message_id = _claude_message_id(record)
        if message_id is None:
            if (
                record.source_format == "claude-code"
                and record.kind == "call"
                and record.assistant_call
            ):
                unidentified_count[0] += 1
                yield _unknown_claude_usage(record)
                continue
            yield record
            continue
        if message_id not in message_index:
            # A source append can introduce a valid ID after indexing. Keep its
            # observed usage and compare any repeated rows within this pass; an
            # unconflicted new ID alone does not make coverage indeterminate.
            signature = _claude_usage_signature(record)
            previous_signature = unindexed_ids.get(message_id)
            if previous_signature is None:
                unindexed_ids[message_id] = signature
                yield record
            else:
                unindexed_duplicate_records[0] += 1
                if signature != previous_signature:
                    unindexed_conflicting_ids.add(message_id)
            continue
        indexed = message_index[message_id]
        if indexed is None:
            continue
        message_index[message_id] = None
        _usage_signature, reporting_signature, conflicted = indexed
        changed = _claude_reporting_signature(record) != reporting_signature
        if changed and not conflicted:
            changed_ids.add(message_id)
        metadata_changed = (
            _claude_metadata_signature(record) != reporting_signature[:5]
        )
        if conflicted or changed:
            yield (
                _unknown_claude_message(record)
                if metadata_changed else _unknown_claude_usage(record)
            )
        else:
            yield record
    for message_id, indexed in message_index.items():
        if indexed is not None:
            missing_ids.add(message_id)
            message_index[message_id] = None
            _, reporting_signature, _ = indexed
            timestamp, model, effort, context_tokens, turn_count, _ = reporting_signature
            yield UsageRecord(
                marker="claude-index-missing",
                source_format="claude-code",
                kind="call",
                assistant_call=True,
                timestamp=timestamp,
                model=model,
                effort=effort,
                context_tokens_override=context_tokens,
                turn_count=turn_count,
                message_id=message_id,
            )


def build_usage_report(
    family: SessionFamily, *, runs_dir: Path | None = None, every: int = 25,
) -> dict[str, Any]:
    """Aggregate a resolved family without retaining transcript records."""
    if every < 1:
        raise ValueError("--every must be at least 1")

    resolved_runs_dir = Path(runs_dir).expanduser() if runs_dir is not None else None
    runs_dir_issue: str | None = None
    if resolved_runs_dir is None:
        runs_dir_paths = []
    else:
        try:
            runs_dir_paths = _list_run_dir(resolved_runs_dir)
        except (OSError, ValueError) as exc:
            runs_dir_paths = []
            runs_dir_issue = f"{type(exc).__name__}: {exc}"
    runs_dir_by_name = {path.name: path for path in runs_dir_paths}
    missing_run_paths = {
        issue.path.resolve(strict=False) for issue in family.issues
        if issue.code == "missing_run_log"
    }
    resolved_missing_run_paths = {
        path for path in missing_run_paths if path.name in runs_dir_by_name
    }

    parent_member = family.primary
    parent_identity = parent_member.session_id if parent_member is not None else None
    sessions: list[_Session] = []
    compactions: list[dict[str, Any]] = []
    by_model: dict[str, _Totals] = {}
    by_day: dict[str, _Totals] = {}
    issues: list[dict[str, str]] = []
    seen_issues: set[tuple[str, str]] = set()
    if runs_dir_issue is not None and resolved_runs_dir is not None:
        _append_issue(
            issues, seen_issues, code="runs_dir_unavailable", disposition="indeterminate",
            path=resolved_runs_dir, detail=runs_dir_issue,
        )
    for issue in family.issues:
        if (
            issue.code == "missing_run_log"
            and issue.path.resolve(strict=False) in resolved_missing_run_paths
        ):
            continue
        _append_issue(
            issues, seen_issues, code=issue.code,
            disposition=(
                "informational" if issue.code in {"duplicate_member", "duplicate_run"}
                else issue.disposition
            ),
            path=issue.path, detail=issue.detail,
        )
    seen_members: set[tuple[str, str]] = set()
    counted_member_ids: set[tuple[str, str]] = set()
    member_paths: set[str] = set()
    previous_snapshots_by_scope: dict[str, UsageRecord] = {}
    thread_totals: dict[str, _ThreadTotals] = {}

    for member in family.members:
        member_key = (member.client, member.session_id)
        if member_key in seen_members:
            _append_issue(
                issues, seen_issues, code="duplicate_member", disposition="informational",
                path=member.path, detail=f"duplicate family member {member.client}:{member.session_id}",
            )
            continue
        seen_members.add(member_key)
        counted_member_ids.add(member_key)
        member_paths.add(str(member.path.resolve(strict=False)))
        role = _member_role(member, member.client)
        source_format = "claude-code" if member.client == "claude" else member.client
        session = _Session(
            session_id=member.session_id,
            role=role,
            client=member.client,
            parent_id=member.parent_id,
            source_format=source_format,
            every=every,
            source_path=str(member.path.resolve(strict=False)),
        )
        _read_source(
            session, member.path, source_format, is_parent=member is parent_member,
            by_model=by_model, by_day=by_day, compactions=compactions,
            issues=issues, seen_issues=seen_issues, kind="member",
            previous_snapshots_by_scope=previous_snapshots_by_scope,
            thread_totals=thread_totals,
        )
        sessions.append(session)

    # The configured run directory is a relocation map for family-linked
    # names, not an instruction to ingest every transcript in a shared pool.
    run_paths: list[Path] = []
    listed_run_refs: set[Path] = set()
    for original_path in family.run_logs:
        reference = Path(original_path).expanduser()
        reference_key = reference.resolve(strict=False)
        listed_run_refs.add(reference_key)
        if reference_key in resolved_missing_run_paths:
            replacement = runs_dir_by_name[reference.name]
            run_paths.append(replacement)
            _append_issue(
                issues, seen_issues, code="run_source_relocated", disposition="informational",
                path=reference,
                detail=(
                    f"resolved to {replacement.resolve(strict=False)} by filename match only; "
                    "source identity is unverified"
                ),
            )
        else:
            run_paths.append(reference)
    for issue in family.issues:
        if issue.code != "missing_run_log":
            continue
        reference = issue.path.expanduser()
        reference_key = reference.resolve(strict=False)
        if reference_key in listed_run_refs:
            continue
        replacement = runs_dir_by_name.get(reference.name)
        if replacement is not None:
            run_paths.append(replacement)
            _append_issue(
                issues, seen_issues, code="run_source_relocated", disposition="informational",
                path=reference,
                detail=(
                    f"resolved to {replacement.resolve(strict=False)} by filename match only; "
                    "source identity is unverified"
                ),
            )
    seen_run_paths: set[str] = set()
    seen_run_ids: set[tuple[str, str]] = set()
    for original_path in run_paths:
        path = Path(original_path).expanduser()
        path_key = str(path.resolve(strict=False))
        if path_key in seen_run_paths:
            _append_issue(
                issues, seen_issues, code="duplicate_run", disposition="informational",
                path=path,
                detail="run source was resolved from more than one family reference",
            )
            continue
        seen_run_paths.add(path_key)
        if path_key in member_paths:
            _append_issue(
                issues, seen_issues, code="duplicate_run", disposition="informational",
                path=path, detail="run source is already counted as a family member",
            )
            continue
        try:
            file_info = path.stat()
        except FileNotFoundError:
            _append_issue(
                issues, seen_issues, code="missing_run_log", disposition="partial",
                path=path, detail="run log does not exist",
            )
            continue
        except OSError as exc:
            _append_issue(
                issues, seen_issues, code="unreadable_run_log", disposition="indeterminate",
                path=path, detail=f"{type(exc).__name__}: {exc}",
            )
            continue
        if not stat.S_ISREG(file_info.st_mode):
            _append_issue(
                issues, seen_issues, code="unsupported_run_log", disposition="partial",
                path=path, detail="run source is not a regular file",
            )
            continue
        try:
            with path.open("rb"):
                pass
        except OSError as exc:
            _append_issue(
                issues, seen_issues, code="unreadable_run_log", disposition="indeterminate",
                path=path, detail=f"{type(exc).__name__}: {exc}",
            )
            continue
        try:
            source_format = _run_format(path)
        except _AmbiguousUsageSource as exc:
            _append_issue(
                issues, seen_issues, code="unsupported_run_log", disposition="partial",
                path=path, detail=f"ambiguous usage source: {exc}",
            )
            continue
        except (OSError, sqlite3.Error) as exc:
            _append_issue(
                issues, seen_issues, code="unreadable_run_log", disposition="indeterminate",
                path=path, detail=f"{type(exc).__name__}: {exc}",
            )
            continue
        if source_format is None:
            try:
                with path.open("rb"):
                    pass
            except OSError as exc:
                _append_issue(
                    issues, seen_issues, code="unreadable_run_log",
                    disposition="indeterminate", path=path,
                    detail=f"{type(exc).__name__}: {exc}",
                )
                continue
            _append_issue(
                issues, seen_issues, code="unsupported_run_log", disposition="partial",
                path=path, detail="no supported usage adapter matched",
            )
            continue
        try:
            run_id = _run_id(path, source_format)
        except (OSError, sqlite3.Error) as exc:
            _append_issue(
                issues, seen_issues, code="unreadable_run_log",
                disposition="indeterminate", path=path,
                detail=f"{type(exc).__name__}: {exc}",
            )
            continue
        run_key = (source_format, run_id)
        member_run_key = (
            "claude" if source_format == "claude-code" else source_format,
            run_id,
        )
        if member_run_key in counted_member_ids:
            _append_issue(
                issues, seen_issues, code="duplicate_run", disposition="informational",
                path=path,
                detail=f"duplicate {source_format} run id {run_id} matches a family member",
            )
            continue
        if run_key in seen_run_ids:
            _append_issue(
                issues, seen_issues, code="duplicate_run", disposition="informational",
                path=path, detail=f"duplicate {source_format} run id {run_id}",
            )
            continue
        seen_run_ids.add(run_key)
        run = _Session(
            session_id=run_id,
            role="codex-run" if source_format in {"codex", "codex-exec"} else "controller-run",
            client="claude" if source_format == "claude-code" else source_format,
            parent_id=parent_identity,
            source_format=source_format,
            every=every,
            source_path=str(path.resolve(strict=False)),
        )
        _read_source(
            run, path, source_format, is_parent=False,
            by_model=by_model, by_day=by_day, compactions=compactions,
            issues=issues, seen_issues=seen_issues, kind="run",
            previous_snapshots_by_scope=previous_snapshots_by_scope,
            thread_totals=thread_totals,
        )
        sessions.append(run)

    for session in sessions:
        if session.session_id == parent_identity and session.totals.calls:
            last_call = session.totals.calls
            has_final_sample = any(
                point.get("kind") == "sample" and point.get("call") == last_call
                for point in session.curve_points
            )
            if session.last_context_call == last_call and not has_final_sample:
                session.curve_points.append({
                    "call": last_call,
                    "timestamp": session.last_context_timestamp,
                    "context_tokens": session.last_context,
                    "kind": "final",
                    "estimated": True,
                })
            # Source order is authoritative when timestamps are absent, naive,
            # or affected by clock skew. The reader already streams this order.

    compactions.sort(key=lambda item: (
        0 if _parse_time(item["timestamp"]) is not None else 1,
        _parse_time(item["timestamp"]) or datetime.max.replace(tzinfo=UTC),
        item["_source_order"],
    ))
    qualified_compactions = [
        (item, parsed_time)
        for item in compactions
        if (parsed_time := _parse_time(item["timestamp"])) is not None
    ]
    naive_timestamp_count = sum(
        _is_naive_time(item["timestamp"]) for item in compactions
    )
    incomplete_timestamp_count = sum(
        bool(item["timestamp"]) and _parse_time(item["timestamp"]) is None
        and not _is_naive_time(item["timestamp"])
        for item in compactions
    ) + sum(not item["timestamp"] for item in compactions)
    if not compactions:
        last_compaction_status = "none"
    elif naive_timestamp_count:
        last_compaction_status = "timezone-unqualified"
    elif incomplete_timestamp_count:
        last_compaction_status = "missing-or-invalid-timestamp"
    else:
        last_compaction_status = "available"

    if last_compaction_status == "available":
        previous_time: datetime | None = None
        previous_id: str | None = None
        for item, current_time in qualified_compactions:
            if previous_time is not None:
                item["since_previous_seconds"] = max(
                    0.0, (current_time - previous_time).total_seconds(),
                )
                item["previous_session_id"] = previous_id
            previous_time = current_time
            previous_id = item["session_id"]

    parent = next((session for session in sessions if session.session_id == parent_identity), None)
    subagent_count = sum(session.role == "subagent" for session in sessions)
    last_compaction = (
        qualified_compactions[-1][0]
        if last_compaction_status == "available" else None
    )
    for item in compactions:
        item.pop("_source_order", None)
    report_status = "complete"
    if any(item["disposition"] == "indeterminate" for item in issues):
        report_status = "indeterminate"
    elif any(item["disposition"] == "partial" for item in issues):
        report_status = "partial"
    return {
        "schema_version": "session-family-usage-v1",
        "family": {
            "client": family.client,
            "root_session_id": family.root_session_id,
            "status": report_status,
            "session_count": len(sessions),
            "subagent_count": subagent_count,
            "controller_run_count": sum(
                session.role in ("controller-run", "codex-run") for session in sessions
            ),
            "codex_run_count": sum(
                session.role == "codex-run" for session in sessions
            ),
            "issues": issues,
        },
        "sessions": [session.to_dict() for session in sessions],
        "parent_context_growth": {
            "session_id": parent_identity,
            "sample_every_calls": every,
            "points": parent.curve_points if parent is not None else [],
        },
        "compactions": compactions,
        "thread_totals": [
            item.to_dict() for _, item in sorted(thread_totals.items())
        ],
        "last_compaction": last_compaction,
        "last_compaction_status": last_compaction_status,
        "compactions_with_naive_timestamps": naive_timestamp_count,
        "totals": {
            "by_model": [
                {"model": key, **value.to_dict()}
                for key, value in sorted(by_model.items())
            ],
            "by_day": [
                {"day": key, **value.to_dict()}
                for key, value in sorted(by_day.items())
            ],
        },
        "estimates": [
            "Context tokens are derived as input + cache-creation + cache-read usage, not read from a model context-window counter.",
            "A compaction context point uses the source pre-token count when present; otherwise it carries the last observed call context and is marked estimated.",
            "Pi estimatedTokensAfter values are estimates; failed or aborted Pi compaction attempts are not counted as completed compactions.",
            "Codex fresh input subtracts each reported cached-input and cache-write subset; an absent subset is treated as zero for this derived value, while its own cache dimension remains unknown, so fresh input can be overstated.",
            "Codex exec token records are thread-cumulative: each run-file session row shows its increment since the prior linked snapshot, thread_totals shows the latest full cumulative snapshot, and model/day totals use successive deltas. Context growth is unavailable for those snapshots. The first observed snapshot is attributed to its model and day; if a stream starts mid-thread, those groups may include earlier usage.",
            "Real codex exec --json streams commonly omit model, effort, and timestamp on turn.completed; absent values group under unknown and session First/Last/Wall remain unavailable.",
            "Cross-file Codex exec snapshot deduplication requires a thread ID; unscoped snapshots are compared only within each file and may overcount when the same thread resumes in another file without a thread ID.",
            "Pi usage reports count compaction_end stream events and stored compaction records; synthetic compactionSummary messages are ignored because they can duplicate a stored compaction event.",
            "Codex rollout model and effort are carried forward from the latest turn_context record when no per-call value is available.",
            "Only source-reported USD amounts are shown. Pi cost dimensions retain their recorded values with unspecified currency; no price-based dollar estimate is made.",
            "Wall time is the difference between the earliest and latest timestamped assistant usage records.",
        ],
    }


def _number(value: float | None) -> str:
    return "?" if value is None else f"{value:,}"


def _duration(value: float | None) -> str:
    return "?" if value is None else f"{value:g}s"


def _session_cost_text(session: dict[str, Any]) -> tuple[str, str]:
    usd = session["recorded_cost_usd"]["total"]
    usd_text = "?" if usd is None else f"${usd:.6f}"
    dimensions = session["recorded_cost_dimensions"]["totals"]
    if not dimensions:
        return usd_text, "?"
    unit = session["recorded_cost_dimensions"]["unit"] or "source units"
    rendered = ", ".join(f"{key}={value:g}" for key, value in sorted(dimensions.items()))
    return usd_text, f"{unit}: {rendered}"


def render_usage_report(report: dict[str, Any]) -> str:
    """Render a compact, content-free text view of the family report."""
    family = report["family"]
    sessions = report["sessions"]
    summary_line = (
        f"Session family {family['root_session_id'] or '(unknown root)'} "
        f"({family['status']}; {family['session_count']} sessions, "
        f"{family['subagent_count']} subagents, {family['controller_run_count']} linked runs, "
        f"{family['codex_run_count']} Codex runs)"
    )
    lines = [
        summary_line,
        "",
        "ID | Role | Model | Effort | Source | Thread | Calls | Turns | Input | Cache-create | Cache-read | Output | Thinking | Cost USD | Native cost dimensions | Peak context | Last context | First | Last | Wall",
        "-- | ---- | ----- | ------ | ------ | ------ | ----- | ----- | ----- | ------------ | ---------- | ------ | -------- | -------- | ---------------------- | ------------ | ------------ | ----- | ---- | ----",
    ]
    for session in sessions:
        tokens = session["tokens"]
        usd_text, dimensions_text = _session_cost_text(session)
        lines.append(" | ".join((
            str(session["id"]),
            session["role"],
            str(session["model"] or "?"),
            str(session["effort"] or "?"),
            str(session["source_path"]),
            ", ".join(session["thread_ids"]) or "?",
            str(session["assistant_calls"]),
            str(session["turns"]),
            _number(tokens["input_tokens"]["total"]),
            _number(tokens["cache_creation_tokens"]["total"]),
            _number(tokens["cache_read_tokens"]["total"]),
            _number(tokens["output_tokens"]["total"]),
            _number(tokens["thinking_tokens"]["total"]),
            usd_text,
            dimensions_text,
            _number(session["peak_context_tokens"]),
            _number(session["last_context_tokens"]),
            str(session["first_timestamp"] or "?"),
            str(session["last_timestamp"] or "?"),
            _duration(session["wall_seconds"]),
        )))

    if report.get("thread_totals"):
        lines.extend(("", "Codex exec thread totals:"))
        for thread in report["thread_totals"]:
            tokens = thread["tokens"]
            lines.append(
                f"  {thread['scope_id']} ({thread['model'] or '?'}, "
                f"{thread['turns']} observed turns): "
                f"input={_number(tokens['input_tokens']['total'])}, "
                f"cache-create={_number(tokens['cache_creation_tokens']['total'])}, "
                f"cache-read={_number(tokens['cache_read_tokens']['total'])}, "
                f"output={_number(tokens['output_tokens']['total'])}, "
                f"thinking={_number(tokens['thinking_tokens']['total'])}"
            )

    lines.extend(("", "Last compaction:"))
    latest = report["last_compaction"]
    if latest is None:
        status = report["last_compaction_status"]
        if status == "none":
            lines.append("  none recorded")
        elif status == "timezone-unqualified":
            lines.append("  unavailable: one or more compaction timestamps lack a timezone")
        else:
            lines.append("  unavailable: one or more compaction timestamps are missing or invalid")
    else:
        before = _number(latest["before_tokens"])
        after = _number(latest["after_tokens"])
        if latest["after_estimated"]:
            after = f"~{after}"
        lines.append(
            f"  {latest['timestamp'] or '?'} session={latest['session_id']} "
            f"trigger={latest['trigger'] or 'unknown'} {before}→{after} tokens"
        )

    lines.extend(("", "Compactions:"))
    if not report["compactions"]:
        lines.append("  none recorded")
    for compact in report["compactions"]:
        gap = compact["since_previous_seconds"]
        gap_text = "?" if gap is None else f"{gap:g}s since prior family compaction"
        after = _number(compact["after_tokens"])
        if compact["after_estimated"]:
            after = f"~{after}"
        lines.append(
            f"  {compact['timestamp'] or '?'} session={compact['session_id']} "
            f"trigger={compact['trigger'] or 'unknown'} "
            f"{_number(compact['before_tokens'])}→{after} tokens; {gap_text}"
        )

    lines.extend(("", "Parent context growth:"))
    points = report["parent_context_growth"]["points"]
    if not points:
        lines.append("  no context observations")
    for point in points:
        kind = point["kind"]
        label = f"call {point['call']}" if kind != "compaction" else f"after call {point['call']} compaction"
        suffix = " (estimated)" if point.get("estimated") else ""
        after = point.get("after_tokens")
        after_text = f", after={'~' if point.get('after_estimated') else ''}{_number(after)}" if after is not None else ""
        lines.append(
            f"  {label}: {point['timestamp'] or '?'} context={_number(point['context_tokens'])}"
            f"{after_text}{suffix}"
        )

    lines.extend(("", "Totals by model:"))
    for row in report["totals"]["by_model"]:
        usd_text, dimensions_text = _session_cost_text(row)
        lines.append(
            f"  {row['model']}: {row['assistant_calls']} calls, {row['turns']} turns, "
            f"input={_number(row['tokens']['input_tokens']['total'])}, "
            f"cache-create={_number(row['tokens']['cache_creation_tokens']['total'])}, "
            f"cache-read={_number(row['tokens']['cache_read_tokens']['total'])}, "
            f"output={_number(row['tokens']['output_tokens']['total'])}, "
            f"thinking={_number(row['tokens']['thinking_tokens']['total'])}, "
            f"cost USD={usd_text}, native cost={dimensions_text}"
        )
    lines.extend(("", "Totals by day (UTC when the source has a timezone):"))
    for row in report["totals"]["by_day"]:
        usd_text, dimensions_text = _session_cost_text(row)
        lines.append(
            f"  {row['day']}: {row['assistant_calls']} calls, {row['turns']} turns, "
            f"input={_number(row['tokens']['input_tokens']['total'])}, "
            f"cache-create={_number(row['tokens']['cache_creation_tokens']['total'])}, "
            f"cache-read={_number(row['tokens']['cache_read_tokens']['total'])}, "
            f"output={_number(row['tokens']['output_tokens']['total'])}, "
            f"thinking={_number(row['tokens']['thinking_tokens']['total'])}, "
            f"cost USD={usd_text}, native cost={dimensions_text}"
        )
    coverage_issues = [
        item for item in family["issues"] if item["disposition"] != "informational"
    ]
    informational_issues = [
        item for item in family["issues"] if item["disposition"] == "informational"
    ]
    relocation_issues = [
        item for item in informational_issues if item["code"] == "run_source_relocated"
    ]
    duplicate_issues = [
        item for item in informational_issues
        if item["code"] in {"duplicate_member", "duplicate_run"}
    ]
    source_notes = [
        item for item in informational_issues
        if item not in relocation_issues and item not in duplicate_issues
    ]
    if coverage_issues:
        lines.extend(("", "Family coverage issues:"))
        lines.extend(
            f"  {item['code']} ({item['disposition']}) {item['path']}: {item['detail']}"
            for item in coverage_issues
        )
    if relocation_issues:
        lines.extend(("", "Run source resolutions:"))
        lines.extend(
            f"  {item['path']} → {item['detail'].removeprefix('resolved to ')}"
            for item in relocation_issues
        )
    if duplicate_issues:
        lines.extend(("", "Deduplicated sources:"))
        lines.extend(
            f"  {item['code']} {item['path']}: {item['detail']}"
            for item in duplicate_issues
        )
    if source_notes:
        lines.extend(("", "Informational source notes:"))
        lines.extend(
            f"  {item['code']} {item['path']}: {item['detail']}"
            for item in source_notes
        )
    lines.extend(("", "Estimates and accounting:"))
    lines.extend(f"  {note}" for note in report["estimates"])
    return "\n".join(lines) + "\n"
