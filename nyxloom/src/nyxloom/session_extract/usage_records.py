"""Streaming, content-free projections of transcript usage records.

This module is the shared source reader for ``extract-report``, the family
usage report, and ``jsonl-metrics.py``.  It retains only token/cost metadata,
timestamps, safe identifiers, and tool names; transcript text and tool inputs
never enter a usage observation.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal


@dataclass(frozen=True)
class UsageRecord:
    """One usage-bearing assistant record or one compaction boundary."""

    marker: str
    source_format: str
    kind: Literal["call", "compaction"]
    timestamp: str = ""
    assistant_call: bool = False
    model: str | None = None
    effort: str | None = None
    input_tokens: int | None = None
    cache_creation_tokens: int | None = None
    cache_creation_1h_tokens: int | None = None
    cache_creation_5m_tokens: int | None = None
    cache_read_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int | None = None
    cost_usd: float | None = None
    cost_dimensions: dict[str, int | float] | None = None
    cost_unit: str | None = None
    pi_usage: dict[str, int] | None = None
    pi_cost: dict[str, int | float] | None = None
    tool_names: tuple[str, ...] = ()
    compact_trigger: str | None = None
    compact_pre_tokens: int | None = None
    compact_post_tokens: int | None = None
    compact_duration_ms: int | None = None

    @property
    def context_tokens(self) -> int | None:
        values = (
            self.input_tokens,
            self.cache_creation_tokens,
            self.cache_read_tokens,
        )
        return None if any(value is None for value in values) else sum(values)


def iter_jsonl_records(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    """Yield parseable object records one line at a time with physical indexes."""
    with Path(path).open("r", encoding="utf-8", errors="replace") as stream:
        for line_index, line in enumerate(stream):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                yield line_index, record


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _trigger(value: Any) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) else None


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _cost(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) and number >= 0 else None


def claude_compaction_metadata(record: dict[str, Any]) -> dict[str, int | str | None] | None:
    """Read only Claude's structural compact boundary fields."""
    if record.get("type") != "system" or record.get("subtype") != "compact_boundary":
        return None
    metadata = record.get("compactMetadata")
    if not isinstance(metadata, dict) or not metadata:
        return None
    trigger = _trigger(metadata.get("trigger"))
    result: dict[str, int | str | None] = {"trigger": trigger}
    for source, target in (
        ("preTokens", "pre_tokens"),
        ("postTokens", "post_tokens"),
        ("durationMs", "duration_ms"),
    ):
        result[target] = _count(metadata.get(source))
    return result


def claude_usage_record(
    record: dict[str, Any], *, marker: str,
) -> UsageRecord | None:
    """Normalize one Claude assistant record without retaining its content."""
    if record.get("type") == "system":
        metadata = claude_compaction_metadata(record)
        if metadata is None:
            return None
        return UsageRecord(
            marker=marker,
            source_format="claude-code",
            kind="compaction",
            timestamp=_text(record.get("timestamp")) or "",
            compact_trigger=metadata["trigger"],
            compact_pre_tokens=metadata["pre_tokens"],
            compact_post_tokens=metadata["post_tokens"],
            compact_duration_ms=metadata["duration_ms"],
        )
    if record.get("type") != "assistant":
        return None
    message = record.get("message")
    message = message if isinstance(message, dict) else {}
    usage = message.get("usage")
    has_usage = isinstance(usage, dict) and bool(usage)
    usage = usage if isinstance(usage, dict) else {}
    cache_creation = usage.get("cache_creation")
    cache_creation = cache_creation if isinstance(cache_creation, dict) else {}
    details = usage.get("output_tokens_details")
    details = details if isinstance(details, dict) else {}
    content = message.get("content")
    content = content if isinstance(content, list) else []
    tool_names = tuple(
        block["name"] for block in content
        if isinstance(block, dict)
        and block.get("type") == "tool_use"
        and isinstance(block.get("name"), str)
    )
    return UsageRecord(
        marker=marker,
        source_format="claude-code",
        kind="call",
        timestamp=_text(record.get("timestamp")) or "",
        assistant_call=has_usage,
        model=_text(message.get("model")),
        effort=_text(record.get("effort")),
        input_tokens=_count(usage.get("input_tokens")) if has_usage else None,
        cache_creation_tokens=(
            _count(usage.get("cache_creation_input_tokens")) if has_usage else None
        ),
        cache_creation_1h_tokens=(
            _count(cache_creation.get("ephemeral_1h_input_tokens")) if has_usage else None
        ),
        cache_creation_5m_tokens=(
            _count(cache_creation.get("ephemeral_5m_input_tokens")) if has_usage else None
        ),
        cache_read_tokens=(
            _count(usage.get("cache_read_input_tokens")) if has_usage else None
        ),
        output_tokens=_count(usage.get("output_tokens")) if has_usage else None,
        thinking_tokens=_count(details.get("thinking_tokens")) if has_usage else None,
        tool_names=tool_names,
    )


