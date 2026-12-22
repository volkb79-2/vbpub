"""Read Claude Code JSONL as canonical context observer events.

Claude records compaction measurements as additive metadata, not as ordinary
usage requests. The adapter exposes those numbers separately through
:func:`read_claude_compactions` and emits the existing ``in_place_compaction``
marker in the event stream. That tag deliberately invalidates the Observer's
current generation for cross-session matching: a compacted history is not a
fresh comparable sample, and ``session_end`` would assert a different fact.

Claude writes **one assistant line per content block** of one API response, and
repeats that response's whole ``usage`` on each line, so the response key
(``message.id``) is the request key here. A real Claude session's first request
is **warm** (a cached system prompt reused across sessions, measured
``input 2 / cache_read 26,577 / cache_creation 27,094``), which is not the
Observer's cold-successor shape, and that invariant (``not rows and cache_read``)
refuses it whole; callers therefore observe a segment that starts at a
caller-chosen start point, and the boundary semantics stay theirs. A transcript
whose FIRST real request is cold (``cache_read`` 0) reads whole with no start
point at all -- measured 2026-12-17: 29 of 65 warm, 22 cold (AGC-58).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Iterator

from .transcript import fail, iter_records, marker_tag

_COMPACTION_COUNTS = (
    ("preTokens", "pre_tokens"),
    ("postTokens", "post_tokens"),
    ("durationMs", "duration_ms"),
)

# Claude's API-error and empty placeholders carry this model name. They are not
# a model identity: their usage is all zero and 17% are not flagged
# ``isApiErrorMessage`` (measured 2026-12-17: 17 of 98 such rows across 65 real
# session files -- AGC-58 corrected the old "about half"), and 6 of those 65
# files begin with one.
_SYNTHETIC_MODEL = "<synthetic>"

_ZERO_COUNTS = (0, 0, 0, 0)


def _check_session_id(
    path: Path, line_number: int, entry: dict[str, Any], found: str | None
) -> str | None:
    """Validate and accumulate the one session id; every entry carries it."""

    if "sessionId" not in entry:
        return found
    value = entry["sessionId"]
    if not isinstance(value, str) or not value.strip():
        raise fail(path, line_number, "sessionId must be a non-empty string")
    if found is None:
        return value
    if value != found:
        raise fail(path, line_number, f"mixed session ids {found!r} and {value!r}")
    return found


def _sidechain(path: Path, line_number: int, entry: dict[str, Any]) -> bool:
    """Read the entry's own ``isSidechain`` flag; an absent key is the main chain.

    MEASURED 2026-12-17 (keys only, no content): Claude records this boolean on
    message-bearing entries of ONE session tree. A main transcript carries
    ``false`` on its ``user``/``assistant``/``system``/``attachment`` entries and
    no such key on its filler entries (``file-history-snapshot``, ``mode``,
    ``api-request``, ...); a subagent transcript (``<sessionId>/subagents/
    agent-*.jsonl``) carries ``true`` on those same four types. So absence means
    "this entry is not sidechain traffic", which is the only reading the file
    supports, and a value that is not a boolean is refused rather than read as
    truthy.
    """

    if "isSidechain" not in entry:
        return False
    value = entry["isSidechain"]
    if type(value) is not bool:
        raise fail(path, line_number, "isSidechain must be a boolean")
    return value


def _tool_calls(message: Any) -> int:
    """Count this response's ``tool_use`` blocks across its content-block lines.

    Claude writes one line per content block, so one response's tool calls are
    spread over that ``message.id`` group's lines: measured 2026-12-17 at 1 to 11
    ``tool_use`` blocks per response (5,073 tool-bearing responses in a sample
    transcript, 4,155 of them single-call).
    """

    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return 0
    return sum(
        1 for block in content if isinstance(block, dict) and block.get("type") == "tool_use"
    )


def _count(path: Path, line_number: int, usage: dict[str, Any], key: str, *, optional: bool = False) -> int:
    if optional and key not in usage:
        return 0
    value = usage.get(key)
    if type(value) is not int or value < 0:
        raise fail(path, line_number, f"assistant usage requires a non-negative integer {key}")
    return value


def _assistant_counts(
    path: Path, line_number: int, message: Any
) -> tuple[int, int, int, int]:
    usage = message.get("usage") if isinstance(message, dict) else None
    if not isinstance(usage, dict):
        raise fail(path, line_number, "assistant entry requires usage")
    return (
        _count(path, line_number, usage, "input_tokens"),
        _count(path, line_number, usage, "cache_read_input_tokens", optional=True),
        _count(path, line_number, usage, "cache_creation_input_tokens", optional=True),
        _count(path, line_number, usage, "output_tokens"),
    )


def _is_placeholder(entry: dict[str, Any], message: Any) -> bool:
    """True for an API-error or ``<synthetic>`` entry, before any model assertion."""

    return entry.get("isApiErrorMessage") is True or (
        isinstance(message, dict) and message.get("model") == _SYNTHETIC_MODEL
    )


def _group_key(message: Any, line_number: int) -> str:
    """The response key: ``message.id`` when the entry carries one.

    One response is written as one line per content block with the whole usage
    repeated, so a per-line key counts a two-to-nine block response two to nine
    times (measured 18,074 assistant lines vs 8,860 distinct ids, 2.04x). The
    line number is a fallback ONLY for an entry that carries no id, where the
    group is that single line and the per-line reading is unchanged.
    """

    message_id = message.get("id") if isinstance(message, dict) else None
    if isinstance(message_id, str) and message_id:
        return f"id:{message_id}"
    return f"line:{line_number}"


def _group_request(
    members: list[tuple[int, tuple[int, int, int, int], int, bool]],
) -> tuple[int, tuple[int, int, int, int]] | None:
    """Choose the one usage the group's response carries, or None when it did no work.

    The RULE is "the first member with non-zero ``input_tokens``", and it is
    indifferent to WHICH member carries the counts. What the corpus actually
    holds is the ZERO-FIRST shape: the FIRST line is all-zero and a LATER block
    (``tool_use``, typically last) carries the usage -- measured 2026-12-17 at
    14256 of 88091 multi-member groups, against 0 carrying the older "first line
    counts, later lines zero" note this docstring used to assert (AGC-58). A
    group of one member is taken as it is, because its counts may be zero in the
    input class while carrying cache or output work. A group whose every member
    is zero usage did no work and becomes no request at all.
    """

    if all(counts == _ZERO_COUNTS for _, counts, _, _ in members):
        return None
    for line_number, counts, _, _ in members:
        if counts[0] > 0:
            return line_number, counts
    return members[0][0], members[0][1]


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
                marker_tag(path, line_number, marker_line)
                raise fail(path, line_number, "AGCTL_STATE marker appears outside user text")


def _user_text(path: Path, line_number: int, content: Any) -> list[str]:
    if isinstance(content, str):
        return [content]
    if not isinstance(content, list):
        raise fail(path, line_number, "user message content must be text or content blocks")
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
            raise fail(path, line_number, "user text block requires string text")
        result.append(text)
    return result


def _compaction(path: Path, line_number: int, entry: dict[str, Any]) -> dict[str, Any] | None:
    if entry.get("type") != "system" or "compactMetadata" not in entry:
        return None
    metadata = entry["compactMetadata"]
    if not isinstance(metadata, dict):
        raise fail(path, line_number, "compactMetadata must be an object")
    normalized: dict[str, Any] = {"trigger": metadata.get("trigger")}
    for source_key, output_key in _COMPACTION_COUNTS:
        value = metadata.get(source_key)
        if type(value) is not int or value < 0:
            raise fail(
                path,
                line_number,
                f"compactMetadata requires a non-negative integer {source_key}",
            )
        normalized[output_key] = value
    return normalized


def _compaction_records(
    path: Path, records: Iterable[tuple[int, dict[str, Any]]]
) -> list[tuple[int, dict[str, Any]]]:
    result = []
    for line_number, entry in records:
        measurement = _compaction(path, line_number, entry)
        if measurement is not None:
            result.append((line_number, measurement))
    return result


def read_claude_compactions(path: str | Path) -> list[dict[str, Any]]:
    """Return measured compaction trigger, token counts, and duration."""

    source_path = Path(path).expanduser()
    return [
        measurement
        for _, measurement in _compaction_records(source_path, iter_records(source_path))
    ]


def _start_point(source_path: Path, start_point: Any) -> tuple[str | None, int | None]:
    """Split a start point into an entry uuid or a 1-based line number."""

    if start_point is None:
        return None, None
    if type(start_point) is int:
        if start_point < 1:
            raise ValueError(f"{source_path}: start point line must be at least 1")
        return None, start_point
    if isinstance(start_point, str) and start_point.strip():
        return start_point, None
    raise ValueError(
        f"{source_path}: start point must be a 1-based line number or a non-empty entry uuid"
    )


def _observes(
    entry: dict[str, Any],
    line_number: int,
    start_uuid: str | None,
    start_line: int | None,
    started: bool,
) -> bool:
    """Advance the segment start once, then stay inside the observed segment."""

    if started:
        return True
    if start_uuid is not None:
        return entry.get("uuid") == start_uuid
    return line_number >= start_line


def read_claude_session_events(
    path: str | Path,
    role: str | None,
    session_id: str | None = None,
    start_point: int | str | None = None,
) -> list[dict[str, Any]]:
    """Return canonical observer events from one Claude Code session transcript.

    Claude's session role is not the agctl role, so callers must supply it.
    One request is emitted per ``message.id`` group, at the group's first line.
    The first assistant entry with usage selects the model; a later model switch
    inside the observed segment is refused because normalized observer sessions
    have one model identity. ``<synthetic>`` and API-error placeholders are
    skipped before that assertion and never become requests.

    ``start_point`` is a 1-based transcript line number or an entry ``uuid``.
    Only the segment from that entry onward is observed: a real transcript
    begins mid-life with a warm cached prefix, so without a start point the
    downstream cold-successor invariant refuses and says why.
    """

    source_path = Path(path).expanduser()
    if not isinstance(role, str) or not role.strip():
        raise ValueError(f"{source_path}: --role requires a non-empty role")
    role = role.strip()
    start_uuid, start_line = _start_point(source_path, start_point)

    # Pass one validates and indexes. Only per-response group membership (line
    # numbers and four counts) survives, so a 291 MB transcript stays flat
    # instead of materialising every entry, and a refusal is still line-anchored.
    transcript_id: str | None = None
    model: str | None = None
    groups: dict[str, list[tuple[int, tuple[int, int, int, int], int, bool]]] = {}
    compactions: dict[int, dict[str, Any]] = {}
    segment_sidechain: bool | None = None
    started = start_uuid is None and start_line is None
    for line_number, entry in iter_records(source_path):
        transcript_id = _check_session_id(source_path, line_number, entry, transcript_id)
        started = _observes(entry, line_number, start_uuid, start_line, started)
        if not started:
            continue
        sidechain = _sidechain(source_path, line_number, entry)
        if segment_sidechain is None and "isSidechain" in entry:
            segment_sidechain = sidechain
        message = entry.get("message")
        if entry.get("type") == "assistant":
            if _is_placeholder(entry, message):
                continue
            counts = _assistant_counts(source_path, line_number, message)
            message_model = message.get("model")
            if model is None:
                if not isinstance(message_model, str) or not message_model.strip():
                    raise fail(
                        source_path,
                        line_number,
                        "first assistant request requires a non-empty model",
                    )
                model = message_model
            elif message_model is not None:
                if not isinstance(message_model, str) or not message_model.strip():
                    raise fail(
                        source_path, line_number, "message.model must be a non-empty string"
                    )
                if message_model != model:
                    raise fail(
                        source_path,
                        line_number,
                        "message.model differs from the session model; normalized sessions have one model",
                    )
            key = _group_key(message, line_number)
            members = groups.setdefault(key, [])
            if members and members[0][3] != sidechain:
                raise fail(
                    source_path,
                    line_number,
                    f"response {key} mixes sidechain and main-chain lines",
                )
            members.append((line_number, counts, _tool_calls(message), sidechain))
        measurement = _compaction(source_path, line_number, entry)
        if measurement is not None:
            compactions[line_number] = measurement
    if transcript_id is None:
        raise fail(source_path, 1, "no session id found")
    if session_id is not None and session_id != transcript_id:
        raise ValueError(f"{source_path}: session id is {transcript_id!r}, not {session_id!r}")
    if not started:
        raise fail(source_path, 1, f"start point {start_point!r} matches no entry in the transcript")
    if model is None:
        raise fail(
            source_path,
            start_line or 1,
            "no assistant request to select the session model",
        )

    requests: dict[int, tuple[tuple[int, int, int, int], int, bool]] = {}
    for members in groups.values():
        selected = _group_request(members)
        if selected is not None:
            # The row sits at the group's FIRST line, so an interleaved marker
            # keeps a stable order against one response written as many lines.
            requests[members[0][0]] = (
                selected[1],
                sum(tool_calls for _, _, tool_calls, _ in members),
                members[0][3],
            )

    # Pass two emits. It repeats the start-point rule and nothing else, so the
    # validated facts above are the only state carried across the two streams.
    # ``session_start`` carries the segment's own chain: the first entry that
    # states a flag decides it, and a segment that states none (a filler-only
    # start point) is read as the main chain.
    events: list[dict[str, Any]] = [
        {
            "session_id": transcript_id,
            "seq": 0,
            "type": "session_start",
            "role": role,
            "model": model,
            "is_sidechain": segment_sidechain is True,
        }
    ]
    seq = 1
    started = start_uuid is None and start_line is None
    for line_number, entry in iter_records(source_path):
        started = _observes(entry, line_number, start_uuid, start_line, started)
        if not started:
            continue
        entry_type = entry.get("type")
        message = entry.get("message")
        sidechain = _sidechain(source_path, line_number, entry)
        if entry_type in ("attachment", "system"):
            _refuse_marker_outside_user(source_path, line_number, entry)
        elif isinstance(message, dict) and message.get("role") == "user":
            for block in _user_text(source_path, line_number, message.get("content")):
                for marker_line in block.splitlines():
                    tag = marker_tag(source_path, line_number, marker_line)
                    if tag is not None:
                        events.append(
                            {
                                "session_id": transcript_id,
                                "seq": seq,
                                "type": "marker",
                                "tag": tag,
                                "is_sidechain": sidechain,
                            }
                        )
                        seq += 1
        if entry_type == "assistant":
            if isinstance(message, dict) and isinstance(message.get("content"), list):
                for block in message["content"]:
                    if isinstance(block, dict) and block.get("type") in ("thinking", "tool_result"):
                        _refuse_marker_outside_user(source_path, line_number, block)
            request = requests.get(line_number)
            if request is not None:
                counts, tool_calls, request_sidechain = request
                fresh, cache_read, cache_write, output = counts
                events.append(
                    {
                        "session_id": transcript_id,
                        "seq": seq,
                        "type": "request",
                        "fresh_input": fresh,
                        "cache_read": cache_read,
                        "cache_write": cache_write,
                        "output": output,
                        "prompt_tokens": fresh + cache_read + cache_write,
                        "tool_calls": tool_calls,
                        "is_sidechain": request_sidechain,
                    }
                )
                seq += 1
        if line_number in compactions:
            events.append(
                {
                    "session_id": transcript_id,
                    "seq": seq,
                    "type": "marker",
                    "tag": "in_place_compaction",
                    "is_sidechain": sidechain,
                }
            )
            seq += 1
    return events
