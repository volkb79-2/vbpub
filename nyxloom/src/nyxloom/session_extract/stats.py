"""Session cost/timeline analysis -- `nyxloom extract-report` (renamed from
`session-stats` 2026-09-11, operator direction; behavior unchanged). V9 in
`nyxloom/docs/design-context-lifecycle-experiments.md` (E-009): every source
format already carries a full per-call token/cost ledger the extractor
itself never reads (it only needs event text, not usage). This module reads
that ledger and turns it into two views:

  - a DETAILED view, one row per rendered timeline event (`build_call_rows`),
    with each source call's usage attributed to at most one owning row, and
  - a CONDENSED view, up to two rows per block of calls between prompt
    boundaries (`build_blocks`), meant to fit a whole session on one page:
    the block's FIRST REAL RESPONSE (its own individual tokens -- see
    Block's own docstring for why this is the first response and not the
    boundary row itself, which never carries usage in any of the three
    formats) plus, only if the block had more than one real call, a second
    indented row aggregating every TRAILING call after it.

    A real compaction gets its own ROW, `kind="compaction"`, not a separate
    divider line (2026-09-10, second round of operator feedback against real
    output -- a compaction and everything that immediately surrounds it in
    the raw log is itself a cluster of several near-content-free boundary
    records: Claude Code logs the raw `/compact <prompt>` dispatch text, the
    `[compact boundary]` system record carrying `compactMetadata`, AND a
    `[compact summary]` synthetic record, typically all three essentially
    back-to-back with nothing of their own in between. The FIRST version of
    this view suppressed all of them outright, which produced two real bugs
    once checked against the actual dstdns replay: (a) it looked like the
    compaction was "attributed to the following operator row" purely because
    nothing was printed AT the compaction's own chronological position, and
    (b) far worse, any REAL post-compaction work that happened to fall inside
    one of those now-hidden lifecycle-triggered blocks (in the replay: over
    3 hours of real agent activity recovering context from a compacted
    ~16.6k tokens back up past 500k, before the NEXT operator prompt) was
    silently dropped from the rendered view entirely, not just the boundary
    markers -- exactly the kind of information loss this whole package
    exists to avoid. `_coalesce_compaction_clusters` fixes both: it merges a
    maximal run of adjacent lifecycle/`/compact`-dispatch blocks that
    contains a real `compactMetadata` member into ONE block, keeping the
    EARLIEST member's timestamp (closest to "when did the operator actually
    ask for this"), the real member's own trigger/pre/post/duration stats
    (rendered inline in the trigger-text field, e.g. `[Steered, LLM-Endpoint,
    928,592→16,599 tok, 185.2s]`, not a separate divider), and the LAST
    member's own has_response/first_response/trailing content (the real
    post-compaction recovery work, now visible instead of silently absorbed
    into a suppressed block's totals). A lifecycle marker that ISN'T part of
    a real compaction (no real member in its run -- shouldn't normally
    happen, but handled rather than assumed away) is left as an ordinary,
    still-suppressible block; see `_is_suppressed`, `render_condensed`.

    An ORDINARY operator/qa block immediately before such a run, itself
    with zero response before an AUTO compaction fired (2026-09-11,
    operator direction against a real dstdns session: "check if you have in
    your standing guidelines..." got zero response before an auto-compaction,
    and the very next real work directly acted on it), is absorbed into the
    SAME merged block too -- but with THAT block's own trigger identity
    (kind and text), not "compaction": the compaction is real cost, not
    what caused the session to do anything. A bare zero-response row here
    was never a counting bug (nothing ran in that window), but it was
    misleading either way it got shown: labeled "compaction" it looked like
    the operator's own ask vanished; labeled with the operator's own text
    but showing zero it looked like the ask was dropped. Attributing the
    real post-compaction work's numbers to the input that actually caused
    it is neither -- see `_merge_compaction_cluster`'s `real_trigger` param.

Both are annotated with what `select.select()` would have kept, under each
of a small set of named `PROFILES`, if an extraction had been triggered at
that exact point -- so the timeline doubles as a "what would our extractor
have produced here" simulator (`_simulate_profile`), not just a usage log.

Claude Code, Codex, Pi, and opencode are supported today. Each format's
usage ledger has a genuinely different shape -- not just different field
names -- verified against real local files, not guessed:

- Claude Code: usage lives DIRECTLY on the `assistant` record that produced
  it (`message.usage`) -- see `_build_call_rows_claude_code`.
- Codex: usage is a SEPARATE, periodically-emitted `event_msg.payload.type
  == "token_count"` record (a running/cumulative counter), not attached to
  any particular UserMessage/AgentMessage -- see `_build_call_rows_codex`'s
  own docstring for the real-data findings this required (including a
  correction to adapters/codex.py's own module docstring: its claim that
  the NEW generation's `compacted.payload.message` is always "Codex's own
  real compaction summary text" holds for only ~9% of real compaction
  records; the other ~91% -- ordinary auto-compactions -- carry an EMPTY
  `message`, with the real replacement content genuinely encrypted).
- Pi: usage and a cost block live directly on the assistant message. Pi's
  `input`/`output`/`cacheRead`/`cacheWrite`/`reasoning`/`totalTokens` and
  known numeric cost dimensions are kept by their source names. Unknown fields
  are discarded; missing fields remain unknown. The source schema does not
  establish cost currency, so Pi totals do not populate generic USD columns.
- opencode: usage lives DIRECTLY on the `assistant` message's own `data`
  (`tokens`/`cost`/`time`), like Claude Code, but ADDITIVELY decomposed
  (input/cache.read/cache.write/output/reasoning all sum to `tokens.total`)
  rather than Codex's subset-inclusive shape -- see
  `_build_call_rows_opencode`.

No --since/--until support yet, for any format: this always reads the FULL,
unsliced session. Marker fallback (`rec.get("uuid") or f"line{i}"` for
Claude Code) therefore only needs to match each adapter's own fallback for
an UNSLICED parse (config.since_marker=None) -- the absolute-position fix in
adapters/claude_code.py (commit `9d2f06ae`) doesn't need duplicating here
for that reason; if --since support is ever added here, it does. Codex's
`_codex_raw_scan` reuses adapters/codex.py's own `_TOP_LEVEL_TYPES` filter
for exactly this reason: an unsliced unfiltered-vs-filtered index mismatch
would silently misattribute every token_count row.

Known gaps, left honest rather than guessed:
- Codex rows carry no `tools_called` (the UserMessage/AgentMessage layer
  this reads doesn't carry tool_use blocks the way Claude Code's assistant
  records do -- CommandExecution/CollabAgentToolCall are separate, dropped
  item types) and no per-call `model` (Codex's `turn_context` record DOES
  carry one, but it lives outside the event_msg/compacted universe --
  `_build_call_rows_codex` stamps the SESSION's first-seen `turn_context`
  model uniformly on every api_call row rather than tracking mid-session
  model switches, which real Codex sessions can in principle have).
- Codex's `compacted`/`context_compacted` markers carry no `trigger`/
  `preTokens`/`postTokens`/`durationMs` the way Claude Code's
  `compactMetadata` does -- `compact_trigger`/`compact_pre_tokens`/
  `compact_post_tokens`/`compact_duration_ms` are therefore always None on
  Codex rows.
- `cost_usd` is populated only when the source establishes USD units:
  opencode's precomputed cost. Pi's ledger dimensions stay in Pi-specific
  columns because this reader does not establish their currency.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

from . import classifier
from .adapters import claude_code, detect
from .config import PROFILES, ExtractConfig
from .display import count as _format_count
from .events import EventKind, NormalizedEvent
from .select import select
from .usage_records import (
    _PI_COST_KEYS,
    _PI_USAGE_KEYS,
    ClaudeDedupeStats,
    UsageRecord,
    _pi_cost_map,
    _pi_count_map,
    claude_compaction_metadata,
    codex_usage_record,
    iter_jsonl_records,
    iter_unique_claude_messages,
    iter_usage_records,
)


@dataclass
class CallRow:
    """One rendered timeline row, with source usage where it has an owner.

    Claude Code can render one assistant message as several rows. Its usage
    belongs to the first non-boundary row; a message rendered only as boundary
    events is marked unowned instead of presenting measured zeros.

    For Codex, a row is also built per `token_count` event (see
    `_build_call_rows_codex`) -- those carry `kind == "api_call"`, a label
    deliberately distinct from "assistant_minor" so `Block.n_minor_updates`
    (a count of non-checkpoint PROSE rows) is never inflated by a
    content-free usage ping.
    """

    marker: str
    timestamp: str
    elapsed_since_prev_s: float | None
    kind: str  # "operator" | "qa" | "lifecycle" | "checkpoint" | "assistant_minor" | "thinking_only" | "api_call"
    text_preview: str  # first 80 chars of whatever text this row carries, for a human-readable view
    words: int
    input_tokens: int | None
    cache_creation_tokens: int | None
    cache_creation_1h_tokens: int | None
    cache_creation_5m_tokens: int | None
    cache_read_tokens: int | None
    output_tokens: int | None
    thinking_tokens: int | None
    cost_usd: float | None = None  # recorded USD cost only; never price tokens here
    model: str | None = None
    effort: str | None = None
    tools_called: list[str] = field(default_factory=list)
    checkpoint_score: float | None = None
    is_real_lifecycle: bool = False
    compact_trigger: str | None = None
    compact_pre_tokens: int | None = None
    compact_post_tokens: int | None = None
    compact_duration_ms: int | None = None
    # profile name -> cumulative kept-word-count of select()'s walk if it
    # had been triggered starting from the newest row down to (and
    # including) this one; None if this row would not have survived under
    # that profile at all.
    profile_running_words: dict[str, int | None] = field(default_factory=dict)
    # Another rendered row owns this message's usage. The field name keeps its
    # legacy "duplicate" spelling for CSV/JSON compatibility: it is an
    # accounting-ownership marker, not evidence of repeated content.
    usage_duplicate: bool = False
    # The source message has usage, but no non-boundary rendered row can own it.
    usage_unowned: bool = False

    @property
    def context_size(self) -> int | None:
        values = (self.input_tokens, self.cache_creation_tokens, self.cache_read_tokens)
        return None if any(value is None for value in values) else sum(values)


@dataclass
class PiCallRow(CallRow):
    """Call/timeline row that retains Pi's original ledger blocks."""

    pi_usage: dict[str, int] | None = None
    pi_cost: dict[str, int | float] | None = None
    pi_is_assistant: bool = False
    pi_total_tokens: int | None = None


