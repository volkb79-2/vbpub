"""Shared context policy: one evaluator for events, notes and the pressure backstop.

Review row 6 (REVIEW-2026-12-28b-holistic-architecture). This module owns:

* the canonical event schema ``agctl-context-event/1`` (startup, request_usage, tool_call,
  ready, boundary, compaction) with a measured ``origin`` and replay through
  :class:`agctl.context.live.Observer` (growth/quantile math is reused, never re-implemented);
* the accepted user-text marker vocabulary (:mod:`agctl.context.transcript` ``marker_tag``)
  for model-authored boundaries;
* the derived-input calculations: hard ceiling from the resolved model window, a verified
  smaller effective harness limit and the configured reserve; the force line given the
  measured cost of the force grace; voluntary advice from the measured resume floor, recent
  growth per request and boundary spacing; and whether reaching the next boundary fits,
  with evidence and confidence;
* the E-021 worker contract read from the same typed snapshot;
* the ONE decision engine both adapters feed (``claude-hook`` and ``pi-extension``
  observation shapes normalise to the same canonical event and produce identical decisions).

Compatibility policy. Until the verified ceiling, measured-growth inputs and the native
harness stop are verified on a route, the ONLY active policy is the declared legacy ladder,
named ``legacy`` and reported with its source (``policy.source`` maps every typed key to the
layer it came from). Derived thresholds are computed and reported but never enabled here.

Typed settings come from :func:`agctl.controller_config.snapshot`; this module never reads
a standalone policy JSON file or its own TOML parser.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from statistics import mean
from typing import Any, Mapping

from .. import controller_config
from ..context.live import MARKERS, Observer, quantile
from ..context.transcript import marker_tag

EVENT_SCHEMA = "agctl-context-event/1"
DECISION_SCHEMA = "agctl-context-decision/1"
ADVICE_SCHEMA = "agctl-context-policy-advice/1"
LEGACY_POLICY = "legacy"
ADAPTERS = ("claude-hook", "pi-extension")
CANONICAL_TYPES = ("startup", "request_usage", "tool_call", "ready", "boundary", "compaction")
LADDERS = ("controller", "worker", "agent")
WORKER_NUMBERS = (
    "soft_tokens",
    "hard_tokens",
    "step_tokens",
    "window_reserve_tokens",
    "hard_grace_calls",
    "hard_max_blocked",
)
WORKER_TEXTS = (
    "status",
    "soft",
    "soft_repeat",
    "hard",
    "compacted",
    "blocked",
    "blocked_repeat",
    "how",
)
TEXT_FIELDS = ("used", "window", "soft", "hard", "left", "run", "prime", "how")
BLOCKED_PREFIX = "[context] Blocked"
_PLACEHOLDER = re.compile(r"\{([a-z]+)\}")
_CONTROLLER_KEYS = (
    "inform_tokens",
    "urge_tokens",
    "force_tokens",
    "force_grace_calls",
    "agent_soft_tokens",
)
_ADAPTER_FIELDS = ("tokens", "tool", "text", "tag", "role", "model", "ladder", "window", "handover", "yield_call")


def _typed_int(snapshot, dotted: str, *, minimum: int = 0) -> tuple[int, str]:
    value = snapshot.value(dotted)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{dotted} must be an integer >= {minimum} (got {value!r})")
    return value, snapshot.field(dotted).source


def worker_policy(snapshot, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The E-021 worker contract: typed worker keys, E021_* overrides, validated texts."""

    environment = {} if env is None else env
    numbers: dict[str, int] = {}
    source: dict[str, str] = {}
    for key in WORKER_NUMBERS:
        value, origin = _typed_int(snapshot, f"context.worker.{key}")
        numbers[key] = value
        source[f"context.worker.{key}"] = origin
    for key, name in (("soft_tokens", "E021_SOFT"), ("hard_tokens", "E021_HARD")):
        raw = environment.get(name)
        if raw is not None and raw != "":
            try:
                numbers[key] = int(raw)
            except (TypeError, ValueError) as error:
                raise ValueError(f"{name} must be an integer (got {raw!r})") from error
            source[f"context.worker.{key}"] = f"env:{name}"
    for key in WORKER_NUMBERS:
        value = numbers[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"context policy: {key} must be a non-negative integer")
    for key in ("step_tokens", "hard_tokens", "soft_tokens"):
        if numbers[key] == 0:
            raise ValueError(f"context policy: {key} must be positive")
    if numbers["soft_tokens"] > numbers["hard_tokens"]:
        raise ValueError("context policy: soft_tokens must not exceed hard_tokens")
    texts: dict[str, str] = {}
    for name in WORKER_TEXTS:
        text = snapshot.value(f"context.texts.{name}")
        if not isinstance(text, str) or text == "":
            raise ValueError(f"context policy: texts.{name} is missing")
        texts[name] = text
    for name, text in texts.items():
        for field in _PLACEHOLDER.findall(text):
            if field not in TEXT_FIELDS:
                raise ValueError(f"context policy: texts.{name} names unknown field {{{field}}}")
            if name == "how" and field == "how":
                raise ValueError("context policy: texts.how may not name {how}")
    for name in ("blocked", "blocked_repeat"):
        if not texts[name].startswith(BLOCKED_PREFIX):
            raise ValueError(f'context policy: texts.{name} must start with "{BLOCKED_PREFIX}"')
    return {**numbers, "texts": texts, "source": source}


