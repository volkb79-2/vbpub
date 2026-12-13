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
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal


@dataclass(frozen=True)
class UsageRecord:
    """One usage record, cumulative run snapshot, compaction, or identity marker.

    ``metadata`` records carry safe identity such as a Codex thread ID and are
    not token observations. For Claude, ``assistant_call`` tracks call
    existence while ``usage_payload_observed`` tracks a non-empty usage object.
    """

    marker: str
    source_format: str
    kind: Literal["call", "compaction", "metadata"]
    scope: Literal["per-call", "thread-cumulative"] = "per-call"
    scope_id: str | None = None
    timestamp: str = ""
    assistant_call: bool = False
    turn_count: int = 0
    model: str | None = None
    effort: str | None = None
    input_tokens: int | None = None
    cache_creation_tokens: int | None = None
    cache_creation_1h_tokens: int | None = None
    cache_creation_5m_tokens: int | None = None
    cache_read_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int | None = None
    context_tokens_override: int | None = None
    cost_usd: float | None = None
    cost_dimensions: dict[str, int | float] | None = None
    cost_unit: str | None = None
    pi_usage: dict[str, int] | None = None
    pi_cost: dict[str, int | float] | None = None
    tool_names: tuple[str, ...] = ()
    compact_trigger: str | None = None
    compact_pre_tokens: int | None = None
    compact_post_tokens: int | None = None
    compact_post_estimated: bool = False
    compact_duration_ms: int | None = None
    compact_usage: dict[str, int] | None = None
    compact_cost: float | None = None
    message_id: str | None = None
    source_seq: int | None = None
    is_sidechain: bool = False
    usage_payload_observed: bool | None = None

    @property
    def context_tokens(self) -> int | None:
        if self.scope == "thread-cumulative":
            return None
        if self.context_tokens_override is not None:
            return self.context_tokens_override
        values = (
            self.input_tokens,
            self.cache_creation_tokens,
            self.cache_read_tokens,
        )
        return None if any(value is None for value in values) else sum(values)

    @property
    def has_token_usage_observation(self) -> bool:
        """Whether this call row contributes an observed usage record.

        An explicit numeric zero is an observation; being an assistant call is
        not. Claude tracks a non-empty usage payload independently from the
        call flag, including when a missing or conflicting message ID withholds
        its values. A Pi usage map counts through its own recognized keys, and
        a Codex raw input counts through the context override even when fresh
        input is unknown.
        """
        values = (
            self.input_tokens,
            self.cache_creation_tokens,
            self.cache_creation_1h_tokens,
            self.cache_creation_5m_tokens,
            self.cache_read_tokens,
            self.output_tokens,
            self.thinking_tokens,
            self.context_tokens_override,
        )
        if any(
            isinstance(value, int) and not isinstance(value, bool) and value >= 0
            for value in values
        ):
            return True
        if self.pi_usage:
            return True
        if self.source_format == "claude-code":
            if self.usage_payload_observed is not None:
                return self.usage_payload_observed
            return self.assistant_call
        return False


@dataclass
class ClaudeDedupeStats:
    """Content-free Claude duplicate accounting for shared usage surfaces."""

    duplicate_rows: int = 0
    conflicting_ids: set[str] = field(default_factory=set)
    unidentified_rows: int = 0
    ambiguous_markers: set[str] = field(default_factory=set)
    message_ids_by_marker: dict[str, set[str | None]] = field(default_factory=dict)
    tool_names_by_source_seq: dict[int, list[str]] = field(default_factory=dict)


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


