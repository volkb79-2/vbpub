"""Session-family token usage reports built from streaming source records."""

from __future__ import annotations

import sqlite3
import stat
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .contracts import (
    Client,
    CompactionStatus,
    ContextPointKind,
    FamilyStatus,
    IssueCode,
    IssueDisposition,
    Role,
    SourceFormat,
)
from .display import UNKNOWN
from .locate import FamilyMember, SessionFamily
from .usage_records import (
    ClaudeDedupeStats,
    UsageRecord,
    iter_unique_claude_messages,
    iter_usage_records,
)

_TOKEN_FIELDS = {
    "input_tokens": "input_tokens",
    "output_tokens": "output_tokens",
    "cache_creation_tokens": "cache_creation_tokens",
    "cache_read_tokens": "cache_read_tokens",
    "thinking_tokens": "thinking_tokens",
}

DEFAULT_USAGE_REPORT_EVERY = 25

# The count placeholder is shared with the documents that quote this marker;
# `_token_text` substitutes the measured count phrase for it.
_OMISSION_COUNT_PLACEHOLDER = "K snapshot(s)"
_LATEST_SNAPSHOT_OMISSION_TEMPLATE = (
    f"{UNKNOWN} (latest snapshot omitted; {_OMISSION_COUNT_PLACEHOLDER} observed)"
)
_TOKEN_LEGEND = (
    f"  Token cells: {UNKNOWN} = no usage records observed; "
    "N (M/K unknown) = recorded subtotal N, with M of K accounted calls/turns "
    f"omitting the dimension or reporting no recognized token usage; {UNKNOWN} "
    "(K unknown) = every accounted call/turn omitted it. Codex exec thread totals "
    "show the latest cumulative snapshot; earlier snapshots are superseded, so a "
    "dimension the latest snapshot omits is unknown, not zero, and renders as "
    f"{_LATEST_SNAPSHOT_OMISSION_TEMPLATE}."
)
_OTHER_LEGEND = (
    "  Other cells: ? = a source value that was not reported or cannot be derived "
    "from it; it can be a token count (for example a context-curve, peak-context, or "
    "compaction token count) or a non-token value such as cost, model, or duration. "
    "A measured duration ends in s. Usage-token cells use "
    f"{UNKNOWN} instead: they distinguish no records observed, every record missing, "
    "a partial subtotal, and a complete total."
)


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
        self.calls += int(record.assistant_call)
        self.turns += record.turn_count
        if record.has_token_usage_observation:
            self.usage_records_observed += 1
        # Every call row that reaches this accumulator is an accounting row:
        # `_read_call_records` forwards assistant calls directly and completed
        # turns as cumulative deltas, and non-call rows return above. A row
        # with no recognized usage omits every dimension rather than
        # disappearing from the denominator, so a mixed source keeps its
        # recorded subtotal visible.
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
        self.usage_records_observed += int(record.has_token_usage_observation)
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
    role: Role
    client: Client
    parent_id: str | None
    source_format: SourceFormat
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
                    "kind": ContextPointKind.SAMPLE,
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


def _member_role(member: FamilyMember, client: str) -> Role:
    if member.role == "primary":
        if client == Client.CLAUDE:
            return Role.CONTROLLER
        if client in {Client.CODEX, Client.CODEX_EXEC}:
            return Role.CODEX_RUN
        if client == Client.PI:
            from .adapters import pi

            try:
                if pi.classify_source_kind(member.path) == "pi-run-stream":
                    return Role.CONTROLLER_RUN
            except OSError:
                pass
        return Role.SESSION
    return Role(member.role)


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
                "kind": ContextPointKind.COMPACTION,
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
    issues: list[dict[str, str]], seen: set[tuple[str, ...]], *,
    code: IssueCode, disposition: IssueDisposition, path: Path, detail: str,
    dedupe_key_extra: str | None = None,
) -> None:
    path_text = str(path)
    key = (code, path_text)
    if dedupe_key_extra is not None:
        key += (dedupe_key_extra,)
    if key in seen:
        return
    seen.add(key)
    issues.append({
        "code": code,
        "disposition": disposition,
        "path": path_text,
        "detail": detail,
    })


def _try_resolve_path(path: Path) -> tuple[Path, str | None]:
    try:
        return path.resolve(strict=False), None
    except (OSError, RuntimeError, ValueError) as exc:
        return path.absolute(), f"{type(exc).__name__}: {exc}"


def _resolved_path(
    path: Path, issues: list[dict[str, str]], seen_issues: set[tuple[str, ...]],
) -> Path:
    resolved, error = _try_resolve_path(path)
    if error is not None:
        _append_issue(
            issues, seen_issues, code=IssueCode.PATH_RESOLUTION_FAILED,
            disposition=IssueDisposition.INDETERMINATE, path=path, detail=error,
        )
    return resolved