def extract_compaction_metadata(record: dict) -> dict[str, int | str | None] | None:
    """Return validated fields from Claude's structural compact boundary.

    Usage reporting and extract-report share this boundary parser so a
    summary marker or arbitrary record carrying a similarly named field
    cannot become a second, incompatible compaction detector.
    """
    return claude_compaction_metadata(record)


@dataclass
class Block:
    """One span between prompt boundaries -- a human "turn" of the session:
    an OPERATOR_TEXT/QA_PAIR row (or the very start of the file) through the
    row right before the NEXT OPERATOR_TEXT/QA_PAIR/LIFECYCLE_MARKER row.

    Split into the block's FIRST REAL RESPONSE and a TRAILING aggregate over
    every call after it (2026-09-10, operator feedback, refined after
    checking real data): the original ask was "a row for the operator call,
    a row for the agent-induced aggregate," to see whether the operator's
    own prompt landed a warm cache -- but a boundary row does not own usage
    in this view. Claude can have source usage on a message that renders only
    as a boundary event (for example, AskUserQuestion); that usage is marked
    unowned and omitted from block aggregates instead of being assigned to a
    false zero. The cache-warmth signal the operator actually wants -- was
    THIS prompt answered
    from a warm cache -- lives on the FIRST real call that responded to the
    boundary, not on the boundary row itself. So `first_response_*` here is
    that first call's own individual tokens (high cache_read/low
    cache_creation = warm; the reverse = cold), and `sum_*`/`n_trailing_calls`
    aggregate everything AFTER it -- not "everything but the trigger," which
    would still have buried this exact signal in a sum.
    """

    trigger_marker: str
    trigger_kind: str
    trigger_text_preview: str  # verbatim preview of whatever opened this block -- see module docstring
    trigger_timestamp: str
    has_response: bool  # False for a block with no real call at all (e.g. the session's very last operator turn)
    first_response_input_tokens: int | None
    first_response_cache_creation_tokens: int | None
    first_response_cache_read_tokens: int | None
    first_response_output_tokens: int | None
    first_response_context_size: int | None
    # This block's OWN duration, not a gap to some other block (2026-09-10,
    # operator correction of the first cut's "+prev" column, which measured
    # wall-clock gap to the PREVIOUS block's trigger -- that mixes in
    # however long the operator spent reading/thinking before typing the
    # NEXT prompt, not how long this row's own work took). Given as three
    # raw timestamps so render_condensed can show each printed row's own
    # span: trigger_timestamp -> first_response_timestamp is "how long did
    # this ask take to get answered" (the numbered row's own duration);
    # first_response_timestamp -> end_ts is "how long did the trailing
    # agent work that followed take" (the `↳agents` row's own duration).
    first_response_timestamp: str
    start_ts: str
    end_ts: str
    n_trailing_calls: int  # calls in this block AFTER the first response (excludes trigger AND first response)
    n_checkpoints: int
    n_minor_updates: int  # non-checkpoint ASSISTANT_TEXT rows -- "mini prose status updates"
    tool_call_counts: dict[str, int]
    sum_input_tokens: int | None  # trailing calls only -- excludes the trigger AND the first response
    sum_cache_creation_tokens: int | None
    sum_cache_read_tokens: int | None
    sum_output_tokens: int | None
    sum_cost_usd: float | None  # None for Pi because its cost currency is unverified
    peak_context_size: int | None  # max over EVERY row in the block -- a true peak, not trailing-only
    contains_real_lifecycle_marker: bool
    # Only meaningful when contains_real_lifecycle_marker -- see
    # render_condensed's bracketed compaction trigger-text.
    compact_trigger: str | None = None
    compact_pre_tokens: int | None = None
    compact_post_tokens: int | None = None
    compact_duration_ms: int | None = None
    # Rendered rows whose usage is attributed to another row.
    n_duplicate_rows: int = 0
    # Rendered rows whose source message has usage but no non-boundary row to own it.
    n_unowned_rows: int = 0


