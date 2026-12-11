"""Closed, source-aware projections for session evidence.

Each adapter projects one raw source record into zero or more normalized
records. The projection deliberately names only supported text-bearing fields;
arbitrary JSON keys are never recursively treated as conversation text.
Search indexes these projected records. Extraction maps the shared prose,
thinking, and lifecycle records into its richer readback model, then applies
its own redaction, selection, and rendering policy. Metadata-only records stay
available to indexed search without becoming readback events.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

PROJECTION_VERSION = 5

PROJECTION_KINDS = frozenset({"conversation", "synthetic", "metadata", "lifecycle"})
PROJECTION_ROLES = frozenset({
    "operator", "assistant", "tool", "agent", "system", "document", "metadata",
})
RECORD_TYPES = frozenset({
    "operator_text", "assistant_prose", "assistant_thinking", "tool_input",
    "tool_result", "agent_input", "agent_result", "lifecycle_marker",
    "system_metadata", "client_metadata", "agent_metadata",
    "persisted_document", "unknown",
})
SOURCE_KINDS = frozenset({
    "claude-transcript", "codex-rollout", "controller-run-log",
    "opencode-session", "pi-stored-session", "pi-run-stream",
    "reasonix-transcript", "extra-text",
})

# Metadata-only records can expose these fields to a query. Content records
# expose only tool_call_id: matching session/project lineage there would repeat
# the same metadata hit on every message in a session. source_path and
# source_kind are output provenance, never match text.
SEARCHABLE_METADATA_FIELDS = frozenset({
    "session_id", "cwd", "project", "parent_session_id", "subagent_id",
    "spawn_depth", "agent_type", "description", "title", "tool_call_id",
})
CONTENT_SEARCHABLE_METADATA_FIELDS = frozenset({"tool_call_id"})
METADATA_FIELDS = frozenset({
    *SEARCHABLE_METADATA_FIELDS, "source_kind", "source_path", "role",
    "record_type", "timestamp",
})

ProjectionKind = Literal["conversation", "synthetic", "metadata", "lifecycle"]


@dataclass(frozen=True)
class ProjectedRecord:
    client: str
    session_id: str
    source_path: str
    source_kind: str
    timestamp: str | None
    role: str
    record_type: str
    kind: ProjectionKind
    text: str
    synthetic: bool = False
    metadata_fields: Mapping[str, str] | None = None
    context_target: str | None = None
    context_action: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in PROJECTION_KINDS:
            raise ValueError(f"unknown projection kind {self.kind!r}")
        if self.role not in PROJECTION_ROLES:
            raise ValueError(f"unknown projection role {self.role!r}")
        if self.record_type not in RECORD_TYPES:
            raise ValueError(f"unknown projected record type {self.record_type!r}")
        if self.source_kind not in SOURCE_KINDS:
            raise ValueError(f"unknown projected source kind {self.source_kind!r}")
        fields = self.metadata_fields or {}
        unknown = set(fields) - METADATA_FIELDS
        if unknown:
            raise ValueError(f"unknown projection metadata field {min(unknown)!r}")
        if self.context_action not in {None, "remove", "replace", "unspecified"}:
            raise ValueError(f"unknown projected context action {self.context_action!r}")

    @property
    def metadata_text(self) -> str:
        fields = self.metadata_fields or {}
        return "\n".join(
            f"{name}: {fields[name]}"
            for name in sorted(SEARCHABLE_METADATA_FIELDS)
            if fields.get(name)
        )


_RAW_LIFECYCLE_COMMAND = re.compile(r"^/(?:compact|clear)(?:\s|$)", re.IGNORECASE)
_STREAM_PI_RECORDS = frozenset({
    "agent_start", "turn_start", "message_start", "message_update", "message_end",
    "tool_execution_start", "tool_execution_update", "tool_execution_end",
    "turn_end", "compaction_start", "compaction_end", "agent_end", "agent_settled",
})


def normalize_timestamp(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)):
            seconds = value / 1000 if abs(value) >= 100_000_000_000 else value
            parsed = datetime.fromtimestamp(seconds, tz=UTC)
        elif isinstance(value, str) and value.strip():
            parsed = datetime.fromisoformat(value.strip())
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            parsed = parsed.astimezone(UTC)
        else:
            return None
    except (OverflowError, OSError, TypeError, ValueError):
        return None
    return parsed.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _clean_fields(values: Mapping[str, Any]) -> dict[str, str]:
    return {
        key: value.strip()
        for key, raw in values.items()
        if key in SEARCHABLE_METADATA_FIELDS
        and isinstance(raw, (str, int))
        and not isinstance(raw, bool)
        and (value := str(raw)).strip()
    }


def _base_fields(
    *, session_id: str, source_path: Path | None, source_kind: str,
    cwd: str | None = None, parent_session_id: str | None = None,
    subagent_id: str | None = None,
) -> dict[str, str]:
    return _clean_fields({
        "session_id": session_id,
        "cwd": cwd,
        "project": cwd,
        "parent_session_id": parent_session_id,
        "subagent_id": subagent_id,
        "source_kind": source_kind,
        "source_path": str(source_path) if source_path is not None else None,
    })


def _record(
    *, client: str, session_id: str, source_path: Path | None, source_kind: str,
    timestamp: Any, role: str, record_type: str, kind: ProjectionKind,
    text: str = "", synthetic: bool = False,
    metadata_fields: Mapping[str, str] | None = None,
    context_target: str | None = None, context_action: str | None = None,
) -> ProjectedRecord:
    fields = dict(metadata_fields or {})
    fields.update({
        "source_kind": source_kind,
        "source_path": str(source_path) if source_path is not None else "",
        "role": role,
        "record_type": record_type,
    })
    normalized_time = normalize_timestamp(timestamp)
    if normalized_time:
        fields["timestamp"] = normalized_time
    return ProjectedRecord(
        client=client, session_id=session_id,
        source_path=str(source_path) if source_path is not None else "",
        source_kind=source_kind, timestamp=normalized_time, role=role,
        record_type=record_type, kind=kind, text=text,
        synthetic=synthetic, metadata_fields=fields,
        context_target=context_target, context_action=context_action,
    )


def _metadata_record(
    *, client: str, session_id: str, source_path: Path | None, source_kind: str,
    timestamp: Any, fields: Mapping[str, Any], record_type: str = "client_metadata",
) -> ProjectedRecord:
    return _record(
        client=client, session_id=session_id, source_path=source_path,
        source_kind=source_kind, timestamp=timestamp, role="metadata",
        record_type=record_type, kind="metadata",
        metadata_fields=_clean_fields(fields),
    )


def _content_text(value: Any) -> str:
    """Extract text only from declared text/content fields."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(
            str(item["text"])
            for item in value
            if isinstance(item, dict)
            and item.get("type") in {"text", "output_text"}
            and isinstance(item.get("text"), str)
        )
    return ""