def legacy_policy(snapshot=None, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The declared legacy ladder, named ``legacy``, with each threshold's source.

    ``snapshot`` is the typed controller snapshot (:func:`controller_config.snapshot`);
    when omitted the shipped/host/env snapshot is built with warnings suppressed.
    """

    snap = snapshot if snapshot is not None else controller_config.snapshot(env=env, warn=lambda _m: None)
    values: dict[str, int] = {}
    source: dict[str, str] = {}
    for key in _CONTROLLER_KEYS:
        minimum = 0 if key == "force_grace_calls" else 1
        value, origin = _typed_int(snap, f"context.controller.{key}", minimum=minimum)
        values[key] = value
        source[f"context.controller.{key}"] = origin
    inform = values["inform_tokens"]
    urge = max(inform, values["urge_tokens"])
    force = max(urge, values["force_tokens"])
    worker = worker_policy(snap, env)
    source.update(worker["source"])
    return {
        "policy": LEGACY_POLICY,
        "schema_version": snap.schema_version,
        "controller": {
            "inform_tokens": inform,
            "urge_tokens": urge,
            "force_tokens": force,
            "force_grace_calls": values["force_grace_calls"],
            "agent_soft_tokens": values["agent_soft_tokens"],
        },
        "worker": worker,
        "source": source,
    }


def _opt_int(name: str, value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer or None (got {value!r})")
    return value


def resolve_model_window(config, model: str, provider: str | None = None) -> int | None:
    """The resolved model window from the loaded config's role profiles (None: unknown)."""

    found = [
        profile.context_window
        for profile in config.role_profiles
        if profile.model == model and (provider is None or profile.provider == provider)
    ]
    if not found:
        return None
    if len(set(found)) != 1:
        raise ValueError(f"role profiles disagree on context_window for model {model!r}")
    return found[0]


def hard_ceiling(model_window: int | None, reserve: int | None, harness_limit: int | None = None) -> dict[str, Any]:
    """Effective window minus reserve; a verified smaller harness limit wins."""

    window = _opt_int("model_window", model_window)
    reserve_value = _opt_int("reserve", reserve)
    if reserve_value is None:
        raise ValueError("reserve is required")
    harness = _opt_int("harness_limit", harness_limit)
    evidence = {"model_window": window, "harness_limit": harness, "reserve": reserve_value}
    if window is None:
        return {
            "state": "unavailable",
            "ceiling": None,
            "reason": "the resolved model window is unknown; no ceiling is invented",
            "evidence": evidence,
        }
    effective = window
    limited_by = "model_window"
    if harness is not None and harness < window:
        effective = harness
        limited_by = "harness_limit"
    if reserve_value >= effective:
        raise ValueError("reserve must be less than the effective window")
    return {
        "state": "available",
        "ceiling": effective - reserve_value,
        "effective_window": effective,
        "limited_by": limited_by,
        "source": "derived",
        "evidence": dict(evidence, effective_window=effective, limited_by=limited_by),
    }


def force_line(ceiling: int | None, grace_calls: int, growth_per_call: float | None) -> dict[str, Any]:
    """Where FORCE starts so the grace's measured token cost still fits below the ceiling."""

    evidence = {"ceiling": ceiling, "grace_calls": grace_calls, "growth_per_call": growth_per_call}
    if ceiling is None or growth_per_call is None:
        return {
            "state": "unavailable",
            "force_at": None,
            "reason": "ceiling or measured growth per call is absent; the legacy force line stands",
            "evidence": evidence,
        }
    for name, value in (("ceiling", ceiling), ("grace_calls", grace_calls)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer")
    if isinstance(growth_per_call, bool) or not isinstance(growth_per_call, (int, float)) or growth_per_call < 0:
        raise ValueError("growth_per_call must be a non-negative number")
    cost = math.ceil(grace_calls * growth_per_call)
    return {
        "state": "available",
        "force_at": max(0, ceiling - cost),
        "grace_cost_tokens": cost,
        "source": "measured",
        "evidence": evidence,
    }


def growth_per_call(events: list[Mapping[str, Any]]) -> float | None:
    """Mean non-negative fill growth between consecutive measured tool calls, or None."""

    last: dict[str, int] = {}
    deltas: list[int] = []
    for event in events:
        if event.get("type") != "tool_call":
            continue
        tokens = event.get("tokens")
        if isinstance(tokens, bool) or not isinstance(tokens, int):
            continue
        sid = event["session_id"]
        if sid in last:
            deltas.append(max(0, tokens - last[sid]))
        last[sid] = tokens
    return mean(deltas) if deltas else None


def boundary_fit(session, ceiling: int | None) -> dict[str, Any]:
    """Whether reaching the next boundary fits: measured evidence and confidence."""

    growth = session.growths()
    if ceiling is None or session.prompt is None or not growth:
        return {
            "state": "unavailable",
            "fits": None,
            "reason": "ceiling, current prompt or productive growth samples are absent",
            "evidence": {"samples": len(growth), "ceiling": ceiling, "current_prompt": session.prompt},
        }
    lengths = session.boundary_lengths()
    if not lengths:
        return {
            "state": "unavailable",
            "fits": None,
            "reason": "no completed semantic-boundary spacing has been observed",
            "evidence": {"samples": len(growth), "ceiling": ceiling, "boundary_samples": 0},
        }
    spacing = quantile(lengths, 0.9)
    growth_mean = mean(growth)
    next_tokens = math.ceil(spacing * growth_mean)
    remaining = ceiling - session.prompt
    confidence = "high" if len(growth) >= 5 and len(lengths) >= 3 else "low"
    return {
        "state": "available",
        "fits": next_tokens <= remaining,
        "remaining_tokens": remaining,
        "next_boundary_tokens": next_tokens,
        "growth_per_request": growth_mean,
        "growth_p90": quantile(growth, 0.9),
        "boundary_requests": spacing,
        "boundary_samples": len(lengths),
        "samples": len(growth),
        "confidence": confidence,
        "evidence": {"source": "measured", "sample_source": "observer"},
    }


def voluntary_advice(observer: Observer, session_id: str, ceiling: int | None) -> dict[str, Any]:
    """Voluntary stop point from measured resume floor, growth and boundary spacing."""

    session = observer.sessions.get(session_id)
    if session is None:
        raise ValueError(f"unknown session {session_id!r}")
    if session.ready_context is None:
        return {
            "schema": ADVICE_SCHEMA,
            "state": "unavailable",
            "reason": "the ready marker has not been observed; no resume floor is invented",
            "evidence": {"ready_context": None},
        }
    fit = boundary_fit(session, ceiling)
    if fit["state"] != "available":
        return {
            "schema": ADVICE_SCHEMA,
            "state": "unavailable",
            "reason": fit["reason"],
            "resume_floor": session.ready_context,
            "evidence": fit["evidence"],
        }
    voluntary_from = ceiling - fit["next_boundary_tokens"]
    if voluntary_from <= session.ready_context:
        return {
            "schema": ADVICE_SCHEMA,
            "state": "unavailable",
            "reason": "the window cannot hold one resume floor plus one boundary",
            "resume_floor": session.ready_context,
            "evidence": fit["evidence"],
        }
    return {
        "schema": ADVICE_SCHEMA,
        "state": "available",
        "policy": "derived_advice",
        "voluntary_from": voluntary_from,
        "resume_floor": session.ready_context,
        "current_prompt": session.prompt,
        "recommendation": "wrap_up" if session.prompt >= voluntary_from else "continue",
        "fits": fit["fits"],
        "next_boundary_tokens": fit["next_boundary_tokens"],
        "growth_per_request": fit["growth_per_request"],
        "boundary_requests": fit["boundary_requests"],
        "confidence": fit["confidence"],
        "evidence": fit["evidence"],
    }


def _validate_canonical(event: Any) -> None:
    if not isinstance(event, dict):
        raise ValueError("canonical event must be an object")
    if event.get("schema") != EVENT_SCHEMA:
        raise ValueError(f"canonical event schema must be {EVENT_SCHEMA}")
    sid = event.get("session_id")
    if not isinstance(sid, str) or not sid:
        raise ValueError("canonical event requires a non-empty session_id")
    seq = event.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
        raise ValueError("canonical event seq must be a non-negative integer")
    if event.get("type") not in CANONICAL_TYPES:
        raise ValueError(f"unknown canonical event type {event.get('type')!r}")
    origin = event.get("origin")
    if not isinstance(origin, str) or not origin:
        raise ValueError("canonical event requires a measured origin")
    if event.get("ladder") not in (None,) + LADDERS:
        raise ValueError("canonical event has an unknown ladder")
    if event["type"] == "startup" and not all(
        isinstance(event.get(key), str) and event.get(key) for key in ("role", "model")
    ):
        raise ValueError("startup event requires role and model")


def _canonical(origin: str, sid: Any, seq: Any, kind: Any, values: Mapping[str, Any]) -> dict[str, Any]:
    event: dict[str, Any] = {"schema": EVENT_SCHEMA, "origin": origin, "session_id": sid, "seq": seq, "type": kind}
    for key, value in values.items():
        if value is not None:
            event[key] = value
    _validate_canonical(event)
    return event


def canonical_from_claude_hook(observation: Mapping[str, Any]) -> dict[str, Any]:
    """Claude hook observation shape -> canonical event (measured origin ``claude-hook``)."""

    if not isinstance(observation, Mapping):
        raise ValueError("observation must be an object")
    values = {
        "tokens": observation.get("fill"),
        "tool": observation.get("tool_name"),
        "text": observation.get("text"),
        "tag": observation.get("tag"),
        "role": observation.get("role"),
        "model": observation.get("model"),
        "ladder": observation.get("ladder"),
        "window": observation.get("window"),
        "handover": observation.get("handover"),
        "yield_call": observation.get("yield_call"),
    }
    return _canonical(
        "claude-hook",
        observation.get("session_id"),
        observation.get("seq"),
        observation.get("kind"),
        values,
    )


def canonical_from_pi_extension(observation: Mapping[str, Any]) -> dict[str, Any]:
    """Pi extension observation shape -> canonical event (measured origin ``pi-extension``)."""

    if not isinstance(observation, Mapping):
        raise ValueError("observation must be an object")
    values = {
        "tokens": observation.get("tokens"),
        "tool": observation.get("toolName"),
        "text": observation.get("text"),
        "tag": observation.get("tag"),
        "role": observation.get("role"),
        "model": observation.get("model"),
        "ladder": observation.get("ladder"),
        "window": observation.get("contextWindow"),
        "handover": observation.get("handover"),
        "yield_call": observation.get("yield_call"),
    }
    return _canonical(
        "pi-extension",
        observation.get("sessionId"),
        observation.get("seq"),
        observation.get("type"),
        values,
    )


def user_marker_events(
    session_id: str, text: str, seq_start: int = 1, origin: str = "user-text"
) -> list[dict[str, Any]]:
    """Accepted user-text ``AGCTL_STATE v1`` marker lines -> canonical events."""

    if not isinstance(session_id, str) or not session_id:
        raise ValueError("session_id required")
    if isinstance(seq_start, bool) or not isinstance(seq_start, int) or seq_start < 0:
        raise ValueError("seq_start must be a non-negative integer")
    events: list[dict[str, Any]] = []
    seq = seq_start
    for line in text.splitlines():
        tag = marker_tag(Path("<user-text>"), 1, line)
        if tag is None:
            continue
        event: dict[str, Any] = {
            "schema": EVENT_SCHEMA,
            "origin": origin,
            "session_id": session_id,
            "seq": seq,
            "type": "ready" if tag == "ready" else "boundary",
        }
        if tag != "ready":
            event["tag"] = tag
        events.append(event)
        seq += 1
    return events


def to_observer_event(event: Mapping[str, Any]) -> dict[str, Any] | None:
    """Canonical event -> :class:`Observer` event (tool calls have no Observer shape)."""

    kind = event["type"]
    sid, seq = event["session_id"], event["seq"]
    if kind == "startup":
        return {"session_id": sid, "seq": seq, "type": "session_start", "role": event["role"], "model": event["model"]}
    if kind == "request_usage":
        tokens = event.get("tokens")
        if isinstance(tokens, bool) or not isinstance(tokens, int) or tokens <= 0:
            raise ValueError("request_usage requires positive integer tokens")
        return {
            "session_id": sid,
            "seq": seq,
            "type": "request",
            "fresh_input": tokens,
            "cache_read": 0,
            "cache_write": 0,
            "output": 0,
            "prompt_tokens": tokens,
        }
    if kind == "tool_call":
        return None
    if kind == "ready":
        tag = "ready"
    elif kind == "compaction":
        tag = "in_place_compaction"
    else:
        tag = event.get("tag") if event.get("tag") in MARKERS else "semantic_boundary"
    return {"session_id": sid, "seq": seq, "type": "marker", "tag": tag}


class CanonicalFeed:
    """Feed canonical events into an Observer with measured origin and deduplication.

    Identical repeats are counted duplicates; a conflicting event at the same seq refuses;
    an unseen event below the session's cursor is recorded as late and not replayed.
    """

    def __init__(self) -> None:
        self.observer = Observer()
        self._seen: dict[tuple[str, int], str] = {}
        self._cursor: dict[str, int] = {}
        self.origins: dict[str, int] = {}
        self.duplicates = 0
        self.late = 0

    def accept(self, event: Mapping[str, Any]) -> str:
        _validate_canonical(event)
        sid, seq = event["session_id"], event["seq"]
        fingerprint = json.dumps(event, sort_keys=True)
        key = (sid, seq)
        origin = event["origin"]
        self.origins[origin] = self.origins.get(origin, 0) + 1
        if key in self._seen:
            if self._seen[key] == fingerprint:
                self.duplicates += 1
                return "duplicate"
            raise ValueError(f"conflicting canonical event for session {sid!r} seq {seq}")
        if seq <= self._cursor.get(sid, -1):
            self.late += 1
            return "late"
        self._seen[key] = fingerprint
        self._cursor[sid] = seq
        mapped = to_observer_event(event)
        if mapped is not None:
            self.observer.ingest(mapped)
        return "ingested"


def _clamp_hard(policy: Mapping[str, Any], window: Any) -> int:
    worker = policy["worker"]
    if isinstance(window, int) and not isinstance(window, bool) and window > 0:
        return min(worker["hard_tokens"], max(window - worker["window_reserve_tokens"], window // 2))
    return worker["hard_tokens"]


def _controller_urgency(tokens: int, controller: Mapping[str, int]) -> str:
    if tokens >= controller["force_tokens"]:
        return "forced"
    if tokens >= controller["urge_tokens"]:
        return "urge"
    if tokens >= controller["inform_tokens"]:
        return "inform"
    return "below_inform"


def _blank_state() -> dict[str, Any]:
    return {"grace_used": 0, "worker_forced": None, "worker_calls": 0, "blocked": 0, "ladder": "controller"}


class PolicyEngine:
    """One evaluator for both adapter shapes. ``legacy`` is the only active policy."""

    def __init__(self, policy: Mapping[str, Any] | None = None, *, snapshot=None, env=None) -> None:
        self.policy = legacy_policy(snapshot, env) if policy is None else policy
        self._states: dict[str, dict[str, Any]] = {}

    def _source(self, ladder: str) -> dict[str, str]:
        key = {
            "controller": "context.controller.force_tokens",
            "worker": "context.worker.hard_tokens",
            "agent": "context.controller.agent_soft_tokens",
        }[ladder]
        return {"policy": LEGACY_POLICY, "key": key, "origin": self.policy["source"].get(key, "supplied-policy")}

    def decision(self, adapter: str, observation: Mapping[str, Any]) -> dict[str, Any]:
        if adapter == "claude-hook":
            event = canonical_from_claude_hook(observation)
        elif adapter == "pi-extension":
            event = canonical_from_pi_extension(observation)
        else:
            raise ValueError(f"unknown adapter {adapter!r}")
        return self.apply(event)

    def apply(self, event: Mapping[str, Any]) -> dict[str, Any]:
        _validate_canonical(event)
        sid = event["session_id"]
        state = self._states.setdefault(sid, _blank_state())
        ladder = event.get("ladder") or state["ladder"]
        base = {
            "schema": DECISION_SCHEMA,
            "policy": LEGACY_POLICY,
            "origin": event["origin"],
            "session_id": sid,
            "seq": event["seq"],
            "ladder": ladder,
            "source": self._source(ladder),
        }
        kind = event["type"]
        if kind in ("startup", "compaction"):
            self._states[sid] = {**_blank_state(), "ladder": ladder}
            return dict(base, action="allow", urgency="reset", reason=f"{kind} resets the grace band")
        if kind in ("ready", "boundary"):
            return dict(base, action="allow", urgency="marker", reason=f"{kind} marker observed")
        tokens = event.get("tokens")
        measure = kind == "request_usage"
        if ladder == "agent":
            soft = self.policy["controller"]["agent_soft_tokens"]
            urgency = "unknown" if tokens is None else ("agent_soft" if tokens >= soft else "below_soft")
            return dict(
                base,
                action="note" if measure else "allow",
                urgency=urgency,
                soft=soft,
                reason="spawned sessions get marker-only advice; no forced yield",
            )
        if ladder == "worker":
            worker = self.policy["worker"]
            hard = _clamp_hard(self.policy, event.get("window"))
            soft = min(worker["soft_tokens"], hard)
            if state["worker_forced"] is None and tokens is not None and tokens >= hard:
                state["worker_forced"] = "hard"
            if state["worker_forced"] is None:
                urgency = "soft" if tokens is not None and tokens >= soft else "below_soft"
                return dict(base, action="note" if measure else "allow", urgency=urgency, soft=soft, hard=hard)
            left = max(0, worker["hard_grace_calls"] - state["worker_calls"])
            if measure:
                return dict(base, action="note", urgency="forced", left=left, soft=soft, hard=hard)
            if event.get("yield_call"):
                return dict(base, action="allow", urgency="yield", grace_used=state["worker_calls"],
                            left=left, soft=soft, hard=hard)
            state["worker_calls"] += 1
            used = state["worker_calls"]
            left = max(0, worker["hard_grace_calls"] - used)
            if used <= worker["hard_grace_calls"]:
                return dict(base, action="allow", urgency="forced", grace_used=used, left=left,
                            soft=soft, hard=hard)
            state["blocked"] += 1
            return dict(
                base,
                action="block",
                urgency="blocked",
                grace_used=used,
                left=left,
                terminate=state["blocked"] > worker["hard_max_blocked"],
                soft=soft,
                hard=hard,
            )
        controller = self.policy["controller"]
        if tokens is None:
            return dict(base, action="allow", urgency="unknown", reason="context fill was not observed")
        force, grace = controller["force_tokens"], controller["force_grace_calls"]
        urgency = _controller_urgency(tokens, controller)
        if tokens < force:
            state["grace_used"] = 0
            return dict(base, action="note" if measure else "allow", urgency=urgency, left=grace)
        if measure:
            return dict(base, action="note", urgency="forced", left=max(0, grace - state["grace_used"]))
        if event.get("handover"):
            return dict(
                base,
                action="allow",
                urgency="forced",
                handover=True,
                left=max(0, grace - state["grace_used"]),
            )
        state["grace_used"] += 1
        used = state["grace_used"]
        allowed = used <= grace
        return dict(
            base,
            action="allow" if allowed else "deny",
            urgency="forced",
            grace_used=used,
            grace=grace,
            left=max(0, grace - used),
        )