def _parse_ts(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _event_kind_str(ev: NormalizedEvent, checkpoint_threshold: float) -> str:
    if ev.kind is EventKind.OPERATOR_TEXT:
        return "operator"
    if ev.kind is EventKind.QA_PAIR:
        return "qa"
    if ev.kind is EventKind.LIFECYCLE_MARKER:
        return "lifecycle"
    if ev.kind is EventKind.THINKING:
        return "thinking_only"
    if (ev.checkpoint_score or 0.0) >= checkpoint_threshold:
        return "checkpoint"
    return "assistant_minor"


def _simulate_profile(events: list[NormalizedEvent], config: ExtractConfig) -> dict[str, int]:
    """Duplicates select()'s own walk (newest -> oldest), instrumented to
    record the CUMULATIVE kept-word-count at every marker instead of only
    the final kept list -- select.py itself stays untouched/uncoupled from
    this analysis feature. Kept logic must track select.select() exactly;
    if that function's windowing rules change, this needs the same change.
    """
    from . import _select_epochs

    events = _select_epochs(events, config.epochs)
    running: dict[str, int] = {}
    checkpoints_found = 0
    word_count = 0
    compactions_passed = 0

    for ev in reversed(events):
        if ev.kind is EventKind.LIFECYCLE_MARKER:
            word_count += len(ev.text.split())
            running[ev.marker] = word_count
            boundary_type = ev.meta.get("boundary_type")
            is_compaction = boundary_type == "compaction" or (
                boundary_type is None
                and ev.text.startswith((
                    "[compacted]", "[context_compacted]", "[compaction:", "[compact boundary]",
                ))
            )
            if is_compaction:
                may_pass = config.max_compactions == -1 or compactions_passed < config.max_compactions
                if not may_pass:
                    break
                compactions_passed += 1
            if config.max_words != -1 and word_count > config.max_words:
                break
            continue

        if ev.kind in (EventKind.OPERATOR_TEXT, EventKind.QA_PAIR, EventKind.TOOL_CALL):
            word_count += len(ev.text.split())
            running[ev.marker] = word_count

        elif ev.kind in (EventKind.ASSISTANT_TEXT, EventKind.THINKING):
            if (config.hide_api_errors and ev.kind is EventKind.ASSISTANT_TEXT
                    and classifier.is_api_error(ev.text)):
                continue
            is_checkpoint = (
                ev.kind is EventKind.ASSISTANT_TEXT
                and (ev.checkpoint_score or 0.0) >= config.checkpoint_score_threshold
            )
            if is_checkpoint:
                checkpoints_found += 1
                word_count += len(ev.text.split())
                running[ev.marker] = word_count
                if config.max_checkpoints != -1 and checkpoints_found >= config.max_checkpoints:
                    break
            elif len(ev.text) > config.long_comment_chars or classifier.has_finding_signal(ev.text):
                word_count += len(ev.text.split())
                running[ev.marker] = word_count

        if config.max_words != -1 and word_count > config.max_words:
            break

    return running


def build_call_rows(path: Path, fmt: str | None = None, session_id: str | None = None) -> list[CallRow]:
    """Claude Code, Codex, Pi, and opencode -- see module docstring for the real
    per-format usage-ledger shape each dispatches to. Raises
    NotImplementedError for any other detected format rather than silently
    returning nothing.
    """
    path = Path(path)
    resolved_fmt = fmt or detect(path).name

    if resolved_fmt == "claude-code":
        return _build_call_rows_claude_code(path, session_id)
    if resolved_fmt == "codex":
        return _build_call_rows_codex(path, session_id)
    if resolved_fmt == "pi":
        return _build_call_rows_pi(path)
    if resolved_fmt == "opencode":
        return _build_call_rows_opencode(path, session_id)
    raise NotImplementedError(
        f"extract-report does not support {resolved_fmt!r} -- see stats.py's module docstring"
    )


def _pi_dimension_keys(
    rows: list[CallRow], field_name: str, preferred: tuple[str, ...],
) -> list[str]:
    keys = [
        key for key in preferred
        if any(
            isinstance(row, PiCallRow)
            and (value := getattr(row, field_name)) is not None
            and key in value
            for row in rows
        )
    ]
    return keys


def _build_call_rows_pi(path: Path) -> list[PiCallRow]:
    """Build one row per Pi conversation record, with its own usage block.

    Pi attaches the API ledger to the assistant message itself. Grouping by
    source record avoids duplicating usage when a message has several text or
    tool-call blocks. Missing usage dimensions and cost fields remain None in
    the generic columns and absent in the retained source dictionaries.
    """
    from .adapters import pi

    config = ExtractConfig()
    events, _report = pi.parse_with_stats(path, str(path), config)
    usage_by_marker = {
        record.marker: record for record in iter_usage_records(path, "pi")
    }
    classifier.score_events(events)
    checkpoint_threshold = config.checkpoint_score_threshold
    profile_running = {name: _simulate_profile(events, cfg) for name, cfg in PROFILES.items()}
    events_by_marker: dict[str, list[NormalizedEvent]] = {}
    for event in events:
        events_by_marker.setdefault(event.marker, []).append(event)

    rows: list[PiCallRow] = []
    previous_timestamp: datetime | None = None
    for line_index, rec in pi.records(path):
        marker = f"line{line_index}"
        usage_record = usage_by_marker.get(marker)
        message = pi.message_of(rec)
        role = message.get("role") if message is not None else None
        source_events = events_by_marker.get(marker, [])
        if role != "assistant" and not source_events:
            continue

        if message is not None:
            if usage_record is not None and usage_record.kind == "call":
                usage = usage_record.pi_usage
                cost = usage_record.pi_cost
            else:
                # Synthetic summary rows remain visible in extract-report but
                # are excluded from the usage stream. Use the same validators.
                usage = _pi_count_map(message.get("usage"), _PI_USAGE_KEYS)
                cost = _pi_cost_map(message.get("cost"), _PI_COST_KEYS)
            content_blocks = pi.blocks(message)
            tools_called = [
                block["name"] for block in content_blocks
                if block.get("type") == "toolCall"
                and isinstance(block.get("name"), str)
            ]
            text_parts = [
                block["text"] for block in content_blocks
                if block.get("type") == "text" and isinstance(block.get("text"), str)
                and block["text"]
            ]
            thinking_parts = [
                block["thinking"] for block in content_blocks
                if block.get("type") == "thinking"
                and isinstance(block.get("thinking"), str) and block["thinking"]
            ]
            if role == "custom":
                text_parts = [pi.custom_message_text(message.get("content"))]
            elif role in ("branchSummary", "compactionSummary"):
                summary = message.get("summary")
                text_parts = [summary] if isinstance(summary, str) and summary else []
            model_value = message.get("model")
            model = model_value if isinstance(model_value, str) else None
            is_assistant = role == "assistant"
        else:
            usage = None
            cost = None
            tools_called = []
            if pi.record_type(rec) == "custom_message":
                text_parts = [pi.custom_message_text(rec.get("content"))]
            else:
                summary = pi.compaction_summary(rec) if pi.record_type(rec) in (
                    "compaction", "compaction_end",
                ) else rec.get("summary")
                text_parts = [summary] if isinstance(summary, str) and summary else []
            thinking_parts = []
            model = None
            is_assistant = False

        text = "\n".join(text_parts or thinking_parts)
        primary_event = next((
            event for event in source_events
            if event.kind in (EventKind.ASSISTANT_TEXT, EventKind.OPERATOR_TEXT,
                              EventKind.QA_PAIR, EventKind.LIFECYCLE_MARKER,
                              EventKind.THINKING)
        ), source_events[0] if source_events else None)
        if primary_event is None:
            kind = "api_call"
            checkpoint_score = None
        else:
            kind = _event_kind_str(primary_event, checkpoint_threshold)
            checkpoint_score = primary_event.checkpoint_score
        if is_assistant and not text:
            kind = "api_call"

        timestamp = pi.record_timestamp(rec, message or {})
        parsed_ts = _parse_ts(timestamp)
        elapsed = (parsed_ts - previous_timestamp).total_seconds() \
            if parsed_ts is not None and previous_timestamp is not None else None
        if parsed_ts is not None:
            previous_timestamp = parsed_ts

        if is_assistant:
            input_tokens = usage.get("input") if usage is not None else None
            cache_write = usage.get("cacheWrite") if usage is not None else None
            cache_read = usage.get("cacheRead") if usage is not None else None
            output_tokens = usage.get("output") if usage is not None else None
            reasoning_tokens = usage.get("reasoning") if usage is not None else None
        else:
            # Prompt and lifecycle rows are not API calls; zero here means
            # this source row did not make a model call, not missing usage.
            input_tokens = cache_write = cache_read = output_tokens = reasoning_tokens = 0

        lifecycle = next((event for event in source_events
                          if event.kind is EventKind.LIFECYCLE_MARKER), None)
        rows.append(PiCallRow(
            marker=marker,
            timestamp=timestamp,
            elapsed_since_prev_s=elapsed,
            kind=kind,
            text_preview=text[:80].replace("\n", " "),
            words=len(text.split()),
            input_tokens=input_tokens,
            cache_creation_tokens=cache_write,
            cache_creation_1h_tokens=None if is_assistant else 0,
            cache_creation_5m_tokens=None if is_assistant else 0,
            cache_read_tokens=cache_read,
            output_tokens=output_tokens,
            thinking_tokens=reasoning_tokens,
            cost_usd=None,
            model=model,
            effort=usage_record.effort if usage_record is not None else None,
            tools_called=tools_called,
            checkpoint_score=checkpoint_score,
            is_real_lifecycle=(lifecycle is not None and lifecycle.meta.get("boundary_type") == "compaction"),
            compact_trigger=(
                usage_record.compact_trigger
                if usage_record is not None and usage_record.kind == "compaction" else None
            ),
            compact_pre_tokens=(
                usage_record.compact_pre_tokens
                if usage_record is not None and usage_record.kind == "compaction" else None
            ),
            compact_post_tokens=(
                usage_record.compact_post_tokens
                if usage_record is not None and usage_record.kind == "compaction" else None
            ),
            compact_duration_ms=(
                usage_record.compact_duration_ms
                if usage_record is not None and usage_record.kind == "compaction" else None
            ),
            profile_running_words={name: profile_running[name].get(marker) for name in PROFILES},
            pi_usage=usage,
            pi_cost=cost,
            pi_is_assistant=is_assistant,
            pi_total_tokens=(
                usage.get("totalTokens")
                if is_assistant and usage is not None else None
            ),
        ))

    return rows


def _build_call_rows_claude_code(path: Path, session_id: str | None) -> list[CallRow]:
    sessions = claude_code.list_sessions(path)
    if session_id is None:
        session_id = sessions[0] if len(sessions) == 1 else str(path)

    config = ExtractConfig()
    events = claude_code.parse(path, session_id, config)
    classifier.score_events(events)
    checkpoint_threshold = config.checkpoint_score_threshold

    profile_running = {name: _simulate_profile(events, cfg) for name, cfg in PROFILES.items()}

    claude_dedupe = ClaudeDedupeStats()
    usage_records = list(iter_unique_claude_messages(
        iter_usage_records(path, "claude-code"), claude_dedupe,
        collect_tool_names=True,
    ))
    usage_by_marker = {record.marker: record for record in usage_records}
    usage_by_message_id = {
        record.message_id: record
        for record in usage_records
        if record.kind == "call" and record.assistant_call and record.message_id is not None
    }
    message_id_by_marker = {
        marker: next(iter(message_ids))
        for marker, message_ids in claude_dedupe.message_ids_by_marker.items()
        if marker not in claude_dedupe.ambiguous_markers
        and len(message_ids) == 1
        and None not in message_ids
    }
    first_rendered_row_by_message_id: dict[str, int] = {}
    first_row_by_source_seq: dict[int, int] = {}
    first_question_row_by_source_seq: dict[int, int] = {}
    for row_index, event in enumerate(events):
        first_row_by_source_seq.setdefault(event.seq, row_index)
        if event.kind is EventKind.QA_PAIR:
            first_question_row_by_source_seq.setdefault(event.seq, row_index)
        if _event_kind_str(event, checkpoint_threshold) in _BOUNDARY_KINDS:
            continue
        message_id = message_id_by_marker.get(event.marker)
        if message_id is not None:
            first_rendered_row_by_message_id.setdefault(message_id, row_index)

    rows: list[CallRow] = []
    prev_ts: datetime | None = None

    for row_index, ev in enumerate(events):
        message_id = message_id_by_marker.get(ev.marker)
        usage_duplicate = False
        usage_unowned = False
        row_facts: UsageRecord | None = None
        if ev.marker in claude_dedupe.ambiguous_markers:
            usage = usage_by_marker.get(ev.marker)
        elif message_id is not None:
            message_usage = usage_by_message_id.get(message_id)
            row_facts = message_usage
            owner_row = first_rendered_row_by_message_id.get(message_id)
            if owner_row is None:
                # This message rendered only as boundary events. Keep those
                # rows as boundaries; source usage, if present, has no owner.
                usage_unowned = message_usage is not None
                usage = None
            else:
                usage_duplicate = owner_row != row_index
                usage = None if usage_duplicate else message_usage
        else:
            usage = usage_by_marker.get(ev.marker)
            row_facts = usage

        ts = _parse_ts(ev.timestamp)
        elapsed = (ts - prev_ts).total_seconds() if ts and prev_ts else None
        if ts:
            prev_ts = ts

        row_tool_names = claude_dedupe.tool_names_by_source_seq.get(ev.seq, ())
        question_row = first_question_row_by_source_seq.get(ev.seq)
        has_rendered_question = (
            question_row is not None and "AskUserQuestion" in row_tool_names
        )
        tools_called: list[str] = []
        if first_row_by_source_seq.get(ev.seq) == row_index:
            tools_called.extend(
                name for name in row_tool_names
                if name != "AskUserQuestion" or not has_rendered_question
            )
        if has_rendered_question and row_index == question_row:
            tools_called.extend(
                name for name in row_tool_names if name == "AskUserQuestion"
            )

        usage_is_unattributed = usage_duplicate or usage_unowned
        row = CallRow(
            marker=ev.marker,
            timestamp=ev.timestamp,
            elapsed_since_prev_s=elapsed,
            kind=_event_kind_str(ev, checkpoint_threshold),
            text_preview=ev.text[:80].replace("\n", " "),
            words=len(ev.text.split()),
            input_tokens=(
                None if usage_is_unattributed else usage.input_tokens
                if usage is not None else 0
            ),
            cache_creation_tokens=(
                None if usage_is_unattributed else usage.cache_creation_tokens
                if usage is not None else 0
            ),
            cache_creation_1h_tokens=(
                None if usage_is_unattributed else usage.cache_creation_1h_tokens
                if usage is not None else 0
            ),
            cache_creation_5m_tokens=(
                None if usage_is_unattributed else usage.cache_creation_5m_tokens
                if usage is not None else 0
            ),
            cache_read_tokens=(
                None if usage_is_unattributed else usage.cache_read_tokens
                if usage is not None else 0
            ),
            output_tokens=(
                None if usage_is_unattributed else usage.output_tokens
                if usage is not None else 0
            ),
            thinking_tokens=(
                None if usage_is_unattributed else usage.thinking_tokens
                if usage is not None else 0
            ),
            # Model and effort describe the source message even when this
            # rendered row must not carry its usage dimensions.
            model=row_facts.model if row_facts else None,
            effort=row_facts.effort if row_facts else None,
            checkpoint_score=ev.checkpoint_score,
            is_real_lifecycle=(
                ev.kind is EventKind.LIFECYCLE_MARKER
                and usage is not None
                and usage.kind == "compaction"
            ),
            compact_trigger=usage.compact_trigger if usage else None,
            compact_pre_tokens=usage.compact_pre_tokens if usage else None,
            compact_post_tokens=usage.compact_post_tokens if usage else None,
            compact_duration_ms=usage.compact_duration_ms if usage else None,
            profile_running_words={name: profile_running[name].get(ev.marker) for name in PROFILES},
            usage_duplicate=usage_duplicate,
            usage_unowned=usage_unowned,
            tools_called=tools_called,
        )
        rows.append(row)

    return rows


def _codex_raw_scan(path: Path) -> list[dict]:
    """Mirrors adapters/codex.py's own top-level-type filter (`event_msg`,
    `compacted`, and `response_item`) -- not every raw JSONL record: `turn_context`,
    `world_state`, and `session_meta` are excluded, exactly as codex.py's own `parse()` excludes
    them before it enumerates for its ordinal fallback; response_item is
    included because tool-call visibility parses that layer). Kept in that
    same universe and `_fallback_markers()` policy so a marker computed here
    lands on the EXACT same record codex.py's `parse()` would number it as --
    diverging from that filter would silently
    misattribute every token_count row to the wrong nearby turn, not just
    miss a few.
    """
    from .adapters.codex import is_top_level_record

    return [
        record for _line_index, record in iter_jsonl_records(path)
        if is_top_level_record(record)
    ]


def _codex_session_model(path: Path) -> str | None:
    """The `turn_context.payload.model` of the FIRST turn_context record in
    the file -- `turn_context` lives outside the event_msg/compacted
    universe `_codex_raw_scan` reads, so this is a small separate pass.
    Stamped uniformly on every api_call row; a real session that switches
    models mid-way (Codex allows this) would not have that switch reflected
    here -- an honest simplification, not a claim of per-call fidelity.
    """
    for _line_index, obj in iter_jsonl_records(path):
        if obj.get("type") == "turn_context":
            payload = obj.get("payload")
            model = payload.get("model") if isinstance(payload, dict) else None
            if model:
                return model
    return None


def _build_call_rows_codex(path: Path, session_id: str | None) -> list[CallRow]:
    """Codex: unlike Claude Code, usage isn't attached to the text-bearing
    record itself -- `event_msg.payload.type == "token_count"` is a
    separately-emitted, running/cumulative counter. A CallRow is built per
    REAL occurrence in file order: once for each kept NormalizedEvent
    (operator/assistant/lifecycle -- zero usage, Codex's own record for
    these carries none) and once more for each token_count event (all the
    usage, no text; `kind="api_call"`). `build_blocks` (untouched, generic)
    then naturally attributes every api_call row to whichever block the
    nearest PRECEDING operator/qa/lifecycle boundary row opened -- this is
    the "correlate a token_count event with the nearest preceding real
    turn" behavior, achieved by construction (both kinds of row share one
    time-ordered walk, sorted by the same marker/ordinal space) rather than
    by tracking a separate "current context" pointer.

    Real-data findings (against 400+ local rollout files spanning
    cli_version 0.142.2-0.151.0, both schema generations):

    - `last_token_usage` (not `total_token_usage`, which is a LIFETIME
      cumulative counter that does NOT reset or drop across a real
      compaction -- confirmed directly: `total_token_usage.input_tokens`
      either side of a real `compacted` record was IDENTICAL, 4,457,700
      both times) is the per-call delta this function reads.
    - `last_token_usage.input_tokens` already INCLUDES `cached_input_tokens`
      (and, by the same reasoning, `cache_write_input_tokens`) as a SUBSET,
      not an additive component -- confirmed via `total_tokens ==
      input_tokens + output_tokens` holding exactly across thousands of
      real records (a small fraction of records report all-zero component
      fields with only `total_tokens` nonzero -- handled by flooring at 0,
      not by trusting the mismatch). Mapping `cached_input_tokens`/
      `cache_write_input_tokens` directly onto CallRow's
      `cache_read_tokens`/`cache_creation_tokens` WITHOUT subtracting them
      back out of `input_tokens` first would silently double-count them
      into `context_size` (input+cache_creation+cache_read) -- this
      function subtracts both out, mirroring how Claude Code's OWN usage
      block is already additively split. (opencode, by contrast, IS
      natively additive -- see `_build_call_rows_opencode`; this
      subset-vs-additive split is a genuine per-CLI schema difference, not
      an inconsistency in this module.)
    - The `compacted` record (NEW generation) does NOT carry a `trigger`/
      `preTokens`/`postTokens`/`durationMs` the way Claude Code's
      `compactMetadata` does -- only `window_number`/`window_id`/
      `previous_window_id`/`first_window_id`/`message`/`replacement_history`.
      `compact_trigger`/`compact_pre_tokens`/`compact_post_tokens`/
      `compact_duration_ms` are therefore always None for Codex rows.
    - **Correction to adapters/codex.py's own module docstring**, found
      while validating this function against real files: it describes
      `payload.message` as "Codex's own real compaction summary text", but
      across 132 real `compacted` records in local history, 120 (91%) carry
      an EMPTY `message` -- the real replacement content for an ordinary
      auto-compaction lives in `replacement_history[-1]` as `{"type":
      "compaction", "encrypted_content": ...}`, genuinely encrypted, not
      plain text. The 12 non-empty-`message` records found all belong to a
      DIFFERENT boundary (a session resumed with another model's summary
      injected -- `window_id` discontinuous from the prior record's
      `previous_window_id`), not a routine auto-compaction. codex.py's own
      code already falls back safely (`payload.get("message") or
      "[compacted]"`), so behavior is unaffected -- only the docstring's
      characterization overclaimed. Not fixed here (out of this function's
      file); flagged for a follow-up doc correction.
    """
    from .adapters import codex as codex_adapter

    if session_id is None:
        session_id = str(path)

    config = ExtractConfig()
    events = codex_adapter.parse(path, session_id, config)
    classifier.score_events(events)
    checkpoint_threshold = config.checkpoint_score_threshold
    profile_running = {name: _simulate_profile(events, cfg) for name, cfg in PROFILES.items()}

    raw_records = _codex_raw_scan(path)
    session_model = _codex_session_model(path)
    events_by_marker = {ev.marker: ev for ev in events}

    # Merge every kept NormalizedEvent with every token_count raw record
    # (which never coincides with an existing marker -- token_count carries
    # no text, so codex.parse() never emits an event for it; the check
    # below is defensive, not load-bearing), sorted by the shared raw-record
    # positions both sides come from. The marker
    # string is computed ONCE here and carried through the tuple -- NOT
    # recomputed in the row-building loop below, which has no access to
    # `i` (the raw_records enumeration index) and would otherwise need an
    # arbitrary, WRONG default (an earlier version of this function
    # defaulted to the literal string "0", silently mislabeling every
    # token_count row lacking a real `ordinal` field with the same marker).
    fallback_markers = codex_adapter._fallback_markers(raw_records)
    marker_positions: dict[str, int] = {}
    for i, rec in enumerate(raw_records):
        marker_positions.setdefault(str(rec.get("ordinal", fallback_markers[i])), i)
    # Markers are opaque cursor tokens, not necessarily numbers: a surfaced
    # response_item without an ordinal uses a namespaced fallback such as
    # ``response_item-3``. Sort by each record's position in the shared raw
    # scan instead of coercing every marker to int.
    items: list[tuple[int, str, object]] = [
        (marker_positions[ev.marker], ev.marker, ev) for ev in events
    ]
    for i, rec in enumerate(raw_records):
        if rec.get("type") != "event_msg":
            continue
        if (rec.get("payload") or {}).get("type") != "token_count":
            continue
        marker = str(rec.get("ordinal", fallback_markers[i]))
        if marker in events_by_marker:
            continue
        items.append((i, marker, rec))
    items.sort(key=lambda t: t[0])

    rows: list[CallRow] = []
    prev_ts: datetime | None = None

    for _, marker, item in items:
        if isinstance(item, NormalizedEvent):
            ev = item
            ts = _parse_ts(ev.timestamp)
            elapsed = (ts - prev_ts).total_seconds() if ts and prev_ts else None
            if ts:
                prev_ts = ts
            rows.append(CallRow(
                marker=ev.marker,
                timestamp=ev.timestamp,
                elapsed_since_prev_s=elapsed,
                kind=_event_kind_str(ev, checkpoint_threshold),
                text_preview=ev.text[:80].replace("\n", " "),
                words=len(ev.text.split()),
                input_tokens=0,
                cache_creation_tokens=0,
                cache_creation_1h_tokens=0,
                cache_creation_5m_tokens=0,
                cache_read_tokens=0,
                output_tokens=0,
                thinking_tokens=0,
                model=None,
                effort=None,
                tools_called=[],
                checkpoint_score=ev.checkpoint_score,
                is_real_lifecycle=ev.kind is EventKind.LIFECYCLE_MARKER,
                profile_running_words={name: profile_running[name].get(ev.marker) for name in PROFILES},
            ))
        else:
            rec = item
            usage_record = codex_usage_record(
                rec, marker=marker, model=session_model,
            )
            # `items` only receives this branch after the raw scan has
            # filtered the record to event_msg/token_count above.
            usage_record = cast(UsageRecord, usage_record)

            ts = _parse_ts(rec.get("timestamp", ""))
            elapsed = (ts - prev_ts).total_seconds() if ts and prev_ts else None
            if ts:
                prev_ts = ts

            # Unknown dimensions stay None: a contradictory raw input keeps
            # fresh input and the derived context unknown instead of inventing
            # a measured zero. An explicit source zero remains numeric zero.
            rows.append(CallRow(
                marker=marker,
                timestamp=rec.get("timestamp", ""),
                elapsed_since_prev_s=elapsed,
                kind="api_call",
                text_preview="",
                words=0,
                input_tokens=usage_record.input_tokens,
                cache_creation_tokens=usage_record.cache_creation_tokens,
                cache_creation_1h_tokens=0,
                cache_creation_5m_tokens=0,
                cache_read_tokens=usage_record.cache_read_tokens,
                output_tokens=usage_record.output_tokens,
                thinking_tokens=usage_record.thinking_tokens,
                model=usage_record.model,
                effort=usage_record.effort,
                tools_called=[],
                checkpoint_score=None,
                is_real_lifecycle=False,
                profile_running_words={name: None for name in PROFILES},
            ))

    return rows


def _opencode_raw_scan(db_path: Path, session_id: str) -> list[dict]:
    """Every message row's raw `data` dict (plus its own `id` under `_id`)
    for one opencode session, both roles -- a SEPARATE sqlite3
    connection/query from adapters/opencode.py's own `parse()` (this
    module's usual "don't share code with the thing it's meant to help
    judge" convention, matching the prior Claude raw-scan's independence
    from adapters/claude_code.py), though the query shape itself mirrors
    that adapter's `SELECT ... FROM message WHERE session_id = ?` exactly.
    """
    import sqlite3

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT id, data FROM message WHERE session_id = ?", (session_id,)
        ).fetchall()
    finally:
        conn.close()

    out: list[dict] = []
    for msg_id, data_json in rows:
        try:
            data = json.loads(data_json)
        except json.JSONDecodeError:
            continue
        data["_id"] = msg_id
        out.append(data)
    return out