def _lifecycle_command(text: str) -> bool:
    return bool(_RAW_LIFECYCLE_COMMAND.match(text.lstrip()))


def _project_claude(
    record: dict[str, Any], *, session_id: str, source_path: Path | None,
    inherited: Mapping[str, str],
) -> tuple[ProjectedRecord, ...]:
    from .adapters import claude_code

    rtype = record.get("type")
    timestamp = record.get("timestamp")
    fields = dict(inherited)
    for key, field_name in (("cwd", "cwd"), ("sessionId", "session_id")):
        value = record.get(key)
        if isinstance(value, str) and value:
            fields[field_name] = value
    if rtype in {"custom-title", "ai-title"}:
        title = next((record.get(key) for key in ("customTitle", "aiTitle", "title", "content")
                      if isinstance(record.get(key), str) and record.get(key)), None)
        if title:
            fields["title"] = title
            return (_metadata_record(
                client="claude", session_id=session_id, source_path=source_path,
                source_kind="claude-transcript", timestamp=timestamp,
                fields=fields, record_type="client_metadata",
            ),)
        return ()
    is_compaction_boundary = (
        rtype == "system" and record.get("subtype") == "compact_boundary"
    )
    is_compaction_summary = (
        rtype in {"user", "assistant"} and record.get("isCompactSummary") is True
    )
    if rtype in {"compact_boundary", "compact_summary"} or is_compaction_boundary or is_compaction_summary:
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else record.get("content")
        text = _content_text(content) or "[compact boundary]"
        return (_record(
            client="claude", session_id=session_id, source_path=source_path,
            source_kind="claude-transcript", timestamp=timestamp, role="system",
            record_type="lifecycle_marker", kind="lifecycle", text=text,
            synthetic=True, metadata_fields=_clean_fields(fields),
        ),)
    if rtype not in {"user", "assistant"}:
        return ()
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
    out: list[ProjectedRecord] = []
    base_role = "operator" if rtype == "user" else "assistant"
    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        text = block.get("text") if block_type == "text" else None
        if isinstance(text, str) and text:
            notifications = []
            if rtype == "user":
                from . import agentcomms
                notifications = agentcomms._notification_payloads(text)
            for payload in notifications:
                body = "\n".join(
                    f"{key}: {value}" for key, value in sorted(payload.items()) if value
                )
                out.append(_record(
                    client="claude", session_id=session_id, source_path=source_path,
                    source_kind="claude-transcript", timestamp=timestamp,
                    role="agent", record_type="agent_result", kind="conversation",
                    text=body, metadata_fields=_clean_fields(fields),
                ))
            if notifications:
                from . import agentcomms
                text = agentcomms.notification_free_text(text)
            if not text.strip():
                continue
            raw_text = text
            command = claude_code._command_name(raw_text)
            is_lifecycle = False
            if command in {"compact", "clear"}:
                text = f"[/{command}]"
                is_lifecycle = True
            elif _lifecycle_command(raw_text):
                text = raw_text.strip()
                is_lifecycle = True
            if is_lifecycle:
                out.append(_record(
                    client="claude", session_id=session_id, source_path=source_path,
                    source_kind="claude-transcript", timestamp=timestamp,
                    role="operator", record_type="lifecycle_marker", kind="lifecycle",
                    text=text, synthetic=True, metadata_fields=_clean_fields(fields),
                ))
                continue
            from .layout import strip_system_reminders
            text = strip_system_reminders(text)
            text = claude_code._strip_harness_tags(text)
            if not text:
                continue
            synthetic = (
                claude_code.is_framing_record(record)
                or claude_code.is_interrupted_record(record)
                or claude_code.is_api_error_record(record)
                or claude_code.is_harness_tag_only(text)
            )
            out.append(_record(
                client="claude", session_id=session_id, source_path=source_path,
                source_kind="claude-transcript", timestamp=timestamp,
                role=base_role,
                record_type="operator_text" if rtype == "user" else "assistant_prose",
                kind="synthetic" if synthetic else "conversation", text=text,
                synthetic=synthetic, metadata_fields=_clean_fields(fields),
            ))
        elif block_type == "thinking" and rtype == "assistant":
            thinking = block.get("thinking")
            if isinstance(thinking, str) and thinking:
                out.append(_record(
                    client="claude", session_id=session_id, source_path=source_path,
                    source_kind="claude-transcript", timestamp=timestamp,
                    role="assistant", record_type="assistant_thinking",
                    kind="conversation", text=thinking,
                    metadata_fields=_clean_fields(fields),
                ))
        elif block_type == "tool_use":
            name = block.get("name")
            tool_input = block.get("input")
            if not isinstance(name, str):
                continue
            is_agent = name in {"Agent", "Task", "SendMessage"}
            selected = tool_input if isinstance(tool_input, (dict, list, str, int, float, bool)) else {}
            body = json.dumps({"name": name, "input": selected}, ensure_ascii=False, sort_keys=True)
            call_fields = dict(fields)
            call_id = block.get("id")
            if isinstance(call_id, str) and call_id:
                call_fields["tool_call_id"] = call_id
            out.append(_record(
                client="claude", session_id=session_id, source_path=source_path,
                source_kind="claude-transcript", timestamp=timestamp,
                role="agent" if is_agent else "tool",
                record_type="agent_input" if is_agent else "tool_input",
                kind="conversation", text=body,
                metadata_fields=_clean_fields(call_fields),
            ))
        elif block_type == "tool_result":
            body = _content_text(block.get("content"))
            if body:
                call_fields = dict(fields)
                call_id = block.get("tool_use_id")
                if isinstance(call_id, str) and call_id:
                    call_fields["tool_call_id"] = call_id
                out.append(_record(
                    client="claude", session_id=session_id, source_path=source_path,
                    source_kind="claude-transcript", timestamp=timestamp,
                    role="tool", record_type="tool_result", kind="conversation",
                    text=body, metadata_fields=_clean_fields(call_fields),
                ))
    return tuple(out)


