"""Claude Code adapter -- ~/.claude/projects/<project>/<session>.jsonl.

Schema facts this adapter relies on (verified directly against real session
files during this tool's design, not from documentation):

- One JSON object per line. Relevant top-level `type` values: "user",
  "assistant", "system" (plus a long tail of harness bookkeeping types --
  mode, bridge-session, attachment, last-prompt, atis-latch, ai-title,
  queue-operation, cost-state, file-history-* -- all ignored here).
- `assistant` messages carry message.content as a list of blocks: "text",
  "thinking", "tool_use". A message with BOTH tool_use and text blocks is
  common (the model narrates, then calls a tool) -- text blocks are always
  emitted as ASSISTANT_TEXT regardless; classifier.py, not this adapter,
  decides whether a given block reads as a checkpoint.
- `user` messages are mostly synthetic tool_result feedback, not real
  operator input -- in one 10k-line real session, 1753 of 1812 "user"-type
  records were tool_result, only 58 were a real typed prompt. Real operator
  text has message.content as a plain string (or a list containing exactly
  one "text" block); harness-injected framing (a context-usage report, a
  local-command-caveat notice, "session continued from...") is marked
  `isMeta: true` or `isVisibleInTranscriptOnly: true` and is excluded here
  rather than treated as operator intent. A Ctrl+C interrupt injects its own
  synthetic `user`-type record ("[Request interrupted by user]") carrying a
  top-level `interruptedMessageId`; excluded the same way -- it is harness
  bookkeeping, not something the operator typed.
- A real API-level failure (429 rate limit, `overloaded_error`, etc.) is an
  `assistant`-type record too (`model: "<synthetic>"`, `isApiErrorMessage:
  true`, `error`/`apiErrorStatus` giving the kind/HTTP status), indistin-
  guishable from genuine model prose without checking that flag -- verified
  against a real 429 ("You've hit your session limit ... resets 12:20am
  (UTC)", `error: "rate_limit"`, `apiErrorStatus: 429`). Tagged as its own
  ASSISTANT_TEXT with a `[API ERROR: ...]` prefix (still assistant-channel
  content, just not model-generated) rather than a new EventKind, so
  classifier.has_finding_signal's own dedicated pattern keeps it regardless
  of length -- a rate-limit notice is usually one short line, exactly what
  select()'s length filter would otherwise silently drop, and the fact a
  session actually stalled on a real API error is never noise.
- Claude Code wraps slash-command invocations in the operator's own text as
  `<command-name>NAME</command-name>` (+ optional `<command-message>` /
  `<command-args>`); `/compact` and `/clear` specifically are promoted to
  LIFECYCLE_MARKER since they bound what a resume ever needs to look past.
- AskUserQuestion: the tool_use lives on an assistant turn; its answer
  arrives later as a `user`-type tool_result whose `tool_use_id` matches.
  Verified on a real 4-question batch: the harness ALREADY renders every
  question+answer pair into one string ('"Q1"="A1", "Q2"="A2", ...') --
  this adapter uses that string verbatim rather than re-deriving pairing
  from tool_use.input.questions.
- `system` records with `subtype: "compact_boundary"`, and `user` records
  with top-level `isCompactSummary: true`, mark an auto-compaction; both
  become LIFECYCLE_MARKER (selection never looks earlier than the nearest
  one -- that content is already a different kind of artifact).
- Branch points (a parentUuid with >1 child) were investigated directly:
  every one found was a parallel-tool-call fan-out artifact (one assistant
  turn issuing several tool calls forces a tree structure onto what is
  really a fan-out), never message-edit/retry branching, and file order was
  confirmed strictly timestamp-monotonic. Since this adapter discards all
  tool_use/tool_result content except AskUserQuestion answers anyway, that
  branching is invisible here -- this is a straight top-to-bottom scan,
  deliberately NOT parentUuid-chain-aware. Genuine message-edit/resubmit
  branching was not observed and is not specifically handled; if it turns
  out to matter, this is the place to add it.
- A dispatched Agent-tool subagent's own conversation lives in a SEPARATE
  file, `<project>/<session>/subagents/agent-<agentId>.jsonl` (reachable
  from the Agent tool's own `output_file` result, a symlink typically ending
  in `.output` rather than `.jsonl` -- see sniff()'s docstring), paired with
  an `agent-<agentId>.meta.json` sidecar (agentType, isFork, description,
  toolUseId, spawnDepth). The TOP-LEVEL interactive session file never
  contains this subagent's content inline and never carries an `agentId`
  itself (verified: 59/59 real top-level files on this machine, zero
  isSidechain=true records and zero agentId values among them) -- dispatch
  leaves no trace in the parent file beyond the Agent tool_use/tool_result
  pair that requested it.
- **Nested subagents (a subagent that itself dispatches another subagent
  via the Agent tool) get their own separate file too** -- verified
  directly, not assumed: real sessions were found where a subagent's own
  file uses the Agent tool, and the resulting child file exists as a FLAT
  SIBLING under the SAME top-level session's `subagents/` directory (no
  `subagents/.../subagents/...` nesting in the path). The parent-child link
  is carried EXTERNALLY, in the child's `.meta.json` (`spawnDepth`: 1 =
  dispatched directly from the interactive session, 2 = dispatched from
  within another subagent, etc. -- a real session showed the histogram
  {1: 34, 2: 3}, confirming multi-level nesting occurs) and `toolUseId`
  (cross-referenced against the Agent-tool tool_use block ids found inside
  the presumed PARENT's own file to establish the actual edge -- confirmed
  concretely on real data: a depth-1 subagent file containing 4 Agent
  tool_use blocks, two of which matched the `toolUseId` of two sibling
  depth-2 `.meta.json` files). isSidechain does NOT carry this signal --
  it is `true` uniformly for every record at every depth, so it tells you
  "this file is someone's subagent," never which one dispatched it or how
  deep. Lineage/depth is a `.meta.json`-only fact.
"""

from __future__ import annotations

import json
import re
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import agentcomms, shellcmd, toolresult
from ..config import ExtractConfig
from ..events import EventKind, NormalizedEvent
from ..record_projection import ProjectedRecord
from ..sessions import SessionNode

name = "claude-code"


def project_record(
    record: dict[str, Any], *, source_path: Path | None = None, session_id: str = "",
    parent_session_id: str | None = None, subagent_id: str | None = None,
    cwd: str | None = None,
) -> tuple[ProjectedRecord, ...]:
    """Shared search/extract projection for one Claude transcript record."""
    from ..record_projection import project_jsonl_record

    return project_jsonl_record(
        "claude", record, source_path=source_path, session_id=session_id,
        parent_session_id=parent_session_id, subagent_id=subagent_id, cwd=cwd,
    )

# The only top-level record types that can carry conversation content --
# everything else in this file's long tail (mode, bridge-session,
# attachment, file-history-*, ...) is harness bookkeeping. Named here
# because both the whole-file loader below and follow.py's incremental
# tailer must agree exactly on what counts as a record, or their record
# numbering (and therefore a uuid-less record's fallback marker) drifts.
_CONVERSATION_TYPES = ("user", "assistant", "system")


@dataclass(frozen=True, slots=True)
class AgentLineage:
    """Resolved parent edge shared by family discovery and usage reporting."""

    agent_id: str
    parent_agent_id: str | None
    parent_is_root: bool
    status: str
    candidate_agent_ids: tuple[str | None, ...]
    claimed_parent_agent_id: str | None
    tool_use_id: str | None