def iter_unique_claude_messages(
    records: Iterable[UsageRecord], stats: ClaudeDedupeStats,
    *, collect_tool_names: bool = False,
) -> Iterator[UsageRecord]:
    """Collapse repeated Claude message IDs before usage aggregation.

    Identical repeated usage records emit once. A conflicting signature or
    missing safe ID emits the row with usage dimensions withheld. Assistant
    calls without a usage payload are still retained and deduplicated by ID,
    but do not create usage-identity diagnostics. Source order and non-call
    events are retained for compaction reporting. Extract-report may also
    request row tool names, keyed by source sequence; identical
    marker/message/sidechain/name rows collapse without collapsing repeated
    names inside one row.
    """
    messages: dict[str, UsageRecord] = {}
    signatures: dict[str, tuple[Any, ...]] = {}
    conflicts: set[str] = set()
    seen_tool_rows: set[tuple[str, str | None, bool, tuple[str, ...]]] = set()
    events: list[tuple[str, str | UsageRecord]] = []
    read_error: OSError | sqlite3.Error | ValueError | None = None
    try:
        for record in records:
            is_call = (
                record.source_format == "claude-code"
                and record.kind == "call"
                and record.assistant_call
            )
            has_usage = is_call and record.has_token_usage_observation
            message_id = (
                record.message_id
                if is_call and record.message_id is not None else None
            )
            if (
                collect_tool_names
                and record.source_format == "claude-code"
                and record.kind == "call"
                and record.source_seq is not None
                and record.tool_names
            ):
                # A repeated UUID identifies the same source row, even if the
                # transcript physically repeats that record. Keep repeated
                # names within one record, but don't count an identical row
                # twice. In a file with a primary thread, sidechain state
                # affects whether the adapter renders the row, so it is part
                # of the row identity here.
                tool_row = (
                    record.marker, record.message_id, record.is_sidechain,
                    record.tool_names,
                )
                if tool_row not in seen_tool_rows:
                    seen_tool_rows.add(tool_row)
                    stats.tool_names_by_source_seq.setdefault(
                        record.source_seq, [],
                    ).extend(record.tool_names)
            if has_usage:
                stats.message_ids_by_marker.setdefault(record.marker, set()).add(message_id)
            if message_id is None:
                if has_usage:
                    stats.unidentified_rows += 1
                    events.append(("record", _unknown_claude_usage(record)))
                else:
                    events.append(("record", record))
                continue

            signature = _claude_usage_signature(record)
            if message_id not in messages:
                messages[message_id] = record
                if has_usage:
                    signatures[message_id] = signature
                events.append(("message", message_id))
                continue

            existing = messages[message_id]
            existing_has_usage = existing.has_token_usage_observation
            if has_usage and not existing_has_usage:
                messages[message_id] = record
                signatures[message_id] = signature
                continue
            if not has_usage:
                continue

            stats.duplicate_rows += 1
            if signatures[message_id] != signature:
                conflicts.add(message_id)
    except (OSError, sqlite3.Error, ValueError) as exc:
        read_error = exc

    # A row marker is ambiguous only when it maps to more than one message
    # identity. Repeated copies with one safe message.id remain ordinary
    # deduplicated rows; unidentified rows are disclosed by their own count.
    stats.ambiguous_markers.update(
        marker
        for marker, message_ids in stats.message_ids_by_marker.items()
        if len(message_ids) > 1
    )
    stats.conflicting_ids.update(conflicts)
    for event_kind, value in events:
        if event_kind == "record":
            assert isinstance(value, UsageRecord)
            yield value
            continue
        assert isinstance(value, str)
        record = messages[value]
        yield (
            _unknown_claude_usage(record)
            if value in conflicts or record.marker in stats.ambiguous_markers
            else record
        )

    if read_error is not None:
        raise read_error


def iter_jsonl_records(
    path: Path, *, on_malformed_line: Callable[[int], None] | None = None,
) -> Iterator[tuple[int, dict[str, Any]]]:
    """Yield object records and optionally report skipped malformed lines.

    Callback indexes are zero-based physical line positions.
    """
    with Path(path).open("r", encoding="utf-8", errors="replace") as stream:
        for line_index, line in enumerate(stream):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                if on_malformed_line is not None:
                    on_malformed_line(line_index)
                continue
            if isinstance(record, dict):
                yield line_index, record
            elif on_malformed_line is not None:
                on_malformed_line(line_index)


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
    record: dict[str, Any], *, marker: str, source_seq: int | None = None,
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
        source_seq=source_seq,
        is_sidechain=bool(record.get("isSidechain")),
        message_id=(
            message.get("id")
            if isinstance(message.get("id"), str)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", message["id"])
            else None
        ),
        timestamp=_text(record.get("timestamp")) or "",
        assistant_call=True,
        usage_payload_observed=has_usage,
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


