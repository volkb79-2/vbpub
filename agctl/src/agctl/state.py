"""The session state word: ONE closed vocabulary, emitted as the last line of a session's turn.

Why a closed set (AGC-25, DESIGN section 3a): an interactive session has no ``READY run=…`` /
``YIELD run=…`` / ``DONE|PARTIAL|BLOCKED`` equivalent — those belong to AGENTS. So a controller
(or any interactive session) is invisible to a mechanical reader: ctlstat's Progress column and
NL-97's "is this a good compaction point" both have to guess from git and files, and cannot tell
"working quietly" from "waiting for a human".

The answer is a tag, not prose::

    STATE session=<id or name> at=<UTC> phase=<CLOSED SET> next="<120 chars>"

Three rules make it usable by a program, and each is enforced here rather than documented and
hoped for:

1. ``phase`` is a CLOSED set. A new phase needs a code change (and so a test), never a silent
   extension by the session that invented one — otherwise the reader is back to interpreting
   prose.
2. The line is emitted as the LAST line and matched by its prefix. A reader therefore never
   sees a tag that a session quoted in the middle of a status report.
3. **The tag is a CLAIM, and it corroborates, never replaces, file and git evidence.** Every
   reader in this package scores effects; a session that says ``phase=AT-BOUNDARY`` while its
   worktree is dirty is described by the worktree, with the tag shown beside it and marked
   unconfirmed. :func:`parse` returns exactly that shape — a claim with the fields a caller
   needs to check it — and never a conclusion.
"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass

# The closed set, in the order a session passes through them. AT-BOUNDARY and READY-FOR-COMPACT
# are the two a reader must be able to answer "is compaction cheap here" from; AWAITING-DECISION
# is the one for "is this waiting on a human"; BLOCKED is an external obstacle, never a budget
# stop (DESIGN section 7's rule for agents, applied to a session).
PHASES: tuple[str, ...] = (
    "CONVERGING",  # work in progress, no boundary yet
    "IMPLEMENTING",  # a job is dispatched or a change is being written
    "AT-BOUNDARY",  # a clean step boundary: nothing half-edited
    "READY-FOR-COMPACT",  # at a boundary AND the handover/STATE/guidance are written
    "READY-TO-IMPLEMENT",  # boundary, work chosen, not started
    "AWAITING-DECISION",  # waiting on a human; cannot proceed
    "BLOCKED",  # an external obstacle, not a decision and not a budget stop
)
# The phases a reader may treat as "compaction is cheap here". A file boundary alone is not
# enough: READY-FOR-COMPACT asserts the handover exists, which AT-BOUNDARY deliberately does not.
COMPACT_READY_PHASES: frozenset[str] = frozenset({"READY-FOR-COMPACT"})
# ... and the ones that mean "a human is the blocker", which is the other question asked.
AWAITING_HUMAN_PHASES: frozenset[str] = frozenset({"AWAITING-DECISION", "BLOCKED"})

PREFIX = "STATE "
# A GC-25's own number, not configuration: the limit is what makes `next` a next STEP rather
# than a paragraph, and a caller-selectable one would let a session opt out of the rule it
# exists to enforce. It lives in code (and in the test that pins it), never in a config file.
NEXT_LIMIT = 120  # characters

# The session id is an opaque token: it may be a Claude session uuid, a pane id, a controller
# name, or a short label a reader greps for. No whitespace (it would split the field) and no
# quote (it would end the next field early); everything else passes.
_SESSION_RE = re.compile(r"[^\s\"`<>]+")

# `next` is a quoted value. A `"` inside it is refused rather than escaped: every consumer of
# this format is a grep or a split, and both read `\"` as an end-quote plus junk, so an escape
# nobody unescapes is a field that silently loses its tail.
_NEXT_RE = re.compile(r'"([^"]*)"')

# `at` is a UTC instant. Two shapes are accepted because two writers exist: the shell's
# `date -u +%FT%TZ` and a Python `isoformat()`, which omits the trailing Z when naive UTC.
_AT_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-]00:00)")


class StateError(ValueError):
    """A state line that cannot be rendered or parsed. The message names the field."""


def phase_hint() -> str:
    """The closed set as one line, for a refusal that must name the alternatives."""

    return ", ".join(PHASES)


@dataclass(frozen=True)
class SessionState:
    """One parsed (or to-be-rendered) session state word.

    ``session`` and ``phase`` are required because a line missing either answers no question;
    ``at`` defaults to the render time and is ``None`` when the source line did not carry one
    (older writers), so a reader can say "time unknown" instead of inventing one.
    """

    session: str
    phase: str
    next: str = ""
    at: str | None = None

    def __post_init__(self) -> None:
        if self.phase not in PHASES:
            raise StateError(
                f"phase {self.phase!r} is not in the closed set; use one of: " + phase_hint()
            )
        if not _SESSION_RE.fullmatch(self.session):
            raise StateError(
                f"session {self.session!r} must be non-empty and free of whitespace and quotes"
            )
        if len(self.next) > NEXT_LIMIT:
            raise StateError(f"next is {len(self.next)} characters; the limit is {NEXT_LIMIT}")
        if '"' in self.next:
            raise StateError('next must not contain a double quote; consumers split on it')
        if "\n" in self.next or "\r" in self.next:
            # The claim IS the last line: a newline inside `next` would split it in
            # two, and a reader that matches whole lines would keep only the half
            # that happens to start with the prefix.
            raise StateError("next must be one line; a newline inside it splits the claim")

    @property
    def compacts_cheaply(self) -> bool:
        """Whether this phase says a compaction point is cheap. A claim, not a measurement."""

        return self.phase in COMPACT_READY_PHASES

    @property
    def awaits_human(self) -> bool:
        """Whether this phase says a human is the blocker. A claim, not a measurement."""

        return self.phase in AWAITING_HUMAN_PHASES

    def render(self, at: str | None = None) -> str:
        """The one line, ready to be a session's last output line (``at`` stamped if absent)."""

        stamp = at or self.at or utc_now()
        if not _AT_RE.fullmatch(stamp):
            raise StateError(f"at {stamp!r} must be a UTC instant like 2026-12-14T13:20:00Z")
        parts = [PREFIX.rstrip(), f"session={self.session}", f"at={stamp}", f"phase={self.phase}"]
        parts.append(f'next="{self.next}"')
        return " ".join(parts)


