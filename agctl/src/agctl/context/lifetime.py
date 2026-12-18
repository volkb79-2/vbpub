"""Group canonical context events into resume-to-yield lifetimes.

A **lifetime** is the analysable unit the decision record names (decision
§4g, `docs/design/agctl/DECISION-2026-12-PRODUCT-SHAPE.md`): "the span from a
resume (initial or successor) through productive work to a self-yield, a
self-compaction or a session end. Every ``AGCTL_STATE`` marker is a boundary
INSIDE a lifetime; the pair ``ready -> preparing_handoff`` delimits the
productive part."

So exactly three canonical markers END a lifetime, and they are the vocabulary's
own names for those three enders:

* ``handoff_complete`` -- a completed self-yield. ``preparing_handoff`` begins
  that yield and stays INSIDE the lifetime it ends, which is why it is not an
  ender too: closing on both would report the handoff request as a lifetime of
  its own.
* ``in_place_compaction`` -- a self-compaction reset.
* ``session_end`` -- a session end.

A lifetime is measured by its REQUESTS; markers carry no token counts, so an
interval opens at the chain's first request (or its first request after the
previous end) and closes at the next ender. A marker that follows an end without
a request between them closes nothing and opens nothing (a ``handoff_complete``
followed by ``session_end`` is one lifetime, not one plus an empty one), and an
interval still open at the end of the input is reported with ``closed: false``
instead of being dropped: a truncated transcript is a fact about the sample.

``is_sidechain`` scopes the lifetime. Chains are keyed by
``(session_id, is_sidechain)``, so a subagent's interval is reported separately
from its parent's and never pooled with it, even when both arrive in one file
(the pre-subagent-file Claude shape, where sidechain entries are interleaved
inline). An interval is never pooled across chains, and the token classes are
therefore per chain.

The grouping key is ``(role, model, effort, blocks, task class)``. ``role`` and
``model`` come from that CHAIN's own ``session_start``; every other component is
reported as the literal ``unknown`` with its reason in ``derivation``, because
the canonical event surface carries none of them and this verb does not invent a
value it cannot derive (the reasons name what is measured and what is missing).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from .live import MARKERS
from .transcript import iter_records

LIFETIME_ENDERS = ("handoff_complete", "in_place_compaction", "session_end")

GROUP_FIELDS = ("role", "model", "effort", "blocks", "task_class")

GROUP_UNKNOWN = "unknown"

TOKEN_FIELDS = ("fresh_input", "cache_read", "cache_write", "output")

DERIVATION = {
    "role": "this chain's own session_start; `unknown` when the chain has none of its own "
    "(sidechain traffic interleaved into a main-chain transcript has none)",
    "model": "this chain's own session_start, by the same rule as role",
    "effort": "unavailable: canonical events carry no effort field. Claude records `effort`/"
    "`perTurnEffort` beside an assistant response and Pi records `message.thinkingLevel`, "
    "but neither adapter emits it, so this verb cannot derive it",
    "blocks": "unavailable: neither harness records which instruction block or template "
    "produced the session",
    "task_class": "unavailable: no adapter records a task class; a caller must supply it "
    "out of band",
    "tool_calls": "summed from each request's `tool_calls`; the literal `unknown` when a "
    "request omits it",
}


def load_events(path: str | Path) -> list[dict[str, Any]]:
    """Read canonical event JSONL with the shared line-anchored parser."""

    source_path = Path(path).expanduser()
    return [event for _, event in iter_records(source_path)]


def _sidechain_flag(event: dict[str, Any], seq: int, session_id: str) -> bool:
    """Read the one field a lifetime cannot be scoped without."""

    if "is_sidechain" not in event:
        raise ValueError(
            f"session {session_id!r} seq {seq}: no is_sidechain; a lifetime cannot be scoped without it"
        )
    value = event["is_sidechain"]
    if type(value) is not bool:
        raise ValueError(f"session {session_id!r} seq {seq}: is_sidechain must be a boolean")
    return value


def _seq(event: dict[str, Any], session_id: str) -> int:
    value = event.get("seq")
    if type(value) is not int or value < 0:
        raise ValueError(f"session {session_id!r}: seq must be a non-negative integer")
    return value


def _counts(event: dict[str, Any]) -> dict[str, int]:
    """Read the four token classes of one request."""

    session_id, seq = event["session_id"], event["seq"]
    result: dict[str, int] = {}
    for field in TOKEN_FIELDS:
        value = event.get(field)
        if type(value) is not int or value < 0:
            raise ValueError(
                f"session {session_id!r} seq {seq}: request requires a non-negative integer {field}"
            )
        result[field] = value
    return result


def _tool_count(event: dict[str, Any]) -> int | None:
    """A request's tool-call count, or None when the event does not state it."""

    if "tool_calls" not in event:
        return None
    value = event["tool_calls"]
    session_id, seq = event["session_id"], event["seq"]
    if type(value) is not int or value < 0:
        raise ValueError(
            f"session {session_id!r} seq {seq}: request tool_calls must be a non-negative integer"
        )
    return value