def _build_call_rows_opencode(path: Path, session_id: str | None) -> list[CallRow]:
    """opencode: unlike Codex, usage is embedded DIRECTLY on the assistant
    message's own `data` (`tokens`/`cost`/`time`) -- the same "usage on the
    record itself" shape Claude Code already has -- so this mirrors
    `_build_call_rows_claude_code` closely: one CallRow per NormalizedEvent
    (from adapters/opencode.py's own `parse()`, keyed by its `marker`,
    which IS the real `message.id` -- opencode's marker is never a
    positional fallback), usage looked up from the raw message row by that
    same id.

    Real-data findings (against a real local `opencode.db`, 4,455 message
    rows across 72 sessions):
    - `tokens`/`cost` keys are ALWAYS present on an assistant row (0/0.0 for
      an aborted/errored call, never a missing key) -- safe to `.get(...)`
      without a fallback-shape guess.
    - `tokens.{input,output,reasoning,cache.read,cache.write}` sum to
      `tokens.total` (confirmed on a real nonzero-cost row: 620+0+4+6805+0
      == 7429 ~= total 7428) -- ADDITIVE, unlike Codex's subset-inclusive
      `input_tokens` (see `_build_call_rows_codex`'s own docstring). No
      subtraction needed here; direct field mapping is correct.
    - `time.completed` is missing on 8/4,455 real assistant rows (an
      in-flight/interrupted call) -- `elapsed_since_prev_s` falls back to
      the generic timestamp-diff used by every other format for those rows.
    - A message with only tool-call/error parts (no `part` row of
      `type=="text"`) never becomes a NormalizedEvent at all
      (adapters/opencode.py's own `parse()` drops it) and therefore never
      gets a CallRow here -- a real, precedented limitation this module
      ALREADY has for Claude Code (a tool-use-only assistant record, no
      text block, is likewise dropped there), not a new gap introduced for
      opencode.

    A session's own real per-call latency (`time.completed - time.created`)
    is used for `elapsed_since_prev_s` on assistant rows directly, rather
    than diffing against the previous row's timestamp the way every other
    format here has to -- genuinely more accurate than "timestamp-diffing"
    for exactly the row where it matters, per E-009's own callout.
    """
    from .adapters import opencode as opencode_adapter

    db_path = opencode_adapter._db_path(Path(path))
    if db_path is None:
        raise ValueError(f"{path} is not an opencode SQLite store")

    if session_id is None:
        sessions = opencode_adapter.list_sessions(path)
        if len(sessions) == 1:
            session_id = sessions[0]
        elif not sessions:
            raise ValueError(f"{path}: no opencode sessions found")
        else:
            raise ValueError(
                f"{path} holds {len(sessions)} opencode sessions; pass session_id "
                f"(e.g. {sessions[0]!r}) -- extract-report's --opencode-session flag selects it"
            )

    config = ExtractConfig()
    events = opencode_adapter.parse(path, session_id, config)
    classifier.score_events(events)
    checkpoint_threshold = config.checkpoint_score_threshold
    profile_running = {name: _simulate_profile(events, cfg) for name, cfg in PROFILES.items()}

    raw_by_marker = {rec["_id"]: rec for rec in _opencode_raw_scan(db_path, session_id)}

    rows: list[CallRow] = []
    prev_ts: datetime | None = None

    for ev in events:
        rec = raw_by_marker.get(ev.marker, {})
        tokens = rec.get("tokens") or {}
        cache = tokens.get("cache") or {}
        time_info = rec.get("time") or {}

        ts = _parse_ts(ev.timestamp)
        real_latency = None
        if rec.get("role") == "assistant" and "completed" in time_info and "created" in time_info:
            real_latency = (time_info["completed"] - time_info["created"]) / 1000.0
        elapsed = real_latency if real_latency is not None else (
            (ts - prev_ts).total_seconds() if ts and prev_ts else None
        )
        if ts:
            prev_ts = ts

        rows.append(CallRow(
            marker=ev.marker,
            timestamp=ev.timestamp,
            elapsed_since_prev_s=elapsed,
            kind=_event_kind_str(ev, checkpoint_threshold),
            text_preview=ev.text[:80].replace("\n", " "),
            words=len(ev.text.split()),
            input_tokens=tokens.get("input", 0) or 0,
            cache_creation_tokens=cache.get("write", 0) or 0,
            cache_creation_1h_tokens=0,
            cache_creation_5m_tokens=0,
            cache_read_tokens=cache.get("read", 0) or 0,
            output_tokens=tokens.get("output", 0) or 0,
            thinking_tokens=tokens.get("reasoning", 0) or 0,
            cost_usd=rec.get("cost"),
            model=rec.get("modelID"),
            effort=rec.get("variant"),
            tools_called=[],
            checkpoint_score=ev.checkpoint_score,
            is_real_lifecycle=False,  # opencode never emits LIFECYCLE_MARKER -- adapters/opencode.py's own honest gap
            profile_running_words={name: profile_running[name].get(ev.marker) for name in PROFILES},
        ))

    return rows