def utc_now() -> str:
    """The current instant in the one shape this module writes: ``YYYY-MM-DDTHH:MM:SSZ``."""

    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(line: str) -> SessionState:
    """Parse ONE state line (without its newline) or raise :class:`StateError`.

    The caller is expected to have chosen the line (see :func:`last_state_line`); this function
    refuses a line that is not a state line at all, so a wrong line can never parse as "empty
    state" and be reported as one.
    """

    text = line.strip()
    if not text.startswith(PREFIX):
        raise StateError(f"not a state line: {text[:40]!r} does not start with {PREFIX!r}")
    body = text[len(PREFIX) :]

    session = _scalar(body, "session")
    phase = _scalar(body, "phase")
    at = _scalar(body, "at")
    if session is None:
        raise StateError("state line has no session= field")
    if phase is None:
        raise StateError("state line has no phase= field")
    next_text = ""
    next_match = re.search(r"\bnext=" + _NEXT_RE.pattern, body)
    if next_match is not None:
        next_text = next_match.group(1)
    return SessionState(session=session, phase=phase, next=next_text, at=at)


def _scalar(body: str, field: str) -> str | None:
    """The bare value of ``field=`` in `body`, or ``None`` when the field is absent.

    A field is matched at a word boundary so ``session=`` never matches inside ``next="`` prose.
    An unquoted value ends at whitespace; a quoted one is not accepted for these fields because
    only ``next`` is free text.
    """

    match = re.search(rf"(?:^|\s){re.escape(field)}=(\S+)", body)
    if match is None:
        return None
    return match.group(1).strip('"')


def last_state_line(text: str) -> str | None:
    """The LAST line of `text` that starts with the prefix, or ``None`` when there is none.

    "Last" and "starts with" are both load-bearing: a session quotes earlier tags in its prose
    (``it printed `STATE …` ``), and a reader that scanned the whole transcript, or matched the
    prefix anywhere in a line, would answer from a quotation. This is the same
    absence-for-emptiness distinction as AGENTS' ``YIELD``/``READY`` readers.
    """

    found: str | None = None
    for line in text.splitlines():
        if line.startswith(PREFIX):
            found = line
    return found


def read_transcript(text: str) -> SessionState | None:
    """The state claimed by the last state line of a transcript, or ``None`` when it carries none.

    ``None`` means "this session never said", which a reader must render as ``unknown`` —
    never as ``CONVERGING``, the default phase, which would claim work is happening.
    """

    line = last_state_line(text)
    if line is None:
        return None
    return parse(line)


def last_claim(text: str) -> SessionState | None:
    """The last line of `text` that both starts with the prefix AND parses.

    A writer appends, so a reader can arrive mid-write and see a truncated final
    line (`STATE session=s at=2026-12-14T0`). That line is not a claim — it is an
    incomplete write — so it must be SKIPPED, not raised on and not returned
    half-formed. Walking backwards also keeps the "last wins" rule for a file that
    accumulated many claims.

    This is the counterpart to :func:`parse`, which deliberately refuses a line
    that is not a state line: the difference is that `parse` is handed ONE line
    by a caller that chose it, while this function is handed a file that may be
    mid-append. Nothing that fails to parse is ever returned as empty state.
    """

    for line in reversed(text.splitlines()):
        if not line.startswith(PREFIX):
            continue
        try:
            return parse(line)
        except StateError:
            continue
    return None
