"""Session-family token usage reports built from streaming source records."""

from __future__ import annotations

import sqlite3
import stat
from collections.abc import Iterable
from dataclasses import dataclass, field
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


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else None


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


def _token_dimension(value: int, missing: int) -> dict[str, int | None]:
    return {
        "total": value if missing == 0 else None,
        "recorded_total": value,
        "missing_calls": missing,
    }


@dataclass
class _Totals:
    calls: int = 0
    tokens: dict[str, int] = field(default_factory=lambda: {key: 0 for key in _TOKEN_FIELDS})
    missing: dict[str, int] = field(default_factory=lambda: {key: 0 for key in _TOKEN_FIELDS})
    usd_total: float = 0.0
    usd_calls: int = 0
    cost_dimensions: dict[str, int | float] = field(default_factory=dict)
    cost_dimension_calls: int = 0
    cost_dimension_observations: dict[str, int] = field(default_factory=dict)
    cost_unit: str | None = None

    def add(self, record: UsageRecord) -> None:
        self.calls += 1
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "assistant_calls": self.calls,
            "tokens": {
                field_name: _token_dimension(
                    self.tokens[field_name], self.missing[field_name],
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
class _Session:
    session_id: str
    role: str
    client: str
    parent_id: str | None
    source_format: str
    every: int
    totals: _Totals = field(default_factory=_Totals)
    models: set[str] = field(default_factory=set)
    efforts: set[str] = field(default_factory=set)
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
        return "controller" if client == "claude" else "session"
    return member.role


def _read_call_records(
    session: _Session, records: Iterable[UsageRecord], *, is_parent: bool,
    by_model: dict[str, _Totals], by_day: dict[str, _Totals],
    compactions: list[dict[str, Any]],
) -> None:
    for record in records:
        if record.kind == "call" and record.assistant_call:
            session.add_call(record, is_parent=is_parent)
            model_key = record.model or "unknown"
            day_key = _day(record.timestamp)
            by_model.setdefault(model_key, _Totals()).add(record)
            by_day.setdefault(day_key, _Totals()).add(record)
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
            "trigger": record.compact_trigger,
            "before_tokens": before,
            "after_tokens": record.compact_post_tokens,
            "duration_ms": record.compact_duration_ms,
            "since_previous_seconds": None,
            "previous_session_id": None,
            "context_estimated": estimated_context,
        }
        compactions.append(compaction)
        if is_parent:
            session.curve_points.append({
                "call": session.totals.calls,
                "timestamp": record.timestamp or None,
                "context_tokens": point_context,
                "after_tokens": record.compact_post_tokens,
                "kind": "compaction",
                "estimated": estimated_context,
            })


def _run_id(path: Path, source_format: str) -> str:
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
        from .usage_records import iter_jsonl_records

        for _line_index, record in iter_jsonl_records(path):
            if record.get("type") == "thread.started":
                value = record.get("thread_id")
                if isinstance(value, str) and value:
                    return value
    return path.stem


def _run_format(path: Path) -> str | None:
    from .adapters import DetectionError, detect

    try:
        adapter = detect(path)
    except DetectionError:
        return None
    if adapter.name == "pi":
        from .adapters import pi

        return "pi" if pi.classify_source_kind(path) == "pi-run-stream" else None
    if adapter.name in {"codex", "codex-exec"}:
        return adapter.name
    return None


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


def _read_source(
    session: _Session, path: Path, source_format: str, *, is_parent: bool,
    by_model: dict[str, _Totals], by_day: dict[str, _Totals],
    compactions: list[dict[str, Any]], issues: list[dict[str, str]],
    seen_issues: set[tuple[str, str]], kind: str,
) -> None:
    try:
        _read_call_records(
            session,
            iter_usage_records(path, source_format, session_id=session.session_id if kind == "member" else None),
            is_parent=is_parent,
            by_model=by_model,
            by_day=by_day,
            compactions=compactions,
        )
    except (OSError, sqlite3.Error) as exc:
        code = "unreadable_session" if kind == "member" else "unreadable_run_log"
        _append_issue(
            issues, seen_issues, code=code, disposition="indeterminate", path=path,
            detail=f"{type(exc).__name__}: {exc}",
        )
    except ValueError as exc:
        code = "unsupported_session_source" if kind == "member" else "unsupported_run_log"
        _append_issue(
            issues, seen_issues, code=code, disposition="partial", path=path,
            detail=str(exc),
        )


def build_usage_report(
    family: SessionFamily, *, runs_dir: Path | None = None, every: int = 25,
) -> dict[str, Any]:
    """Aggregate a resolved family without retaining transcript records."""
    if every < 1:
        raise ValueError("--every must be at least 1")

    parent_member = family.primary
    parent_identity = parent_member.session_id if parent_member is not None else None
    sessions: list[_Session] = []
    compactions: list[dict[str, Any]] = []
    by_model: dict[str, _Totals] = {}
    by_day: dict[str, _Totals] = {}
    issues: list[dict[str, str]] = []
    seen_issues: set[tuple[str, str]] = set()
    for issue in family.issues:
        _append_issue(
            issues, seen_issues, code=issue.code, disposition=issue.disposition,
            path=issue.path, detail=issue.detail,
        )
    seen_members: set[tuple[str, str]] = set()
    member_paths: set[str] = set()

    for member in family.members:
        member_key = (member.client, member.session_id)
        if member_key in seen_members:
            _append_issue(
                issues, seen_issues, code="duplicate_member", disposition="partial",
                path=member.path, detail=f"duplicate family member {member.client}:{member.session_id}",
            )
            continue
        seen_members.add(member_key)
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
        )
        _read_source(
            session, member.path, source_format, is_parent=member is parent_member,
            by_model=by_model, by_day=by_day, compactions=compactions,
            issues=issues, seen_issues=seen_issues, kind="member",
        )
        sessions.append(session)

    run_paths = list(family.run_logs)
    if runs_dir is not None:
        run_paths.extend(_list_run_dir(Path(runs_dir).expanduser()))
    seen_run_paths: set[str] = set()
    seen_run_ids: set[tuple[str, str]] = set()
    for original_path in run_paths:
        path = Path(original_path).expanduser()
        path_key = str(path.resolve(strict=False))
        if path_key in seen_run_paths:
            _append_issue(
                issues, seen_issues, code="duplicate_run", disposition="partial",
                path=path, detail="run source was listed more than once",
            )
            continue
        seen_run_paths.add(path_key)
        if path_key in member_paths:
            _append_issue(
                issues, seen_issues, code="duplicate_run", disposition="partial",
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
        except (OSError, sqlite3.Error) as exc:
            _append_issue(
                issues, seen_issues, code="unreadable_run_log", disposition="indeterminate",
                path=path, detail=f"{type(exc).__name__}: {exc}",
            )
            continue
        if source_format is None:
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
        if run_key in seen_run_ids:
            _append_issue(
                issues, seen_issues, code="duplicate_run", disposition="partial",
                path=path, detail=f"duplicate {source_format} run id {run_id}",
            )
            continue
        seen_run_ids.add(run_key)
        run = _Session(
            session_id=run_id,
            role="codex-run" if source_format in {"codex", "codex-exec"} else "controller-run",
            client=source_format,
            parent_id=parent_identity,
            source_format=source_format,
            every=every,
        )
        _read_source(
            run, path, source_format, is_parent=False,
            by_model=by_model, by_day=by_day, compactions=compactions,
            issues=issues, seen_issues=seen_issues, kind="run",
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
        _parse_time(item["timestamp"]) or datetime.max.replace(tzinfo=UTC),
        item["session_id"],
    ))
    previous_time: datetime | None = None
    previous_id: str | None = None
    for item in compactions:
        current_time = _parse_time(item["timestamp"])
        if current_time is not None and previous_time is not None:
            item["since_previous_seconds"] = max(0.0, (current_time - previous_time).total_seconds())
            item["previous_session_id"] = previous_id
        if current_time is not None:
            previous_time = current_time
            previous_id = item["session_id"]

    parent = next((session for session in sessions if session.session_id == parent_identity), None)
    subagent_count = sum(session.role == "subagent" for session in sessions)
    timestamped_compactions = [
        item for item in compactions if _parse_time(item["timestamp"]) is not None
    ]
    last_compaction = timestamped_compactions[-1] if timestamped_compactions else None
    report_status = family.status
    if any(item["disposition"] == "indeterminate" for item in issues):
        report_status = "indeterminate"
    elif issues:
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
        "last_compaction": last_compaction,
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
            "Codex input is reconstructed from last_token_usage.input_tokens after subtracting its cached-input and cache-write subsets.",
            "Only source-reported USD amounts are shown. Pi cost dimensions retain their recorded values with unspecified currency; no price-based dollar estimate is made.",
            "Wall time is the difference between the earliest and latest timestamped assistant usage records.",
        ],
    }