def _project_codex(
    record: dict[str, Any], *, session_id: str, source_path: Path | None,
    inherited: Mapping[str, str],
) -> tuple[ProjectedRecord, ...]:
    from .adapters import codex

    rtype = record.get("type")
    payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
    timestamp = record.get("timestamp") or payload.get("timestamp")
    fields = dict(inherited)
    if rtype == "session_meta":
        for source_key, field_name in (
            ("cwd", "cwd"), ("id", "session_id"),
            ("forked_from_id", "parent_session_id"), ("title", "title"),
        ):
            value = payload.get(source_key)
            if isinstance(value, str) and value:
                fields[field_name] = value
        return (_metadata_record(
            client="codex", session_id=session_id, source_path=source_path,
            source_kind="codex-rollout", timestamp=timestamp, fields=fields,
        ),)
    if rtype == "event_msg":
        projection = codex.message_projection(record)
        if projection is not None:
            role, text = projection
            if not text:
                return ()
            synthetic = (
                record.get("subtype") in ("compact_summary", "compact_boundary")
                or record.get("isCompactSummary") is True
            )
            if role == "user" and _lifecycle_command(text):
                return (_record(
                    client="codex", session_id=session_id, source_path=source_path,
                    source_kind="codex-rollout", timestamp=timestamp,
                    role="operator", record_type="lifecycle_marker", kind="lifecycle",
                    text=text, synthetic=True, metadata_fields=_clean_fields(fields),
                ),)
            return (_record(
                client="codex", session_id=session_id, source_path=source_path,
                source_kind="codex-rollout", timestamp=timestamp,
                role="operator" if role == "user" else "assistant",
                record_type="operator_text" if role == "user" else "assistant_prose",
                kind="synthetic" if synthetic else "conversation", text=text,
                synthetic=synthetic, metadata_fields=_clean_fields(fields),
            ),)
        if payload.get("type") == "context_compacted":
            return (_record(
                client="codex", session_id=session_id, source_path=source_path,
                source_kind="codex-rollout", timestamp=timestamp, role="system",
                record_type="lifecycle_marker", kind="lifecycle",
                text="[context_compacted]", synthetic=True,
                metadata_fields=_clean_fields(fields),
            ),)
        if payload.get("type") == "reasoning":
            raw = payload.get("raw_content")
            text = "\n".join(item for item in raw if isinstance(item, str)) if isinstance(raw, list) else ""
            if text:
                return (_record(
                    client="codex", session_id=session_id, source_path=source_path,
                    source_kind="codex-rollout", timestamp=timestamp,
                    role="assistant", record_type="assistant_thinking",
                    kind="conversation", text=text, synthetic=False,
                    metadata_fields=_clean_fields(fields),
                ),)
        if payload.get("type") == "item_completed":
            item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
            if item.get("type") == "Reasoning":
                raw = item.get("raw_content")
                text = "\n".join(
                    value for value in raw if isinstance(value, str)
                ) if isinstance(raw, list) else ""
                if text:
                    return (_record(
                        client="codex", session_id=session_id, source_path=source_path,
                        source_kind="codex-rollout", timestamp=timestamp,
                        role="assistant", record_type="assistant_thinking",
                        kind="conversation", text=text,
                        metadata_fields=_clean_fields(fields),
                    ),)
        return ()
    if rtype == "response_item":
        item_type = payload.get("type")
        if item_type in {"function_call", "custom_tool_call"}:
            arguments = payload.get("arguments", payload.get("input"))
            body = json.dumps({
                "name": payload.get("name"), "arguments": arguments,
            }, ensure_ascii=False, sort_keys=True)
            return (_record(
                client="codex", session_id=session_id, source_path=source_path,
                source_kind="codex-rollout", timestamp=timestamp, role="tool",
                record_type="tool_input", kind="conversation", text=body,
                metadata_fields=_clean_fields(fields),
            ),)
        if item_type == "item_completed":
            item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
            if item.get("type") == "Reasoning":
                raw = item.get("raw_content")
                text = "\n".join(value for value in raw if isinstance(value, str)) if isinstance(raw, list) else ""
                if text:
                    return (_record(
                        client="codex", session_id=session_id, source_path=source_path,
                        source_kind="codex-rollout", timestamp=timestamp,
                        role="assistant", record_type="assistant_thinking",
                        kind="conversation", text=text,
                        metadata_fields=_clean_fields(fields),
                    ),)
        if item_type == "function_call_output":
            text = _content_text(payload.get("output"))
            if text:
                return (_record(
                    client="codex", session_id=session_id, source_path=source_path,
                    source_kind="codex-rollout", timestamp=timestamp, role="tool",
                    record_type="tool_result", kind="conversation", text=text,
                    metadata_fields=_clean_fields(fields),
                ),)
    if rtype == "compacted":
        text = _content_text(payload.get("message")) or "[compaction boundary]"
        return (_record(
            client="codex", session_id=session_id, source_path=source_path,
            source_kind="codex-rollout", timestamp=timestamp, role="system",
            record_type="lifecycle_marker", kind="lifecycle", text=text,
            synthetic=True, metadata_fields=_clean_fields(fields),
        ),)
    return ()