def resolve_agent_lineage(
    agent_metadata: dict[str, dict[str, Any]],
    tool_use_owners: dict[str, set[str | None]],
    *,
    known_agent_ids: set[str],
    root_available: bool,
) -> dict[str, AgentLineage]:
    """Resolve source-level Claude parent edges without timestamp guesses.

    A valid ``parentAgentId`` wins when it agrees with the available
    ``toolUseId`` owners (or when that source has no owner record). Otherwise
    only a unique tool-use owner is accepted. Missing and ambiguous edges stay
    unresolved for callers to expose; ``spawnDepth`` is descriptive and never
    invents a parent.
    """
    result: dict[str, AgentLineage] = {}
    for agent_id in sorted(known_agent_ids):
        metadata = agent_metadata.get(agent_id, {})
        claimed = metadata.get("parentAgentId")
        claimed = (
            claimed
            if isinstance(claimed, str) and claimed and "/" not in claimed and "\\" not in claimed
            else None
        )
        tool_use_id = metadata.get("toolUseId")
        tool_use_id = (
            tool_use_id
            if isinstance(tool_use_id, str) and tool_use_id and "/" not in tool_use_id and "\\" not in tool_use_id
            else None
        )
        owners = set(tool_use_owners.get(tool_use_id, set())) if tool_use_id else set()
        candidates = tuple(sorted(owners, key=lambda owner: (owner is not None, owner or "")))

        parent_agent_id: str | None = None
        parent_is_root = False
        if claimed is not None and claimed in known_agent_ids:
            if not owners or claimed in owners:
                parent_agent_id = claimed
                status = "resolved_parent_agent_id"
            elif len(owners) == 1:
                owner = next(iter(owners))
                if owner is None and root_available:
                    parent_is_root = True
                    status = "resolved_tool_use_id_parent_metadata_conflict"
                elif owner is not None and owner in known_agent_ids:
                    parent_agent_id = owner
                    status = "resolved_tool_use_id_parent_metadata_conflict"
                else:
                    status = "unresolved_unknown_parent"
            else:
                status = "unresolved_parent_conflict"
        elif claimed is not None:
            if len(owners) == 1:
                owner = next(iter(owners))
                if owner is None and root_available:
                    parent_is_root = True
                    status = "resolved_tool_use_id_parent_metadata_conflict"
                elif owner is not None and owner in known_agent_ids:
                    parent_agent_id = owner
                    status = "resolved_tool_use_id_parent_metadata_conflict"
                else:
                    status = "unresolved_unknown_parent"
            else:
                status = "unresolved_unknown_parent"
        elif tool_use_id is None:
            status = "unresolved_missing_lineage_metadata"
        elif len(owners) > 1:
            status = "unresolved_ambiguous_tool_use"
        elif not owners:
            status = "unresolved_missing_tool_use_owner"
        else:
            owner = next(iter(owners))
            if owner is None and root_available:
                parent_is_root = True
                status = "resolved_tool_use_id"
            elif owner is not None and owner in known_agent_ids:
                parent_agent_id = owner
                status = "resolved_tool_use_id"
            else:
                status = "unresolved_missing_parent_source"

        result[agent_id] = AgentLineage(
            agent_id=agent_id,
            parent_agent_id=parent_agent_id,
            parent_is_root=parent_is_root,
            status=status,
            candidate_agent_ids=candidates,
            claimed_parent_agent_id=claimed,
            tool_use_id=tool_use_id,
        )
    return result

_COMMAND_NAME_RE = re.compile(r"<command-name>([^<]*)</command-name>", re.IGNORECASE)
_TOOL_USE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_LEADING_CAVEAT_RE = re.compile(r"\A\s*<local-command-caveat>.*?</local-command-caveat>\s*", re.IGNORECASE | re.DOTALL)
# command-args is deliberately NOT in this strip set: its inner content is
# the operator's own typed argument text (e.g. "/review please check the
# auth module"), not harness noise -- see _strip_harness_tags, which
# unwraps it to plain text instead of discarding it. task-notification IS
# noise (a controller-injected background-agent push, never operator
# intent) and belongs here so it's removed wherever it appears in a
# message, not just when it's the entire message (see the docstring above
# on the "task-notification is pure noise" finding).
_HARNESS_TAG_RE = re.compile(
    # First branch: an opening tag (attributes allowed -- a real
    # task-notification carries e.g. id="...") through to its matching
    # close tag via backreference, so both the tag AND its body are
    # removed. Second branch is the fallback for a tag with no matching
    # close anywhere in the text (malformed/truncated content) or a
    # genuinely self-closing tag -- strips just the tag itself, since
    # there is no body to consume.
    r"<(local-command-caveat|local-command-stdout|command-name|command-message|task-notification)"
    r"\b[^>]*>.*?</\1>"
    r"|<(local-command-caveat|local-command-stdout|command-name|command-message|task-notification)\b[^>]*/?>",
    re.IGNORECASE | re.DOTALL,
)
_COMMAND_ARGS_RE = re.compile(r"<command-args>(.*?)</command-args>", re.IGNORECASE | re.DOTALL)
_LIFECYCLE_COMMANDS = {"compact", "clear"}

# Mirrors stats.py's own _COMPACT_LABEL -- same trigger vocabulary
# (compactMetadata.trigger is "manual" for an operator-issued /compact,
# "auto" for the harness's own auto-compaction), a distinct dict because
# stats.py's is capitalized for a table column ("Steered"/"Auto") while this
# one reads as prose inside a bracketed hint ("steered"/"automatic"). Not
# shared code on purpose -- see this module's and lossless.py's own "each
# reads independently" design point; both call the same underlying concept
# by name only, not by an imported constant.
_COMPACTION_TRIGGER_WORD = {"manual": "steered", "auto": "automatic"}


def _compaction_boundary_label(rec: dict) -> str:
    """Text for a compact_boundary record's own LIFECYCLE_MARKER (2026-09-11,
    operator direction: "the compaction step itself should only be present
    as hint `[compaction: steered|automatic happened]`... the extract prose
    should never include the content of the compaction itself -- it would
    be repetitive, we concat all text before"). compactMetadata (present on
    every real compact_boundary record) carries the real token/duration
    facts -- format mirrors stats.py's own _compaction_label bracket
    ("just like our extract-report", operator's own words) rather than the
    record's own `content` field, which is always just the fixed literal
    string "Conversation compacted" (verified against real dstdns session
    data), never the actual multi-KB retained-context summary -- that lives
    on the SEPARATE isCompactSummary record this adapter already hints-only
    ("[compact summary]", unchanged by this feature)."""
    meta = rec.get("compactMetadata") or {}
    trigger = meta.get("trigger")
    word = _COMPACTION_TRIGGER_WORD.get(trigger, trigger or "unknown")
    pre, post, dur_ms = meta.get("preTokens"), meta.get("postTokens"), meta.get("durationMs")
    detail = f", {pre:,}→{post:,} tok, {(dur_ms or 0) / 1000.0:.1f}s" if pre is not None and post is not None else ""
    return f"[compaction: {word} happened{detail}]"

def _split_qa_pairs(text: str, questions: list[Any]) -> list[tuple[str, str]] | None:
    """Best-effort re-split of the harness's own flattened tool_result
    string ('"Q1"="A1", "Q2"="A2", ...') back into (question, answer) pairs,
    anchored on each question's OWN verbatim text from
    tool_use.input.questions -- unambiguous, no quote-escaping guesswork
    needed. Returns None (render the raw string unmodified) the moment an
    expected marker isn't found, e.g. a harness rendering change this
    adapter hasn't seen yet.
    """
    pairs: list[tuple[str, str]] = []
    pos = 0
    for i, q in enumerate(questions):
        qtext = q.get("question") if isinstance(q, dict) else None
        if not qtext:
            return None
        marker = f'"{qtext}"='
        idx = text.find(marker, pos)
        if idx == -1:
            return None
        start = idx + len(marker)
        if i + 1 < len(questions):
            next_q = questions[i + 1]
            next_qtext = next_q.get("question") if isinstance(next_q, dict) else None
            if not next_qtext:
                return None
            end = text.find(f'"{next_qtext}"=', start)
            if end == -1:
                return None
            segment = text[start:end].rstrip()
            if segment.endswith(","):
                segment = segment[:-1].rstrip()
        else:
            # Last question: the harness always wraps the answer value in
            # its own matching quotes immediately after "="; whatever
            # trailing prose it appends afterward starts right after that
            # closing quote. Observed to vary ("Read the answers
            # carefully..." vs "You can now continue with these answers in
            # mind.") -- anchoring on the quote pairing itself, not specific
            # wording, is robust to that.
            remainder = text[start:]
            if remainder.startswith('"'):
                close = remainder.find('"', 1)
                segment = remainder[1:close] if close != -1 else remainder[1:]
            else:
                segment = remainder
        answer = segment.strip()
        if len(answer) >= 2 and answer.startswith('"') and answer.endswith('"'):
            answer = answer[1:-1]
        pairs.append((qtext, answer))
        pos = start
    return pairs or None