def _pi_count_map(source: Any, keys: tuple[str, ...]) -> dict[str, int] | None:
    if not isinstance(source, dict):
        return None
    return {
        key: parsed for key in keys
        if (parsed := _count(source.get(key))) is not None
    }


def _pi_cost_map(source: Any, keys: tuple[str, ...]) -> dict[str, int | float] | None:
    if not isinstance(source, dict):
        return None
    result: dict[str, int | float] = {}
    for key in keys:
        value = source.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            result[key] = value
        elif (parsed := _cost(value)) is not None:
            result[key] = parsed
    return result


def _pi_timestamp(record: dict[str, Any], message: dict[str, Any] | None = None) -> str:
    from .adapters import pi

    return pi.record_timestamp(record, message or {})


def pi_usage_record(line_index: int, record: dict[str, Any]) -> UsageRecord | None:
    """Normalize one stored Pi or ``pi --mode json`` record."""
    from .adapters import pi

    message = pi.message_of(record)
    if message is not None and message.get("role") == "assistant":
        usage = message.get("usage")
        costs = message.get("cost")
        usage_map = _pi_count_map(
            usage, ("input", "cacheRead", "cacheWrite", "output", "reasoning", "totalTokens"),
        )
        cost_map = _pi_cost_map(costs, ("input", "output", "cacheRead", "cacheWrite", "total"))
        return UsageRecord(
            marker=f"line{line_index}",
            source_format="pi",
            kind="call",
            timestamp=_pi_timestamp(record, message),
            assistant_call=True,
            model=_text(message.get("model")),
            effort=_text(message.get("effort")),
            input_tokens=_count(usage.get("input")) if isinstance(usage, dict) else None,
            cache_creation_tokens=_count(usage.get("cacheWrite")) if isinstance(usage, dict) else None,
            cache_read_tokens=_count(usage.get("cacheRead")) if isinstance(usage, dict) else None,
            output_tokens=_count(usage.get("output")) if isinstance(usage, dict) else None,
            thinking_tokens=_count(usage.get("reasoning")) if isinstance(usage, dict) else None,
            cost_dimensions=cost_map,
            cost_unit="unspecified",
            pi_usage=usage_map,
            pi_cost=cost_map,
        )

    record_type = pi.record_type(record)
    if record_type in pi.COMPACTION_RECORD_TYPES and record_type != "compaction_start":
        nested = record.get("result")
        nested = nested if isinstance(nested, dict) else {}
        metadata = record.get("compactMetadata")
        metadata = metadata if isinstance(metadata, dict) else nested
        return UsageRecord(
            marker=f"line{line_index}",
            source_format="pi",
            kind="compaction",
            timestamp=_pi_timestamp(record),
            compact_trigger=_trigger(record.get("trigger") or metadata.get("trigger")),
            compact_pre_tokens=_count(record.get("preTokens", metadata.get("preTokens"))),
            compact_post_tokens=_count(record.get("postTokens", metadata.get("postTokens"))),
            compact_duration_ms=_count(record.get("durationMs", metadata.get("durationMs"))),
        )
    return None


