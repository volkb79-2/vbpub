"""Read Claude Code JSONL as canonical context observer events.

Claude records compaction measurements as additive metadata, not as ordinary
usage requests. The adapter exposes those numbers separately through
:func:`read_claude_compactions` and emits the existing ``in_place_compaction``
marker in the event stream. That tag deliberately invalidates the Observer's
current generation for cross-session matching: a compacted history is not a
fresh comparable sample, and ``session_end`` would assert a different fact.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

# Share Pi's marker parser and regex catalog rather than maintaining a second vocabulary.
from .pi_session import _failure, _marker_tag, _read_records

_COMPACTION_COUNTS = (
    ("preTokens", "pre_tokens"),
    ("postTokens", "post_tokens"),
    ("durationMs", "duration_ms"),
)


def _session_id(path: Path, records: list[tuple[int, dict[str, Any]]]) -> str:
    found: str | None = None
    for line_number, entry in records:
        if "sessionId" not in entry:
            continue
        value = entry["sessionId"]
        if not isinstance(value, str) or not value.strip():
            raise _failure(path, line_number, "sessionId must be a non-empty string")
        if found is None:
            found = value
        elif value != found:
            raise _failure(path, line_number, f"mixed session ids {found!r} and {value!r}")
    if found is None:
        raise _failure(path, 1, "no session id found")
    return found


def _count(path: Path, line_number: int, usage: dict[str, Any], key: str, *, optional: bool = False) -> int:
    if optional and key not in usage:
        return 0
    value = usage.get(key)
    if type(value) is not int or value < 0:
        raise _failure(path, line_number, f"assistant usage requires a non-negative integer {key}")
    return value


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


def _refuse_marker_outside_user(path: Path, line_number: int, value: Any) -> None:
    for text in _strings(value):
        for marker_line in text.splitlines():
            if marker_line.startswith("AGCTL_STATE"):
                _marker_tag(path, line_number, marker_line)
                raise _failure(path, line_number, "AGCTL_STATE marker appears outside user text")


def _user_text(path: Path, line_number: int, content: Any) -> list[str]:
    if isinstance(content, str):
        return [content]
    if not isinstance(content, list):
        raise _failure(path, line_number, "user message content must be text or content blocks")
    result = []
    for block in content:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type in ("thinking", "tool_result"):
            _refuse_marker_outside_user(path, line_number, block)
        if block_type != "text":
            continue
        text = block.get("text")
        if not isinstance(text, str):
            raise _failure(path, line_number, "user text block requires string text")
        result.append(text)
    return result


def _compaction_records(
    path: Path, records: list[tuple[int, dict[str, Any]]]
) -> list[tuple[int, dict[str, Any]]]:
    result = []
    for line_number, entry in records:
        if entry.get("type") != "system" or "compactMetadata" not in entry:
            continue
        metadata = entry["compactMetadata"]
        if not isinstance(metadata, dict):
            raise _failure(path, line_number, "compactMetadata must be an object")
        normalized: dict[str, Any] = {"trigger": metadata.get("trigger")}
        for source_key, output_key in _COMPACTION_COUNTS:
            value = metadata.get(source_key)
            if type(value) is not int or value < 0:
                raise _failure(
                    path,
                    line_number,
                    f"compactMetadata requires a non-negative integer {source_key}",
                )
            normalized[output_key] = value
        result.append((line_number, normalized))
    return result


def read_claude_compactions(path: str | Path) -> list[dict[str, Any]]:
    """Return measured compaction trigger, token counts, and duration."""

    source_path = Path(path).expanduser()
    records = _read_records(source_path)
    return [measurement for _, measurement in _compaction_records(source_path, records)]


def read_claude_session_events(
    path: str | Path, role: str | None, session_id: str | None = None
) -> list[dict[str, Any]]:
    """Return canonical observer events from one Claude Code session transcript.

    Claude's session role is not the agctl role, so callers must supply it.
    The first assistant entry with usage selects the model; a later model switch
    is refused because normalized observer sessions have one model identity.
    """

    source_path = Path(path).expanduser()
    if not isinstance(role, str) or not role.strip():
        raise ValueError(f"{source_path}: --role requires a non-empty role")
    role = role.strip()
    records = _read_records(source_path)
    transcript_id = _session_id(source_path, records)
    if session_id is not None and session_id != transcript_id:
        raise ValueError(f"{source_path}: session id is {transcript_id!r}, not {session_id!r}")

    requests: dict[int, dict[str, Any]] = {}
    model: str | None = None
    for line_number, entry in records:
        if entry.get("type") != "assistant":
            continue
        message = entry.get("message")
        usage = message.get("usage") if isinstance(message, dict) else None
        if not isinstance(usage, dict):
            raise _failure(source_path, line_number, "assistant entry requires usage")
        message_model = message.get("model")
        if model is None:
            if not isinstance(message_model, str) or not message_model.strip():
                raise _failure(source_path, line_number, "first assistant request requires a non-empty model")
            model = message_model
        elif message_model is not None:
            if not isinstance(message_model, str) or not message_model.strip():
                raise _failure(source_path, line_number, "message.model must be a non-empty string")
            if message_model != model:
                raise _failure(
                    source_path,
                    line_number,
                    "message.model differs from the session model; normalized sessions have one model",
                )

        fresh = _count(source_path, line_number, usage, "input_tokens")
        cache_read = _count(
            source_path, line_number, usage, "cache_read_input_tokens", optional=True
        )
        cache_write = _count(
            source_path, line_number, usage, "cache_creation_input_tokens", optional=True
        )
        output = _count(source_path, line_number, usage, "output_tokens")
        requests[line_number] = {
            "session_id": transcript_id,
            "type": "request",
            "fresh_input": fresh,
            "cache_read": cache_read,
            "cache_write": cache_write,
            "output": output,
            "prompt_tokens": fresh + cache_read + cache_write,
        }
    if model is None:
        raise _failure(source_path, records[0][0] if records else 1, "no assistant request to select the session model")

    compactions = dict(_compaction_records(source_path, records))
    events: list[dict[str, Any]] = [
        {"session_id": transcript_id, "seq": 0, "type": "session_start", "role": role, "model": model}
    ]
    seq = 1
    for line_number, entry in records:
        entry_type = entry.get("type")
        message = entry.get("message")
        if entry_type in ("attachment", "system"):
            _refuse_marker_outside_user(source_path, line_number, entry)
        elif isinstance(message, dict) and message.get("role") == "user":
            for block in _user_text(source_path, line_number, message.get("content")):
                for marker_line in block.splitlines():
                    tag = _marker_tag(source_path, line_number, marker_line)
                    if tag is not None:
                        events.append(
                            {"session_id": transcript_id, "seq": seq, "type": "marker", "tag": tag}
                        )
                        seq += 1
        if entry_type == "assistant":
            if isinstance(message, dict) and isinstance(message.get("content"), list):
                for block in message["content"]:
                    if isinstance(block, dict) and block.get("type") in ("thinking", "tool_result"):
                        _refuse_marker_outside_user(source_path, line_number, block)
            request = requests[line_number]
            events.append({"session_id": transcript_id, "seq": seq, **request})
            seq += 1
        if line_number in compactions:
            events.append(
                {
                    "session_id": transcript_id,
                    "seq": seq,
                    "type": "marker",
                    "tag": "in_place_compaction",
                }
            )
            seq += 1
    return events