def _group_value(value: Any, field: str, session_id: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"session {session_id!r}: session_start requires a non-empty {field}")
    return value.strip()


def _open_interval(session_id: str, sidechain: bool, seq: int) -> dict[str, Any]:
    row: dict[str, Any] = {
        "session_id": session_id,
        "is_sidechain": sidechain,
        "start_seq": seq,
        "last_seq": seq,
        "closed": False,
        "closed_by": None,
        "requests": 0,
        "tool_calls": 0,
    }
    row.update({field: 0 for field in TOKEN_FIELDS})
    row["_tool_calls_unknown"] = False
    return row


def _add_request(row: dict[str, Any], event: dict[str, Any]) -> None:
    for field, value in _counts(event).items():
        row[field] += value
    tool_calls = _tool_count(event)
    if tool_calls is None:
        row["_tool_calls_unknown"] = True
    else:
        row["tool_calls"] += tool_calls
    row["requests"] += 1
    row["last_seq"] = event["seq"]


def _chains(events: Iterable[dict[str, Any]]) -> dict[tuple[str, bool], list[dict[str, Any]]]:
    """Partition events by ``(session_id, is_sidechain)``, refusing an unscopable event."""

    chains: dict[tuple[str, bool], list[dict[str, Any]]] = {}
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("event must be an object")
        session_id = event.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id required")
        seq = _seq(event, session_id)
        sidechain = _sidechain_flag(event, seq, session_id)
        chains.setdefault((session_id, sidechain), []).append(event)
    return chains


def group_lifetimes(events: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Group canonical events into per-chain resume-to-yield intervals."""

    chains = _chains(events)
    intervals: list[dict[str, Any]] = []
    for (session_id, sidechain), chain in chains.items():
        chain.sort(key=lambda event: event["seq"])
        seen: set[int] = set()
        role = model = None
        current: dict[str, Any] | None = None
        chain_intervals: list[dict[str, Any]] = []
        for event in chain:
            seq = event["seq"]
            if seq in seen:
                raise ValueError(f"session {session_id!r}: duplicate seq {seq}")
            seen.add(seq)
            kind = event.get("type")
            if kind == "session_start":
                if role is not None:
                    raise ValueError(f"session {session_id!r}: duplicate session_start")
                role = _group_value(event.get("role"), "role", session_id)
                model = _group_value(event.get("model"), "model", session_id)
                continue
            if kind == "marker":
                tag = event.get("tag")
                if tag not in MARKERS:
                    raise ValueError(f"session {session_id!r} seq {seq}: unknown marker tag {tag!r}")
                if tag in LIFETIME_ENDERS and current is not None:
                    current["closed"] = True
                    current["closed_by"] = tag
                    current["last_seq"] = seq
                    current = None
                continue
            if kind != "request":
                raise ValueError(f"session {session_id!r} seq {seq}: unknown event type {kind!r}")
            if current is None:
                current = _open_interval(session_id, sidechain, seq)
                chain_intervals.append(current)
            _add_request(current, event)
        group = {
            "role": role if role is not None else GROUP_UNKNOWN,
            "model": model if model is not None else GROUP_UNKNOWN,
            "effort": GROUP_UNKNOWN,
            "blocks": GROUP_UNKNOWN,
            "task_class": GROUP_UNKNOWN,
        }
        for row in chain_intervals:
            if row["_tool_calls_unknown"]:
                row["tool_calls"] = GROUP_UNKNOWN
            del row["_tool_calls_unknown"]
            row["group"] = dict(group)
        intervals.extend(chain_intervals)
    return {"schema": "context-lifetime/1", "intervals": intervals, "derivation": dict(DERIVATION)}


def render_lifetimes(payload: Any) -> str:
    """Render one line per interval: identity, work, and the grouping key."""

    lines: list[str] = []
    for index, row in enumerate(payload["intervals"], 1):
        group = row["group"]
        state = f"closed by {row['closed_by']}" if row["closed"] else "open"
        key = " ".join(f"{field}={group[field]}" for field in GROUP_FIELDS)
        lines.append(
            f"{row['session_id']} sidechain={'yes' if row['is_sidechain'] else 'no'}: "
            f"interval {index} seq {row['start_seq']}-{row['last_seq']} {state}; "
            f"{row['requests']} requests, tool_calls {row['tool_calls']}; "
            f"fresh {row['fresh_input']:,} cache_read {row['cache_read']:,} "
            f"cache_write {row['cache_write']:,} output {row['output']:,}; {key}"
        )
    return "\n".join(lines) if lines else "no interval (no request in the input)"