def _count_phrase(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


def _malformed_source_detail(
    count: int, singular: str, plural: str, *, qualifier: str = "",
    reason_singular: str, reason_plural: str, location: str,
) -> str:
    return (
        f"{_count_phrase(count, singular, plural)}{qualifier} "
        f"{'was' if count == 1 else 'were'} skipped because "
        f"{reason_singular if count == 1 else reason_plural}; "
        f"first at {location}. Reported usage may be incomplete"
    )


@dataclass
class _SourceReadStats:
    records_observed: int = 0
    malformed_line_count: int = 0
    first_malformed_line: int | None = None
    malformed_opencode_row_count: int = 0
    first_malformed_opencode_row: int | None = None
    codex_input_relation_count: int = 0
    first_codex_input_relation_marker: str | None = None

    def observe_malformed_line(self, line_index: int) -> None:
        self.malformed_line_count += 1
        if self.first_malformed_line is None:
            self.first_malformed_line = line_index + 1

    def observe_malformed_opencode_row(self, row_index: int) -> None:
        self.malformed_opencode_row_count += 1
        if self.first_malformed_opencode_row is None:
            self.first_malformed_opencode_row = row_index + 1

    def observe_codex_input_relation(self, marker: str) -> None:
        self.codex_input_relation_count += 1
        if self.first_codex_input_relation_marker is None:
            self.first_codex_input_relation_marker = marker


def _count_source_records(
    records: Iterable[UsageRecord], stats: _SourceReadStats,
) -> Iterable[UsageRecord]:
    for record in records:
        stats.records_observed += 1
        if record.source_format in {"codex", "codex-exec"}:
            raw_input = record.context_tokens_override
            if raw_input is not None and (
                (record.cache_read_tokens or 0)
                + (record.cache_creation_tokens or 0)
                > raw_input
            ):
                stats.observe_codex_input_relation(record.marker)
        yield record


def _read_source(
    session: _Session, path: Path, source_format: str, *, is_parent: bool,
    by_model: dict[str, _Totals], by_day: dict[str, _Totals],
    compactions: list[dict[str, Any]], issues: list[dict[str, str]],
    seen_issues: set[tuple[str, ...]], kind: str,
    previous_snapshots_by_scope: dict[str, UsageRecord],
    thread_totals: dict[str, _ThreadTotals],
) -> None:
    read_completed = False
    source_stats = _SourceReadStats()
    claude_stats = ClaudeDedupeStats()
    read_error: OSError | sqlite3.Error | ValueError | None = None
    try:
        if source_format == "opencode":
            records: Iterable[UsageRecord] = iter_usage_records(
                path,
                source_format,
                session_id=session.session_id if kind == "member" else None,
                on_malformed_row=source_stats.observe_malformed_opencode_row,
            )
        else:
            records = iter_usage_records(
                path,
                source_format,
                session_id=session.session_id if kind == "member" else None,
                on_malformed_line=source_stats.observe_malformed_line,
            )
        records = _count_source_records(records, source_stats)
        if source_format == "claude-code":
            records = iter_unique_claude_messages(records, claude_stats)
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
    if isinstance(read_error, (OSError, sqlite3.Error)):
        code = IssueCode.UNREADABLE_SESSION if kind == "member" else IssueCode.UNREADABLE_RUN_LOG
        _append_issue(
            issues, seen_issues, code=code, disposition=IssueDisposition.INDETERMINATE, path=path,
            detail=(
                f"{type(read_error).__name__}: {read_error}; after "
                f"{_count_phrase(source_stats.records_observed, 'normalized source record', 'normalized source records')}"
            ),
        )
    elif isinstance(read_error, ValueError):
        code = IssueCode.UNSUPPORTED_SESSION_SOURCE if kind == "member" else IssueCode.UNSUPPORTED_RUN_LOG
        _append_issue(
            issues, seen_issues, code=code, disposition=IssueDisposition.PARTIAL, path=path,
            detail=(
                f"{type(read_error).__name__}: {read_error}; after "
                f"{_count_phrase(source_stats.records_observed, 'normalized source record', 'normalized source records')}"
            ),
        )
    if source_stats.malformed_line_count:
        count = source_stats.malformed_line_count
        first_line = source_stats.first_malformed_line
        assert first_line is not None
        _append_issue(
            issues, seen_issues, code=IssueCode.MALFORMED_SOURCE_RECORD,
            disposition=IssueDisposition.PARTIAL, path=path,
            detail=_malformed_source_detail(
                count, "nonblank JSONL line", "nonblank JSONL lines",
                reason_singular="it was invalid JSON or a non-object",
                reason_plural="they were invalid JSON or a non-object",
                location=f"physical line {first_line}",
            ),
        )
    if source_stats.malformed_opencode_row_count:
        count = source_stats.malformed_opencode_row_count
        first_row = source_stats.first_malformed_opencode_row
        assert first_row is not None
        _append_issue(
            issues, seen_issues, code=IssueCode.MALFORMED_SOURCE_RECORD,
            disposition=IssueDisposition.PARTIAL, path=path,
            detail=_malformed_source_detail(
                count, "OpenCode message row", "OpenCode message rows",
                qualifier=f" for session {session.session_id}",
                reason_singular="its data was invalid JSON or a non-object",
                reason_plural="their data was invalid JSON or a non-object",
                location=f"one-based query row {first_row}",
            ),
            dedupe_key_extra=session.session_id,
        )
    if source_stats.codex_input_relation_count:
        count = source_stats.codex_input_relation_count
        first_marker = source_stats.first_codex_input_relation_marker
        assert first_marker is not None
        _append_issue(
            issues, seen_issues, code=IssueCode.MALFORMED_SOURCE_RECORD,
            disposition=IssueDisposition.PARTIAL, path=path,
            detail=(
                f"{_count_phrase(count, 'Codex token snapshot', 'Codex token snapshots')} "
                "reported raw input smaller than the sum of "
                f"{'its' if count == 1 else 'their'} reported cache-read and "
                "cache-write subsets; fresh input is unknown and the raw context "
                "total and cache dimensions are retained, first at record marker "
                f"{first_marker}. Reported usage may be incomplete"
            ),
            dedupe_key_extra="codex-input-relation",
        )
    if claude_stats.unidentified_rows:
        _append_issue(
            issues, seen_issues, code=IssueCode.UNIDENTIFIED_CLAUDE_USAGE,
            disposition=IssueDisposition.INDETERMINATE, path=path,
            detail=(
                f"{_count_phrase(claude_stats.unidentified_rows, 'Claude usage row', 'Claude usage rows')} lacked a safe message.id. "
                "Token and cost usage are unknown because safe IDs are required "
                "for reliable deduplication"
            ),
        )
    if claude_stats.ambiguous_markers:
        count = len(claude_stats.ambiguous_markers)
        _append_issue(
            issues, seen_issues, code=IssueCode.AMBIGUOUS_CLAUDE_USAGE,
            disposition=IssueDisposition.INDETERMINATE, path=path,
            detail=(
                f"{_count_phrase(count, 'Claude usage marker', 'Claude usage markers')} "
                f"{'was' if count == 1 else 'were'} reused across assistant rows; "
                "token and cost values for those calls are unknown"
            ),
        )
    if claude_stats.duplicate_rows:
        _append_issue(
            issues, seen_issues, code=IssueCode.DUPLICATE_CLAUDE_USAGE, disposition=IssueDisposition.INFORMATIONAL,
            path=path,
            detail=(
                f"{_count_phrase(claude_stats.duplicate_rows, 'repeated Claude message usage row', 'repeated Claude message usage rows')} "
                f"{'was' if claude_stats.duplicate_rows == 1 else 'were'} collapsed by message ID"
            ),
        )
    if claude_stats.conflicting_ids:
        _append_issue(
            issues, seen_issues, code=IssueCode.CONFLICTING_CLAUDE_USAGE, disposition=IssueDisposition.INDETERMINATE,
            path=path,
            detail=(
                f"{_count_phrase(len(claude_stats.conflicting_ids), 'Claude message ID', 'Claude message IDs')} "
                "had conflicting repeated usage rows; token and cost values for those calls are unknown"
            ),
        )
    if read_completed and session.totals.usage_records_observed == 0:
        _append_issue(
            issues, seen_issues, code=IssueCode.NO_USAGE_RECORDED, disposition=IssueDisposition.INFORMATIONAL,
            path=path,
            detail="source contains no recognized token-usage records; token totals are unknown",
        )


def build_usage_report(
    family: SessionFamily, *, runs_dir: Path | None = None,
    every: int = DEFAULT_USAGE_REPORT_EVERY,
) -> dict[str, Any]:
    """Aggregate a resolved family without retaining transcript records."""
    if every < 1:
        raise ValueError("--every must be at least 1")

    issues: list[dict[str, str]] = []
    seen_issues: set[tuple[str, ...]] = set()
    requested_runs_dir = Path(runs_dir).expanduser() if runs_dir is not None else None
    resolved_runs_dir = None
    runs_dir_issue: str | None = None
    runs_dir_paths: list[Path] = []
    if requested_runs_dir is not None:
        resolved_runs_dir, runs_dir_issue = _try_resolve_path(requested_runs_dir)
        if runs_dir_issue is None:
            try:
                runs_dir_paths = _list_run_dir(resolved_runs_dir)
            except (OSError, RuntimeError, ValueError) as exc:
                runs_dir_paths = []
                runs_dir_issue = f"{type(exc).__name__}: {exc}"
        else:
            runs_dir_paths = []
    runs_dir_by_name = {path.name: path for path in runs_dir_paths}
    missing_run_paths = {
        _resolved_path(issue.path, issues, seen_issues) for issue in family.issues
        if issue.code == IssueCode.MISSING_RUN_LOG
    }
    resolved_missing_run_paths = {
        path for path in missing_run_paths if path.name in runs_dir_by_name
    }

    def select_run_source(reference: Path, reference_key: Path) -> Path:
        """Select the configured source for one family-linked run reference.

        An explicit runs directory is the configured location for a matching
        resolved basename, so it wins even when the originally derived sibling
        still exists. A candidate that resolves to the same physical path
        needs no disclosure; any other candidate is a filename-only match and
        its identity is unverified, so coverage becomes partial.
        """
        candidate = runs_dir_by_name.get(reference_key.name)
        if candidate is None:
            return reference
        candidate_key = _resolved_path(candidate, issues, seen_issues)
        if candidate_key == reference_key:
            return reference
        _append_issue(
            issues, seen_issues, code=IssueCode.RUN_SOURCE_RELOCATED,
            disposition=IssueDisposition.PARTIAL, path=reference,
            detail=(
                f"resolved to {candidate_key} by filename match only; "
                "source identity is unverified"
            ),
        )
        return candidate

    parent_member = family.primary
    parent_identity = parent_member.session_id if parent_member is not None else None
    sessions: list[_Session] = []
    compactions: list[dict[str, Any]] = []
    by_model: dict[str, _Totals] = {}
    by_day: dict[str, _Totals] = {}
    if runs_dir_issue is not None and resolved_runs_dir is not None:
        _append_issue(
            issues, seen_issues, code=IssueCode.RUNS_DIR_UNAVAILABLE, disposition=IssueDisposition.INDETERMINATE,
            path=resolved_runs_dir, detail=runs_dir_issue,
        )
    for issue in family.issues:
        if (
            issue.code == IssueCode.MISSING_RUN_LOG
            and _resolved_path(issue.path, issues, seen_issues) in resolved_missing_run_paths
        ):
            continue
        # A family issue already declares its own severity. Duplicate identity
        # is informational only when the family resolver found the same
        # physical source twice; a duplicate at a distinct path is partial
        # coverage, and blanket-downgrading the code here would hide that.
        _append_issue(
            issues, seen_issues, code=issue.code, disposition=issue.disposition,
            path=issue.path, detail=issue.detail,
        )
    seen_members: set[tuple[str, str]] = set()
    member_paths_by_key: dict[tuple[str, str], str] = {}
    counted_member_ids: set[tuple[str, str]] = set()
    member_paths: set[str] = set()
    previous_snapshots_by_scope: dict[str, UsageRecord] = {}
    thread_totals: dict[str, _ThreadTotals] = {}

    for member in family.members:
        member_key = (member.client, member.session_id)
        if member_key in seen_members:
            duplicate_path = _resolved_path(member.path, issues, seen_issues)
            first_path = member_paths_by_key[member_key]
            if str(duplicate_path) == first_path:
                _append_issue(
                    issues, seen_issues, code=IssueCode.DUPLICATE_MEMBER, disposition=IssueDisposition.INFORMATIONAL,
                    path=member.path, detail=f"duplicate family member {member.client}:{member.session_id}",
                )
            else:
                _append_issue(
                    issues, seen_issues, code=IssueCode.DUPLICATE_MEMBER, disposition=IssueDisposition.PARTIAL,
                    path=duplicate_path,
                    detail=(
                        f"duplicate family member {member.client}:{member.session_id} at "
                        f"{duplicate_path} conflicts with the same identity at {first_path}; "
                        "coverage is incomplete"
                    ),
                    dedupe_key_extra="distinct-source-path",
                )
            continue
        seen_members.add(member_key)
        counted_member_ids.add(member_key)
        resolved_member_path = _resolved_path(member.path, issues, seen_issues)
        member_paths_by_key[member_key] = str(resolved_member_path)
        member_paths.add(str(resolved_member_path))
        role = _member_role(member, member.client)
        source_format = (
            SourceFormat.CLAUDE_CODE if member.client == Client.CLAUDE
            else SourceFormat(member.client)
        )
        session = _Session(
            session_id=member.session_id,
            role=role,
            client=Client(member.client),
            parent_id=member.parent_id,
            source_format=source_format,
            every=every,
            source_path=str(resolved_member_path),
        )
        _read_source(
            session, member.path, source_format, is_parent=member is parent_member,
            by_model=by_model, by_day=by_day, compactions=compactions,
            issues=issues, seen_issues=seen_issues, kind="member",
            previous_snapshots_by_scope=previous_snapshots_by_scope,
            thread_totals=thread_totals,
        )
        sessions.append(session)

    # The configured run directory is the source for family-linked names, not
    # an instruction to ingest every transcript in a shared pool.
    run_paths: list[Path] = []
    listed_run_refs: set[Path] = set()
    for original_path in family.run_logs:
        reference = Path(original_path).expanduser()
        reference_key = _resolved_path(reference, issues, seen_issues)
        listed_run_refs.add(reference_key)
        run_paths.append(select_run_source(reference, reference_key))
    for issue in family.issues:
        if issue.code != IssueCode.MISSING_RUN_LOG:
            continue
        reference = issue.path.expanduser()
        reference_key = _resolved_path(reference, issues, seen_issues)
        if reference_key in listed_run_refs:
            continue
        if reference_key.name in runs_dir_by_name:
            run_paths.append(select_run_source(reference, reference_key))
    seen_run_paths: set[str] = set()
    seen_run_ids: set[tuple[str, str]] = set()
    run_paths_by_key: dict[tuple[str, str], str] = {}
    for original_path in run_paths:
        path = Path(original_path).expanduser()
        resolved_path = _resolved_path(path, issues, seen_issues)
        path_key = str(resolved_path)
        if path_key in seen_run_paths:
            _append_issue(
                issues, seen_issues, code=IssueCode.DUPLICATE_RUN, disposition=IssueDisposition.INFORMATIONAL,
                path=path,
                detail="run source was resolved from more than one family reference",
            )
            continue
        seen_run_paths.add(path_key)
        if path_key in member_paths:
            _append_issue(
                issues, seen_issues, code=IssueCode.DUPLICATE_RUN, disposition=IssueDisposition.INFORMATIONAL,
                path=path, detail="run source is already counted as a family member",
            )
            continue
        try:
            file_info = path.stat()
        except FileNotFoundError:
            _append_issue(
                issues, seen_issues, code=IssueCode.MISSING_RUN_LOG, disposition=IssueDisposition.PARTIAL,
                path=path, detail="run log does not exist",
            )
            continue
        except (OSError, ValueError) as exc:
            _append_issue(
                issues, seen_issues, code=IssueCode.UNREADABLE_RUN_LOG, disposition=IssueDisposition.INDETERMINATE,
                path=path, detail=f"{type(exc).__name__}: {exc}",
            )
            continue
        if not stat.S_ISREG(file_info.st_mode):
            _append_issue(
                issues, seen_issues, code=IssueCode.UNSUPPORTED_RUN_LOG, disposition=IssueDisposition.PARTIAL,
                path=path, detail="run source is not a regular file",
            )
            continue
        try:
            with path.open("rb"):
                pass
        except (OSError, ValueError) as exc:
            _append_issue(
                issues, seen_issues, code=IssueCode.UNREADABLE_RUN_LOG, disposition=IssueDisposition.INDETERMINATE,
                path=path, detail=f"{type(exc).__name__}: {exc}",
            )
            continue
        try:
            source_format = _run_format(path)
        except _AmbiguousUsageSource as exc:
            _append_issue(
                issues, seen_issues, code=IssueCode.UNSUPPORTED_RUN_LOG, disposition=IssueDisposition.PARTIAL,
                path=path, detail=f"ambiguous usage source: {exc}",
            )
            continue
        except (OSError, sqlite3.Error) as exc:
            _append_issue(
                issues, seen_issues, code=IssueCode.UNREADABLE_RUN_LOG, disposition=IssueDisposition.INDETERMINATE,
                path=path, detail=f"{type(exc).__name__}: {exc}",
            )
            continue
        if source_format is None:
            try:
                with path.open("rb"):
                    pass
            except OSError as exc:
                _append_issue(
                    issues, seen_issues, code=IssueCode.UNREADABLE_RUN_LOG,
                    disposition=IssueDisposition.INDETERMINATE, path=path,
                    detail=f"{type(exc).__name__}: {exc}",
                )
                continue
            _append_issue(
                issues, seen_issues, code=IssueCode.UNSUPPORTED_RUN_LOG, disposition=IssueDisposition.PARTIAL,
                path=path, detail="no supported usage adapter matched",
            )
            continue
        try:
            run_id = _run_id(path, source_format)
        except (OSError, sqlite3.Error) as exc:
            _append_issue(
                issues, seen_issues, code=IssueCode.UNREADABLE_RUN_LOG,
                disposition=IssueDisposition.INDETERMINATE, path=path,
                detail=f"{type(exc).__name__}: {exc}",
            )
            continue
        run_key = (source_format, run_id)
        member_run_key = (
            "claude" if source_format == "claude-code" else source_format,
            run_id,
        )
        if member_run_key in counted_member_ids:
            # A reference to the same physical file was handled above by the
            # resolved-path check; this identity therefore names a distinct
            # source file and its coverage cannot be verified as the same run.
            member_path = member_paths_by_key[member_run_key]
            _append_issue(
                issues, seen_issues, code=IssueCode.DUPLICATE_RUN, disposition=IssueDisposition.PARTIAL,
                path=path,
                detail=(
                    f"duplicate {source_format} run id {run_id} at {resolved_path} conflicts "
                    f"with the same identity counted as a family member at {member_path}; "
                    "coverage is incomplete"
                ),
                dedupe_key_extra="distinct-source-path",
            )
            continue
        if run_key in seen_run_ids:
            # Same reasoning: the resolved-path check above already covered a
            # repeated reference to one physical file.
            first_path = run_paths_by_key[run_key]
            _append_issue(
                issues, seen_issues, code=IssueCode.DUPLICATE_RUN, disposition=IssueDisposition.PARTIAL,
                path=path,
                detail=(
                    f"duplicate {source_format} run id {run_id} at {resolved_path} conflicts "
                    f"with the same identity at {first_path}; coverage is incomplete"
                ),
                dedupe_key_extra="distinct-source-path",
            )
            continue
        seen_run_ids.add(run_key)
        run_paths_by_key[run_key] = str(resolved_path)
        run = _Session(
            session_id=run_id,
            role=(
                Role.CODEX_RUN
                if source_format in {SourceFormat.CODEX, SourceFormat.CODEX_EXEC}
                else Role.CONTROLLER_RUN
            ),
            client=(
                Client.CLAUDE if source_format == SourceFormat.CLAUDE_CODE
                else Client(source_format)
            ),
            parent_id=parent_identity,
            source_format=SourceFormat(source_format),
            every=every,
            source_path=str(resolved_path),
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
                point.get("kind") == ContextPointKind.SAMPLE and point.get("call") == last_call
                for point in session.curve_points
            )
            if session.last_context_call == last_call and not has_final_sample:
                session.curve_points.append({
                    "call": last_call,
                    "timestamp": session.last_context_timestamp,
                    "context_tokens": session.last_context,
                    "kind": ContextPointKind.FINAL,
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
        last_compaction_status = CompactionStatus.NONE
    elif naive_timestamp_count:
        last_compaction_status = CompactionStatus.TIMEZONE_UNQUALIFIED
    elif incomplete_timestamp_count:
        last_compaction_status = CompactionStatus.MISSING_OR_INVALID_TIMESTAMP
    else:
        last_compaction_status = CompactionStatus.AVAILABLE

    if last_compaction_status == CompactionStatus.AVAILABLE:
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
    subagent_count = sum(session.role == Role.SUBAGENT for session in sessions)
    last_compaction = (
        qualified_compactions[-1][0]
        if last_compaction_status == CompactionStatus.AVAILABLE else None
    )
    for item in compactions:
        item.pop("_source_order", None)
    report_status = FamilyStatus.COMPLETE
    if any(item["disposition"] == IssueDisposition.INDETERMINATE for item in issues):
        report_status = FamilyStatus.INDETERMINATE
    elif any(item["disposition"] == IssueDisposition.PARTIAL for item in issues):
        report_status = FamilyStatus.PARTIAL
    return {
        "schema_version": "session-family-usage-v1",
        "family": {
            # Refuse an unsupported family client rather than emit a report
            # outside the schema's closed client vocabulary. Do not map it to
            # another client; the CLI boundary turns this ValueError into an
            # error instead of a schema-invalid document.
            "client": Client(family.client),
            "root_session_id": family.root_session_id,
            "status": report_status,
            "session_count": len(sessions),
            "subagent_count": subagent_count,
            "controller_run_count": sum(
                session.role in (Role.CONTROLLER_RUN, Role.CODEX_RUN) for session in sessions
            ),
            "codex_run_count": sum(
                session.role == Role.CODEX_RUN for session in sessions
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


def _table_cell(value: object) -> str:
    """Escape one source-derived value so it cannot forge rows or sections."""
    escaped: list[str] = []
    for character in str(value):
        category = unicodedata.category(character)
        if character == "|":
            escaped.append("\\|")
        elif character == "\r":
            escaped.append("\\r")
        elif character == "\n":
            escaped.append("\\n")
        elif character == "\t":
            escaped.append("\\t")
        elif category == "Cc":
            escaped.append(f"\\x{ord(character):02x}")
        elif category in {"Zl", "Zp", "Cs"}:
            escaped.append(f"\\u{ord(character):04x}")
        else:
            escaped.append(character)
    return "".join(escaped)


def _token_text(
    dimension: dict[str, Any], observed: int, *, cumulative: bool = False,
    records: int | None = None,
) -> str:
    """Render one token dimension from its published total or recorded subtotal.

    When no usage record was observed, `UNKNOWN` is returned first for both
    arms, even when a cumulative caller supplies a stale non-null total; that
    guard deliberately wins over the published value.

    A cumulative dimension's source of truth is `_token_dimension`'s `total`
    field: it is `None` when the latest snapshot omitted the dimension, and
    otherwise carries the measured value, including an explicit zero. Render
    from that field rather than from `_Totals.set_cumulative_snapshot`'s private
    `missing_records` bookkeeping, so the text cannot disagree with the JSON.

    A per-record dimension renders its `recorded_total` subtotal plus its
    `missing_records` gap; it does not read `total`. `records` is the number of
    accounted calls or turns, including those with no recognized token usage;
    it is the gap denominator so an unobserved call is disclosed alongside the
    subtotal its peers recorded.
    """
    # The shared no-records guard wins over any supplied total: observed == 0
    # means no snapshot exists to report, even when stale bookkeeping carries one.
    if observed == 0:
        return UNKNOWN
    if cumulative:
        total = dimension["total"]
        if total is None:
            snapshots = _count_phrase(observed, "snapshot", "snapshots")
            return _LATEST_SNAPSHOT_OMISSION_TEMPLATE.replace(
                _OMISSION_COUNT_PLACEHOLDER, snapshots,
            )
        return f"{total:,}"
    recorded = dimension["recorded_total"]
    missing = dimension["missing_records"]
    denominator = observed if records is None else max(observed, records)
    if missing >= denominator:
        return f"{UNKNOWN} ({missing} unknown)"
    if missing:
        return f"{recorded:,} ({missing}/{denominator} unknown)"
    return f"{recorded:,}"


def _duration(value: float | None) -> str:
    return "?" if value is None else f"{value:g}s"


def _accounted_records(row: dict[str, Any]) -> int:
    """Calls or completed turns covered by the row's token accounting."""
    return int(row.get("assistant_calls", 0)) + int(row.get("turns", 0))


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
    root_text = _table_cell(family["root_session_id"] or "(unknown root)")
    summary_line = (
        f"Session family {root_text} "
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
        accounted = _accounted_records(session)
        lines.append(" | ".join((
            _table_cell(session["id"]),
            _table_cell(session["role"]),
            _table_cell(session["model"] or "?"),
            _table_cell(session["effort"] or "?"),
            _table_cell(session["source_path"]),
            _table_cell(", ".join(session["thread_ids"]) or "?"),
            _table_cell(session["assistant_calls"]),
            _table_cell(session["turns"]),
            _token_text(tokens["input_tokens"], session["usage_records_observed"], records=accounted),
            _token_text(tokens["cache_creation_tokens"], session["usage_records_observed"], records=accounted),
            _token_text(tokens["cache_read_tokens"], session["usage_records_observed"], records=accounted),
            _token_text(tokens["output_tokens"], session["usage_records_observed"], records=accounted),
            _token_text(tokens["thinking_tokens"], session["usage_records_observed"], records=accounted),
            usd_text,
            _table_cell(dimensions_text),
            _number(session["peak_context_tokens"]),
            _number(session["last_context_tokens"]),
            _table_cell(session["first_timestamp"] or "?"),
            _table_cell(session["last_timestamp"] or "?"),
            _duration(session["wall_seconds"]),
        )))
    lines.extend(("", _TOKEN_LEGEND, _OTHER_LEGEND))

    if report.get("thread_totals"):
        lines.extend(("", "Codex exec thread totals:"))
        for thread in report["thread_totals"]:
            tokens = thread["tokens"]
            observed = thread["usage_records_observed"]
            lines.append(
                f"  {_table_cell(thread['scope_id'])} ({_table_cell(thread['model'] or '?')}, "
                f"{_count_phrase(thread['turns'], 'observed turn', 'observed turns')}): "
                f"input={_token_text(tokens['input_tokens'], observed, cumulative=True)}, "
                f"cache-create={_token_text(tokens['cache_creation_tokens'], observed, cumulative=True)}, "
                f"cache-read={_token_text(tokens['cache_read_tokens'], observed, cumulative=True)}, "
                f"output={_token_text(tokens['output_tokens'], observed, cumulative=True)}, "
                f"thinking={_token_text(tokens['thinking_tokens'], observed, cumulative=True)}"
            )

    lines.extend(("", "Last compaction:"))
    latest = report["last_compaction"]
    if latest is None:
        status = report["last_compaction_status"]
        if status == CompactionStatus.NONE:
            lines.append("  none recorded")
        elif status == CompactionStatus.TIMEZONE_UNQUALIFIED:
            lines.append("  unavailable: one or more compaction timestamps lack a timezone")
        else:
            lines.append("  unavailable: one or more compaction timestamps are missing or invalid")
    else:
        before = _number(latest["before_tokens"])
        after = _number(latest["after_tokens"])
        if latest["after_estimated"]:
            after = f"~{after}"
        lines.append(
            f"  {_table_cell(latest['timestamp'] or '?')} "
            f"session={_table_cell(latest['session_id'])} "
            f"trigger={_table_cell(latest['trigger'] or 'unknown')} {before}→{after} tokens"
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
            f"  {_table_cell(compact['timestamp'] or '?')} "
            f"session={_table_cell(compact['session_id'])} "
            f"trigger={_table_cell(compact['trigger'] or 'unknown')} "
            f"{_number(compact['before_tokens'])}→{after} tokens; {gap_text}"
        )

    lines.extend(("", "Parent context growth:"))
    points = report["parent_context_growth"]["points"]
    if not points:
        lines.append("  no context observations")
    for point in points:
        kind = point["kind"]
        label = (
            f"call {point['call']}" if kind != ContextPointKind.COMPACTION
            else f"after call {point['call']} compaction"
        )
        suffix = " (estimated)" if point.get("estimated") else ""
        after = point.get("after_tokens")
        after_text = f", after={'~' if point.get('after_estimated') else ''}{_number(after)}" if after is not None else ""
        lines.append(
            f"  {label}: {_table_cell(point['timestamp'] or '?')} "
            f"context={_number(point['context_tokens'])}"
            f"{after_text}{suffix}"
        )

    lines.extend(("", "Totals by model:"))
    for row in report["totals"]["by_model"]:
        usd_text, dimensions_text = _session_cost_text(row)
        observed = row["usage_records_observed"]
        accounted = _accounted_records(row)
        lines.append(
            f"  {_table_cell(row['model'])}: {row['assistant_calls']} calls, {row['turns']} turns, "
            f"input={_token_text(row['tokens']['input_tokens'], observed, records=accounted)}, "
            f"cache-create={_token_text(row['tokens']['cache_creation_tokens'], observed, records=accounted)}, "
            f"cache-read={_token_text(row['tokens']['cache_read_tokens'], observed, records=accounted)}, "
            f"output={_token_text(row['tokens']['output_tokens'], observed, records=accounted)}, "
            f"thinking={_token_text(row['tokens']['thinking_tokens'], observed, records=accounted)}, "
            f"cost USD={usd_text}, native cost={_table_cell(dimensions_text)}"
        )
    lines.extend(("", "Totals by day (UTC when the source has a timezone):"))
    for row in report["totals"]["by_day"]:
        usd_text, dimensions_text = _session_cost_text(row)
        observed = row["usage_records_observed"]
        accounted = _accounted_records(row)
        lines.append(
            f"  {_table_cell(row['day'])}: {row['assistant_calls']} calls, {row['turns']} turns, "
            f"input={_token_text(row['tokens']['input_tokens'], observed, records=accounted)}, "
            f"cache-create={_token_text(row['tokens']['cache_creation_tokens'], observed, records=accounted)}, "
            f"cache-read={_token_text(row['tokens']['cache_read_tokens'], observed, records=accounted)}, "
            f"output={_token_text(row['tokens']['output_tokens'], observed, records=accounted)}, "
            f"thinking={_token_text(row['tokens']['thinking_tokens'], observed, records=accounted)}, "
            f"cost USD={usd_text}, native cost={_table_cell(dimensions_text)}"
        )
    coverage_issues = [
        item for item in family["issues"]
        if item["disposition"] != IssueDisposition.INFORMATIONAL
    ]
    informational_issues = [
        item for item in family["issues"]
        if item["disposition"] == IssueDisposition.INFORMATIONAL
    ]
    relocation_issues = [
        item for item in family["issues"]
        if item["code"] == IssueCode.RUN_SOURCE_RELOCATED
    ]
    duplicate_issues = [
        item for item in informational_issues
        if item["code"] in {IssueCode.DUPLICATE_MEMBER, IssueCode.DUPLICATE_RUN}
    ]
    source_notes = [
        item for item in informational_issues
        if item not in relocation_issues and item not in duplicate_issues
    ]
    coverage_issues = [
        item for item in coverage_issues
        if item not in relocation_issues
    ]
    if coverage_issues:
        lines.extend(("", "Family coverage issues:"))
        lines.extend(
            f"  {_table_cell(item['code'])} ({_table_cell(item['disposition'])}) "
            f"{_table_cell(item['path'])}: {_table_cell(item['detail'])}"
            for item in coverage_issues
        )
    if relocation_issues:
        lines.extend(("", "Run source resolutions:"))
        lines.extend(
            f"  {_table_cell(item['code'])} ({_table_cell(item['disposition'])}) "
            f"{_table_cell(item['path'])} → "
            f"{_table_cell(item['detail'].removeprefix('resolved to '))}"
            for item in relocation_issues
        )
    if duplicate_issues:
        lines.extend(("", "Deduplicated sources:"))
        lines.extend(
            f"  {_table_cell(item['code'])} ({_table_cell(item['disposition'])}) "
            f"{_table_cell(item['path'])}: {_table_cell(item['detail'])}"
            for item in duplicate_issues
        )
    if source_notes:
        lines.extend(("", "Informational source notes:"))
        lines.extend(
            f"  {_table_cell(item['code'])} {_table_cell(item['path'])}: "
            f"{_table_cell(item['detail'])}"
            for item in source_notes
        )
    lines.extend(("", "Estimates and accounting:"))
    lines.extend(f"  {note}" for note in report["estimates"])
    return "\n".join(lines) + "\n"
