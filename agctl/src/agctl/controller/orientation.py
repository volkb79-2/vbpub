"""One builder for the next action, growth note and bounded orientation (review step 6).

Companion to :mod:`agctl.controller.context_policy`: the policy engine decides *what* the
pressure state is, this module renders the *words* and keeps the orientation surface bounded:

* :func:`growth_note` — the free context marker every note carries, worded exactly as
  ``scripts/controller/hooks/ctx-hooks.py``'s legacy ``growth_marker`` so the hook can delegate;
* :func:`next_action` — the one imperative line for a decision from the engine, for every
  ladder (``controller``, ``worker``); the spawned ``agent`` ladder is marker-only and never
  gets a forced yield (:func:`spawned_advice` carries the forward-handoff path of DESIGN §11);
* :func:`bound` / :func:`build_orientation` — the bounded orientation block (growth, next
  action, pending work, extra lanes) in one fixed order, truncated only at the tail with a
  marker; the NEXT ACTION line is rendered through :mod:`agctl.controller.templates`, so the
  packaged prompt blocks and this builder share one wording;
* :class:`PendingWork` / :class:`Delivery` / :class:`Orientation` — jobs, wake-ups and monitors
  that MUST survive a supported compaction, and an orientation delivered **exactly once** per
  ``(session_id, event_id)`` (re-emitted by :meth:`Orientation.on_compaction` with the
  compaction header as a NEW event);
* :func:`orientation_cost` — attribution of a planned orientation ledger to its sources,
  reusing :func:`agctl.context.model.orientation_cost_for_steps` (the 74.2k-before-first-tool
  figure of ``RESEARCH-2026-12-26-resume-context-economics.md`` is the first orientation row).
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from .. import context
from . import templates

TRUNCATED_MARKER = " …[truncated]"
IN_FLIGHT_HEADER = "IN-FLIGHT (survives compaction):\n"
COMPACTED_PREFIX = "[orientation] Context was compacted; re-emitting pending work."
FORWARD_HANDOFF_PATH = (
    "The forward-oriented report carries only what a successor would NOT otherwise have: "
    "exact next actions, traps already hit, open files and worktrees, test commands, "
    "in-flight identifiers, and the operator turns received."
)
# The sentence every pressure note for a role carries (AGENTS.md "Context pressure ladder");
# identical to ctx-hooks.py's WEIGH (a test holds the two equal).
WEIGH = (
    "Weigh the REMAINING EFFORT (how many units are left, and whether they fit), what already lives in tools and files "
    "(commits, state files, logs, gate output) versus only in this conversation's prose, and how well the work would "
    "resume from a prose readback alone."
)

_NEXT_ACTIONS: dict[str, dict[str, str]] = {
    "controller": {
        "inform": "finish the current unit of work, record its outcome in the state files, then plan a voluntary "
        "stop for compaction at the next semantic boundary",
        "urge": "at the next semantic boundary STOP voluntarily: draft the handover, sync the plan and hand it to "
        "`ctl compact --self` in ONE call",
        "forced": "FORCED YIELD: write the handover and hand it to `ctl compact --self` in ONE call, then end the turn",
    },
    "worker": {
        "soft": "finish the current subtask at the next subtask boundary and yield",
        "forced": "FORCED YIELD: finish only the edit in progress, write the priming brief, then stop with YIELD",
        "blocked": "this run must yield now: write the priming brief, then stop with the YIELD line",
    },
}


def growth_note(fill: int, previous: int | None, calls: int, target: int, label: str) -> str:
    """The free context marker: size, growth since the last marker and the extrapolated number of
    tool calls left to ``target`` (named ``label``) — the same wording as ``ctx-hooks.py``
    ``growth_marker``, so the legacy hook delegates here instead of keeping a second copy."""

    if isinstance(fill, bool) or not isinstance(fill, int) or fill < 0:
        raise ValueError("fill must be a non-negative integer")
    if previous is not None and (
        isinstance(previous, bool) or not isinstance(previous, int) or previous < 0
    ):
        raise ValueError("previous must be a non-negative integer or None")
    if isinstance(calls, bool) or not isinstance(calls, int) or calls < 0:
        raise ValueError("calls must be a non-negative integer")
    if isinstance(target, bool) or not isinstance(target, int) or target <= 0:
        raise ValueError("target must be a positive integer")
    if not isinstance(label, str) or not label:
        raise ValueError("label must be a non-empty string")
    k = fill // 1000
    if not previous:
        return f"[ctx {k}k]"
    per_call = (fill - previous) / calls if calls else 0
    text = f"[ctx {k}k | +{(fill - previous) // 1000}k over {calls} tool calls since the last marker"
    if per_call > 0 and fill < target:
        text += (
            f" (~{int(per_call)} tokens/call) | ~{int((target - fill) / per_call)} "
            f"calls to the {target // 1000}k {label} at this rate"
        )
    return text + "]"


def next_action(decision: Mapping[str, Any]) -> str | None:
    """The one imperative next action for an engine decision, or None when it is only a marker.

    The ``agent`` ladder is marker-only: it never gets a forced yield (DESIGN §11); its advice
    lives in :func:`spawned_advice`."""

    if not isinstance(decision, Mapping):
        raise ValueError("decision must be a mapping")
    ladder = decision.get("ladder")
    if ladder == "agent":
        return None
    table = _NEXT_ACTIONS.get(ladder)
    if table is None:
        raise ValueError(f"unknown ladder {ladder!r}")
    return table.get(decision.get("urgency"))


def _require_name(kind: str, value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{kind} must be a non-empty string")
    return value


def _require_positive(kind: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{kind} must be a positive integer")
    return value


class PendingWork:
    """Jobs, wake-ups and monitors of one session that survive a supported compaction."""

    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.wakeups: dict[str, dict[str, Any]] = {}
        self.monitors: list[str] = []

    def add_job(self, run: str, worktree: str) -> "PendingWork":
        _require_name("run", run)
        _require_name("worktree", worktree)
        self.jobs[run] = {"run": run, "worktree": worktree}
        return self

    def finish_job(self, run: str) -> None:
        if run not in self.jobs:
            raise ValueError(f"unknown job {run!r}")
        del self.jobs[run]

    def add_wakeup(self, wakeup_id: str, after_seconds: int) -> "PendingWork":
        _require_name("wakeup id", wakeup_id)
        _require_positive("after_seconds", after_seconds)
        self.wakeups[wakeup_id] = {"id": wakeup_id, "after_seconds": after_seconds}
        return self

    def fire_wakeup(self, wakeup_id: str) -> None:
        if wakeup_id not in self.wakeups:
            raise ValueError(f"unknown wake-up {wakeup_id!r}")
        del self.wakeups[wakeup_id]

    def add_monitor(self, name: str) -> "PendingWork":
        _require_name("monitor name", name)
        if name in self.monitors:
            raise ValueError(f"monitor {name!r} is already pending")
        self.monitors.append(name)
        return self

    def stop_monitor(self, name: str) -> None:
        if name not in self.monitors:
            raise ValueError(f"unknown monitor {name!r}")
        self.monitors.remove(name)

    def render(self) -> list[str]:
        """The pending lines in one fixed order: jobs, wake-ups, then monitors."""
        lines = [f"- job {job['run']} ({job['worktree']}) [running]" for job in self.jobs.values()]
        lines += [f"- wake-up {item['id']} after {item['after_seconds']}s" for item in self.wakeups.values()]
        lines += [f"- monitor {name}" for name in self.monitors]
        return lines


def _orientation_parts(
    *,
    next_action: str | None = None,
    growth: str | None = None,
    pending: PendingWork | None = None,
    extra: str | None = None,
    lead: str | None = None,
) -> list[str]:
    """The fixed order: lead (compaction line), growth, NEXT ACTION, pending, extra."""

    parts: list[str] = []
    if lead:
        parts.append(lead)
    if growth:
        parts.append(growth)
    if next_action is not None:
        parts.append(templates.next_action(next_action))
    lines = pending.render() if pending is not None else []
    if lines:
        parts.append(IN_FLIGHT_HEADER + "\n".join(lines))
    if extra:
        parts.append(extra)
    return parts


def bound(text: str, max_chars: int) -> str:
    """Cut ``text`` to ``max_chars`` with a marked tail (never mid-line silence)."""

    if not isinstance(text, str):
        raise ValueError("text must be a string")
    _require_positive("max_chars", max_chars)
    if len(text) <= max_chars:
        return text
    keep = max(0, max_chars - len(TRUNCATED_MARKER))
    return text[:keep].rstrip() + TRUNCATED_MARKER


def build_orientation(
    *,
    next_action: str | None = None,
    growth: str | None = None,
    pending: PendingWork | None = None,
    extra: str | None = None,
    max_chars: int = 4000,
) -> str:
    """The bounded orientation block in one fixed order: growth, NEXT ACTION, pending, extra."""

    parts = _orientation_parts(
        next_action=next_action, growth=growth, pending=pending, extra=extra
    )
    return bound("\n".join(parts), max_chars)


class Delivery:
    """Delivers an orientation exactly once per ``(session_id, event_id)``."""

    def __init__(self) -> None:
        self._delivered: set[tuple[str, str]] = set()

    def once(self, session_id: str, event_id: str, text: str) -> str | None:
        _require_name("session_id", session_id)
        _require_name("event_id", event_id)
        if not isinstance(text, str) or not text:
            raise ValueError("text must be a non-empty string")
        key = (session_id, event_id)
        if key in self._delivered:
            return None
        self._delivered.add(key)
        return text


class Orientation:
    """Per-session pending work and the once-only orientation delivery."""

    def __init__(self) -> None:
        self._pending: dict[str, PendingWork] = {}
        self.delivery = Delivery()

    def pending(self, session_id: str) -> PendingWork:
        """The session's pending-work registry, created on first use."""
        _require_name("session_id", session_id)
        if session_id not in self._pending:
            self._pending[session_id] = PendingWork()
        return self._pending[session_id]

    def render(
        self,
        session_id: str,
        event_id: str,
        *,
        next_action: str | None = None,
        growth: str | None = None,
        extra: str | None = None,
        max_chars: int = 4000,
    ) -> str | None:
        """The bounded orientation for this event, delivered once (None when repeated or empty)."""
        pending = self.pending(session_id)
        text = build_orientation(
            next_action=next_action, growth=growth, pending=pending, extra=extra, max_chars=max_chars
        )
        if not text:
            return None
        return self.delivery.once(session_id, event_id, text)

    def on_compaction(
        self,
        session_id: str,
        event_id: str,
        *,
        decision: Mapping[str, Any] | None = None,
        growth: str | None = None,
        extra: str | None = None,
        max_chars: int = 4000,
    ) -> str | None:
        """Re-emit the surviving pending work after a supported compaction, as a NEW event.

        The compaction line leads, then ``extra`` if given, then the fixed orientation order;
        the whole block is bounded to ``max_chars``."""
        action = next_action(decision) if decision is not None else None
        parts = _orientation_parts(
            next_action=action, growth=growth, pending=self.pending(session_id), extra=extra,
            lead=COMPACTED_PREFIX,
        )
        return self.delivery.once(session_id, event_id, bound("\n".join(parts), max_chars))