def _number(value: float | None) -> str:
    return "?" if value is None else f"{value:,}"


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
        "ID | Role | Model | Effort | Calls | Input | Cache-create | Cache-read | Output | Thinking | Cost USD | Native cost dimensions | Peak context | Last context",
        "-- | ---- | ----- | ------ | ----- | ----- | ------------ | ---------- | ------ | -------- | -------- | ---------------------- | ------------ | ------------",
    ]
    for session in sessions:
        tokens = session["tokens"]
        usd_text, dimensions_text = _session_cost_text(session)
        lines.append(" | ".join((
            str(session["id"]),
            session["role"],
            str(session["model"] or "?"),
            str(session["effort"] or "?"),
            str(session["assistant_calls"]),
            _number(tokens["input_tokens"]["total"]),
            _number(tokens["cache_creation_tokens"]["total"]),
            _number(tokens["cache_read_tokens"]["total"]),
            _number(tokens["output_tokens"]["total"]),
            _number(tokens["thinking_tokens"]["total"]),
            usd_text,
            dimensions_text,
            _number(session["peak_context_tokens"]),
            _number(session["last_context_tokens"]),
        )))

    lines.extend(("", "Last compaction:"))
    latest = report["last_compaction"]
    if latest is None:
        lines.append("  no timestamped compaction" if report["compactions"] else "  none recorded")
    else:
        before = _number(latest["before_tokens"])
        after = _number(latest["after_tokens"])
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
        lines.append(
            f"  {compact['timestamp'] or '?'} session={compact['session_id']} "
            f"trigger={compact['trigger'] or 'unknown'} "
            f"{_number(compact['before_tokens'])}→{_number(compact['after_tokens'])} tokens; {gap_text}"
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
        after_text = f", after={_number(after)}" if after is not None else ""
        lines.append(
            f"  {label}: {point['timestamp'] or '?'} context={_number(point['context_tokens'])}"
            f"{after_text}{suffix}"
        )

    lines.extend(("", "Totals by model:"))
    for row in report["totals"]["by_model"]:
        usd_text, dimensions_text = _session_cost_text(row)
        lines.append(
            f"  {row['model']}: {row['assistant_calls']} calls, "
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
            f"  {row['day']}: {row['assistant_calls']} calls, "
            f"input={_number(row['tokens']['input_tokens']['total'])}, "
            f"cache-create={_number(row['tokens']['cache_creation_tokens']['total'])}, "
            f"cache-read={_number(row['tokens']['cache_read_tokens']['total'])}, "
            f"output={_number(row['tokens']['output_tokens']['total'])}, "
            f"thinking={_number(row['tokens']['thinking_tokens']['total'])}, "
            f"cost USD={usd_text}, native cost={dimensions_text}"
        )
    if family["issues"]:
        lines.extend(("", "Family coverage issues:"))
        lines.extend(
            f"  {item['code']} ({item['disposition']}) {item['path']}: {item['detail']}"
            for item in family["issues"]
        )
    lines.extend(("", "Estimates and accounting:"))
    lines.extend(f"  {note}" for note in report["estimates"])
    return "\n".join(lines) + "\n"