def _rejected_qa_question_text(line: str) -> str | None:
    """Decode a quoted question row from Claude's rejection envelope."""
    stripped = line.strip()
    if not stripped.startswith("- "):
        return None
    try:
        value = json.loads(stripped[2:])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, str) else None


def _split_rejected_qa_pairs(
    text: str, questions: list[Any],
) -> list[tuple[str, str | None]] | None:
    """Parse the IDE's rejected-question reply envelope.

    When a user asks to clarify an `AskUserQuestion` batch, Claude Code can
    return a tool-result message headed by ``Questions asked:`` with one
    ``Answer:`` or ``(No answer provided)`` row per question. This is a
    different shape from the usual flattened ``"Q"="A"`` response. Parse
    only when every question supplied by the original tool call is present
    and each row has a recognized answer form; otherwise let the caller keep
    the source text intact.
    """
    heading = "Questions asked:"
    heading_at = text.find(heading)
    if heading_at < 0:
        return None

    lines = text[heading_at + len(heading):].splitlines()
    index = 0
    pairs: list[tuple[str, str | None]] = []
    for question in questions:
        qtext = question.get("question") if isinstance(question, dict) else None
        if not isinstance(qtext, str) or not qtext:
            return None
        while index < len(lines) and _rejected_qa_question_text(lines[index]) != qtext:
            if (lines[index].strip().startswith("- ")
                    or lines[index].strip().startswith("Answer:")
                    or lines[index].strip() == "(No answer provided)"):
                return None
            index += 1
        # The matching question row and its answer row must both exist. This
        # single boundary check handles both an absent question and a final
        # question with no following answer.
        if index + 1 >= len(lines):
            return None
        index += 1

        answer_line = lines[index].strip()
        if answer_line == "(No answer provided)":
            pairs.append((qtext, None))
            index += 1
            continue
        if not answer_line.startswith("Answer:"):
            return None

        first_line = answer_line.partition(":")[2].lstrip()
        answer_lines = [first_line] if first_line else []
        index += 1
        while index < len(lines):
            line = lines[index]
            stripped = line.strip()
            if (_rejected_qa_question_text(line) is not None
                    or stripped == "(No answer provided)"):
                break
            if stripped.startswith(("- ", "Answer:")):
                return None
            answer_lines.append(stripped)
            index += 1
        answer = "\n".join(answer_lines).strip()
        if not answer:
            return None
        pairs.append((qtext, answer))

    if any(line.strip() for line in lines[index:]):
        return None
    return pairs or None