def orientation_cost(
    entries: Iterable[Mapping[str, Any]], pricing: Any, miss_fraction: float
) -> dict[str, Any]:
    """A planned orientation ledger attributed per source (reuses ``context.model``)."""

    price = pricing if isinstance(pricing, context.Pricing) else context.Pricing(**pricing)
    steps = []
    sources: list[str] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise ValueError("orientation entry must be a mapping")
        source = entry.get("source", "unspecified")
        if not isinstance(source, str) or not source:
            raise ValueError("orientation entry source must be a non-empty string")
        try:
            step = context.OrientationStep(
                fresh_tokens=entry["fresh_tokens"], output_tokens=entry["output_tokens"]
            )
        except KeyError as error:
            raise ValueError(f"orientation entry is missing {error}") from error
        steps.append(step)
        sources.append(source)
    ledger = context.orientation_cost_for_steps(price, tuple(steps), miss_fraction)
    rows = [{**row, "source": source} for row, source in zip(ledger["rows"], sources)]
    attribution: dict[str, dict[str, Any]] = {}
    for row in rows:
        bucket = attribution.setdefault(
            row["source"], {"fresh_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "requests": 0}
        )
        bucket["fresh_tokens"] += row["new_cold_tokens"]
        bucket["output_tokens"] += row["output_tokens"]
        bucket["cost_usd"] += row["cost_usd"]
        bucket["requests"] += 1
    return {**ledger, "rows": rows, "sources": attribution}


def spawned_advice(fill: int | None, soft_tokens: int) -> dict[str, Any]:
    """Marker-only lifecycle advice for a spawned session: no forced yield, ever.

    Below the soft threshold the answer is the marker only; from it the session is told to
    self-yield at the next sub-goal boundary with a forward-oriented report (DESIGN §11)."""

    _require_positive("soft_tokens", soft_tokens)
    if fill is not None and (isinstance(fill, bool) or not isinstance(fill, int) or fill < 0):
        raise ValueError("fill must be a non-negative integer or None")
    base: dict[str, Any] = {
        "ladder": "agent",
        "soft_tokens": soft_tokens,
        "forced": False,
        "action": "allow",
    }
    if fill is None:
        return {**base, "state": "unknown", "advice": None}
    if fill < soft_tokens:
        return {**base, "state": "below_soft", "advice": None}
    advice = (
        f"[agent] Past {soft_tokens // 1000}k: at the next semantic boundary (a unit of work "
        "is finished, its outcome is durably recorded, nothing half-edited) finish or return "
        "PARTIAL with a forward-oriented handoff report. "
        f"{FORWARD_HANDOFF_PATH} {WEIGH} The controller decides who continues."
    )
    return {**base, "state": "agent_soft", "action": "note", "advice": advice}