def _pi_fields(record: dict[str, Any], inherited: Mapping[str, str]) -> dict[str, str]:
    fields = dict(inherited)
    for key, field_name in (("id", "session_id"), ("cwd", "cwd"),
                            ("parentId", "parent_session_id")):
        value = record.get(key)
        if isinstance(value, str) and value:
            fields[field_name] = value
    return _clean_fields(fields)


def _project_pi(
    record: dict[str, Any], *, session_id: str, source_path: Path | None,
    inherited: Mapping[str, str],
    source_kind_override: str | None = None,
) -> tuple[ProjectedRecord, ...]:
    from .adapters import pi

    rtype = pi.record_type(record)
    source_kind = source_kind_override or (
        "pi-run-stream" if rtype in _STREAM_PI_RECORDS else "pi-stored-session"
    )
    fields = _pi_fields(record, inherited)
    message = pi.message_of(record)
    timestamp = pi.record_timestamp(record, message or {})
    if rtype == "session":
        return (_metadata_record(
            client="pi", session_id=session_id, source_path=source_path,
            source_kind=source_kind, timestamp=timestamp,
            fields=fields,
        ),)
    if rtype in {"label", "session_info"}:
        title = next((record.get(key) for key in ("name", "title", "label")
                      if isinstance(record.get(key), str) and record.get(key)), None)
        if title:
            fields["title"] = title
            return (_metadata_record(
                client="pi", session_id=session_id, source_path=source_path,
                source_kind=source_kind, timestamp=timestamp, fields=fields,
            ),)
        return ()
    if rtype == "custom_message":
        text = pi.custom_message_text(record.get("content"))
        if text:
            return (_record(
                client="pi", session_id=session_id, source_path=source_path,
                source_kind=source_kind, timestamp=timestamp, role="operator",
                record_type="assistant_prose", kind="synthetic", text=text,
                synthetic=True, metadata_fields=fields,
            ),)
        return ()
    if rtype == "context_edit":
        target = next((record.get(key) for key in ("targetId", "target_id", "id")
                       if isinstance(record.get(key), str) and record.get(key)), "unknown")
        disposition = (
            "remove" if "replacement" in record and record.get("replacement") is None
            else "replace" if "replacement" in record else "unspecified"
        )
        return (_record(
            client="pi", session_id=session_id, source_path=source_path,
            source_kind=source_kind, timestamp=timestamp, role="system",
            record_type="lifecycle_marker", kind="lifecycle",
            text=f"context_edit target={target} action={disposition}",
            synthetic=True, metadata_fields=fields,
            context_target=target, context_action=disposition,
        ),)
    if rtype in {"compaction", "compaction_end", "branch_summary"}:
        return (_record(
            client="pi", session_id=session_id, source_path=source_path,
            source_kind=source_kind, timestamp=timestamp, role="system",
            record_type="lifecycle_marker", kind="lifecycle",
            text=f"[{rtype.replace('_', ' ')} boundary]", synthetic=True,
            metadata_fields=fields,
        ),)
    if rtype not in {"message", "message_end"} or message is None:
        return ()
    out: list[ProjectedRecord] = []
    role = message.get("role")
    blocks = pi.blocks(message)
    if role in {"branchSummary", "compactionSummary", "custom"}:
        body = pi.block_text(blocks, "text", "text")
        if not body and role in {"branchSummary", "compactionSummary"}:
            summary = message.get("summary")
            body = summary if isinstance(summary, str) else ""
        if not body and role == "custom":
            body = pi.custom_message_text(message.get("content"))
        if body:
            out.append(_record(
                client="pi", session_id=session_id, source_path=source_path,
                source_kind=source_kind, timestamp=timestamp, role="assistant",
                record_type="assistant_prose", kind="synthetic", text=body,
                synthetic=True, metadata_fields=fields,
            ))
        return tuple(out)
    if role == "system":
        body = pi.block_text(blocks, "text", "text")
        if body:
            out.append(_record(
                client="pi", session_id=session_id, source_path=source_path,
                source_kind=source_kind, timestamp=timestamp, role="system",
                record_type="system_metadata", kind="synthetic", text=body,
                synthetic=True, metadata_fields=fields,
            ))
        return tuple(out)
    if role not in {"user", "assistant", "toolResult", "bashExecution"}:
        return ()
    for block in blocks:
        block_type = pi.block_kind(block)
        if block_type == "text":
            body = block.get("text")
            if not isinstance(body, str) or not body:
                continue
            if role == "user" and _lifecycle_command(body):
                out.append(_record(
                    client="pi", session_id=session_id, source_path=source_path,
                    source_kind=source_kind, timestamp=timestamp, role="operator",
                    record_type="lifecycle_marker", kind="lifecycle", text=body,
                    synthetic=True, metadata_fields=fields,
                ))
            elif role in {"user", "assistant"}:
                out.append(_record(
                    client="pi", session_id=session_id, source_path=source_path,
                    source_kind=source_kind, timestamp=timestamp,
                    role="operator" if role == "user" else "assistant",
                    record_type="operator_text" if role == "user" else "assistant_prose",
                    kind="conversation", text=body, metadata_fields=fields,
                ))
            elif role == "toolResult":
                out.append(_record(
                    client="pi", session_id=session_id, source_path=source_path,
                    source_kind=source_kind, timestamp=timestamp, role="tool",
                    record_type="tool_result", kind="conversation", text=body,
                    metadata_fields=fields,
                ))
            else:
                out.append(_record(
                    client="pi", session_id=session_id, source_path=source_path,
                    source_kind=source_kind, timestamp=timestamp, role="tool",
                    record_type="tool_input", kind="conversation", text=body,
                    metadata_fields=fields,
                ))
        elif block_type == "thinking" and role == "assistant":
            body = block.get("thinking")
            if isinstance(body, str) and body:
                out.append(_record(
                    client="pi", session_id=session_id, source_path=source_path,
                    source_kind=source_kind, timestamp=timestamp, role="assistant",
                    record_type="assistant_thinking", kind="conversation", text=body,
                    metadata_fields=fields,
                ))
        elif block_type == "toolCall" and role == "assistant":
            body = json.dumps({
                "name": block.get("name"), "arguments": block.get("arguments"),
            }, ensure_ascii=False, sort_keys=True)
            out.append(_record(
                client="pi", session_id=session_id, source_path=source_path,
                source_kind=source_kind, timestamp=timestamp, role="tool",
                record_type="tool_input", kind="conversation", text=body,
                metadata_fields=fields,
            ))
    return tuple(out)