_BOUNDARY_KINDS = {"operator", "qa", "lifecycle"}


def _sum_recorded(rows: list[CallRow], field_name: str) -> int | None:
    """Sum attributed usage, skipping copies and rows without an owner."""
    values = [
        getattr(row, field_name) for row in rows
        if not row.usage_duplicate and not row.usage_unowned
    ]
    return None if not values or any(value is None for value in values) else sum(values)


def _block_cost(rows: list[CallRow]) -> float | None:
    counted_rows = [
        row for row in rows if not row.usage_duplicate and not row.usage_unowned
    ]
    pi_rows = [row for row in counted_rows if isinstance(row, PiCallRow)]
    if pi_rows:
        # Pi records a numeric total but the schema does not establish units;
        # retain it in the Pi ledger and leave the generic USD aggregate blank.
        return None
    cost_rows = [
        row for row in counted_rows
        if row.kind in {"api_call", "checkpoint", "assistant_minor", "thinking_only", "qa"}
    ]
    costs = [row.cost_usd for row in cost_rows]
    if not costs or any(cost is None for cost in costs):
        return None
    return sum(cost for cost in costs if cost is not None)


def _peak_context(rows: list[CallRow]) -> int | None:
    sizes = [
        row.context_size for row in rows
        if not row.usage_duplicate and not row.usage_unowned
    ]
    return None if not sizes or any(size is None for size in sizes) else max(sizes)