_PI_USAGE_KEYS = ("input", "cacheRead", "cacheWrite", "output", "reasoning", "totalTokens")
_PI_COST_KEYS = ("input", "output", "cacheRead", "cacheWrite", "total")


def _pi_cost_map(source: Any, keys: tuple[str, ...]) -> dict[str, int | float] | None:
    if not isinstance(source, dict):
        return None
    result: dict[str, int | float] = {}
    for key in keys:
        value = source.get(key)
        parsed = _cost(value)
        if parsed is None:
            continue
        if isinstance(value, int) and not isinstance(value, bool):
            result[key] = value
        else:
            result[key] = parsed
    return result


def _pi_compaction_trigger(record: dict[str, Any]) -> str | None:
    reason = record.get("reason")
    if reason == "threshold":
        return "auto"
    if reason == "manual":
        return "manual"
    return None


def _pi_timestamp(record: dict[str, Any], message: dict[str, Any] | None = None) -> str:
    from .adapters import pi

    return pi.record_timestamp(record, message or {})


def pi_usage_record(line_index: int, record: dict[str, Any]) -> UsageRecord | None:
    """Normalize one stored Pi or ``pi --mode json`` record."""
    from .adapters import pi

    message = pi.message_of(record)
    # Pi's generated compactionSummary context message contains summary text
    # and tokensBefore, not usage. Count the separate lifecycle record instead
    # so one compaction is not reported twice.
    if message is not None and message.get("role") == "compactionSummary":
        return None
    if message is not None and message.get("role") == "assistant":
        usage = message.get("usage")
        costs = message.get("cost")
        usage_map = _pi_count_map(
            usage, _PI_USAGE_KEYS,
        )
        cost_map = _pi_cost_map(costs, _PI_COST_KEYS)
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
    if record_type == "compaction_start":
        return None
    if record_type == "compaction_end":
        nested = record.get("result")
        if (
            record.get("aborted") is True
            or bool(_text(record.get("errorMessage")))
            or not isinstance(nested, dict)
            or not nested
        ):
            return None
        usage = nested.get("usage")
        cost = _cost(usage.get("cost")) if isinstance(usage, dict) else None
        return UsageRecord(
            marker=f"line{line_index}",
            source_format="pi",
            kind="compaction",
            timestamp=_pi_timestamp(record),
            compact_trigger=_pi_compaction_trigger(record),
            compact_pre_tokens=_count(nested.get("tokensBefore")),
            compact_post_tokens=_count(nested.get("estimatedTokensAfter")),
            compact_post_estimated=_count(nested.get("estimatedTokensAfter")) is not None,
            compact_usage=_pi_count_map(
                usage, _PI_USAGE_KEYS,
            ),
            compact_cost=cost,
        )
    if record_type == "compaction":
        usage = record.get("usage")
        cost = _cost(usage.get("cost")) if isinstance(usage, dict) else None
        return UsageRecord(
            marker=f"line{line_index}",
            source_format="pi",
            kind="compaction",
            timestamp=_pi_timestamp(record),
            compact_pre_tokens=_count(record.get("tokensBefore")),
            compact_post_tokens=_count(record.get("estimatedTokensAfter")),
            compact_post_estimated=_count(record.get("estimatedTokensAfter")) is not None,
            compact_usage=_pi_count_map(
                usage, _PI_USAGE_KEYS,
            ),
            compact_cost=cost,
        )
    return None