def _project_opencode(
    record: dict[str, Any], *, session_id: str, source_path: Path | None,
    inherited: Mapping[str, str],
) -> tuple[ProjectedRecord, ...]:
    message = record.get("message")
    if not isinstance(message, dict):
        return ()
    role = record.get("role") or message.get("role")
    timestamp = record.get("timestamp")
    if role not in {"user", "assistant"}:
        return ()
    fields = dict(inherited)
    parts = record.get("parts")
    text_parts: list[str] = []
    tool_records: list[ProjectedRecord] = []
    for part in parts if isinstance(parts, list) else []:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text":
            text = part.get("text")
            if isinstance(text, str) and text:
                text_parts.append(text)
            continue
        if part.get("type") != "tool":
            continue
        state = part.get("state")
        state = state if isinstance(state, dict) else {}
        tool_name = part.get("tool") or part.get("name") or "unknown"
        call_id = part.get("callID") or part.get("call_id")
        call_fields = dict(fields)
        if isinstance(call_id, str) and call_id:
            call_fields["tool_call_id"] = call_id
        tool_input = state.get("input", part.get("input"))
        if tool_input is not None:
            tool_records.append(_record(
                client="opencode", session_id=session_id, source_path=source_path,
                source_kind="opencode-session", timestamp=timestamp, role="tool",
                record_type="tool_input", kind="conversation",
                text=json.dumps(
                    {"name": tool_name, "input": tool_input},
                    ensure_ascii=False, sort_keys=True,
                ), metadata_fields=_clean_fields(call_fields),
            ))
        tool_output = state.get("output", part.get("output"))
        if tool_output is not None:
            output_text = (
                tool_output if isinstance(tool_output, str)
                else json.dumps(tool_output, ensure_ascii=False, sort_keys=True)
            )
            if output_text:
                tool_records.append(_record(
                    client="opencode", session_id=session_id, source_path=source_path,
                    source_kind="opencode-session", timestamp=timestamp, role="tool",
                    record_type="tool_result", kind="conversation", text=output_text,
                    metadata_fields=_clean_fields(call_fields),
                ))
    lifecycle = [text for text in text_parts if role == "user" and _lifecycle_command(text)]
    prose = [text for text in text_parts if text not in lifecycle]
    out = list(tool_records)
    if lifecycle:
        out.append(_record(
            client="opencode", session_id=session_id, source_path=source_path,
            source_kind="opencode-session", timestamp=timestamp, role="operator",
            record_type="lifecycle_marker", kind="lifecycle",
            text="\n".join(lifecycle), synthetic=True,
            metadata_fields=_clean_fields(fields),
        ))
    if prose:
        out.append(_record(
            client="opencode", session_id=session_id, source_path=source_path,
            source_kind="opencode-session", timestamp=timestamp,
            role="operator" if role == "user" else "assistant",
            record_type="operator_text" if role == "user" else "assistant_prose",
            kind="conversation", text="\n".join(prose),
            metadata_fields=_clean_fields(fields),
        ))
    return tuple(out)