def _add_recorded(left: int | None, right: int | None) -> int | None:
    return None if left is None or right is None else left + right


def _display_count(value: int | None) -> str:
    return _format_count(value)


def build_blocks(rows: list[CallRow]) -> list[Block]:
    """Groups rows into spans between prompt boundaries. A block always
    STARTS at a boundary row (operator/qa/lifecycle) and runs through every
    row up to (not including) the next boundary row -- so a block reads as
    "what happened in response to this one trigger." A non-boundary row
    (checkpoint/assistant_minor/thinking_only/api_call) always folds into
    whichever block is currently open, which is how a Codex `api_call` row
    ends up correlated with the nearest preceding real turn without any
    extra bookkeeping -- see `_build_call_rows_codex`'s own docstring.
    """
    blocks: list[Block] = []
    current: list[CallRow] = []

    def flush() -> None:
        if not current:
            return
        trigger = current[0]
        rest = current[1:]  # candidate responses after the boundary row itself
        first_response_index = next(
            (
                index for index, row in enumerate(rest)
                if not row.usage_duplicate and not row.usage_unowned
            ),
            None,
        )
        first_response = (
            rest[first_response_index] if first_response_index is not None else None
        )
        trailing = (
            rest[first_response_index + 1:]
            if first_response_index is not None else []
        )
        tool_counts: dict[str, int] = {}
        for r in current:
            for t in r.tools_called:
                tool_counts[t] = tool_counts.get(t, 0) + 1

        is_real = trigger.is_real_lifecycle
        blocks.append(Block(
            trigger_marker=trigger.marker,
            trigger_kind=trigger.kind,
            trigger_text_preview=trigger.text_preview,
            trigger_timestamp=trigger.timestamp,
            has_response=first_response is not None,
            first_response_input_tokens=first_response.input_tokens if first_response else None,
            first_response_cache_creation_tokens=(
                first_response.cache_creation_tokens if first_response else None
            ),
            first_response_cache_read_tokens=(
                first_response.cache_read_tokens if first_response else None
            ),
            first_response_output_tokens=first_response.output_tokens if first_response else None,
            first_response_context_size=first_response.context_size if first_response else None,
            first_response_timestamp=first_response.timestamp if first_response else "",
            start_ts=current[0].timestamp,
            end_ts=current[-1].timestamp,
            n_trailing_calls=sum(
                1 for r in trailing
                if not r.usage_duplicate and not r.usage_unowned
            ),
            n_checkpoints=sum(
                1 for r in current
                if r.kind == "checkpoint" and not r.usage_duplicate and not r.usage_unowned
            ),
            n_minor_updates=sum(
                1 for r in current
                if r.kind == "assistant_minor" and not r.usage_duplicate and not r.usage_unowned
            ),
            tool_call_counts=tool_counts,
            sum_input_tokens=_sum_recorded(trailing, "input_tokens"),
            sum_cache_creation_tokens=_sum_recorded(trailing, "cache_creation_tokens"),
            sum_cache_read_tokens=_sum_recorded(trailing, "cache_read_tokens"),
            sum_output_tokens=_sum_recorded(trailing, "output_tokens"),
            sum_cost_usd=_block_cost(current),
            peak_context_size=_peak_context(current),
            contains_real_lifecycle_marker=is_real,
            compact_trigger=trigger.compact_trigger if is_real else None,
            compact_pre_tokens=trigger.compact_pre_tokens if is_real else None,
            compact_post_tokens=trigger.compact_post_tokens if is_real else None,
            compact_duration_ms=trigger.compact_duration_ms if is_real else None,
            n_duplicate_rows=sum(1 for row in current if row.usage_duplicate),
            n_unowned_rows=sum(1 for row in current if row.usage_unowned),
        ))

    for row in rows:
        if row.kind in _BOUNDARY_KINDS and current:
            flush()
            current = [row]
        else:
            current.append(row)
    flush()

    return _coalesce_compaction_clusters(blocks)


def _is_compaction_cluster_member(b: Block) -> bool:
    """A block whose own trigger is pure compaction-lifecycle furniture --
    `[compact boundary]`/`[compact summary]` (kind=="lifecycle"), or a raw
    `/compact <prompt>` dispatch line typed by the operator (which Claude
    Code only classifies as kind=="lifecycle" when wrapped in its own
    structured `<command-name>` tag -- a raw-typed one renders as an
    ordinary operator-kind row instead, so both shapes must be checked here).
    """
    if b.trigger_kind == "lifecycle":
        return True
    return b.trigger_kind in ("operator", "qa") and b.trigger_text_preview.strip().lower().startswith(_COMPACT_PREFIX)


def _merge_compaction_cluster(run: list[Block], real_trigger: Block | None = None) -> Block:
    """Collapse a run of `_is_compaction_cluster_member` blocks (found by
    `_coalesce_compaction_clusters`) into ONE block: the real member's own
    compactMetadata, and the LAST member's own has_response/first_response/
    trailing content -- that's the one whose `rest` actually reaches the
    real post-compaction work, since every earlier member in the run is, by
    construction, itself content-free (see `_coalesce_compaction_clusters`).

    `real_trigger`, when given, is an ORDINARY (non-cluster-member)
    OPERATOR_TEXT/QA_PAIR block that immediately preceded this run and
    itself had zero response before the compaction fired (2026-09-11,
    operator direction against a real dstdns AUTO compaction, not a
    `/compact` dispatch: an ordinary ask -- "check if you have in your
    standing guidelines..." -- got zero response before an auto-compaction,
    and the very next real work directly acted on it, verified against the
    raw session). That block's OWN text is what actually influenced the
    session -- the compaction is real infrastructure cost, not the cause --
    so it becomes this merged block's trigger identity, with the
    compaction's own bracketed cost folded in as a suffix rather than
    replacing it. Without `real_trigger`, falls back to the original
    behavior: an earliest-timestamp `kind="compaction"` block, used when the
    run's own first member IS the actual cause (a real `/compact <prompt>`
    dispatch).
    """
    real = next((m for m in run if m.contains_real_lifecycle_marker), run[0])
    last = run[-1]
    duplicate_rows = sum(member.n_duplicate_rows for member in run)
    unowned_rows = sum(member.n_unowned_rows for member in run)
    if real_trigger is not None:
        duplicate_rows += real_trigger.n_duplicate_rows
        unowned_rows += real_trigger.n_unowned_rows
    if real_trigger is not None:
        return replace(
            last,
            trigger_marker=real_trigger.trigger_marker,
            trigger_kind=real_trigger.trigger_kind,
            trigger_text_preview=f"{real_trigger.trigger_text_preview} {_compaction_label(real)}",
            trigger_timestamp=real_trigger.trigger_timestamp,
            start_ts=real_trigger.trigger_timestamp,
            contains_real_lifecycle_marker=True,
            compact_trigger=real.compact_trigger,
            compact_pre_tokens=real.compact_pre_tokens,
            compact_post_tokens=real.compact_post_tokens,
            compact_duration_ms=real.compact_duration_ms,
            n_duplicate_rows=duplicate_rows,
            n_unowned_rows=unowned_rows,
        )
    dated = [(t, m) for m in run if (t := _parse_ts(m.trigger_timestamp))]
    earliest = min(dated, key=lambda pair: pair[0])[1].trigger_timestamp if dated else real.trigger_timestamp
    return replace(
        last,
        trigger_marker=real.trigger_marker,
        trigger_kind="compaction",
        trigger_text_preview=_compaction_label(real),
        trigger_timestamp=earliest,
        start_ts=earliest,
        contains_real_lifecycle_marker=True,
        compact_trigger=real.compact_trigger,
        compact_pre_tokens=real.compact_pre_tokens,
        compact_post_tokens=real.compact_post_tokens,
        compact_duration_ms=real.compact_duration_ms,
        n_duplicate_rows=duplicate_rows,
        n_unowned_rows=unowned_rows,
    )


