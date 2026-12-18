"""Read version 3 Pi session JSONL as normalized context observer events."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

# The parse refusal wording and the marker vocabulary are shared contracts.
from .transcript import fail, iter_records, marker_tag


SESSION_VERSION = 3
_FINAL_STOP_REASONS = {"stop", "length", "toolUse", "error", "aborted", "deferred"}


def _session_header(path: Path, records: list[tuple[int, dict[str, Any]]]) -> str:
    if not records:
        raise fail(path, 1, "missing session header")
    line_number, header = records[0]
    if line_number != 1 or header.get("type") != "session":
        raise fail(path, 1, "first line must be the session header")
    version = header.get("version")
    if type(version) is not int or version != SESSION_VERSION:
        raise fail(path, 1, f"unsupported session version {version!r}")
    session_id = header.get("id")
    if not isinstance(session_id, str) or not session_id:
        raise fail(path, 1, "session header requires a non-empty id")
    return session_id


def _is_assistant(entry: dict[str, Any]) -> bool:
    message = entry.get("message")
    return entry.get("type") == "message" and isinstance(message, dict) and message.get("role") == "assistant"


def _is_final_assistant(entry: dict[str, Any]) -> bool:
    return _is_assistant(entry) and entry["message"].get("stopReason") != "pending"


def _model_id(path: Path, line_number: int, entry: dict[str, Any]) -> str:
    model_id = entry.get("modelId")
    if not isinstance(model_id, str) or not model_id:
        raise fail(path, line_number, "model_change requires a non-empty modelId")
    return model_id


def _select_model(path: Path, records: list[tuple[int, dict[str, Any]]]) -> tuple[str, int | None]:
    first_request = next(
        (line for line, entry in records[1:] if _is_final_assistant(entry)),
        None,
    )
    selected: str | None = None
    last_model: str | None = None
    for line_number, entry in records[1:]:
        if first_request is not None and line_number >= first_request:
            break
        if entry.get("type") == "model_change":
            last_model = _model_id(path, line_number, entry)
            selected = last_model
    if first_request is None:
        for line_number, entry in records[1:]:
            if entry.get("type") == "model_change":
                last_model = _model_id(path, line_number, entry)
        selected = last_model
    if selected is None:
        missing_at = first_request if first_request is not None else 1
        raise fail(path, missing_at, "no model_change before the first assistant request")
    return selected, first_request


def _count(path: Path, line_number: int, usage: dict[str, Any], key: str) -> int:
    value = usage.get(key)
    if type(value) is not int or value < 0:
        raise fail(path, line_number, f"assistant usage requires a non-negative integer {key}")
    return value


def _observed_cost(path: Path, line_number: int, usage: dict[str, Any]) -> int | float | None:
    cost = usage.get("cost")
    if cost is None:
        return None
    if not isinstance(cost, dict):
        raise fail(path, line_number, "assistant usage cost must be an object")
    provider_confirmed = cost.get("totalFromProvider")
    if provider_confirmed is not True:
        if provider_confirmed is not None and type(provider_confirmed) is not bool:
            raise fail(path, line_number, "cost.totalFromProvider must be a boolean")
        return None
    total = cost.get("total")
    try:
        finite = math.isfinite(total)
    except (OverflowError, TypeError):
        finite = False
    if type(total) not in (int, float) or not finite or total < 0:
        raise fail(path, line_number, "provider-confirmed cost.total must be finite and non-negative")
    if total == 0:
        return None
    return total


def _tool_calls(content: Any) -> int:
    """Count the ``toolCall`` blocks of one finalized assistant message.

    MEASURED 2026-12-17 on real Pi v3 sessions: only finalized ``toolUse``
    messages carry ``toolCall`` blocks (19 of 19 such messages had exactly one,
    and 19 ``toolResult`` messages carried the matching ``toolName``);
    ``aborted``/``error``/``stop`` messages carried none. A streaming ``pending``
    message is skipped by this reader before this count, so it never adds a
    call that its final message also reports.
    """

    if not isinstance(content, list):
        return 0
    return sum(
        1 for block in content if isinstance(block, dict) and block.get("type") == "toolCall"
    )


def _text_blocks(path: Path, line_number: int, content: Any) -> list[str]:
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        result = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if not isinstance(text, str):
                    raise fail(path, line_number, "user text block requires string text")
                result.append(text)
        return result
    raise fail(path, line_number, "user message content must be text or content blocks")


def read_pi_session_events(path: str | Path, role: str | None) -> list[dict[str, Any]]:
    """Return normalized observer events from one named Pi v3 session.

    The role is not stored in a Pi session and is therefore mandatory input.
    Model identity comes from the last ``model_change`` before the first
    finalized assistant message. A later change to another model is refused
    because observer sessions have one model identity.

    ``is_sidechain`` is **False on every event**: MEASURED 2026-12-17 over 12 real
    Pi session files (3,433 records) of entry types ``session``, ``model_change``,
    ``thinking_level_change``, ``message``, ``context_edit``, ``custom_message`` and
    ``compaction``, no key marks a subagent, a separate chain or a thread: the
    only parent-like key is ``parentId``, which is the entry-tree link inside ONE
    session, and a tool call is a ``toolCall`` block on the finalized assistant
    message with its ``toolResult`` message beside it. Pi therefore records no
    sidechain boundary to read, and this reader states that rather than guessing a
    flag: a consumer that partitions on ``is_sidechain`` gets one Pi chain.
    """

    source_path = Path(path).expanduser()
    if not isinstance(role, str) or not role.strip():
        raise ValueError(f"{source_path}: --role requires a non-empty role")
    role = role.strip()
    records = list(iter_records(source_path))
    session_id = _session_header(source_path, records)
    model, first_request = _select_model(source_path, records)
    events: list[dict[str, Any]] = [
        {
            "session_id": session_id,
            "seq": 0,
            "type": "session_start",
            "role": role,
            "model": model,
            "is_sidechain": False,
        }
    ]
    seq = 1
    for line_number, entry in records[1:]:
        if entry.get("type") == "model_change":
            changed_model = _model_id(source_path, line_number, entry)
            if first_request is not None and line_number > first_request and changed_model != model:
                raise fail(
                    source_path,
                    line_number,
                    "model_change differs from the session model; normalized sessions have one model",
                )
            continue
        if entry.get("type") != "message" or not isinstance(entry.get("message"), dict):
            continue
        message = entry["message"]
        if message.get("role") == "user":
            for block in _text_blocks(source_path, line_number, message.get("content")):
                for marker_line in block.splitlines():
                    tag = marker_tag(source_path, line_number, marker_line)
                    if tag is not None:
                        events.append(
                            {
                                "session_id": session_id,
                                "seq": seq,
                                "type": "marker",
                                "tag": tag,
                                "is_sidechain": False,
                            }
                        )
                        seq += 1
            continue
        if message.get("role") != "assistant":
            continue
        stop_reason = message.get("stopReason")
        if stop_reason == "pending":
            continue
        if stop_reason not in _FINAL_STOP_REASONS:
            raise fail(source_path, line_number, f"assistant message has invalid stopReason {stop_reason!r}")
        usage = message.get("usage")
        if not isinstance(usage, dict):
            raise fail(source_path, line_number, "finalized assistant message requires usage")
        fresh = _count(source_path, line_number, usage, "input")
        cache_read = _count(source_path, line_number, usage, "cacheRead")
        cache_write = _count(source_path, line_number, usage, "cacheWrite")
        output = _count(source_path, line_number, usage, "output")
        request = {
            "session_id": session_id,
            "seq": seq,
            "type": "request",
            "fresh_input": fresh,
            "cache_read": cache_read,
            "cache_write": cache_write,
            "output": output,
            "prompt_tokens": fresh + cache_read + cache_write,
            "tool_calls": _tool_calls(message.get("content")),
            "is_sidechain": False,
        }
        observed_cost = _observed_cost(source_path, line_number, usage)
        if observed_cost is not None:
            request["cost_usd"] = observed_cost
        events.append(request)
        seq += 1
    return events