def project_jsonl_record(
    client: str,
    record: dict[str, Any],
    *,
    source_path: str | Path | None = None,
    session_id: str = "",
    parent_session_id: str | None = None,
    subagent_id: str | None = None,
    cwd: str | None = None,
    pi_source_kind: str | None = None,
) -> tuple[ProjectedRecord, ...]:
    """Project one raw JSONL record according to a registered client schema."""
    path = Path(source_path) if source_path is not None else None
    if client == "claude":
        inherited = _base_fields(
            session_id=session_id, source_path=path,
            source_kind="claude-transcript", cwd=cwd,
            parent_session_id=parent_session_id, subagent_id=subagent_id,
        )
        return _project_claude(record, session_id=session_id, source_path=path, inherited=inherited)
    if client == "codex":
        inherited = _base_fields(
            session_id=session_id, source_path=path,
            source_kind="codex-rollout", cwd=cwd,
            parent_session_id=parent_session_id, subagent_id=subagent_id,
        )
        return _project_codex(record, session_id=session_id, source_path=path, inherited=inherited)
    if client == "pi":
        inherited = _base_fields(
            session_id=session_id, source_path=path,
            source_kind="pi-stored-session", cwd=cwd,
            parent_session_id=parent_session_id, subagent_id=subagent_id,
        )
        return _project_pi(
            record, session_id=session_id, source_path=path, inherited=inherited,
            source_kind_override=pi_source_kind,
        )
    if client == "reasonix":
        inherited = _base_fields(
            session_id=session_id, source_path=path,
            source_kind="reasonix-transcript", cwd=cwd,
            parent_session_id=parent_session_id, subagent_id=subagent_id,
        )
        role = record.get("role")
        if role not in {"user", "assistant"}:
            return ()
        content = record.get("content")
        out: list[ProjectedRecord] = []
        if isinstance(content, str) and content:
            out.append(_record(
                client="reasonix", session_id=session_id, source_path=path,
                source_kind="reasonix-transcript", timestamp=None,
                role="operator" if role == "user" else "assistant",
                record_type="operator_text" if role == "user" else "assistant_prose",
                kind="conversation", text=content,
                metadata_fields=inherited,
            ))
        reasoning = record.get("reasoning_content")
        if role == "assistant" and isinstance(reasoning, str) and reasoning:
            out.append(_record(
                client="reasonix", session_id=session_id, source_path=path,
                source_kind="reasonix-transcript", timestamp=None,
                role="assistant", record_type="assistant_thinking",
                kind="conversation", text=reasoning,
                metadata_fields=inherited,
            ))
        return tuple(out)
    if client == "opencode":
        inherited = _base_fields(
            session_id=session_id, source_path=path,
            source_kind="opencode-session", cwd=cwd,
            parent_session_id=parent_session_id, subagent_id=subagent_id,
        )
        return _project_opencode(record, session_id=session_id, source_path=path, inherited=inherited)
    raise ValueError(f"no session record projection for {client!r}")