def _coalesce_compaction_clusters(blocks: list[Block]) -> list[Block]:
    """Merge each maximal run of adjacent `_is_compaction_cluster_member`
    blocks that contains a real compaction into one block -- see
    `build_blocks`'s own docstring for why (real post-compaction work was
    silently vanishing into a suppressed block otherwise). A run with no
    real member (shouldn't normally happen, but not assumed away) is left
    untouched, block-for-block.

    Also absorbs the ORDINARY block immediately before such a run when that
    block itself has zero response (2026-09-11, operator direction): an
    operator/qa turn followed directly by an AUTO compaction with no
    response in between is not a "dropped instruction" (has_response=False
    is correct -- nothing ran before the boundary) and not a separate
    zero-value row either -- the real post-compaction work IS the response,
    just attributed to the compaction's own generic label instead of the
    input that actually caused it. See `_merge_compaction_cluster`'s
    `real_trigger` param.
    """
    out: list[Block] = []
    i, n = 0, len(blocks)
    while i < n:
        b = blocks[i]
        if not _is_compaction_cluster_member(b):
            out.append(b)
            i += 1
            continue
        run = [b]
        i += 1
        while not run[-1].has_response and i < n and _is_compaction_cluster_member(blocks[i]):
            run.append(blocks[i])
            i += 1
        if not any(m.contains_real_lifecycle_marker for m in run):
            out.extend(run)
            continue
        real_trigger = None
        if out and not out[-1].has_response:
            real_trigger = out.pop()
        out.append(_merge_compaction_cluster(run, real_trigger))
    return out


def render_detailed_csv(rows: list[CallRow]) -> str:
    """One line per rendered timeline event. Profile columns show the cumulative
    kept-word-count select() would report if extraction had been triggered
    starting from the newest row down to this one, under that profile --
    blank if this row wouldn't have survived that profile's bar at all.
    """
    import csv
    import io

    profile_names = sorted(PROFILES)
    pi_rows = [row for row in rows if isinstance(row, PiCallRow)]
    pi_usage_keys = _pi_dimension_keys(
        rows, "pi_usage", ("input", "cacheRead", "cacheWrite", "output", "reasoning", "totalTokens"),
    )
    pi_cost_order = ("input", "output", "cacheRead", "cacheWrite", "total")
    pi_cost_keys = _pi_dimension_keys(rows, "pi_cost", pi_cost_order)
    out = io.StringIO()
    w = csv.writer(out)
    headers = [
        "marker", "timestamp", "elapsed_since_prev_s", "kind", "text_preview", "words",
        "input_tokens", "cache_creation_tokens", "cache_creation_1h_tokens",
        "cache_creation_5m_tokens", "cache_read_tokens", "output_tokens", "thinking_tokens",
        "cost_usd", "context_size", "model", "effort", "tools_called", "checkpoint_score",
        "is_real_lifecycle", "compact_trigger", "compact_pre_tokens", "compact_post_tokens",
        "compact_duration_ms",
    ]
    if pi_rows:
        headers.extend(f"pi_usage_{key}" for key in pi_usage_keys)
        headers.extend(f"pi_cost_{key}" for key in pi_cost_keys)
    profile_headers = [f"profile_{p}_words" for p in profile_names]
    usage_headers = ["usage_duplicate", "usage_unowned"]
    w.writerow(headers + profile_headers + usage_headers)
    for r in rows:
        values = [
            r.marker, r.timestamp,
            f"{r.elapsed_since_prev_s:.1f}" if r.elapsed_since_prev_s is not None else "",
            r.kind, r.text_preview, r.words,
            r.input_tokens, r.cache_creation_tokens, r.cache_creation_1h_tokens,
            r.cache_creation_5m_tokens, r.cache_read_tokens, r.output_tokens, r.thinking_tokens,
            f"{r.cost_usd:.6f}" if r.cost_usd is not None else "",
            r.context_size, r.model or "", r.effort or "", ";".join(r.tools_called),
            f"{r.checkpoint_score:.2f}" if r.checkpoint_score is not None else "",
            r.is_real_lifecycle, r.compact_trigger or "", r.compact_pre_tokens or "",
            r.compact_post_tokens or "", r.compact_duration_ms or "",
        ]
        if pi_rows:
            pi_usage = r.pi_usage if isinstance(r, PiCallRow) and r.pi_usage is not None else {}
            pi_cost = r.pi_cost if isinstance(r, PiCallRow) and r.pi_cost is not None else {}
            values.extend(pi_usage.get(key, "") if pi_usage.get(key) is not None else ""
                          for key in pi_usage_keys)
            values.extend(pi_cost.get(key, "") if pi_cost.get(key) is not None else ""
                          for key in pi_cost_keys)
        profile_values = [
            r.profile_running_words.get(p) if r.profile_running_words.get(p) is not None else ""
            for p in profile_names
        ]
        usage_values = [r.usage_duplicate, r.usage_unowned]
        output_values = values + profile_values + usage_values
        w.writerow(["" if value is None else value for value in output_values])
    return out.getvalue()


def render_detailed_text(rows: list[CallRow]) -> str:
    """Human-readable one-row-per-event report; use render_detailed_csv for
    spreadsheet/import workflows where stable columns matter more than width.
    A USAGE_STATE legend under the table names the ownership states.
    """
    pi_rows = [row for row in rows if isinstance(row, PiCallRow)]
    pi_usage_keys = _pi_dimension_keys(
        rows, "pi_usage", ("input", "cacheRead", "cacheWrite", "output", "reasoning", "totalTokens"),
    )
    pi_cost_keys = _pi_dimension_keys(
        rows, "pi_cost", ("input", "output", "cacheRead", "cacheWrite", "total"),
    )
    headers = ("#", "TIME", "KIND", "USAGE_STATE", "DURATION", "IN", "CACHE_W", "CACHE_R", "OUT",
               "COST", "MODEL", "TOOLS", "TEXT")
    if pi_rows:
        headers += tuple(f"PI_USAGE_{key}" for key in pi_usage_keys)
        headers += tuple(f"PI_COST_{key}" for key in pi_cost_keys)
    table_rows = []
    for index, row in enumerate(rows, 1):
        values = (
            str(index), _fmt_time(row.timestamp), row.kind,
            "non-owner" if row.usage_duplicate else "unowned" if row.usage_unowned else "",
            _fmt_elapsed(row.elapsed_since_prev_s),
            _display_count(row.input_tokens) if row.input_tokens is not None else "",
            _display_count(row.cache_creation_tokens) if row.cache_creation_tokens is not None else "",
            _display_count(row.cache_read_tokens) if row.cache_read_tokens is not None else "",
            _display_count(row.output_tokens) if row.output_tokens is not None else "",
            f"{row.cost_usd:.6f}" if row.cost_usd is not None else "",
            (row.model or "")[:24], ",".join(row.tools_called)[:24], row.text_preview.replace("\n", " ")[:72],
        )
        if pi_rows:
            usage = row.pi_usage if isinstance(row, PiCallRow) and row.pi_usage is not None else {}
            cost = row.pi_cost if isinstance(row, PiCallRow) and row.pi_cost is not None else {}
            values += tuple(str(usage[key]) if key in usage and usage[key] is not None else ""
                            for key in pi_usage_keys)
            values += tuple(str(cost[key]) if key in cost and cost[key] is not None else ""
                            for key in pi_cost_keys)
        table_rows.append(values)
    widths = [max(len(header), *(len(row[i]) for row in table_rows)) if table_rows else len(header)
              for i, header in enumerate(headers)]
    lines = ["  ".join(header.ljust(widths[i]) for i, header in enumerate(headers)),
             "  ".join("-" * width for width in widths)]
    lines.extend("  ".join(value.ljust(widths[i]) for i, value in enumerate(row)) for row in table_rows)
    lines.append("")
    lines.append(
        "USAGE_STATE: blank = no ownership marker; non-owner = another rendered row owns the "
        "usage; unowned = the message has usage but no rendered non-boundary owner"
    )
    return "\n".join(lines) + "\n"


_TABLE_WIDTH = 124

# compactMetadata.trigger's real observed values (dstdns 8ebff140 replay,
# E-009/E-012) -> the reader-facing label. "Steered" over "Manual" to match
# design-context-lifecycle-experiments.md's own established taxonomy
# ("steered compaction": `/compact <prompt>` or equivalent, semantic,
# operator-directed). "LLM-Endpoint" is the second field, always this value
# today (every real compaction this package can currently observe went
# through the real Anthropic endpoint) -- kept as its own field, not folded
# into the first, so a future substitution (E-010's endpoint-control idea,
# or a mechanical nyxloom-authored compaction) has a place to show up
# without changing this line's shape.
_COMPACT_LABEL = {"auto": "Auto", "manual": "Steered"}

_COMPACT_PREFIX = "/compact"


def _compaction_label(b: Block) -> str:
    """The bracketed trigger-text a merged `kind="compaction"` block shows
    in place of prose, e.g. `[Steered, LLM-Endpoint, 928,592→16,599 tok,
    185.2s]` -- moved inline (2026-09-10, operator feedback) from what used
    to be a separate full-width divider line, so the compaction is an
    ordinary row like any other rather than special-cased chrome.
    """
    label = _COMPACT_LABEL.get(b.compact_trigger, b.compact_trigger or "unknown")
    detail = ""
    if b.compact_pre_tokens is not None and b.compact_post_tokens is not None:
        detail = f", {b.compact_pre_tokens:,}→{b.compact_post_tokens:,} tok"
        if b.compact_duration_ms is not None:
            detail += f", {b.compact_duration_ms / 1000.0:.1f}s"
    return f"[{label}, LLM-Endpoint{detail}]"


def _fmt_elapsed(seconds: float | None) -> str:
    if seconds is None:
        return ""
    seconds = max(0, seconds)
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h{m:02d}m"
    if m:
        return f"{m}m{s:02d}s"
    return f"{s}s"