def _codex_usage_record(
    record: dict[str, Any], *, marker: str, model: str | None, effort: str | None,
    source_format: str = "codex",
    scope: Literal["per-call", "thread-cumulative"] = "per-call",
    scope_id: str | None = None,
    assistant_call: bool = True,
    turn_count: int = 0,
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
    # A raw input smaller than the reported cache subsets is a contradictory
    # source relation. Publishing fresh input as None keeps the contradiction
    # visible; clamping it to zero would invent a measured value.
    fresh_input: int | None = None
    if raw_input is not None and raw_input >= (cached or 0) + (cache_write or 0):
        fresh_input = raw_input - (cached or 0) - (cache_write or 0)
    return UsageRecord(
        marker=marker,
        source_format=source_format,
        kind="call",
        scope=scope,
        scope_id=scope_id,
        timestamp=_text(record.get("timestamp")) or "",
        assistant_call=assistant_call,
        turn_count=turn_count,
        model=model,
        effort=effort,
        input_tokens=fresh_input,
        context_tokens_override=raw_input,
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


def codex_exec_usage_record(
    line_index: int, record: dict[str, Any], *, scope_id: str | None = None,
) -> UsageRecord | None:
    """Normalize one completed controller turn, with or without usage.

    Every ``turn.completed`` is one completed turn. An absent, null, or empty
    ``usage`` object leaves all token dimensions unknown and contributes no
    token observation; an explicit zero remains a measured zero. A record of
    any other type is ignored.
    """
    if record.get("type") != "turn.completed":
        return None
    usage = record.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    wrapped = {
        "type": "event_msg",
        "timestamp": record.get("timestamp"),
        "payload": {
            "type": "token_count",
            "info": {"last_token_usage": usage},
        },
    }
    return _codex_usage_record(
        wrapped,
        marker=str(line_index),
        model=_text(record.get("model")),
        effort=_text(record.get("effort")),
        source_format="codex-exec",
        scope="thread-cumulative",
        scope_id=scope_id,
        assistant_call=False,
        turn_count=1,
    )


def _opencode_timestamp(value: Any, fallback: Any) -> str:
    timestamp_ms = _count(value)
    if timestamp_ms is None:
        timestamp_ms = _count(fallback)
    if timestamp_ms is None:
        return ""
    try:
        return datetime.fromtimestamp(timestamp_ms / 1000, tz=UTC).isoformat()
    except (OverflowError, OSError, ValueError):
        return ""


def _opencode_usage_records(
    path: Path, session_id: str | None, *,
    on_malformed_row: Callable[[int], None] | None = None,
) -> Iterator[UsageRecord]:
    from .adapters import opencode

    db_path = opencode._db_path(path)
    if db_path is None:
        raise ValueError(f"{path} is not an opencode SQLite store")
    if session_id is None:
        session_ids = opencode.list_sessions(path)
        if not session_ids:
            raise ValueError(f"{path}: no opencode sessions found")
        if len(session_ids) != 1:
            raise ValueError(
                f"{path} holds {len(session_ids)} opencode sessions; pass session_id"
            )
        session_id = session_ids[0]

    conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        cursor = conn.execute(
            "SELECT id, time_created, data FROM message WHERE session_id = ? "
            "ORDER BY time_created ASC, id ASC",
            (session_id,),
        )
        try:
            for row_index, (marker, time_created, data_json) in enumerate(cursor):
                try:
                    message = json.loads(data_json)
                except (json.JSONDecodeError, TypeError):
                    if on_malformed_row is not None:
                        on_malformed_row(row_index)
                    continue
                if not isinstance(message, dict):
                    if on_malformed_row is not None:
                        on_malformed_row(row_index)
                    continue
                if message.get("role") != "assistant":
                    continue
                tokens = message.get("tokens")
                tokens = tokens if isinstance(tokens, dict) else {}
                cache = tokens.get("cache")
                cache = cache if isinstance(cache, dict) else {}
                time_data = message.get("time")
                time_data = time_data if isinstance(time_data, dict) else {}
                yield UsageRecord(
                    marker=_text(marker) or "",
                    source_format="opencode",
                    kind="call",
                    timestamp=_opencode_timestamp(time_data.get("created"), time_created),
                    assistant_call=True,
                    model=_text(message.get("modelID")),
                    effort=_text(message.get("variant")),
                    input_tokens=_count(tokens.get("input")),
                    cache_creation_tokens=_count(cache.get("write")),
                    cache_read_tokens=_count(cache.get("read")),
                    output_tokens=_count(tokens.get("output")),
                    thinking_tokens=_count(tokens.get("reasoning")),
                    cost_usd=_cost(message.get("cost")),
                )
        finally:
            cursor.close()
    finally:
        conn.close()


def iter_usage_records(
    path: Path, source_format: str, *, session_id: str | None = None,
    on_malformed_line: Callable[[int], None] | None = None,
    on_malformed_row: Callable[[int], None] | None = None,
) -> Iterator[UsageRecord]:
    """Yield content-free records incrementally.

    ``on_malformed_line`` receives zero-based physical JSONL line indexes;
    ``on_malformed_row`` receives zero-based OpenCode rows in the selected
    session query. Both callbacks report invalid JSON and JSON non-objects.
    """
    path = Path(path)

    def jsonl_records() -> Iterator[tuple[int, dict[str, Any]]]:
        yield from iter_jsonl_records(path, on_malformed_line=on_malformed_line)

    if source_format == "claude-code":
        from .adapters import claude_code

        # Extraction drops sidechain rows when the file has a primary thread,
        # but keeps an all-sidechain file as a dedicated subagent transcript.
        # Apply the same whole-file selection here in ONE streaming pass: a
        # primary row resolves the file's policy the moment it is read, so the
        # reader never parses ahead. Sidechain projections seen before that are
        # held only as content-free UsageRecords; the first primary row proves
        # this is a mixed transcript and discards them, while EOF with no
        # primary row yields them in source order (a dedicated subagent file).
        pending_sidechain: list[UsageRecord] = []
        has_primary = False
        filtered_position = 0
        for _line_index, record in jsonl_records():
            if not claude_code.is_conversation_record(record):
                continue
            # This is the same filtered index as enumerate(_load_records(path)):
            # both readers count every Claude conversation record, including
            # dropped sidechain rows, before the adapter assigns abs_i/source_seq.
            source_seq = filtered_position
            marker = str(record.get("uuid") or f"line{filtered_position}")
            filtered_position += 1
            if record.get("isSidechain"):
                if has_primary:
                    continue
                observation = claude_usage_record(
                    record, marker=marker, source_seq=source_seq,
                )
                if observation is not None:
                    pending_sidechain.append(observation)
                continue
            if not has_primary:
                has_primary = True
                pending_sidechain.clear()
            observation = claude_usage_record(
                record, marker=marker, source_seq=source_seq,
            )
            if observation is not None:
                yield observation
        yield from pending_sidechain
        return

    if source_format == "codex":
        # These adapter-private helpers are intentional shared seams: usage
        # projection must preserve the parser's record universe and cursor IDs.
        from .adapters import codex

        filtered_position = 0
        legacy_position = 0
        current_model: str | None = None
        current_effort: str | None = None
        for _line_index, record in jsonl_records():
            if record.get("type") == "turn_context":
                payload = record.get("payload")
                if isinstance(payload, dict):
                    current_model = _text(payload.get("model")) or current_model
                    current_effort = _text(payload.get("effort")) or current_effort
                continue
            if not codex.is_top_level_record(record):
                continue
            rec_type = record.get("type")
            fallback = codex._fallback_marker(record, filtered_position, legacy_position)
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
        for line_index, record in jsonl_records():
            observation = pi_usage_record(line_index, record)
            if observation is not None:
                yield observation
        return

    if source_format == "codex-exec":
        current_thread_id: str | None = None
        for line_index, record in jsonl_records():
            if record.get("type") == "thread.started":
                current_thread_id = _text(record.get("thread_id")) or current_thread_id
                yield UsageRecord(
                    marker=str(line_index),
                    source_format="codex-exec",
                    kind="metadata",
                    scope_id=current_thread_id,
                )
            observation = codex_exec_usage_record(
                line_index, record, scope_id=current_thread_id,
            )
            if observation is not None:
                yield observation
        return

    if source_format == "opencode":
        yield from _opencode_usage_records(
            path, session_id, on_malformed_row=on_malformed_row,
        )
        return

    raise ValueError(f"unsupported usage source format: {source_format!r}")