def _format_qa_pairs(text: str, questions: list[Any]) -> str:
    """Render an AskUserQuestion tool_result as, per question: an
    `INTERVIEW: <question text>` block with its displayed header, option
    labels and descriptions, and multi-select behavior, then
    `OPERATOR: <the actual answer>` -- a batch answering several questions
    at once gets one such block per question, blank line between blocks
    (operator-reported, 2026-09-10: the harness's
    own verbatim '"Q"="A"'-joined string was unreadable; INTERVIEW: prefix
    added 2026-09-11, operator direction, so a question line reads as a
    labeled question at a glance, distinct from the OPERATOR: answer below
    it and from unprefixed prose elsewhere in the render). Falls back to
    the raw string unmodified if re-splitting doesn't line up (see
    _split_qa_pairs) -- never raises, never silently drops content it
    couldn't parse.
    """
    if not questions:
        return text
    pairs = _split_qa_pairs(text, questions)
    if pairs is None:
        pairs = _split_rejected_qa_pairs(text, questions)
    if pairs is None:
        return text
    blocks = []
    for (qtext, answer), q in zip(pairs, questions):
        prompt = _format_askuserquestion_prompt(q)
        lines = prompt.splitlines() if prompt is not None else [f"INTERVIEW: {qtext}"]
        lines.append("")
        lines.append(f"OPERATOR: {answer if answer is not None else '(No answer provided)'}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _format_askuserquestion_prompt(question: Any) -> str | None:
    """Render one Claude Code UI question at the record where it was shown."""
    if not isinstance(question, dict):
        return None
    qtext = question.get("question")
    if not isinstance(qtext, str) or not qtext:
        return None
    lines = [f"INTERVIEW: {qtext}"]
    header = question.get("header")
    if isinstance(header, str) and header:
        lines.append(f"Header: {header}")
    options = question.get("options")
    if isinstance(options, list):
        for option in options:
            label = option.get("label") if isinstance(option, dict) else None
            if isinstance(label, str) and label:
                description = option.get("description")
                if (isinstance(description, str) and description
                        and description != label):
                    lines.append(f"- {label}: {description}")
                else:
                    lines.append(f"- {label}")
    if question.get("multiSelect") is True:
        lines.append("Multiple selections are allowed.")
    return "\n".join(lines)


_SNIFF_SCAN_LINES = 50


def session_metadata(path: Path) -> dict[str, Any] | None:
    """Return source-declared session identity and cwd from the transcript.

    The first line is often housekeeping (``mode``, ``bridge-session``)
    without a parent UUID, so inspect the same bounded prefix as ``sniff``.
    Filesystem errors propagate: project matching must not turn an unreadable
    transcript into a false non-match.
    """
    with Path(path).open("r", encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if i >= _SNIFF_SCAN_LINES:
                break
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and "sessionId" in obj and "parentUuid" in obj:
                return {
                    "session_id": obj.get("sessionId"),
                    "cwd": obj.get("cwd"),
                }
    return None


def has_conversation_records(path: Path) -> bool:
    """Whether a bounded transcript prefix contains conversation-shaped rows.

    Project discovery uses this to report a malformed or metadata-less Claude
    transcript without treating the escaped project-directory name as proof of
    membership. Read errors propagate so the caller can mark the scope
    indeterminate.
    """
    with Path(path).open("r", encoding="utf-8", errors="replace") as source:
        for index, line in enumerate(source):
            if index >= _SNIFF_SCAN_LINES:
                break
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and record.get("type") in _CONVERSATION_TYPES:
                return True
    return False


def launch_run_references(path: Path) -> tuple[tuple[str, Path], ...]:
    """Return controller run logs explicitly named by Bash launch records.

    This is a bounded-memory source scan used by family resolution. It reads
    no tool results and does not render an extract; each path is reconstructed
    by the same launcher parser that ``agent_comms`` uses for AGENT-IN events.
    """
    references: list[tuple[str, Path]] = []
    seen: set[tuple[str, Path]] = set()
    patterns = ExtractConfig().agent_launch_patterns
    with Path(path).open("r", encoding="utf-8", errors="replace") as source:
        for line in source:
            if '"Bash"' not in line or '"tool_use"' not in line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict) or record.get("type") != "assistant":
                continue
            message = record.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                if block.get("name") != "Bash":
                    continue
                tool_input = block.get("input")
                command = tool_input.get("command") if isinstance(tool_input, dict) else None
                if not isinstance(command, str):
                    continue
                reference = agentcomms.launch_run_reference(
                    command, record.get("cwd"), patterns,
                )
                if reference is None:
                    continue
                run_id, run_path = reference
                identity = (run_id, run_path)
                if identity not in seen:
                    seen.add(identity)
                    references.append(identity)
    return tuple(references)


def sniff(path: Path) -> bool:
    """Recognize a Claude transcript by its source-declared session id."""
    try:
        return session_metadata(path) is not None
    except OSError:
        return False


def list_sessions(path: Path) -> list[str]:
    return [str(path)]


def _file_timestamps(path: Path) -> tuple[int, str | None, str | None]:
    records = _load_records(path)
    first_ts = records[0].get("timestamp") if records else None
    last_ts = records[-1].get("timestamp") if records else None
    return len(records), first_ts, last_ts


def tool_use_ids_in_message(message: dict[str, Any]) -> set[str]:
    """Return safe tool-use IDs from one message for lineage joins."""
    content = message.get("content")
    if not isinstance(content, list):
        return set()
    return {
        block["id"] for block in content
        if isinstance(block, dict)
        and block.get("type") == "tool_use"
        and isinstance(block.get("id"), str)
        and _TOOL_USE_ID_RE.fullmatch(block["id"])
    }


def _tool_use_ids(path: Path) -> set[str]:
    """Every safe tool-use ID found in assistant records in this file."""
    ids: set[str] = set()
    for rec in _load_records(path):
        if rec.get("type") != "assistant":
            continue
        message = rec.get("message")
        if isinstance(message, dict):
            ids.update(tool_use_ids_in_message(message))
    return ids


def list_agents(path: Path) -> list[SessionNode]:
    """Discovery for `nyxloom extract-sessions` -- the whole family rooted
    at path's top-level session, whether path itself is that top-level
    file or one specific sub-agent's own file (see module docstring's
    "Nested subagents" section for the on-disk layout this walks, and
    E-015 for how it was verified against real data).

    Parent edges use the shared source-level resolver: a consistent
    `parentAgentId` first, otherwise a unique `toolUseId` owner. Ambiguous
    and missing edges remain visible with no invented parent. `spawnDepth`
    is retained as descriptive metadata and never creates an edge.
    """
    from ..sessions import SessionNode

    if path.parent.name == "subagents":
        session_dir = path.parent.parent
        root_file = session_dir.parent / f"{session_dir.name}.jsonl"
    else:
        root_file = path
        session_dir = path.parent / path.stem

    root_id = str(root_file)
    nodes = []
    if root_file.exists():
        count, first_ts, last_ts = _file_timestamps(root_file)
        root_metadata = session_metadata(root_file) or {}
        nodes.append(SessionNode(
            id=root_id, parent_id=None, depth=0, label="(interactive session)",
            path=root_id, record_count=count, first_ts=first_ts, last_ts=last_ts,
            cwd=(root_metadata.get("cwd") if isinstance(root_metadata.get("cwd"), str) else None),
        ))

    subagents_dir = session_dir / "subagents"
    meta_files = sorted(subagents_dir.glob("agent-*.meta.json")) if subagents_dir.is_dir() else []
    transcript_files = sorted(subagents_dir.glob("agent-*.jsonl")) if subagents_dir.is_dir() else []
    if not root_file.exists() and not meta_files:
        return nodes
    if not meta_files and not transcript_files:
        return nodes

    agent_files = {
        path.stem.removeprefix("agent-"): path for path in transcript_files
    }
    for meta_path in meta_files:
        agent_id = meta_path.name[len("agent-"): -len(".meta.json")]
        agent_files.setdefault(agent_id, subagents_dir / f"agent-{agent_id}.jsonl")
    candidate_files = ([root_file] if root_file.exists() else []) + [
        f for f in agent_files.values() if f.exists()
    ]
    tool_use_owners: dict[str, set[str | None]] = {}
    for f in candidate_files:
        owner = None if f == root_file else f.stem.removeprefix("agent-")
        for tid in _tool_use_ids(f):
            tool_use_owners.setdefault(tid, set()).add(owner)

    metadata_by_agent: dict[str, dict[str, Any]] = {}
    for meta_path in meta_files:
        agent_id = meta_path.name[len("agent-"): -len(".meta.json")]
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            meta = {}
        metadata_by_agent[agent_id] = meta if isinstance(meta, dict) else {}
    known_agent_ids = {
        meta_path.name[len("agent-"): -len(".meta.json")]
        for meta_path in meta_files
    } | {
        agent_id for agent_id in agent_files
    }
    lineage = resolve_agent_lineage(
        metadata_by_agent,
        tool_use_owners,
        known_agent_ids=known_agent_ids,
        root_available=root_file.exists(),
    )

    for agent_id in sorted(known_agent_ids):
        jsonl_path = agent_files[agent_id]
        meta = metadata_by_agent.get(agent_id, {})
        spawn_depth = meta.get("spawnDepth")
        edge = lineage[agent_id]
        if edge.parent_is_root:
            parent_id = root_id
        elif edge.parent_agent_id is not None:
            parent_path = agent_files.get(edge.parent_agent_id)
            parent_id = str(parent_path) if parent_path is not None else None
        else:
            parent_id = None
        label = meta.get("description") or meta.get("agentType") or "(sub-agent)"
        if spawn_depth is not None:
            label = f"{label} (spawnDepth {spawn_depth})"
        count, first_ts, last_ts = _file_timestamps(jsonl_path) if jsonl_path.exists() else (0, None, None)
        child_metadata = session_metadata(jsonl_path) if jsonl_path.exists() else None
        child_cwd = child_metadata.get("cwd") if isinstance(child_metadata, dict) else None
        nodes.append(SessionNode(
            id=str(jsonl_path), parent_id=parent_id,
            depth=spawn_depth if isinstance(spawn_depth, int) else 1,
            label=label, path=str(jsonl_path),
            record_count=count, first_ts=first_ts, last_ts=last_ts,
            cwd=child_cwd if isinstance(child_cwd, str) else None,
        ))
    return nodes


def _strip_harness_tags(text: str) -> str:
    text = _COMMAND_ARGS_RE.sub(r"\1", text)  # unwrap, don't discard
    return _HARNESS_TAG_RE.sub("", text).strip()


def is_harness_tag_only(text: str) -> bool:
    """True when `text` consists ENTIRELY of harness-tag framing
    (`<task-notification>`, `<command-name>`, `<local-command-caveat>`,
    etc. -- see _HARNESS_TAG_RE) with nothing left once stripped -- the
    exact condition parse() itself uses (`if not cleaned: continue`) to
    drop a record without ever emitting a NormalizedEvent for it. Exposed
    (not just `_strip_harness_tags` directly) for extract-debug's own
    reason-labeling (debug_diff.py): a lossless block matching this is
    real, precisely-known noise, not a guess -- distinct from the
    checkpoint/length-based reasons debug_diff otherwise reconstructs,
    which only approximate select()'s per-event decision.
    """
    return not _strip_harness_tags(text)


def _command_name(text: str) -> str | None:
    # Anchored to the actual start of the message (past an optional leading
    # caveat block) -- a real slash-command invocation always begins the
    # message that way. An unanchored search would also match prose merely
    # *mentioning* "<command-name>compact</command-name>" mid-sentence
    # (this tool's own docs/tests are full of that literal string), which
    # would misclassify ordinary narration as a real /compact and hard-stop
    # the backward walk there.
    head = _LEADING_CAVEAT_RE.sub("", text, count=1).lstrip()
    m = _COMMAND_NAME_RE.match(head)
    if not m:
        return None
    return m.group(1).strip().lstrip("/").lower()


def is_conversation_record(rec: dict[str, Any]) -> bool:
    """Whether this raw record is one parse() would even look at -- see
    _CONVERSATION_TYPES. Public because follow.py's tailer decides the same
    thing about each newly-arrived line."""
    return rec.get("type") in _CONVERSATION_TYPES


def _load_records(path: Path) -> list[dict[str, Any]]:
    # Keep the adapter and the shared usage projection on one JSONL source
    # universe. Different UTF-8 recovery rules can otherwise make their
    # filtered source_seq/Event.seq indexes drift after one corrupt row.
    from ..usage_records import iter_jsonl_records

    records: list[dict[str, Any]] = []
    for _line_index, record in iter_jsonl_records(path):
        if is_conversation_record(record):
            records.append(record)
    return records


def has_primary_thread(path: Path) -> bool:
    """Whether this file has any non-sidechain record -- the auto-detected
    signal parse() uses to decide whether isSidechain records are noise to
    drop or ARE the conversation (a dispatched sub-agent's own transcript,
    where every record is isSidechain=true). See parse()'s own comment for
    the exhaustive 59/59 + 358/358 real-data verification behind it.

    Exposed for follow.py, which has to know this before the first tailed
    record arrives: it is a property of the whole file, unanswerable from
    one newly-appended line.
    """
    return any(not r.get("isSidechain") for r in _load_records(path))


@dataclass
class StreamState:
    """The only cross-record state parse_record() needs, so a forward
    stream can carry it the way parse()'s own whole-file pre-passes do.

    `askuserquestion_inputs` accumulates as AskUserQuestion tool_use blocks
    arrive; a real answer always arrives LATER as a tool_result naming the
    same id, so registering forward is enough (parse() keeps its own
    pre-pass as well -- the registration is idempotent).
    """

    has_primary_thread: bool = True
    askuserquestion_inputs: dict[str, list[Any]] = field(default_factory=dict)
    # tool_use id -> (tool name, one-line call summary), so a later
    # tool_result (error / stop record) can name the call it answers.
    # Registered unconditionally as tool_use blocks arrive; an unknown id
    # (a follow stream whose call predates its anchor) degrades to "tool".
    tool_calls: dict[str, tuple[str, str]] = field(default_factory=dict)
    # An `Intent: ...` text line seen as the latest assistant block of message
    # `pending_intent_msg`, waiting to be paired with an Edit/Write call of the
    # SAME message (Claude Code writes one record per content block, all
    # sharing message.id). Cleared by any other block or user record.
    pending_intent: str = ""
    pending_intent_msg: str | None = None
    # The already-emitted ASSISTANT_TEXT event that carries the pending Intent
    # line (full text, Intent line included) and the prose before that line.
    # The line is removed from the prose ONLY when it is actually paired to an
    # Edit/Write call (round-3 ruling D5): an unpaired Intent line is content.
    pending_intent_event: NormalizedEvent | None = None
    pending_intent_rest: str = ""


def _remember_askuserquestion(rec: dict[str, Any], state: StreamState) -> None:
    """Carry the question metadata needed by a later tool_result."""
    if rec.get("type") != "assistant":
        return
    for block in rec.get("message", {}).get("content", []) or []:
        if (isinstance(block, dict) and block.get("type") == "tool_use"
                and block.get("name") == "AskUserQuestion" and block.get("id")):
            tool_input = block.get("input")
            questions = (
                tool_input.get("questions") if isinstance(tool_input, dict) else None
            )
            state.askuserquestion_inputs[block["id"]] = (
                questions if isinstance(questions, list) else []
            )


def prime_stream_state(path: Path, state: StreamState, upto_bytes: int) -> None:
    """Seed forward-only parsing with question metadata before its anchor.

    A follow stream starts after phase 1, but Claude Code can answer an
    AskUserQuestion in a newly-appended record whose tool_use was already in
    the phase-1 prefix. Replaying only that prefix's tiny cross-record state
    prevents the answer from being mistaken for ordinary tool noise. This is
    one startup read, bounded by the caller's anchor; JsonlTailer remains the
    only reader used on every subsequent poll.
    """
    if upto_bytes <= 0:
        return
    consumed = 0
    with ExitStack() as stack:
        try:
            handle = stack.enter_context(Path(path).open("rb"))
        except OSError:
            return
        for raw_line in handle:
            next_consumed = consumed + len(raw_line)
            if next_consumed > upto_bytes:
                break  # the anchor itself may be in the middle of a line
            consumed = next_consumed
            try:
                rec = json.loads(raw_line)
            except (TypeError, ValueError):
                continue
            if not isinstance(rec, dict) or not is_conversation_record(rec):
                continue
            if rec.get("isSidechain") and state.has_primary_thread:
                continue
            _remember_askuserquestion(rec, state)


def update_interview_pending(rec: dict[str, Any], pending: dict[str, str]) -> str | None:
    """Track unanswered AskUserQuestion tool calls across a record stream;
    return the question text when THIS record leaves one outstanding.

    `pending` maps an AskUserQuestion tool_use id -> its first question's
    text, and is owned by the caller (follow.py) so state lives with the
    stream, not in module scope. Uses the same pairing this adapter already
    relies on everywhere else -- the question is a tool_use on an assistant
    turn, its answer a LATER `user`-type tool_result carrying the matching
    `tool_use_id` -- so "asked but not yet answered" is a real structural
    fact here, not a heuristic on prose.

    This is the one genuinely structural "needs you" signal in this adapter
    family. **No equivalent exists in the Codex or opencode schema as
    currently understood** (both adapters' own "Known gaps" notes say so:
    neither has a structured-question tool this package has identified), so
    follow.py's interview_pending signal is Claude-Code-only rather than
    guessed at for the others.
    """
    rtype = rec.get("type")
    content = (rec.get("message") or {}).get("content")

    if rtype == "assistant":
        asked: str | None = None
        for block in content or []:
            if (isinstance(block, dict) and block.get("type") == "tool_use"
                    and block.get("name") == "AskUserQuestion" and block.get("id")):
                tool_input = block.get("input")
                questions = (
                    tool_input.get("questions")
                    if isinstance(tool_input, dict) else None
                )
                first = questions[0] if isinstance(questions, list) and questions else None
                text = first.get("question") if isinstance(first, dict) else None
                pending[block["id"]] = text or "(question)"
                asked = pending[block["id"]]
        return asked

    if rtype == "user" and isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                pending.pop(block.get("tool_use_id"), None)
    return None


def _tool_call_label(
    name: str, tool_input: Any, mode: str, intent: str = "", call: str | None = None,
) -> str | None:
    """One tool_use block -> its rendered event text under `mode` (see
    ExtractConfig.tool_call_mode), or None when the mode renders nothing
    for it. Never includes the tool result. `intent` is the call's resolved
    intent (its own field, or a paired `Intent:` line); `call` the cleaned
    one-line call."""
    if mode == "none":
        return None
    head = f"[tool call: {name}]"
    if mode == "label":
        return head
    if mode == "label-intent":
        return head + (f" {intent}" if intent else "")
    if mode == "intent":
        return f"{head} {intent}" if intent else None
    if call is None:
        call = toolresult.summarize_call(name, tool_input)
    if mode == "intent-or-call":
        text = intent or call
    else:  # "call"
        text = call
    return f"{head} {text}" if text else head


def _tool_call_event(
    name: str, tool_input: Any, config: ExtractConfig, seq: int, uuid: str, ts: str,
    paired: str = "",
) -> NormalizedEvent | None:
    """The TOOL_CALL event for one tool_use block (None = nothing rendered).
    Applies `--strip-cd-prefix`/`--path-aliases` before truncation, pairs an
    `Intent:` line for Edit/Write, and tags the event (`tool`, `tool_kind`,
    `tool_file`, `tool_intent` in meta) for the collapse stage (compress.py).
    `--edit-calls omit` drops edits; `--effect-calls always` prints an
    outside-effect Bash command even when the mode would show only intent;
    collapsing edits/reads keeps their events even without an intent."""
    mode = config.tool_call_mode
    if mode == "none":
        return None
    aliases = config.path_aliases
    intent = toolresult.tool_intent(tool_input, aliases)
    if not intent and paired:
        intent = toolresult.apply_aliases(paired, aliases)[:240]
    call = toolresult.summarize_call(
        name, tool_input, strip_cd_prefix=config.strip_cd_prefix, aliases=aliases,
    )
    kind = toolresult.tool_kind(name, tool_input, config.effect_patterns, config.effect_scp_uploads)
    if kind == "edit" and config.edit_calls == "omit":
        return None
    label = _tool_call_label(name, tool_input, mode, intent, call)
    if kind == "effect" and config.effect_calls == "always" and mode in ("intent", "intent-or-call"):
        hits = shellcmd.effect_segments(
            str(tool_input.get("command", "")), config.effect_patterns, config.effect_scp_uploads,
        )
        if config.strip_cd_prefix:
            hits = [toolresult.strip_cd(h) for h in hits]
        effect = toolresult.one_line("$ " + toolresult.apply_aliases(" ; ".join(hits), aliases), 200)
        label = f"[tool call: {name}] {effect}" + (f" -- {intent}" if intent else "")
    elif label is None and (
        (kind == "edit" and config.edit_calls == "collapse")
        or (kind == "read" and config.read_calls == "collapse")
    ):
        label = f"[tool call: {name}] {call}"
    if label is None:
        return None
    event = NormalizedEvent(seq, uuid, ts, EventKind.TOOL_CALL, label)
    event.meta["tool"] = name
    event.meta["tool_kind"] = kind
    event.meta["tool_intent"] = intent
    if kind == "edit" and isinstance(tool_input, dict):
        event.meta["tool_file"] = toolresult.apply_aliases(
            str(tool_input.get("file_path") or tool_input.get("notebook_path") or ""), aliases,
        )
    return event


def _stop_event(
    seq: int, uuid: str, ts: str, text: str,
) -> NormalizedEvent:
    """The harness's synthetic stop/denial record as a kept marker. It is a
    LIFECYCLE_MARKER (always kept) tagged boundary_type="interrupt" so it is
    neither an OPERATOR turn nor a compaction, and not a ledger boundary."""
    event = NormalizedEvent(seq, uuid, ts, EventKind.LIFECYCLE_MARKER, text)
    event.meta["boundary_type"] = "interrupt"
    return event


def _tool_result_events(
    rec: dict[str, Any], seq: int, uuid: str, ts: str, config: ExtractConfig, state: StreamState,
) -> list[NormalizedEvent]:
    """STOP markers for the harness's synthetic denial results, and (unless
    `--tool-errors hide`) a truncated rendering of every FAILED tool_result,
    independent of `--tool-calls`."""
    content = rec.get("message", {}).get("content")
    out: list[NormalizedEvent] = []
    if not isinstance(content, list):
        return out
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_result":
            continue
        tid = block.get("tool_use_id")
        if tid in state.askuserquestion_inputs:
            continue
        text = toolresult.result_text(block)
        tname, call = state.tool_calls.get(tid, ("tool", ""))
        if toolresult.is_denial(text, rec):
            what = f"{tname}: {call}" if call else tname
            out.append(_stop_event(
                seq, uuid, ts,
                f"[STOP: tool call rejected by the harness, not an operator message -- {what}]",
            ))
            continue
        if config.tool_errors == "show" and toolresult.is_failed(block, rec):
            err = toolresult.one_line(toolresult.apply_aliases(text, config.path_aliases), 240)
            # The failed call itself (cleaned) comes first, in EVERY
            # --tool-calls mode: an error line must say which call failed.
            event = NormalizedEvent(
                seq, uuid, ts, EventKind.TOOL_CALL,
                f"[tool error: {tname}] {call} => {err}" if call else f"[tool error: {tname}] {err}",
            )
            event.meta["tool_error"] = "true"
            out.append(event)
    return out


def is_framing_record(rec: dict[str, Any]) -> bool:
    """Whether a Claude user record is harness framing, not typed intent."""
    return rec.get("type") == "user" and bool(
        rec.get("isMeta") or rec.get("isVisibleInTranscriptOnly")
    )


def is_interrupted_record(rec: dict[str, Any]) -> bool:
    """Whether Claude marked this user record as its synthetic interrupt."""
    return rec.get("type") == "user" and bool(rec.get("interruptedMessageId"))


def is_api_error_record(rec: dict[str, Any]) -> bool:
    """Whether an assistant-shaped record is a harness/API error notice."""
    return rec.get("type") == "assistant" and rec.get("isApiErrorMessage") is True


def parse_record(
    rec: dict[str, Any], seq: int, fallback_marker: str, config: ExtractConfig, state: StreamState
) -> list[NormalizedEvent]:
    """One raw record -> the NormalizedEvents it yields (0, 1, or -- for an
    assistant turn with several text/thinking blocks -- more than one).

    Factored out of parse()'s own loop (2026-09-12) so follow.py's
    incremental tailer applies literally the same per-record rules to a
    newly-appended line as a full parse does; duplicating them would let
    "what counts as an event" drift between a one-shot brief and a live
    stream. `fallback_marker` is the marker to use when the record has no
    uuid of its own -- parse() passes its absolute pre-slice position (see
    its own comment on why that must be pre-slice), follow.py passes a
    stream-local token.
    """
    if rec.get("isSidechain") and state.has_primary_thread:
        return []

    uuid = rec.get("uuid") or fallback_marker
    ts = rec.get("timestamp", "")
    rtype = rec.get("type")
    events: list[NormalizedEvent] = []
    projected_records = project_record(rec)

    if rtype == "system":
        if rec.get("subtype") == "compact_boundary":
            if not any(item.kind == "lifecycle" for item in projected_records):
                return events
            # Unconditional, regardless of hide_compaction_content: the
            # record's own `content` field is always just the fixed literal
            # "Conversation compacted" (never the real retained-context
            # summary -- see _compaction_boundary_label's docstring), so
            # there is no verbatim "content" for that flag to hide here in
            # the first place -- only the trigger/token metadata that flag
            # has no reason to gate, a strict improvement over the old bare
            # "[compact boundary]" text either way.
            event = NormalizedEvent(
                seq, uuid, ts, EventKind.LIFECYCLE_MARKER, _compaction_boundary_label(rec))
            event.meta["boundary_type"] = "compaction"
            events.append(event)
        return events

    if rtype == "assistant":
        if rec.get("isCompactSummary") is True:
            projected = next((
                item for item in projected_records if item.record_type == "lifecycle_marker"
            ), None)
            if projected is not None:
                event = NormalizedEvent(
                    seq, uuid, ts, EventKind.LIFECYCLE_MARKER, "[compact summary]",
                )
                event.meta["boundary_type"] = "compaction_summary"
                return [event]
        content = rec.get("message", {}).get("content", []) or []
        projected_prose = [
            item for item in projected_records
            if item.record_type == "assistant_prose"
        ]
        _remember_askuserquestion(rec, state)

        if is_api_error_record(rec):
            # A real API-level failure (429 rate limit, overloaded_error,
            # etc.) -- Claude Code injects it as an ordinary "assistant"
            # record with model="<synthetic>", so without this check it
            # renders indistinguishably from genuine model prose despite
            # being harness/API-injected notification text, and (being
            # typically short) is exactly the shape select()'s length
            # filter silently drops -- the session-relevant fact that a
            # rate limit was actually HIT would vanish. Tagged
            # ASSISTANT_TEXT still (it IS on the assistant channel, just
            # not model-generated), with the error identity in the text
            # itself so classifier.has_finding_signal keeps it regardless
            # of length.
            text_blocks = [
                b.get("text", "") for b in content
                if isinstance(b, dict) and b.get("type") == "text"
            ]
            body = "\n".join(t for t in text_blocks if t)
            label_parts = [p for p in (rec.get("error"), rec.get("apiErrorStatus")) if p is not None]
            label = ", ".join(
                str(p) if not isinstance(p, int) else f"HTTP {p}" for p in label_parts
            )
            prefix = f"[API ERROR: {label}]" if label else "[API ERROR]"
            events.append(NormalizedEvent(
                seq, uuid, ts, EventKind.ASSISTANT_TEXT,
                f"{prefix} {body}".rstrip() if body else prefix,
            ))
            return events

        msg_id = (rec.get("message") or {}).get("id")
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                text = block.get("text", "")
                if text:
                    match_index = next(
                        (i for i, item in enumerate(projected_prose)
                         if item.text == text),
                        None,
                    )
                    if match_index is not None:
                        text = projected_prose.pop(match_index).text
                    # The shared search projection is intentionally narrower
                    # than extraction. A projection mismatch must never erase
                    # valid source prose from a read-back.
                    intent_line, rest = toolresult.paired_intent(text)
                    state.pending_intent = intent_line
                    state.pending_intent_msg = msg_id
                    text_event = NormalizedEvent(seq, uuid, ts, EventKind.ASSISTANT_TEXT, text)
                    events.append(text_event)
                    # The Intent line is stripped from this event later, and
                    # only if an Edit/Write call of the same message pairs it.
                    state.pending_intent_event = text_event if intent_line else None
                    state.pending_intent_rest = rest
            elif btype == "tool_use":
                if not any(
                    item.record_type in {"tool_input", "agent_input"}
                    for item in projected_records
                ):
                    continue
                name = str(block.get("name") or "unknown")
                tool_input = block.get("input")
                if name == "AskUserQuestion" and isinstance(tool_input, dict):
                    questions = tool_input.get("questions")
                    if isinstance(questions, list):
                        for question in questions:
                            prompt = _format_askuserquestion_prompt(question)
                            if prompt is not None:
                                events.append(NormalizedEvent(
                                    seq, uuid, ts, EventKind.QA_PAIR, prompt,
                                ))
                if block.get("id"):
                    state.tool_calls[block["id"]] = (name, toolresult.summarize_call(
                        name, tool_input, strip_cd_prefix=config.strip_cd_prefix,
                        aliases=config.path_aliases,
                    ))
                communication_events = agentcomms.agent_tool_events(
                    name, tool_input, config, seq, uuid, ts,
                )
                if name == "Bash" and isinstance(tool_input, dict):
                    command = tool_input.get("command")
                    if isinstance(command, str):
                        communication_events += agentcomms.launch_events(
                            command, rec.get("cwd"), config, seq, uuid, ts,
                        )
                if communication_events:
                    events.extend(communication_events)
                paired = ""
                if (name in toolresult.EDIT_TOOLS and state.pending_intent
                        and state.pending_intent_msg == msg_id):
                    paired = state.pending_intent
                state.pending_intent = ""
                call_event = None if communication_events else _tool_call_event(
                    name, tool_input, config, seq, uuid, ts, paired,
                )
                if call_event is not None:
                    events.append(call_event)
                    if (paired and state.pending_intent_event is not None
                            and config.tool_call_mode in ("intent", "intent-or-call")
                            and not toolresult.tool_intent(tool_input)):
                        # Paired and shown on this call: remove the line from
                        # the prose (an empty remainder drops the event in
                        # parse()). Any other case leaves the line in place.
                        state.pending_intent_event.text = state.pending_intent_rest
                        if not state.pending_intent_rest:
                            state.pending_intent_event.meta["paired_intent_emptied"] = "1"
                state.pending_intent_event = None
            elif btype == "thinking" and config.include_thinking:
                text = block.get("thinking", "")
                if text:
                    events.append(NormalizedEvent(seq, uuid, ts, EventKind.THINKING, text))
        return events

    if rtype == "user":
        state.pending_intent = ""
        if rec.get("isCompactSummary"):
            event = NormalizedEvent(seq, uuid, ts, EventKind.LIFECYCLE_MARKER, "[compact summary]")
            event.meta["boundary_type"] = "compaction_summary"
            events.append(event)
            return events

        if is_interrupted_record(rec):
            # Claude Code's OWN synthetic "[Request interrupted by user]"
            # record, injected when Ctrl+C cuts off a running response --
            # not real operator intent (operator-reported, 2026-09-10: it
            # was rendering as an ordinary all-zero OPERATOR_TEXT row,
            # indistinguishable from real content). interruptedMessageId
            # is a structural field the harness sets specifically for this
            # record, not a text-match on the message body, so this can't
            # misfire on a real prompt that happens to contain that phrase.
            return events

        content = rec.get("message", {}).get("content")
        events.extend(_tool_result_events(rec, seq, uuid, ts, config, state))

        separate_lifecycle: tuple[str, str] | None = None
        if isinstance(content, list):
            # A tool_result block for some OTHER tool call can share a
            # content list with a genuine text block (e.g. an operator
            # follow-up typed alongside residual tool output) -- the
            # tool_result is still noise, but a real text block sitting
            # next to it must not be discarded along with it.
            qa_text = None
            qa_tool_id = None
            for block in content:
                if not isinstance(block, dict):
                    continue
                if (block.get("type") == "tool_result"
                        and block.get("tool_use_id") in state.askuserquestion_inputs):
                    c = block.get("content")
                    qa_text = c if isinstance(c, str) else json.dumps(c)
                    qa_tool_id = block.get("tool_use_id")
            if qa_text is not None:
                formatted = _format_qa_pairs(qa_text, state.askuserquestion_inputs.get(qa_tool_id, []))
                events.append(NormalizedEvent(seq, uuid, ts, EventKind.QA_PAIR, formatted))
                return events
            text_blocks = [
                b["text"] for b in content
                if isinstance(b, dict) and b.get("type") == "text"
                and isinstance(b.get("text"), str)
            ]
            if not text_blocks:
                return events
            if len(text_blocks) > 1:
                leading = text_blocks[0]
                leading_command = _command_name(leading)
                raw_match = re.match(r"^/(compact|clear)(?:\s|$)", leading.lstrip(), re.I)
                if leading_command not in _LIFECYCLE_COMMANDS and raw_match:
                    leading_command = raw_match.group(1).lower()
                if leading_command in _LIFECYCLE_COMMANDS:
                    separate_lifecycle = (leading_command, leading)
                    raw_text = "\n".join(text_blocks[1:])
                else:
                    raw_text = "\n".join(text_blocks)
            else:
                raw_text = "\n".join(text_blocks)
        elif isinstance(content, str):
            raw_text = content
        else:
            return events

        if config.agent_comms != "off":
            events.extend(agentcomms.notification_events(raw_text, config, seq, uuid, ts))
            raw_text = agentcomms.notification_free_text(raw_text)

        if is_framing_record(rec):
            return events

        if toolresult.is_interrupt_text(raw_text):
            # The harness's synthetic "[Request interrupted by user for tool
            # use]" record that follows a rejected call (no
            # interruptedMessageId on it). Not operator intent; and the
            # transcript renders a user stop and a controller TaskStop alike
            # -- only .meta.json stoppedByUser tells them apart.
            events.append(_stop_event(
                seq, uuid, ts,
                f"[STOP: harness interrupt record, not an operator message -- {raw_text.strip()}]",
            ))
            return events

        projected_lifecycle = next((
            item for item in projected_records
            if item.record_type == "lifecycle_marker" and item.role == "operator"
        ), None)
        if separate_lifecycle is not None and projected_lifecycle is not None:
            separate_command, separate_text = separate_lifecycle
            cleaned_command = _strip_harness_tags(separate_text)
            if separate_command == "compact" and config.hide_compaction_content:
                label = "[compaction: steered dispatched]"
            else:
                label = f"[/{separate_command}]" + (
                    f" {cleaned_command}" if cleaned_command else ""
                )
            event = NormalizedEvent(seq, uuid, ts, EventKind.LIFECYCLE_MARKER, label)
            event.meta["boundary_type"] = (
                "clear" if separate_command == "clear" else "compact_command"
            )
            events.append(event)
        if separate_lifecycle is not None and not raw_text.strip():
            return events

        cmd = _command_name(raw_text)
        if cmd not in _LIFECYCLE_COMMANDS and projected_lifecycle is not None:
            raw_command = re.match(r"^/(compact|clear)(?:\s|$)", raw_text.lstrip(), re.I)
            if raw_command:
                cmd = raw_command.group(1).lower()
        from ..layout import strip_system_reminders
        cleaned = _strip_harness_tags(strip_system_reminders(raw_text))
        if cmd in _LIFECYCLE_COMMANDS:
            if projected_lifecycle is None:
                return events
            # An operator-issued `/compact <prompt>` dispatch's own argument
            # text is hint-only by default (2026-09-11, operator direction --
            # see _compaction_boundary_label's docstring): it almost always
            # just re-quotes a "compaction prompt" the model already produced
            # as ordinary ASSISTANT_TEXT moments earlier (unaffected by this
            # -- kept in full there, classifier.py's meta_compact scoring
            # sees to that), so repeating it here in full is exactly the
            # redundancy the operator flagged. /clear carries no such risk
            # (no KEEP-block-style argument in practice) and is left as-is.
            # --show-compaction-content (hide_compaction_content=False)
            # restores the pre-2026-09-11 verbatim behavior for either
            # command.
            if cmd == "compact" and config.hide_compaction_content:
                label = "[compaction: steered dispatched]"
            else:
                label = f"[/{cmd}]" + (f" {cleaned}" if cleaned else "")
            event = NormalizedEvent(seq, uuid, ts, EventKind.LIFECYCLE_MARKER, label)
            event.meta["boundary_type"] = "clear" if cmd == "clear" else "compact_command"
            events.append(event)
            return events
        if not cleaned:
            return events
        event = NormalizedEvent(seq, uuid, ts, EventKind.OPERATOR_TEXT, cleaned)
        if cmd is not None:
            # A slash-command invocation (e.g. a controller's
            # `/resume-usage-limited` or a review command) is operator input
            # but NOT the session's goal: the readback layout's goal anchor
            # (layout.py) skips records carrying this tag.
            event.meta["slash_command"] = cmd
        events.append(event)

    return events


def parse(path: Path, session_id: str, config: ExtractConfig) -> list[NormalizedEvent]:
    all_records = _load_records(path)

    # Tag every record with its absolute position in the full (unsliced)
    # file BEFORE any --since/--until slicing, and use that absolute
    # position -- never a position re-numbered from 0 after slicing -- as
    # the uuid fallback everywhere below. A record's real marker is its
    # uuid, falling back to f"line{i}" when absent; resolution must
    # replicate the exact fallback used when a marker was originally
    # emitted, or a marker from a uuid-less record (e.g. a system record in
    # some real sessions) resolves to the WRONG record on a later run once
    # an earlier --since has already sliced the list once. Concretely: if
    # emission re-enumerated the post-slice list from 0, a record's fallback
    # marker would depend on how many prior --since hops had already been
    # applied, so the same physical record could mint a different marker on
    # every chained run -- and a later run resolving an old marker against
    # a freshly re-parsed (unsliced) file would then land on the wrong
    # record entirely, silently re-emitting content already flushed to a
    # prior snapshot. Absolute, pre-slice position is stable across any
    # number of chained --since/--until runs since every run re-parses the
    # same on-disk file from scratch.
    indexed = list(enumerate(all_records))

    # These two values describe the whole transcript, not only the requested
    # output span. A --since cut may begin after the AskUserQuestion tool_use
    # that gives a later tool_result its QA_PAIR shape, and it may leave only
    # sidechain records in the visible suffix even though the file has a
    # primary thread. Derive both before slicing so one-shot extraction has
    # the same state as a forward parse of the complete file.
    has_primary_thread = any(not r.get("isSidechain") for r in all_records)
    askuserquestion_inputs: dict[str, list[Any]] = {}
    for rec in all_records:
        if rec.get("isSidechain") and has_primary_thread:
            continue
        if rec.get("type") != "assistant":
            continue
        for block in rec.get("message", {}).get("content", []) or []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "AskUserQuestion":
                tid = block.get("id")
                if tid:
                    tool_input = block.get("input")
                    questions = (
                        tool_input.get("questions")
                        if isinstance(tool_input, dict) else None
                    )
                    askuserquestion_inputs[tid] = questions if isinstance(questions, list) else []

    since_idx = None
    if config.since_marker is not None:
        since_idx = next((i for i, r in indexed if (r.get("uuid") or f"line{i}") == config.since_marker), None)
        if since_idx is None:
            raise ValueError(
                f"--since marker {config.since_marker!r} not found as a uuid in {path}"
            )

    until_idx = None
    if config.until_marker is not None:
        until_idx = next((i for i, r in indexed if (r.get("uuid") or f"line{i}") == config.until_marker), None)
        if until_idx is None:
            raise ValueError(
                f"--until marker {config.until_marker!r} not found as a uuid in {path}"
            )

    # isSidechain targeting is auto-detected from the file's OWN content, not
    # a CLI flag (an earlier --include-sidechain flag was removed 2026-09-11,
    # operator design critique: the shared `nyxloom extract` surface should
    # stay adapter-agnostic -- "adapters solve the CLI specifics," not expose
    # a Claude-Code-only vocabulary word on the generic command). The signal
    # this replaces it with was verified exhaustively, not assumed: every
    # top-level interactive session file on this machine (59/59) has
    # isSidechain False/absent on EVERY record; every dispatched Agent-tool
    # subagent's own dedicated file (.../subagents/agent-<id>.jsonl, 358/358)
    # has isSidechain=True on EVERY record. Zero exceptions in either
    # direction -- no file mixes the two. So a file with no non-sidechain
    # record present has no "primary thread" to distinguish sidechain
    # content FROM -- dropping it there would silently zero out an entire
    # otherwise-valid file (exit 0, no warning), which is never the right
    # default. A file that DOES have a primary thread keeps the original
    # behavior of dropping sidechain records as noise (their originally-
    # documented case: parallel tool-call fan-out branches interleaved with
    # the real conversation -- not reproduced in this machine's corpus, but
    # the logic below still defends against it if a future session has it).
    # Net effect: targeting a specific subagent's own conversation is just
    # `nyxloom extract <path to that agent's file>` -- same as targeting any
    # other adapter's session, no separate flag required. See this module's
    # own docstring for the nested-subagent (subagent-spawns-subagent) case.
    state = StreamState(
        has_primary_thread=has_primary_thread, askuserquestion_inputs=askuserquestion_inputs
    )
    events: list[NormalizedEvent] = []
    epoch = 1
    for abs_i, rec in indexed:
        record_events = parse_record(rec, abs_i, f"line{abs_i}", config, state)
        if any(event.meta.get("boundary_type") == "clear" for event in record_events):
            epoch += 1
        for event in record_events:
            event.meta["epoch"] = str(epoch)
        if since_idx is not None and abs_i <= since_idx:
            continue
        if until_idx is not None and abs_i > until_idx:
            continue
        events.extend(record_events)

    # A text event that held only a paired Intent line (shown on its call).
    events = [e for e in events if not e.meta.get("paired_intent_emptied")]
    return agentcomms.dedupe_events(events)