def _codex_usage_record(
    record: dict[str, Any], *, marker: str, model: str | None, effort: str | None,
) -> UsageRecord | None:
    if record.get("type") != "event_msg":
        return None
    payload = record.get("payload")
    if not isinstance(payload, dict) or payload.get("type") != "token_count":
        return None
    info = payload.get("info")
    info = info if isinstance(info, dict) else {}
    usage = info.get("last_token_usage")
    usage = usage if isinstance(usage, dict) else {}
    raw_input = _count(usage.get("input_tokens"))
    cached = _count(usage.get("cached_input_tokens"))
    cache_write = _count(usage.get("cache_write_input_tokens"))
    return UsageRecord(
        marker=marker,
        source_format="codex",
        kind="call",
        timestamp=_text(record.get("timestamp")) or "",
        assistant_call=True,
        model=model,
        effort=effort,
        input_tokens=(
            max(0, raw_input - cached - cache_write)
            if raw_input is not None and cached is not None and cache_write is not None
            else None
        ),
        cache_creation_tokens=cache_write,
        cache_read_tokens=cached,
        output_tokens=_count(usage.get("output_tokens")),
        thinking_tokens=_count(usage.get("reasoning_output_tokens")),
    )


def codex_usage_record(
    record: dict[str, Any], *, marker: str, model: str | None, effort: str | None = None,
) -> UsageRecord | None:
    """Public normalizer for a Codex ``token_count`` event."""
    return _codex_usage_record(record, marker=marker, model=model, effort=effort)


def iter_usage_records(
    path: Path, source_format: str, *, session_id: str | None = None,
) -> Iterator[UsageRecord]:
    """Yield content-free usage and compaction observations incrementally."""
    path = Path(path)
    if source_format == "claude-code":
        for raw_position, (_line_index, record) in enumerate(iter_jsonl_records(path)):
            marker = str(record.get("uuid") or f"line{raw_position}")
            observation = claude_usage_record(record, marker=marker)
            if observation is not None:
                yield observation
        return

    if source_format == "codex":
        from .adapters import codex

        filtered_position = 0
        legacy_position = 0
        current_model: str | None = None
        current_effort: str | None = None
        for _line_index, record in iter_jsonl_records(path):
            if record.get("type") == "turn_context":
                payload = record.get("payload")
                if isinstance(payload, dict):
                    current_model = _text(payload.get("model")) or current_model
                    current_effort = _text(payload.get("effort")) or current_effort
                continue
            if not codex.is_top_level_record(record):
                continue
            rec_type = record.get("type")
            fallback = (
                str(legacy_position) if rec_type in codex._LEGACY_MARKER_TYPES
                else f"response_item-{filtered_position}"
            )
            marker = str(record.get("ordinal", fallback))
            if rec_type in codex._LEGACY_MARKER_TYPES:
                legacy_position += 1
            filtered_position += 1

            observation = _codex_usage_record(
                record, marker=marker, model=current_model, effort=current_effort,
            )
            if observation is not None:
                yield observation
            elif rec_type == "compacted" or (
                rec_type == "event_msg"
                and isinstance(record.get("payload"), dict)
                and record["payload"].get("type") == "context_compacted"
            ):
                yield UsageRecord(
                    marker=marker,
                    source_format="codex",
                    kind="compaction",
                    timestamp=_text(record.get("timestamp")) or "",
                )
        return

    if source_format == "pi":
        for line_index, record in iter_jsonl_records(path):
            observation = pi_usage_record(line_index, record)
            if observation is not None:
                yield observation
        return

    if source_format == "opencode":
        # OpenCode stores sessions in SQLite rather than transcript JSONL.
        # Preserve its existing adapter/report semantics; its query result is
        # a single selected session, not a whole family of large files.
        from . import stats

        for row in stats.build_call_rows(path, fmt="opencode", session_id=session_id):
            if row.model is not None or row.cost_usd is not None:
                yield UsageRecord(
                    marker=row.marker,
                    source_format="opencode",
                    kind="call",
                    timestamp=row.timestamp,
                    assistant_call=True,
                    model=row.model,
                    effort=row.effort,
                    input_tokens=row.input_tokens,
                    cache_creation_tokens=row.cache_creation_tokens,
                    cache_read_tokens=row.cache_read_tokens,
                    output_tokens=row.output_tokens,
                    thinking_tokens=row.thinking_tokens,
                    cost_usd=row.cost_usd,
                )
        return

    raise ValueError(f"unsupported usage source format: {source_format!r}")