def project_controller_run_record(
    record: dict[str, Any], *, source_path: str | Path, run_id: str,
    parent_session_id: str | None = None,
) -> tuple[ProjectedRecord, ...]:
    """Project a declared Codex or OpenCode controller run event.

    Controller run files are adjacent to a parent transcript and use either
    Codex's JSON event schema or OpenCode's ``--format json`` event schema.
    Only source-declared prose, tool arguments, and tool output are exposed.
    """
    path = Path(source_path)
    common = {
        "source_path": path, "session_id": run_id,
        "parent_session_id": parent_session_id,
    }
    event_type = record.get("type")
    projected = project_jsonl_record("codex", record, **common)
    if not projected:
        projected = project_jsonl_record("pi", record, **common)
    if projected:
        return tuple(_retag_controller(item) for item in projected)

    if event_type == "item.completed":
        item = record.get("item") if isinstance(record.get("item"), dict) else {}
        item_type = item.get("type")
        item_text = item.get("text")
        if not isinstance(item_text, str):
            item_text = item.get("content")
            if isinstance(item_text, list):
                item_text = "\n".join(
                    part["text"] for part in item_text
                    if isinstance(part, dict) and isinstance(part.get("text"), str)
                )
        if item_type == "agent_message" and isinstance(item_text, str) and item_text:
            return (_record(
                client="controller", session_id=run_id, source_path=path,
                source_kind="controller-run-log", timestamp=None, role="assistant",
                record_type="assistant_prose", kind="conversation", text=item_text,
                metadata_fields=_base_fields(
                    session_id=run_id, source_path=path,
                    source_kind="controller-run-log", parent_session_id=parent_session_id,
                ),
            ),)
        if item_type == "reasoning" and isinstance(item_text, str) and item_text:
            return (_record(
                client="controller", session_id=run_id, source_path=path,
                source_kind="controller-run-log", timestamp=None, role="assistant",
                record_type="assistant_thinking", kind="conversation", text=item_text,
                metadata_fields=_base_fields(
                    session_id=run_id, source_path=path,
                    source_kind="controller-run-log", parent_session_id=parent_session_id,
                ),
            ),)
        if item_type == "command_execution":
            command = item.get("command")
            if isinstance(command, str) and command:
                return (_record(
                    client="controller", session_id=run_id, source_path=path,
                    source_kind="controller-run-log", timestamp=None, role="tool",
                    record_type="tool_input", kind="conversation", text=command,
                    metadata_fields=_base_fields(
                        session_id=run_id, source_path=path,
                        source_kind="controller-run-log", parent_session_id=parent_session_id,
                    ),
                ),)

    part = record.get("part") if isinstance(record.get("part"), dict) else {}
    timestamp = record.get("timestamp")
    text = record.get("text")
    if not isinstance(text, str):
        text = part.get("text")
    if event_type == "text" and isinstance(text, str) and text:
        return (_record(
            client="controller", session_id=run_id, source_path=path,
            source_kind="controller-run-log", timestamp=timestamp,
            role="assistant", record_type="assistant_prose", kind="conversation",
            text=text, metadata_fields=_base_fields(
                session_id=run_id, source_path=path,
                source_kind="controller-run-log", parent_session_id=parent_session_id,
            ),
        ),)
    if event_type in {"tool_use", "tool_call"}:
        payload = record.get("tool") if isinstance(record.get("tool"), dict) else part
        name = payload.get("name") or record.get("name")
        arguments = payload.get("input", payload.get("args", record.get("input")))
        if isinstance(name, str):
            return (_record(
                client="controller", session_id=run_id, source_path=path,
                source_kind="controller-run-log", timestamp=timestamp, role="tool",
                record_type="tool_input", kind="conversation",
                text=json.dumps({"name": name, "arguments": arguments},
                                ensure_ascii=False, sort_keys=True),
                metadata_fields=_base_fields(
                    session_id=run_id, source_path=path,
                    source_kind="controller-run-log", parent_session_id=parent_session_id,
                ),
            ),)
    if event_type in {"tool_result", "tool_output"} and isinstance(text, str) and text:
        return (_record(
            client="controller", session_id=run_id, source_path=path,
            source_kind="controller-run-log", timestamp=timestamp, role="tool",
            record_type="tool_result", kind="conversation", text=text,
            metadata_fields=_base_fields(
                session_id=run_id, source_path=path,
                source_kind="controller-run-log", parent_session_id=parent_session_id,
            ),
        ),)
    return ()