def _fmt_time(ts: str) -> str:
    dt = _parse_ts(ts)
    return dt.strftime("%H:%M:%S") if dt else ""


def _is_suppressed(b: Block) -> bool:
    """A block not worth its own row in the condensed view. Real compactions
    no longer hit this at all -- `build_blocks`'s own
    `_coalesce_compaction_clusters` already turned them into a normal, fully
    visible `kind="compaction"` row -- so what's left here is only the
    leftover case that coalescing deliberately declines to touch: a
    LIFECYCLE_MARKER or bare `/compact <prompt>` dispatch block that was NOT
    part of any real compaction's cluster (no `compactMetadata` anywhere in
    its run). That shouldn't normally happen, but if it does, it's still
    pure boundary furniture with nothing of its own to show.
    """
    if b.trigger_kind == "lifecycle":
        return True
    return b.trigger_kind in ("operator", "qa") and b.trigger_text_preview.strip().lower().startswith(_COMPACT_PREFIX)


def _row_duration_s(start: str, end: str) -> float | None:
    a, b = _parse_ts(start), _parse_ts(end)
    return (b - a).total_seconds() if a and b else None


def render_condensed(blocks: list[Block]) -> str:
    """Two lines per (non-suppressed) block, meant to fit a whole session's
    shape on one page: the block's FIRST REAL RESPONSE (its own individual
    tokens -- the actual cache-warmth signal a summed row hides; see
    Block's own docstring for why this is the first response, not the
    trigger row itself) and, only when the block had more than one real
    call, a second indented row aggregating every TRAILING call after it. A
    real compaction is an ordinary `kind="compaction"` row like any other
    (see `build_blocks`'s `_coalesce_compaction_clusters`), its own
    trigger/pre/post/duration stats folded into the bracketed trigger-text
    field rather than a separate divider.

    `dur` is each printed row's OWN span, not a gap to some other row: on
    the numbered row, trigger timestamp -> first-response timestamp (how
    long this ask took to get answered); on the `↳agents` row,
    first-response timestamp -> the block's own end timestamp (how long the
    trailing agent work that followed took).

    The `#` column numbers every PRINTED row, not one number per block --
    a block with trailing agent work prints two lines (its own trigger row,
    then `↳agents`) and both get their own number (operator feedback,
    2026-09-10: an unnumbered `↳agents` row made it impossible to reference
    it directly). The footer's own "N rows shown" still counts BLOCKS, not
    printed lines -- it can be smaller than the highest `#` printed whenever
    any block had trailing agent work.
    """
    lines = [
        (
            "cp = checkpoint-scored assistant turns; minor = other (non-checkpoint) assistant prose turns; "
            "calls = unique responses; non-owner = rows whose usage another rendered row owns; "
            "unowned = the message has usage but no rendered non-boundary owner; "
            "row 1/block = the first real response (cache_r/cache_w here is the actual cache-warmth signal); "
            "dur = this row's own span (start of its first call to the return of its last), not a gap to the next row"
        ),
        (
            "in = fresh (uncached) input tokens; cache_w = newly cached this call; cache_r = served from cache "
            "(also input tokens, just already-cached ones -- in + cache_w + cache_r = this call's real input size)"
        ),
        (
            f"{'#':>3} {'kind':<11} {'time':<8} {'dur':>7} {'calls':>5} {'non-owner':>10} {'unowned':>8} {'cp':>3} {'minor':>5} "
            f"{'in':>8} {'cache_w':>8} {'cache_r':>8} {'out':>7} {'peak_ctx':>9}  trigger text"
        ),
        "-" * _TABLE_WIDTH,
    ]

    shown = 0
    line_no = 0  # every PRINTED row's own number, trigger and ↳agents alike
    total_calls = total_cp = total_minor = 0
    total_duplicates = total_unowned = 0
    total_in: int | None = 0
    total_cache_w: int | None = 0
    total_cache_r: int | None = 0
    total_out: int | None = 0
    total_peak_ctx: int | None = 0

    for b in blocks:
        total_calls += (1 if b.has_response else 0) + b.n_trailing_calls
        total_duplicates += b.n_duplicate_rows
        total_unowned += b.n_unowned_rows
        total_cp += b.n_checkpoints
        total_minor += b.n_minor_updates
        total_in = _add_recorded(total_in, _add_recorded(
            b.first_response_input_tokens if b.has_response else 0,
            b.sum_input_tokens if b.n_trailing_calls else 0,
        ))
        total_cache_w = _add_recorded(total_cache_w, _add_recorded(
            b.first_response_cache_creation_tokens if b.has_response else 0,
            b.sum_cache_creation_tokens if b.n_trailing_calls else 0,
        ))
        total_cache_r = _add_recorded(total_cache_r, _add_recorded(
            b.first_response_cache_read_tokens if b.has_response else 0,
            b.sum_cache_read_tokens if b.n_trailing_calls else 0,
        ))
        total_out = _add_recorded(total_out, _add_recorded(
            b.first_response_output_tokens if b.has_response else 0,
            b.sum_output_tokens if b.n_trailing_calls else 0,
        ))
        if b.has_response or b.n_trailing_calls:
            if total_peak_ctx is None or b.peak_context_size is None:
                total_peak_ctx = None
            else:
                total_peak_ctx = max(total_peak_ctx, b.peak_context_size)

        if _is_suppressed(b):
            continue
        shown += 1
        line_no += 1
        own_dur = _row_duration_s(b.trigger_timestamp, b.first_response_timestamp) if b.has_response else None
        lines.append(
            f"{line_no:>3} {b.trigger_kind:<11} {_fmt_time(b.trigger_timestamp):<8} "
            f"{_fmt_elapsed(own_dur):>7} {(1 if b.has_response else 0):>5} {b.n_duplicate_rows:>10} {b.n_unowned_rows:>8} "
            f"{0:>3} {0:>5} "
            f"{_display_count(b.first_response_input_tokens if b.has_response else None):>8} "
            f"{_display_count(b.first_response_cache_creation_tokens if b.has_response else None):>8} "
            f"{_display_count(b.first_response_cache_read_tokens if b.has_response else None):>8} "
            f"{_display_count(b.first_response_output_tokens if b.has_response else None):>7} "
            f"{_display_count(b.first_response_context_size if b.has_response else None):>9}  {b.trigger_text_preview}"
        )
        if b.n_trailing_calls or b.tool_call_counts:
            line_no += 1
            trailing_dur = _row_duration_s(b.first_response_timestamp, b.end_ts)
            top_tools = sorted(b.tool_call_counts.items(), key=lambda kv: -kv[1])[:4]
            tool_summary = ", ".join(f"{t}×{n}" for t, n in top_tools)
            lines.append(
                f"{line_no:>3} {'  ↳agents':<11} {'':<8} {_fmt_elapsed(trailing_dur):>7} "
                f"{_display_count(b.n_trailing_calls if b.n_trailing_calls else None):>5} "
                f"{'':>10} {'':>8} {b.n_checkpoints:>3} {b.n_minor_updates:>5} "
                f"{_display_count(b.sum_input_tokens if b.n_trailing_calls else None):>8} "
                f"{_display_count(b.sum_cache_creation_tokens if b.n_trailing_calls else None):>8} "
                f"{_display_count(b.sum_cache_read_tokens if b.n_trailing_calls else None):>8} "
                f"{_display_count(b.sum_output_tokens if b.n_trailing_calls else None):>7} "
                f"{_display_count(b.peak_context_size if b.n_trailing_calls else None):>9}  {tool_summary}"
            )

    if total_calls == 0:
        total_in = total_cache_w = total_cache_r = total_out = total_peak_ctx = None
    lines.append("-" * _TABLE_WIDTH)
    lines.append(
        f"{'':>3} {'':<11} {'':<8} {'':>7} {total_calls:>5} {total_duplicates:>10} {total_unowned:>8} {total_cp:>3} {total_minor:>5} "
        f"{_display_count(total_in):>8} {_display_count(total_cache_w):>8} "
        f"{_display_count(total_cache_r):>8} {_display_count(total_out):>7} "
        f"{_display_count(total_peak_ctx):>9}  "
        f"({shown} rows shown, {len(blocks)} blocks total) "
        f"(non-owner rows excluded: {total_duplicates}; unowned rows excluded: {total_unowned})"
    )
    return "\n".join(lines) + "\n"


def pi_call_ledger(rows: list[CallRow]) -> list[dict[str, Any]]:
    """The exact recorded Pi usage/cost blocks, one entry per assistant row."""
    return [
        {"marker": row.marker, "usage": row.pi_usage, "cost": row.pi_cost}
        for row in rows
        if isinstance(row, PiCallRow) and row.pi_is_assistant
    ]


def render_pi_call_ledger(rows: list[CallRow]) -> str:
    """Readable source ledger for Pi report-sheet's compact overview."""
    ledger = pi_call_ledger(rows)
    if not ledger:
        return ""
    lines = ["Pi recorded per-call usage and cost (source dimensions; null means absent):"]
    for call in ledger:
        lines.append(
            f"  {call['marker']} usage={json.dumps(call['usage'], sort_keys=True, separators=(',', ':'))} "
            f"cost={json.dumps(call['cost'], sort_keys=True, separators=(',', ':'))}"
        )
    return "\n".join(lines) + "\n"