def _retag_controller(record: ProjectedRecord) -> ProjectedRecord:
    fields = dict(record.metadata_fields or {})
    fields["source_kind"] = "controller-run-log"
    return ProjectedRecord(
        client="controller", session_id=record.session_id,
        source_path=record.source_path, source_kind="controller-run-log",
        timestamp=record.timestamp, role=record.role,
        record_type=record.record_type, kind=record.kind, text=record.text,
        synthetic=record.synthetic, metadata_fields=fields,
    )


def project_persisted_text(
    text: str, *, source_path: str | Path, line: int,
) -> ProjectedRecord:
    """Project one explicit text/document line without interpreting markup."""
    path = Path(source_path)
    return _record(
        client="extra", session_id=str(path), source_path=path,
        source_kind="extra-text", timestamp=None, role="document",
        record_type="persisted_document", kind="conversation", text=text,
        metadata_fields={"source_kind": "extra-text", "source_path": str(path),
                         "session_id": str(path), "record_type": "persisted_document",
                         "role": "document"},
    )


def project_metadata_record(
    *, client: str, session_id: str, source_path: str | Path,
    source_kind: str, fields: Mapping[str, Any], timestamp: Any = None,
    record_type: str = "client_metadata",
) -> ProjectedRecord:
    """Project a source-declared metadata row with the same closed field set."""
    return _metadata_record(
        client=client, session_id=session_id, source_path=Path(source_path),
        source_kind=source_kind, timestamp=timestamp, fields=fields,
        record_type=record_type,
    )
