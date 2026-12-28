#!/usr/bin/env python3
"""``ctl compact`` — the whole self-compaction path as ONE operation.

Record §16.1: self-compact is not "write three files, then launch a helper". It is one verb whose
whole sequence runs inside it, and it either completes or fails naming the step it could not
establish. Everything an agent used to do by hand - append a handover block, rotate the state file
against its read cap, write the guidance and the resume prompt, launch the detached helper, verify
the receipt - happens here, in this order:

  1. PREFLIGHT  the pane exists, is a Claude Code pane, is idle, and its input line is clear.
                A pane that is mid-turn REFUSES (exit 3) rather than having text typed into a
                busy editor. Nothing is written before this passes.
  2. PERSIST    the HANDOFF block (prepended, newest first, superseding the previous one), the
                STATE section (appended, rotating the oldest sections into the archive when the
                file would exceed its read cap), the compaction guidance and the resume prompt.
  3. CHECK      the mechanical facts an agent used to re-verify by hand: the block and the state
                total against their EFFECTIVE read caps (the ones `resume-read.sh` applies after
                scaling - REPORTED per file with the share a successor receives, never a refusal),
                the archive holds exactly what was
                rotated out, the guidance names a first action, the resume prompt names a file
                that exists, and no element was written twice.
  4. COMPACT    launch h-claude-compact.sh DETACHED (setsid, never a child of this shell) and
                report its log path and pid.
  5. RETURN     one JSON object: every path written, the caps, the archive totals, the tmux state
                that was read, and the helper's identity - so the caller learns in the SAME call
                whether the prompt field was clear and whether the compaction was started.

WHY a tool and not a prompt instruction: this is the antipattern the operator named (AGC-21).
Every agent, on every handover, used to hand-assemble this with `cat >>`, `mv`, a heredoc python
snippet and a re-read. One verb, one failure vocabulary, no intermediate state to hand-verify.

Exit codes: 0 the whole path completed and the helper is launched · 2 a precondition this tool
cannot establish (bad arguments, unreadable cap config, a file it may not write) · 3 the pane is
not ready (busy, not a Claude pane, or a draft in the input line) - NOTHING was written ·
4 every file was written but the helper could not be launched (the files are the recovery).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
RESUME_BLOCK_RE = re.compile(r"^## RESUME HERE #(\d+)\b", re.MULTILINE)
SECTION_RE = re.compile(r"^## ", re.MULTILINE)

# CTL-223: A SECTION'S ORDER IS STATED, NOT INFERRED FROM THE DATE IN ITS HEADING.
#
# `resume-read.sh`'s `state_body_direction` guesses which end is newest from the DATE text of the
# first and last `## ` heading. That guess cannot be right for every file, and the estate proves it:
# 13 live STATE files are authored in THREE styles (5 append-oldest-first, 5 prepend-newest-first,
# 3 standing-block-plus-log), and `assay/STATE.md` carries NO dated heading at all, so it is served
# by the "no dates" fallback rather than by any statement of order. The fix is not a fifth
# heuristic: the AUTOMATED writer stamps every section it writes with a monotonic `seq`, and the
# reader serves the DECLARED order when the marker is present, falling back to today's date
# heuristic (unchanged) when it is not. A hand-curated file therefore keeps working byte-for-byte,
# and a `ctl compact`-written one stops depending on its headings.
#
# The marker is deliberately ONE integer in the existing heading, not a new heading syntax or a
# front-matter block: it adds no line to a file the reader slices by bytes, survives every
# markdown tool, and is greppable. This is the non-DB step CTL-223 named; a DB remains an idea.
STATE_SEQ_RE = re.compile(r"\s+seq\s+(\d+)\s*$")

# F1 (fresh review 2026-12-25): THE ROTATION POINTER IS REPLACEABLE, NOT PREAMBLE.
#
# Defined HERE, beside the other heading/line patterns. `pointer_text` is written by the f-string in
# `append_state_section`; this pattern must match that function's OWN output exactly or a rotation
# would carry the previous pointer forever -- the accumulation this regex exists to strip. Keep the
# wording in step with that f-string (an ANCHORED `match()` is NOT enough: the pointer sits BELOW
# the title on every real file, so it is stripped with `subn`, wherever in the preamble it lands).
#
# B1 (fresh review, 2026-12-25 -- MY OWN F1 FIX REINTRODUCED THE CTL-225 LOSS). The first version
# of this pattern was `re.DOTALL` with two unbounded `.*?` fields, and under DOTALL `.*?` matches
# ACROSS NEWLINES. So the span ran from ANY "Sections above this line" down to ANY "…capped at N B"
# and consumed every line in between. `ctl state rotate` writes its own pointer in the SAME leading
# position (`ctl-state-rotate.py:90`), and `ctl compact --self` runs that verb as its fold before
# appending here -- so a file carries: rotate-pointer, then the title + `Role:` authority paragraph,
# then compact-pointer. On the next pass the strip ate BOTH pointers AND the title/authority text
# between them, writing it to NEITHER the live file NOR the archive. MEASURED: title SURVIVED False,
# `Role:` paragraph SURVIVED False, residual `'## newest\nx\n'` -- reachable in ordinary production
# use. That is precisely the data loss CTL-225 exists to prevent.
#
# THE FIX: ONE line, anchored at BOTH ends, no cross-line wildcards (`[^\n]*` cannot span a newline
# even without DOTALL, and `re.MULTILINE` lets `^`/`$` mean line bounds). The trailing `\n\n` is
# ACCEPTED, not demanded: a revision of the writer's wording must not silently make the strip inert
# (the old pattern matched 0 hits on the rotate verb's wording and on a pointer not followed by a
# blank line, so those files accumulated a pointer per pass).
ROTATION_POINTER_RE = re.compile(
    r"^# Sections above this line were rotated to [^\n]*? by ctl compact at "
    r"[^\n]*? \(exact text, in order; the live file is capped at \d+ B\)\.(?:\n\n|\n)",
    re.MULTILINE,
)


def highest_state_seq(text: str) -> int:
    """The highest `seq N` marker any `## ` heading in `text` declares (0 when none does).

    Only headings are scanned, and the match must END the heading line: a `seq 3` quoted inside a
    section body is prose about a seq, not a declaration. Returns 0 for a file with no markers,
    which is the signal for "this file is hand-curated -- infer, as before".
    """
    highest = 0
    for line in text.splitlines():
        if not line.startswith("## "):
            continue
        found = STATE_SEQ_RE.search(line)
        if found:
            highest = max(highest, int(found.group(1)))
    return highest


def stamp_state_seq(heading_line: str, seq: int) -> str:
    """The heading line with ` seq N` appended, replacing any marker it already carries."""
    return STATE_SEQ_RE.sub("", heading_line).rstrip() + f" seq {seq}"


# DEC-018 / DECISION-state-front-matter-20261225: the DECLARED-ORDER FRONT-MATTER, shared by EVERY
# writer (compact, rotate, edit, prune, persistence) and mirrored by resume-read.sh's reader.
# ONE definition lives here because the sibling verbs load THIS file by path (`_load_compact_authority`
# in prune/persistence, through edit/rotate) -- a second copy in a sibling would drift.
#
# The block is the TOOL'S: it sits at the FIRST bytes of STATE.md (or DECISIONS.md), is terminated
# by the closing rule line, and must fit the first 2 KB. It is regenerated by every verb that
# rewrites the file from the ordering that result actually has; no content verb may edit its lines.
FRONT_MATTER_HEADER_RE = re.compile(
    r"^# ── (STATE|DECISIONS) front-matter \(written by ctl; do not edit\) ─+$")
FRONT_MATTER_CLOSE_RE = re.compile(r"^# ─+$")
FRONT_MATTER_KEY_RE = re.compile(
    r"^# (state-order|state-seq|state-layout|decisions-order):\s*([^#]*?)(?:\s*#.*)?\s*$")
FRONT_MATTER_TERMINATOR = "# ────────────────────────────────────────────────────────────────────"
FRONT_MATTER_LIMIT = 2048
STATE_ORDER_VALUES = ("ascending", "descending")
STATE_LAYOUT_VALUES = ("log", "flat", "standing+log")
# Paths are refused with the two valid values NAMED.
STATE_ORDER_VALUES_TEXT = "ascending (newest section LAST) or descending (newest section FIRST)"
# The comment column of the key lines (column 35 in the shipped sample; the name sits at column 34-35).
FRONT_MATTER_SAMPLE_COLUMN = 34


def front_matter_header(title: str) -> str:
    return f"# ── {title} front-matter (written by ctl; do not edit) ───────────────"


def _front_matter_key_line(key: str, value: str, comment: str) -> str:
    # The shipped sample pads the value+key to the comment column when it fits; a longer value
    # (seq 123456789, standing+log) is followed by a single space so no information is lost.
    head = f"# {key}: {value}"
    return head.ljust(FRONT_MATTER_SAMPLE_COLUMN) + "# " + comment


def render_state_front_matter(order: str, seq: int, layout: str = "log") -> str:
    """The STATE front-matter block (exact format of DECISION-state-front-matter-20261225 §1)."""
    hint = "LAST" if order == "ascending" else "FIRST"
    lines = [
        front_matter_header("STATE"),
        _front_matter_key_line("state-order", order,
                               f"newest section is the {hint} one in the file"),
        _front_matter_key_line("state-seq", str(seq), "highest seq assigned so far"),
        _front_matter_key_line("state-layout", layout, "log | flat | standing+log"),
        FRONT_MATTER_TERMINATOR,
    ]
    return "\n".join(lines) + "\n"


def render_decisions_front_matter(order: str = "descending") -> str:
    """The DECISIONS front-matter block: the same block with ONE key."""
    hint = "FIRST" if order == "descending" else "LAST"
    lines = [
        front_matter_header("DECISIONS"),
        _front_matter_key_line("decisions-order", order,
                               f"newest decision is the {hint} one in the file"),
        FRONT_MATTER_TERMINATOR,
    ]
    return "\n".join(lines) + "\n"


def parse_front_matter(text: str) -> dict[str, Any]:
    """Parse the front-matter block the tools write at the FIRST bytes of a file.

    Never raises: reports `present`, `title`, `raw` (value per key, comment stripped), `end` (offset
    just past the block and the one blank line after it), `block` (the exact block text), and the
    two malformed shapes (`unclosed`, `too_long`). Validation/refusal belongs to `state_front_matter`
    and the reader, so the reader and every writer agree on what they are looking at.
    """
    info: dict[str, Any] = {"present": False, "title": None, "raw": {}, "end": 0, "block": "",
                            "unclosed": False, "too_long": False, "seq": None, "layout": None,
                            "order_raw": None}
    if not text:
        return info
    lines = text.splitlines(keepends=True)
    header = lines[0].rstrip("\r\n")
    match = FRONT_MATTER_HEADER_RE.match(header)
    if not match:
        return info
    info["present"] = True
    info["title"] = match.group(1)
    offset = 0
    closed = False
    for index, raw_line in enumerate(lines):
        line = raw_line.rstrip("\r\n")
        offset += len(raw_line)
        if index == 0:
            continue
        if FRONT_MATTER_CLOSE_RE.match(line):
            closed = True
            # One blank line after the block belongs to the block: consuming it keeps an add/remove
            # round trip LOSSLESS (the original bytes come back exactly when `--remove-front-matter`
            # is applied to a block this tool added at offset 0).
            tail = text[offset:]
            if tail.startswith("\r\n"):
                offset += 2
            elif tail.startswith("\n"):
                offset += 1
            break
        key_match = FRONT_MATTER_KEY_RE.match(line)
        if key_match:
            info["raw"][key_match.group(1)] = key_match.group(2).strip()
    if not closed:
        info["unclosed"] = True
    info["end"] = offset
    info["block"] = text[:offset]
    if offset > FRONT_MATTER_LIMIT:
        info["too_long"] = True
    raw = info["raw"]
    order_key = "decisions-order" if info["title"] == "DECISIONS" else "state-order"
    info["order_key"] = order_key
    info["has_order_key"] = order_key in raw
    info["order_raw"] = raw.get(order_key)
    if "state-seq" in raw:
        value = raw["state-seq"]
        info["seq"] = int(value) if re.fullmatch(r"\d+", value) else None
    info["layout"] = raw.get("state-layout")
    return info


def body_without_front_matter(text: str, fm: dict[str, Any] | None = None) -> str:
    """The file's content after the front-matter block (the original bytes when none is present)."""
    fm = fm if fm is not None else parse_front_matter(text)
    return text[fm["end"]:] if fm["present"] else text


def compose_with_front_matter(block: str, body: str) -> str:
    """The block FIRST, one blank line, then the body -- the only layout a writer emits."""
    return block + "\n" + body


def state_front_matter(text: str, where: Any) -> dict[str, Any]:
    """Validated STATE front-matter for a WRITER (raises Refusal naming the file on a bad block)."""
    fm = parse_front_matter(text)
    if not fm["present"]:
        return fm
    if fm["title"] != "STATE":
        raise Refusal(f"{where}: the block at the top is a {fm['title']} front-matter, not a STATE "
                      "front-matter")
    if fm["unclosed"]:
        raise Refusal(f"{where}: the STATE front-matter block has no closing '# ──…' rule line")
    if fm["too_long"]:
        raise Refusal(f"{where}: the STATE front-matter block must fit the first "
                      f"{FRONT_MATTER_LIMIT} bytes")
    older = fm["order_raw"]
    if not fm["has_order_key"] or older not in STATE_ORDER_VALUES:
        raise Refusal(f"{where}: state-order {older!r} is not valid; the only valid values are "
                      f"{STATE_ORDER_VALUES_TEXT}")
    if "state-seq" in fm["raw"] and fm["seq"] is None:
        raise Refusal(f"{where}: state-seq {fm['raw']['state-seq']!r} is not a non-negative integer")
    layout = fm["layout"]
    if layout is not None and layout not in STATE_LAYOUT_VALUES:
        raise Refusal(f"{where}: state-layout {layout!r} is not valid; the advisory values are "
                      f"{', '.join(STATE_LAYOUT_VALUES)}")
    return fm


def state_heading_seqs(text: str) -> list[int]:
    """Every ` seq N` marker on a `## ` heading, in FILE order (body only -- headings only)."""
    seqs: list[int] = []
    for line in body_without_front_matter(text).splitlines():
        if line.startswith("## "):
            found = STATE_SEQ_RE.search(line)
            if found:
                seqs.append(int(found.group(1)))
    return seqs


def seq_monotonic_violations(text: str, order: str) -> list[int]:
    """Heading seqs that break the DECLARED order (empty list = monotonic or fewer than two)."""
    seqs = state_heading_seqs(text)
    offending: list[int] = []
    for previous, current in zip(seqs, seqs[1:]):
        if order == "ascending":
            if current <= previous:
                offending.append(current)
        else:
            if current >= previous:
                offending.append(current)
    return offending


def refuse_mixed_seqs(text: str, order: str, where: Any) -> None:
    """Invariant 5 (DECISION §3): a mixed file is refused at the next verb contact."""
    offending = seq_monotonic_violations(text, order)
    if offending:
        raise Refusal(
            f"{where}: declares state-order: {order} but its heading seqs are NOT monotonic in file "
            f"order -- offending seq(s): {', '.join(str(s) for s in offending)}. A section that "
            "reuses or reverses a seq cannot be ordered; repair the file (or its seq markers) "
            "before another write")


def infer_state_order(text: str) -> str:
    """The order a hand-authored file EXHIBITS, for a lossless block add (never a guess silently:
    the verb reports `front-matter added`, and `ctl state edit` refuses to apply without a caller's
    `--declare-order`). Heading seqs first, then heading dates, then ascending (the append shape)."""
    seqs = state_heading_seqs(text)
    if len(seqs) >= 2:
        if all(a < b for a, b in zip(seqs, seqs[1:])):
            return "ascending"
        if all(a > b for a, b in zip(seqs, seqs[1:])):
            return "descending"
    dates: list[str] = []
    for line in body_without_front_matter(text).splitlines():
        if line.startswith("## "):
            found = re.search(r"[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]", line)
            if found:
                dates.append(found.group(0))
    if dates:
        if dates[-1] > dates[0]:
            return "ascending"
        if dates[0] > dates[-1]:
            return "descending"
    return "ascending"


def state_seq_for_write(text: str, fm: dict[str, Any], where: Any) -> int:
    """The next monotonic seq: `state-seq + 1` (or highest heading + 1 when the block is absent).

    A block that LAGS a heading (`state-seq 6` while a heading says `seq 9`) is refused: the two
    declarations disagree and the next seq would collide with one already in the file."""
    highest = highest_state_seq(body_without_front_matter(text))
    declared = fm.get("seq") if fm["present"] else None
    if declared is not None and declared < highest:
        raise Refusal(f"{where}: the front-matter declares state-seq {declared} but a heading in the "
                      f"same file declares seq {highest}; the block and the sections disagree")
    base = declared if declared is not None and declared > highest else highest
    return base + 1


def state_front_matter_for_result(order: str, seq: int, fm: dict[str, Any],
                                  layout: str | None = None) -> str:
    """Re-emitted block for a write, keeping an existing layout value (advisory) when valid.

    `layout` (CTL-234) is an explicit caller declaration (`ctl state edit --declare-layout`); when
    given it WINS over the existing block's value, otherwise the existing valid value is kept.
    """
    if layout is None:
        layout = fm.get("layout") if fm.get("layout") in STATE_LAYOUT_VALUES else "log"
    return render_state_front_matter(order, seq, layout or "log")


def section_seq_list(text: str) -> list[tuple[int, int | None]]:
    """(heading offset, seq or None) for every `## ` section, in FILE order."""
    out: list[tuple[int, int | None]] = []
    for match in SECTION_RE.finditer(text):
        line = text[match.start():text.find("\n", match.start()) if text.find("\n", match.start()) != -1 else len(text)]
        found = STATE_SEQ_RE.search(line.rstrip("\r"))
        out.append((match.start(), int(found.group(1)) if found else None))
    return out


def newest_section_start(ordered: list[tuple[int, int | None]], order: str) -> int:
    """Offset of the DECLARED NEWEST section: the highest `seq N` in the file.

    With NO marked section at all (a hand-authored file) the declared order's own convention
    decides: the END for ascending (what `ctl compact` appends), the START for descending. A
    marked section that is not the max can never be the newest, whatever its position."""
    if not ordered:
        return -1
    marked = [(seq, start) for start, seq in ordered if seq is not None]
    if marked:
        return max(marked)[1]
    return ordered[-1][0] if order == "ascending" else ordered[0][0]


class Refusal(Exception):
    """A step this tool could not establish. Carries its own exit status."""

    def __init__(self, message: str, exit_code: int = 2) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def compaction_helper() -> Path:
    """The helper this run launches. A SEAM, not a constant: a caller (and a witness) can point it
    at another path, so "the helper is missing" is testable without moving `SCRIPT_DIR` -- which the
    decisions module and every other helper lookup also read from, and which a test must leave
    alone. Nothing in production sets the variable; the default is the shipped file.
    """
    override = os.environ.get("COMPACT_HELPER_PATH", "")
    return Path(override) if override else SCRIPT_DIR / "h-claude-compact.sh"


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


STATE_ROOT_NAME = ".controller-state"
ROLE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def state_root(state_dir: Path) -> Path:
    """The `.controller-state` directory this path belongs to, or the path itself.

    A controller state directory is the state root, a role directory under it, or a session
    directory under `sessions/`. The ROOT is the nearest such ancestor, which is where the session
    index lives and where every role's own directory sits; a fixture or a bare directory with no
    such ancestor IS its own root. CTL-163: main keeps its plan at `<root>/main/plan.yaml` like
    every role, so no file of any role lives AT the root any more (the old root `plan.yaml` /
    `HANDOFF.md` are the frozen pre-migration lineage, migrated preserve-first).
    """
    for candidate in [state_dir, *state_dir.parents]:
        if candidate.name == STATE_ROOT_NAME:
            return candidate
    return state_dir


def session_dirs(state_dir: Path) -> dict[str, Path]:
    """role -> its registered session directory, from `<root>/sessions/index.tsv` (role<TAB>dir).

    The SAME index `resume-read.sh`'s `session_dir()` reads, and the same absolute-or-
    `sessions/<dir>` rule. One record per role; two tools naming one role's files must not disagree
    about which file that is (AGC-71/T4).
    """
    root = state_root(state_dir)
    try:
        lines = (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    found: dict[str, Path] = {}
    for line in lines:
        role, separator, directory = line.partition("\t")
        if not separator or not role or not directory:
            continue
        path = Path(directory)
        found[role] = path if path.is_absolute() else root / "sessions" / directory
    return found


def derive_role(state_dir: Path) -> tuple[str, str]:
    """(role, source) for the read geometry: WHICH role's read will print these files.

    The role decides the CAPS (main prints seven slices, a topic nine, and only a topic spends
    budget on DECISIONS.md), so the derivation is named in every receipt and a caller can override
    it with `--topic`. Sources, most specific first: a session index row naming this directory, then
    the directory's own name.

    THE STATE ROOT IS NOT A ROLE (CTL-163). It used to answer `("main", "state-root")`, which made
    "being the root" mean "being main" -- inventory item B'. That was safe only while main's files
    lived AT the root; CTL-163 moved them to `<root>/main`, so the identity now selects a role the
    caller never named. It is not a cosmetic default: `refresh_allowlist` prints the forced-yield
    line as `ctl compact --state-dir {state}` with NO `--topic`, and `{state}` is the root for every
    controller, so `root == main` sent EVERY role's compaction to `<root>/main/` -- main's home --
    which is precisely the cross-role contamination AGC-43/CTL-163 exist to end. The honest answer
    for the root is "no role named": `role_base(state_dir, "")` returns the caller's directory
    verbatim, and a caller that wants a topic's home says so with `--topic`.
    """
    resolved = state_dir.resolve()
    root = state_root(state_dir)
    for role, directory in session_dirs(state_dir).items():
        try:
            if directory.resolve() == resolved:
                return role, "session-index"
        except OSError:
            continue
    if resolved == root.resolve():
        return "", "state-root-has-no-role"
    name = state_dir.name
    if ROLE_NAME_RE.fullmatch(name):
        return name, "directory-name"
    return "", "unresolved"


def role_base(state_dir: Path, role: str) -> tuple[Path, str]:
    """(directory, source): the directory whose files `resume-read.sh` PRINTS for this role.

    THE ONE RULE (AGC-71/T4). `read_topic` resolves a role's session directory FIRST and reads the
    STATE/HANDOFF/DECISIONS there, falling back to `<state>/<role>`; `read_main` reads its own
    session HANDOFF when one is registered, else the state root. Two tools naming one role's files
    and reading two different files is the defect this function removes: `ctl-hygiene.sh` measured
    `.controller-state/cmru/STATE.md` at 144,558 B while the reader printed
    `.controller-state/sessions/<uuid>/STATE.md` at 14,565 B.

    `state_dir` may be the state root, a role directory or a session directory: the role is
    resolved against the ROOT the path belongs to, and the returned directory is what the reader
    would open. The source is named so a report can say WHICH rule decided it.
    """
    root = state_root(state_dir)
    # CTL-163: `main` is a role like every other, so it uses the SAME selection predicate. Before
    # this it had its own rule -- a registered session dir only when it held a `HANDOFF.md`, else
    # the STATE ROOT -- which made "being the root" mean "being main" (B′ in the inventory). Now a
    # role with a registered session dir holding `STATE.md` resolves there, and every other role
    # (including `main`) resolves to `<root>/<role>`.
    if role:
        directory = session_dirs(state_dir).get(role)
        if directory is not None and (directory / "STATE.md").exists():
            return directory, "session-index"
        return root / role, "role-directory"
    return state_dir, "state-dir"


def _registered_row_dir(root: Path, role: str, directory: Path) -> Path:
    """`directory` for a `sessions/index.tsv` row, absolute or `<root>/sessions/<dir>` -- the SAME
    rule `session_dirs`/`resume-read.sh`'s `session_dir` apply, factored so a row can be tested while
    ITERATING (the last row wins in `session_dirs`, but `handoff_base` must scan EVERY row of a role)."""
    return directory if directory.is_absolute() else root / "sessions" / directory


SESSION_FILES = ("STATE.md", "HANDOFF.md", "DECISIONS.md")


def _index_rows(root: Path) -> tuple[list[str] | None, str | None]:
    """(lines of `sessions/index.tsv`, error). (None, error) ONLY when the file exists but
    cannot be read; an ABSENT index is ([], None) -- absence is not unreadability (review finding 3)."""
    index = root / "sessions" / "index.tsv"
    try:
        return index.read_text(encoding="utf-8").splitlines(), None
    except FileNotFoundError:
        return [], None
    except OSError as error:
        return None, f"cannot read {index}: {error}"


def _prior_bases_from_rows(root: Path, role: str, lines: list[str], leaf: str) -> tuple[Path, Path]:
    """(STATE base, HANDOFF base) computed from `lines` ALONE -- never from a pre-lock read.

    The selection is the reader's own rule (`role_base`: a registered row holding STATE.md, else
    `<root>/<role>`; `handoff_base`: the FIRST registered row holding HANDOFF.md, else
    `<root>/<role>`), evaluated while the old rows still stand and under the index lock.
    """
    rows: list[Path] = []
    for line in lines:
        row_role, sep, directory = line.partition("\t")
        if sep and row_role.strip() == role and directory.strip():
            rows.append(_registered_row_dir(root, role, Path(directory.strip())))
    state_base = root / role
    # session_dirs: last-row-wins; role_base serves that dir only when it holds STATE.md.
    for row in reversed(rows):
        if (row / "STATE.md").exists():
            state_base = row
            break
    handoff_base_dir = root / role
    for row in rows:
        if (row / "HANDOFF.md").exists():
            handoff_base_dir = row
            break
    return state_base, handoff_base_dir


def _prior_snapshot(lines: list[str], role: str) -> str | None:
    """The row currently registered for `role` ('' when none), compared against `expected_prior`."""
    rows = [line.partition("\t")[2].strip() for line in lines
            if line.partition("\t")[0].strip() == role and line.partition("\t")[1]]
    return rows[-1] if rows else ""


def register_session(state_dir: Path, role: str, session_dir: Path, *,
                     expected_prior: str | None = None,
                     operation_id: str | None = None) -> dict[str, Any]:
    """Register a NEW session directory for `role` in `<root>/sessions/index.tsv` (CTL-227).

    THE ONE WRITER of the ownership table (readers: session_dirs/role_base/handoff_base/_owns here,
    resume-read.sh, ctx-hooks.py, ctl-session.py, core.mjs). The row is `role<TAB><leaf>` (relative
    under `<root>/sessions/`, the shape every existing row uses).

    THE ORDERING RULE: ONE ROW PER ROLE, NEWEST REGISTRATION WINS. A new registration REPLACES every
    existing row for the role with its own; the state the reader served BEFORE the replacement
    (role_base / handoff_base) is SEEDED into the new directory when it holds nothing yet.

    REVIEW FINDING 3 (2026-12-28b) -- ALL OF THE FOLLOWING ARE NOW DECIDED UNDER THE LOCK:
      1. The prior STATE/HANDOFF bases are computed from the index rows read AFTER `flock`, never
         from a pre-lock snapshot: a second writer that acquired the lock after a newer registration
         seeds from the NEWER base, not the stale one it saw before waiting.
      2. Absence and unreadability are distinct: a missing index is fine; an index or a source file
         that exists but cannot be read/written is an ERROR (`ok=False`, reason), and NO row is
         published (the old code swallowed an index-read error as an empty list and continued).
      3. The index is published (temp + os.replace) only AFTER every required seed has landed. A
         failed seed copy leaves the index untouched and reports the error; prior state stays valid.
      4. `expected_prior` / `operation_id`: a retrying caller passes the row it EXPECTED (the leaf
         string, or '' for "no row") and/or its operation id. If another writer registered a
         different row in between, the retry REFUSES (`ok=False`, "stale registration ...") rather
         than displacing the newer row. `operation_id` is stored on the row only as a diagnostic
         echo in the result; the guard is the row comparison.

    Conditions (anything else is a no-op returning ok=False): a plain role name; an absolute
    `session_dir` resolving to a DIRECT child of `<root>/sessions` (not the root, not deeper, not
    through a symlink out). Atomic: temp file in `sessions/` + `os.replace`, serialized by an flock
    on `sessions/.index.lock`. Idempotent: a second call for the same (role, leaf) rewrites nothing
    and does not re-seed. Never raises: fail-open with the reason on return.
    """
    root = state_root(state_dir)
    sessions = root / "sessions"
    try:
        if not ROLE_NAME_RE.fullmatch(role or ""):
            return {"ok": False, "reason": f"role {role!r} is not a plain role name"}
        candidate = Path(session_dir)
        if not candidate.is_absolute():
            return {"ok": False, "reason": f"session dir {session_dir} is not absolute"}
        resolved = candidate.resolve()
        if resolved.parent != sessions.resolve() or not resolved.is_dir():
            return {"ok": False, "reason": f"{resolved} is not a direct child directory of {sessions}"}
        leaf = resolved.name
        index = sessions / "index.tsv"
        seeded: list[str] = []
        lock_path = sessions / ".index.lock"
        with open(lock_path, "a", encoding="utf-8") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
            except OSError as error:
                return {"ok": False, "reason": f"cannot lock {lock_path}: {error}"}
            lines, read_error = _index_rows(root)
            if lines is None:
                return {"ok": False, "reason": read_error}
            prior_row = _prior_snapshot(lines, role)
            if expected_prior is not None and prior_row != expected_prior:
                return {"ok": False,
                        "reason": f"stale registration: expected prior row {expected_prior!r} for "
                                  f"{role!r}, index holds {prior_row!r}; refusing to displace a newer "
                                  "registration"}
            kept: list[str] = []
            had_row = False
            changed = False
            for line in lines:
                row_role, sep, directory = line.partition("\t")
                if sep and row_role.strip() == role:
                    had_row = True
                    if directory.strip() == leaf:
                        changed = True
                    continue
                kept.append(line)
            old_state, old_handoff = _prior_bases_from_rows(root, role, lines, leaf)
            sources = {"STATE.md": old_state, "HANDOFF.md": old_handoff, "DECISIONS.md": old_state}
            for name in SESSION_FILES:
                target = resolved / name
                source = sources[name] / name
                if target.exists():
                    continue
                try:
                    if source.resolve() == target.resolve():
                        continue
                except OSError:
                    pass
                try:
                    source_exists = source.exists()
                except OSError as error:
                    return {"ok": False, "reason": f"cannot stat seed source {source}: {error}"}
                if not source_exists:
                    continue
                try:
                    data = source.read_bytes()
                except OSError as error:
                    return {"ok": False, "reason": f"cannot read seed source {source}: {error}"}
                temporary = resolved / f".{name}.{os.getpid()}.seed"
                try:
                    temporary.write_bytes(data)
                    os.replace(temporary, target)
                except OSError as error:
                    try:
                        temporary.unlink(missing_ok=True)
                    except OSError:
                        pass
                    return {"ok": False, "reason": f"cannot seed {target} from {source}: {error}"}
                seeded.append(name)
            new_lines = kept + [f"{role}\t{leaf}"]
            if changed and not seeded and new_lines == lines:
                return {"ok": True, "changed": False, "role": role, "dir": leaf, "seeded": seeded,
                        "replaced": had_row}
            try:
                temporary = sessions / f".index.{os.getpid()}.tmp"
                temporary.write_text("".join(line + "\n" for line in new_lines), encoding="utf-8")
                os.replace(temporary, index)
            except OSError as error:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
                return {"ok": False, "reason": f"cannot publish {index}: {error}"}
        result = {"ok": True, "changed": True, "role": role, "dir": leaf, "seeded": seeded,
                  "replaced": had_row, "prior_row": prior_row}
        if operation_id is not None:
            result["operation_id"] = operation_id
        return result
    except Exception as error:  # noqa: BLE001 - a registration is fail-open, never a session failure
        return {"ok": False, "reason": f"{type(error).__name__}: {error}"}

def _owns(root: Path, directory: Path, role: str) -> bool:
    """TRUE iff `directory` IS one of `role`'s registered `sessions/index.tsv` rows -- OWNERSHIP BY
    REGISTRATION, the reader's `_owns` (resume-read.sh:196), ported so the export gate is one rule.

    A `<dir>/topic` marker is deliberately NOT ownership: pi's `recordRoleForSession` stamps the marker
    into WHATEVER `CTL_SESSION_DIR` was exported, so a marker check would trust a foreign export
    (CTL-206). `sessions/index.tsv` is the authoritative row (CTL-187's precedent)."""
    try:
        lines = (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for line in lines:
        reg_role, sep, directory_name = line.partition("\t")
        if not sep or reg_role.strip() != role or not directory_name.strip():
            continue
        row = _registered_row_dir(root, role, Path(directory_name.strip()))
        try:
            if row.resolve() == directory.resolve():
                return True
        except OSError:
            continue
    return False


def handoff_base(state_dir: Path, role: str, *, honour_exports: bool = False) -> tuple[Path, str]:
    """(directory, source): the directory whose `HANDOFF.md` `resume-read.sh:handoff_base` PRINTS for
    this role (CTL-205/206/207/209/212). THE ONE RULE for the HANDOVER slice -- the SAME predicate,
    imported by `ctl-session.py` for its report, so there is no third copy (goal clause iii).

    THE STATE BASE AND THE HANDOVER BASE ARE DIFFERENT PREDICATES (CTL-205). `role_base` is
    STATE.md-gated: a session dir owns the role only when it holds a `STATE.md`. This one is
    HANDOFF.md-gated and falls back to `<state>/<role>`. On the estate they COINCIDE for every role
    whose registered row is `STATE=Y HANDOFF=Y` -- but NOT for a role whose row holds a HANDOFF and no
    STATE (main's OWN live shape: `sessions/01a264ab` is `STATE=N HANDOFF=Y`). Writing a HANDOVER to
    `role_base` while the reader serves `handoff_base` is the CTL-215 defect: `ctl compact --topic main`
    read an ABSENT `.controller-state/main/HANDOFF.md`, numbered its block from #1, and wrote a
    handover the successor -- which the reader points at `sessions/01a264ab/HANDOFF.md` #95 -- never
    opens.

    `honour_exports` ports the reader's `CTL_SESSION_DIR`/`RESUME_SESSION_DIR` arms (:217/:220), each
    honoured ONLY when it HOLDS a `HANDOFF.md` AND `_owns` it (CTL-206). The READER and the REPORT
    (`ctl-session`) set it True. The WRITE side deliberately leaves it False and resolves from the
    DURABLE rows, because a handover written to a transient launch-time export (a pi pane's
    `CTL_SESSION_DIR`) would be located by whatever the PREVIOUS process exported -- a write whose
    destination depends on the previous harness is exactly clause (ii)'s forbidden case. Rows and the
    role directory are a function of the state tree alone.
    """
    root = state_root(state_dir)
    if honour_exports:
        # RESUME_HANDOFF_DIR FIRST (CTL-220): it is the EXPLICIT view override, the highest-precedence
        # carrier the reader applies (resume-read.sh:210) and the old `ctl-session.handoff_base_for`
        # honoured before the rows. It is existence-gated here, like claude (ctx-hooks.py:791) and pi,
        # NOT served blindly -- an override naming a dir with no HANDOFF.md falls through to the rows.
        explicit = (os.environ.get("RESUME_HANDOFF_DIR") or "").strip()
        if explicit:
            directory = Path(explicit).expanduser()
            if (directory / "HANDOFF.md").is_file():
                return directory, "resume_handoff_dir"
        for var in ("CTL_SESSION_DIR", "RESUME_SESSION_DIR"):
            value = (os.environ.get(var) or "").strip()
            if not value:
                continue
            directory = Path(value).expanduser()
            if (directory / "HANDOFF.md").exists() and _owns(root, directory, role):
                return directory, var.lower()
    try:
        lines = (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines:
        reg_role, sep, directory_name = line.partition("\t")
        if not sep or reg_role.strip() != role or not directory_name.strip():
            continue
        row = _registered_row_dir(root, role, Path(directory_name.strip()))
        if (row / "HANDOFF.md").exists():
            return row, "session-index"
    return root / role, "role-directory"


def compact_write_base(state_dir: Path, role: str) -> tuple[Path, str]:
    """(directory, source): where `ctl compact` WRITES this role's persistence files.

    THE WRITE IS THE READER'S (CTL-164). This verb wrote `<--state-dir>/HANDOFF.md` while
    `resume-read.sh` prints the registered SESSION directory's file (`read_topic` and `read_main`
    both prefer it), so for any role with a `sessions/index.tsv` row the compaction carried a
    handover its own successor never opened. Measured 2026-12-23 on this estate: rollback's live
    `DECISIONS.md` is 20,838 B in its session directory and `ctl compact` read the role directory's
    absent one, so the receipt said `has_decisions=False` and over-stated every remaining cap
    (STATE 14,000 instead of the 12,250 the reader actually applies).

    It is a NAME for `role_base`, not a second rule: the read side and the write side resolve
    through ONE function so they cannot drift again (CTL-164(c) pins it). The source string is
    returned so the receipt can say WHICH rule decided, never leaving a caller to infer it.
    """
    return role_base(state_dir, role)


def plan_file_for(state_dir: Path, role: str) -> Path:
    """The plan file a role's read prints: `<root>/<role>/plan.yaml` for EVERY role, `main`
    included (the derivation `hooks/ctx-hooks.py plan_path` owns, restated here as ONE function for
    the geometry reporters; it is a PATH, never a parse). CTL-163 removed the `main`-only branch
    that put its plan at `<root>/../plan.yaml`: a `main` is a controller like every other."""
    root = state_root(state_dir)
    return root / role / "plan.yaml"


def handover_block_at(text: str, number: int) -> str | None:
    """The RESUME HERE #<number> block in `text`, header line included, as a comparison needs it.

    The slice runs from the block's own `## RESUME HERE #` line to the next such line (or EOF), with
    trailing newlines stripped. Applied to BOTH the file and the incoming block, so the comparison
    is symmetric and does not depend on where the header line's text ends: a header rewritten in the
    file and a header typed by a caller are compared the same way. Returns None when that number is
    absent, so the caller keeps the older mis-numbering refusal.
    """
    headers = list(RESUME_BLOCK_RE.finditer(text))
    for index, header in enumerate(headers):
        if int(header.group(1)) != number:
            continue
        end = len(text)
        for later in headers[index + 1:]:
            end = later.start()
            break
        return text[header.start():end].rstrip("\n")
    return None


def newest_handoff_block(handoff: Path) -> dict[str, Any]:
    """The newest `## RESUME HERE #N` block of a handoff file, sliced EXACTLY as `resume-read.sh`
    slices it: the HIGHEST-numbered header (the later line wins a tie), from that line to the line
    before the next `## ` heading (any heading ends the block, not only another RESUME one).

    This is the unit a successor's read receives from that file, so it is the unit the read geometry
    must measure - never the whole file. One implementation, two consumers (`ctl persistence`, and
    `ctl-hygiene.sh` through this module), because a block measured differently in two places is the
    disagreement AGC-71/T4 is about.
    """
    try:
        text = handoff.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"path": str(handoff), "number": None, "bytes": None, "text": None,
                "lines": None, "reason": "MISSING (no such file)"}
    except OSError as error:
        raise Refusal(f"cannot read {handoff}: {error}") from error
    lines = text.splitlines(keepends=True)
    headers = [(index, int(match.group(1)))
               for index, line in enumerate(lines)
               if (match := RESUME_BLOCK_RE.match(line))]
    if not headers:
        return {"path": str(handoff), "number": None, "bytes": None, "text": None,
                "lines": None, "reason": "no '## RESUME HERE #N' heading"}
    start, number = max(headers, key=lambda pair: (pair[1], pair[0]))
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if SECTION_RE.match(lines[index]):
            end = index
            break
    block = "".join(lines[start:end])
    return {"path": str(handoff), "number": number, "bytes": len(block.encode()),
            "text": block, "lines": f"{start + 1}-{end}", "reason": None}


def already_applied_message(handoff: Path, number: int, *, block_bytes: int) -> str:
    """The refusal for a payload that is ALREADY IN THE FILE, distinguishable from a mis-number.

    Says four things a retrying caller needs: it is not a retry, the evidence (the file's mtime and
    size, which is when the earlier run landed), what to do next instead, and that nothing was
    written by this call. The evidence is what a caller cannot reconstruct: the number it "fixes"
    is the wrong repair, and retrying it compacts a pane the first run already freed.
    """
    try:
        stat = handoff.stat()
        landed = (datetime.fromtimestamp(stat.st_mtime, timezone.utc)
                  .strftime("%Y-%m-%dT%H:%M:%SZ"))
        evidence = f"{handoff} was last written {landed} ({stat.st_size} B)"
    except OSError:
        evidence = f"{handoff}'s mtime is unreadable"
    return (f"this payload is ALREADY APPLIED: block #{number} is in the file, byte for byte "
            f"({block_bytes} B body). {evidence}, which is the earlier run that landed it. This is "
            "NOT a mis-numbered block and NOT a retryable input error: do NOT change the number. "
            f"If the compaction really must run again, write the NEXT block as #{number + 1} with "
            "different content. Nothing was written by this call.")




def tmux_socket_argv() -> list[str]:
    """An EXPLICIT `-S <socket>`, or nothing - never TMUX_TMPDIR, which is not a boundary.

    Measured 2026-12-14 in this cockpit: with TMUX and TMUX_PANE removed and TMUX_TMPDIR set to a
    fresh empty directory, `tmux list-sessions` still answered with the LIVE default server's
    sessions (vscode-1, vscode-2). TMUX_TMPDIR only decides where a server is CREATED; it does not
    isolate a client from an existing one, so a test built on it silently reaches the operator's
    server. Only an explicit socket (`-S`) does. CONTROLLER_TMUX_SOCKET is the seam a test sets to
    name a socket that does not exist; unset, tmux uses whatever the caller's environment selects,
    exactly as before (the operator's own pane).
    """
    socket = os.environ.get("CONTROLLER_TMUX_SOCKET", "")
    return ["-S", socket] if socket else []


def tmux(*argv: str) -> str:
    """One tmux call; its output on success, a loud Refusal otherwise."""
    prefix = tmux_socket_argv()
    try:
        completed = subprocess.run(["tmux", *prefix, *argv], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        raise Refusal(f"tmux could not be run: {error}") from error
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip() or "no output"
        raise Refusal(f"tmux {argv[0]} failed ({completed.returncode}): {detail}")
    return completed.stdout


# ── read caps ────────────────────────────────────────────────────────────────
# The caps are NOT literals: resume-read.sh reads them from the same committed defaults, and a
# tool that hard-codes 15000 would drift the moment that file is tuned. A missing key is a
# refusal, not a guess (AGENTS.md "defaults and fallbacks are hazards").
#
# THE RELAUNCH CADENCES ARE CONFIGURATION TOO, for the same reason and with a measured
# precedent: `ctl-pane.sh` shipped its two cadences as inline fallbacks and the suite lane caught
# it (AGC-19). A relaunch's idle-wait, its poll interval, its dead-wait and its exit retries are
# estate policy — how long a controller waits before concluding a pane will not settle — not
# properties of this file, so they live in `.env.controller` beside every other knob and a
# missing one REFUSES rather than guessing. `ctl-relaunch-run.py` reads them through read_caps,
# which is why the map below carries non-RESUME_READ keys: the file is ONE parser, not two.
CAP_KEYS = ("RESUME_READ_CAP_BLOCK", "RESUME_READ_CAP_STATE", "RESUME_READ_CAP_PRIME")
CADENCE_KEYS = (
    "CTL_RELAUNCH_IDLE_TRIES",
    "CTL_RELAUNCH_POLL_SECONDS",
    "CTL_RELAUNCH_DEAD_TRIES",
    "CTL_RELAUNCH_EXIT_TRIES",
)
KEY_SUFFIXES = {
    "RESUME_READ_CAP_BLOCK": "block",
    "RESUME_READ_CAP_STATE": "state",
    "RESUME_READ_CAP_PRIME": "prime",
    "CTL_RELAUNCH_IDLE_TRIES": "relaunch_idle_tries",
    "CTL_RELAUNCH_POLL_SECONDS": "relaunch_poll_seconds",
    "CTL_RELAUNCH_DEAD_TRIES": "relaunch_dead_tries",
    "CTL_RELAUNCH_EXIT_TRIES": "relaunch_exit_tries",
}


# ── the READER's effective caps: ONE authority every tool calls (AGC-71/T1) ───
# `resume-read.sh` SCALES every cap down when the slices a role prints would exceed
# RESUME_READ_TOTAL (its `fit_caps`). Measured 2026-12-18: `ctl compact` certified an 11,618 B STATE
# against its declared 15,000 B cap while the reader printed that same file at 13,125 B, and a
# 2,975 B handover block against 3,000 B while the reader printed it at 2,625 B. A receipt naming
# only the declared cap is a FALSE CERTIFICATION: a successor already reads a smaller file than the
# verb promised. So the arithmetic lives HERE, once, and every reporter (`ctl compact`,
# `ctl persistence`, `ctl-hygiene.sh`) asks this module instead of keeping a copy.
#
# WHAT IS DELIBERATELY NOT HERE: a newly REQUIRED key. `read_caps` refuses a missing key of the trio
# it has always needed, and that refusal set does NOT grow: `ctl-relaunch-run.py` and
# `ctl-state-prune.py` read the same file through it, so demanding a new key would make every
# relaunch and every prune DIE on a host defaults file that lacks it - the hard boundary the
# operator forbade for an ADVISORY cap (`ctl-decisions.py` records the same trap). The geometry keys
# are therefore read NON-REFUSINGLY: absent means None, reported as `unknown` with the missing key
# named, and NEVER guessed.
READ_TOTAL_KEY = "RESUME_READ_TOTAL"
READ_SLICE_KEYS = {
    "prime": "RESUME_READ_CAP_PRIME",
    "plan": "RESUME_READ_CAP_PLAN",
    "block": "RESUME_READ_CAP_BLOCK",
    "updates": "RESUME_READ_CAP_UPDATES",
    "decisions": "RESUME_READ_CAP_DECISIONS",
    "git": "RESUME_READ_CAP_GIT",
    "state": "RESUME_READ_CAP_STATE",
    "successor": "RESUME_READ_CAP_SUCCESSOR",
    "decision_file": "RESUME_READ_CAP_DECISION_FILE",
}
# `section8` and `headings` are GONE (CTL-190): `resume-read.sh` no longer serves any slice of
# `PROGRAM-*/PROGRAM.md` -- neither its `## 1-3.` headings nor its section 8 tail. A cap for a slice
# the reader never prints is a cap in a receipt that describes nothing, and leaving the keys here
# would keep them in `fit_caps`' sum, silently shrinking every cap a successor actually applies. The
# `.env.controller` lines went with them (a required-but-unused key is the same defect one step
# earlier). Everything below is the reader's CURRENT shape, and the arithmetic it mirrors moves with
# it: the topic sum drops from 28,000 to 25,200, so an undecided topic is no longer scaled at all.
#
# The slices each SHAPE of read PRINTS, in resume-read.sh's own order (`read_main`, `read_topic`).
# `main` is the distinguished coordinator read; every other role is the topic read. The order does
# not change the arithmetic (the sum and each share are order-free), but it is the reader's order,
# so a diff of these tuples is a diff of the reader's behaviour.
MAIN_SLICES = ("prime", "plan", "block", "updates", "decisions", "git")
TOPIC_SLICES = ("state", "plan", "block", "updates", "successor", "prime", "decision_file")

read_geometry_cache: dict[str, Any] = {}
# ONE pattern for a numeric cap line, shared by BOTH readers of `.env.controller` (`read_caps` and
# `read_geometry_config`), so they cannot drift about what a numeric key is. `[A-Z0-9_]` and NOT
# `[A-Z_]`: the key `RESUME_READ_CAP_SECTION8` (retired by CTL-190, but the class must stay correct
# for ANY key carrying a digit) was unmatchable by a digit-less class -- so it answered None, None
# poisoned `fit_caps`, and EVERY effective cap in every receipt was None (measured 2026-12-18, GREEN
# lane rgw-20261218T115425). `read_caps` never requested a key containing a digit before, so the
# limitation was latent rather than pre-existing.
CAP_LINE_RE = re.compile(r"^([A-Z0-9_]+)=(\d+)$")


CAP_TOML = {
    "RESUME_READ_TOTAL": "readback.resume.total",
    "RESUME_READ_CAP_PRIME": "readback.resume.caps.prime",
    "RESUME_READ_CAP_PLAN": "readback.resume.caps.plan",
    "RESUME_READ_CAP_BLOCK": "readback.resume.caps.block",
    "RESUME_READ_CAP_UPDATES": "readback.resume.caps.updates",
    "RESUME_READ_CAP_DECISIONS": "readback.resume.caps.decisions",
    "RESUME_READ_CAP_GIT": "readback.resume.caps.git",
    "RESUME_READ_CAP_STATE": "readback.resume.caps.state",
    "RESUME_READ_CAP_SUCCESSOR": "readback.resume.caps.successor",
    "RESUME_READ_CAP_DECISION_FILE": "readback.resume.caps.decision_file",
    "CTL_RELAUNCH_IDLE_TRIES": "relaunch.idle_tries",
    "CTL_RELAUNCH_POLL_SECONDS": "relaunch.poll_seconds",
    "CTL_RELAUNCH_DEAD_TRIES": "relaunch.dead_tries",
    "CTL_RELAUNCH_EXIT_TRIES": "relaunch.exit_tries",
}


def _uses_snapshot(config: Path) -> bool:
    """The committed defaults and any controller.toml host read agctl's typed snapshot; a
    differently-named text file is a legacy-shaped fixture the tests write and keep the legacy
    line parse (it is never the configuration any launcher reads)."""
    if config.suffix == ".toml":
        return True
    try:
        return config.resolve() == (SCRIPT_DIR / ".env.controller").resolve()
    except OSError:
        return False


def _snapshot(config: Path) -> Any:
    """The agctl controller-config snapshot (stdlib-only evaluator in this checkout's agctl/src;
    caller env > host controller.toml > wheel controller.defaults.toml)."""
    source = SCRIPT_DIR.parents[1] / "agctl/src"
    if (source / "agctl/controller_config.py").is_file() and str(source) not in sys.path:
        sys.path.insert(0, str(source))
    try:
        from agctl import controller_config
    except Exception as error:  # noqa: BLE001 - any import failure is the same refusal
        raise Refusal(f"cannot import agctl.controller_config: {error}") from None
    try:
        host = config if config.suffix == ".toml" else None
        return controller_config.snapshot(host_path=host, warn=lambda _message: None)
    except Exception as error:  # noqa: BLE001 - ConfigError is the refusal
        raise Refusal(f"cannot read the controller configuration: {error}") from None


def _snapshot_value(snap: Any, dotted: str) -> Any:
    try:
        return snap.value(dotted)
    except KeyError:
        return None


def read_geometry_config(config: Path) -> dict[str, Any]:
    """The reader's cap keys, with None for any this file does not carry. NEVER refuses a key.

    The parsing rule is `read_caps`'s (`^KEY=digits$`), so the two cannot disagree about what a
    numeric cap is. A missing key is recorded in `missing` and answers None downstream, which the
    reports print as `unknown`; that is the only honest answer, because a number invented here
    would be a cap the reader does not apply.
    """
    found: dict[str, int] = {}
    if _uses_snapshot(config):
        snap = _snapshot(config)
        found["total"] = _snapshot_value(snap, CAP_TOML[READ_TOTAL_KEY])
        for name, env_key in READ_SLICE_KEYS.items():
            found[name] = _snapshot_value(snap, CAP_TOML[env_key])
        caps = {name: found.get(name) for name in READ_SLICE_KEYS}
        missing = [READ_SLICE_KEYS[name] for name in READ_SLICE_KEYS if caps[name] is None]
        if found.get("total") is None:
            missing.insert(0, READ_TOTAL_KEY)
        return {"path": str(config), "total": found.get("total"), "caps": caps, "missing": missing}
    try:
        lines = config.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise Refusal(f"cannot read the controller defaults {config}: {error}") from error
    wanted = {READ_TOTAL_KEY: "total"}
    wanted.update({key: name for name, key in READ_SLICE_KEYS.items()})
    for line in lines:
        match = CAP_LINE_RE.match(line.strip())
        if match and match.group(1) in wanted:
            found[wanted[match.group(1)]] = int(match.group(2))
    caps = {name: found.get(name) for name in READ_SLICE_KEYS}
    missing = [READ_SLICE_KEYS[name] for name in READ_SLICE_KEYS if caps[name] is None]
    if "total" not in found:
        missing.insert(0, READ_TOTAL_KEY)
    return {"path": str(config), "total": found.get("total"), "caps": caps, "missing": missing}


def fit_caps(caps: list[int], total: int | None) -> list[int]:
    """`resume-read.sh`'s `fit_caps` arithmetic, EXACTLY (one implementation, two callers).

    The shell is:

        if TOTAL is all digits AND TOTAL > 0 AND sum > TOTAL:  scale = sum - TOTAL
        effective = cap - (cap * scale + sum - 1) / sum        (integer division, per cap)

    Three boundary cases the reader has, and this keeps: a TOTAL of 0 DISABLES the scaling (the
    documented form, `.env.controller:381`), an absent TOTAL is not a scaling decision here (the
    caller reports `unknown` before reaching this function), and an empty or non-positive sum can
    never divide by zero. With `0 <= scale < sum` every result stays strictly positive; a NEGATIVE
    effective cap is not a receipt, it is a defect.
    """
    caps_total = sum(caps)
    if total is None or total <= 0 or caps_total <= 0:
        return list(caps)
    scale = caps_total - total if caps_total > total else 0
    return [cap - (cap * scale + caps_total - 1) // caps_total for cap in caps]


def slice_lineup(role: str, has_decisions: bool) -> tuple[str, ...]:
    """The slices a role's read prints: the reader's own set, minus a decision slice it will not
    print. A topic WITHOUT a DECISIONS.md still contributes a ZERO decision share to the fit, which
    is what `read_topic`'s `decision_cap=0` does; a zero changes no byte of any other cap."""
    names = MAIN_SLICES if role == "main" else TOPIC_SLICES
    if role == "main" or has_decisions:
        return tuple(names)
    return tuple(name for name in names if name != "decision_file")


def effective_caps(role: str, has_decisions: bool,
                   config: dict[str, Any] | None = None) -> dict[str, int | None]:
    """Every printed slice's EFFECTIVE cap for this role shape, or None where it is unknowable.

    The input the reader uses for the decision slice is the role's own DECISIONS.md EXISTENCE, so it
    is an argument here and not a guess: a topic with the file spends 4,000 B of the budget and
    every other cap shrinks proportionally (measured: STATE 15,000 -> 13,125, BLOCK 3,000 -> 2,625).
    A cap the defaults file does not carry makes the whole set unknown: the reader itself refuses to
    run without it (`${RESUME_READ_CAP_...:?}`), so a number here would describe a read that cannot
    happen.
    """
    config = read_geometry_cache if config is None else config
    names = slice_lineup(role, has_decisions)
    if config.get("total") is None:
        return {name: None for name in names}
    caps = config.get("caps") or {}
    # The decision share is the DECISION_FILE cap when this role prints a decision slice, and a
    # literal 0 when it does not -- exactly `read_topic`'s `decision_cap=0` (resume-read.sh:353-354):
    #
    #     local decision_cap=0
    #     [[ -e $base/DECISIONS.md ]] && decision_cap=$CAP_DECISION_FILE
    #
    # A 0 here for a role that DOES have the file was the whole defect: the sum came to exactly
    # RESUME_READ_TOTAL (28,000), so scale=0 and NO slice was scaled -- effective STATE 15,000 while
    # the reader printed 13,125. That is precisely the disagreement this authority exists to end.
    # `slice_lineup` already encodes which roles print the slice, so `names` is the honest test.
    decision_cap = int(caps.get("decision_file") or 0) if "decision_file" in names else 0
    declared = [decision_cap if name == "decision_file" else caps.get(name) for name in names]
    if any(value is None for value in declared):
        return {name: None for name in names}
    fitted = fit_caps([int(value) for value in declared], config["total"])
    return dict(zip(names, fitted))


def effective_cap(slice_name: str, role: str, has_decisions: bool,
                  config: dict[str, Any] | None = None) -> int | None:
    """The EFFECTIVE cap for ONE named slice of ONE named role: the number the reader applies."""
    config = read_geometry_cache if config is None else config
    return effective_caps(role, has_decisions, config).get(slice_name)


def read_geometry(bytes_count: int, slice_name: str, *, role: str, has_decisions: bool,
                  path: str = "", config: dict[str, Any] | None = None) -> dict[str, Any]:
    """One persistence file's read geometry: BOTH caps, and the share a successor receives.

    Reporting only the declared cap hides that an effective one exists; reporting only the effective
    one hides that the file was configured for the other. So BOTH are always named, and `within_cap`
    is decided against the EFFECTIVE cap - the one the reader honours - never the declared one.
    `over_declared_cap`/`over_effective_cap` are FACTS, never a reason to refuse anything.
    """
    config = read_geometry_cache if config is None else config
    caps = config.get("caps") or {}
    declared = caps.get(slice_name)
    effective = effective_cap(slice_name, role, has_decisions, config)
    geometry: dict[str, Any] = {
        "slice": slice_name,
        "path": path,
        "bytes": bytes_count,
        "declared_cap": declared,
        "effective_cap": effective,
        "served_bytes": None,
        "omitted_bytes": None,
        "served_percent": None,
        "over_declared_cap": None,
        "over_effective_cap": None,
        "within_cap": None,
        "cap_reason": None,
    }
    if effective is None:
        if config.get("total") is None:
            geometry["cap_reason"] = (
                f"cannot compute the EFFECTIVE cap: {READ_TOTAL_KEY} is absent from "
                f"{config.get('path', 'the defaults file')} and resume-read.sh refuses to run "
                "without it, so no successor read exists to report against")
        else:
            key = READ_SLICE_KEYS.get(slice_name, slice_name)
            geometry["cap_reason"] = (
                f"cannot compute the EFFECTIVE cap: {key} is absent from "
                f"{config.get('path', 'the defaults file')} and resume-read.sh refuses to run "
                "without it; no number is invented here")
        return geometry
    served = min(bytes_count, effective)
    geometry.update({
        "served_bytes": served,
        "omitted_bytes": max(0, bytes_count - effective),
        "served_percent": ((served * 100 + bytes_count // 2) // bytes_count) if bytes_count else 100,
        "over_declared_cap": declared is not None and bytes_count > declared,
        "over_effective_cap": bytes_count > effective,
        "within_cap": bytes_count <= effective,
    })
    return geometry


def geometry_report(role: str, has_decisions: bool, entries: list[tuple[str, str, str, int]],
                    config: dict[str, Any] | None = None) -> dict[str, Any]:
    """The pre-compaction read geometry for every persistence file, in ONE object.

    `entries` is (label, path, slice, bytes). The labels are the verb's own vocabulary (`plan`,
    `state`, `handoff_block`, `decisions`), so a caller reads the same names in every report. The
    three summary lists name what a controller must LOOK AT: files past their effective cap, files
    INSIDE their declared cap but OUTSIDE the effective one (the silent-invisibility case the
    2026-12-18 receipt measured), and slices whose cap cannot be computed at all.
    """
    config = read_geometry_cache if config is None else config
    report: dict[str, Any] = {"role": role, "shape": "main" if role == "main" else "topic",
                             "total": config.get("total"), "files": {}}
    over: list[str] = []
    inside_declared: list[str] = []
    unknown: list[str] = []
    for label, path, slice_name, bytes_count in entries:
        geometry = read_geometry(bytes_count, slice_name, role=role,
                                 has_decisions=has_decisions, path=path, config=config)
        report["files"][label] = geometry
        if geometry["effective_cap"] is None:
            unknown.append(label)
        elif geometry["over_effective_cap"]:
            over.append(label)
            if not geometry["over_declared_cap"]:
                inside_declared.append(label)
    report["over_effective_cap"] = over
    report["inside_declared_outside_effective"] = inside_declared
    report["unknown_caps"] = unknown
    return report


def read_caps(config: Path) -> dict[str, int]:
    """The keys `ctl compact` / `ctl relaunch-run` / `ctl state prune` REQUIRE. This set does not
    grow (see the geometry section above for why): a key added to it would make those verbs die on
    a host defaults file that lacks it, which for an ADVISORY cap is the hard boundary the operator
    forbade. Geometry is read through `read_geometry_config`, which never refuses a key."""
    wanted = set(CAP_KEYS) | set(CADENCE_KEYS)
    found: dict[str, int] = {}
    if _uses_snapshot(config):
        snap = _snapshot(config)
        for key in sorted(wanted):
            value = _snapshot_value(snap, CAP_TOML[key])
            if value is not None:
                found[key] = value
        missing = sorted(wanted - set(found))
        if missing:
            raise Refusal(f"{config} does not define {', '.join(missing)}; the caps cannot be guessed")
        return {KEY_SUFFIXES[key]: value for key, value in found.items()}
    try:
        lines = config.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise Refusal(f"cannot read the controller defaults {config}: {error}") from error
    for line in lines:
        match = CAP_LINE_RE.match(line.strip())
        if match and match.group(1) in wanted:
            found[match.group(1)] = int(match.group(2))
    missing = sorted(wanted - set(found))
    if missing:
        raise Refusal(f"{config} does not define {', '.join(missing)}; the caps cannot be guessed")
    return {KEY_SUFFIXES[key]: value for key, value in found.items()}


# ── pane preflight ───────────────────────────────────────────────────────────
# The one thing that must be true BEFORE anything is written: the pane is a Claude Code session
# sitting at an empty input line. The markers are the same ones resime-lib.sh uses, because two
# tools disagreeing about "idle" is how text gets typed into a running turn.
# An idle pane's proof. `? for shortcuts` is one of the ROTATING tips and a settled pane often shows
# the mode line instead (measured 2026-12-14 on 2.1.346: a fresh idle pane, several alike, none carried
# the tip), so either is accepted. Both are footer text, never something a transcript line prints.
IDLE_MARKERS = ("? for shortcuts", "bypass permissions on")
BUSY_MARKERS = ("esc to interrupt", "ctrl+b to run in background", "waiting for")
# The marker an EMPTY-but-in-use prompt shows. A controller's own pane, in its own turn, is exactly
# this: the prompt is clear (nothing typed) and the turn is running. That is not a hazard - nothing
# can be typed over a draft that does not exist - and it is the ONLY state a SELF-compaction can be
# requested from (measured 2026-08/12: every attempt to compact from a busy own pane refused, which
# made the verb unusable for the case it exists for).
BUSY_PROMPT_MARKERS = ("esc to interrupt",)
# A draft in the input line: the prompt marker followed by real text. It is a refusal because the
# helper would type over someone's half-written message. Not anchored to the last line: a draft can
# sit above the footer line when the footer wraps.
# `❯` (U+276F) IS the live prompt marker on Claude Code 2.1.346; `>` and `│` are the older
# and the box-side spellings. The character class omitted `❯` until 2026-12-15, so a draft typed
# at a REAL prompt read as an EMPTY input line: measured
# `pane_state_from_text("❯ half-written message")` → idle=True, draft=False. A relaunch
# (ctl-relaunch.py) refuses on that same verdict, so the miss would have ended a session
# over someone's half-typed message.
DRAFT_RE = re.compile(r"^[│>❯]\s+[^\s?│❯].*$")
DIALOG_MARKERS = ("waiting for", "Do you want", "❯ 1.", "❯ 2.")



def pane_state(pane: str) -> dict[str, Any]:
    return pane_state_from_text(tmux("capture-pane", "-p", "-t", pane), pane)


def pane_state_from_text(captured: str, pane: str = "%test") -> dict[str, Any]:
    """Classify a captured pane. Split out so the states are testable without a live tmux."""
    lines = [line for line in captured.splitlines() if line.strip()]
    footer = "\n".join(lines[-8:])
    busy = next((marker for marker in BUSY_MARKERS if marker in footer), None)
    idle = any(marker in footer for marker in IDLE_MARKERS)
    # "Own turn" is busy ONLY in the `esc to interrupt` sense: the harness is generating, the input
    # line is EMPTY, nothing can be typed into it, and no dialog waits. A draft, a dialog or a
    # missing box is not this state, so it stays a refusal. The draft check looks at the FOOTER
    # window only, because the transcript above the input line is full of lines starting '>' and
    # that is not the input line.
    draft = any(DRAFT_RE.match(line) for line in lines[-8:])
    dialog = any(marker in footer for marker in DIALOG_MARKERS)
    own_turn = busy in BUSY_PROMPT_MARKERS and not dialog and not draft
    # A DRAFT IS NOT IDLE, and a DIALOG IS NOT IDLE. `ready` used to be
    # `(idle and busy is None) or own_turn`, which did not consult `draft` or `dialog` at all:
    # measured 2026-12-15, `"❯ half-written message"` (a real prompt with a draft) returned
    # idle=True and ready=True, so `preflight` would have let the helper TYPE OVER a half-written
    # message. The draft marker was in the dict and every caller reasoned about it separately;
    # the one verdict that gates typing did not. `own_turn` already excludes both, so the idle
    # half is where the correction belongs.
    idle_clean = idle and busy is None and not draft and not dialog
    return {
        "pane": pane,
        "idle": idle_clean,
        "own_turn": own_turn,
        # ready = the helper may start, because it WAITS for idle itself (h-claude-compact.sh
        # idle_or_exit) before typing. Idle, or our own empty-prompt running turn.
        "ready": idle_clean or own_turn,
        "busy_marker": busy,
        "draft": draft,
        "dialog": dialog,
        "frame_tail": lines[-4:] if lines else [],
    }


def pane_command(pane: str) -> str:
    # The one PRE-WRITE fact: the pane exists. Two distinct failures, two distinct reasons:
    # no such pane (tmux: "can't find pane: %N") and NO SERVER AT ALL (tmux: "error connecting to
    # /tmp/tmux-NNN/default (No such file or directory)"). Both are exit 2 with nothing written;
    # neither is a broken-tool message, and a missing tmux binary stays named as such by tmux().
    try:
        out = tmux("list-panes", "-t", pane, "-F", "#{pane_current_command}")
    except Refusal as error:
        message = str(error)
        if "error connecting" in message or "No such file or directory" in message:
            raise Refusal(f"can't find pane {pane}: no tmux server answers here ({message}); "
                          "ctl compact types into a live pane, so run it inside that pane's session") from error
        raise Refusal(message) from error
    return out.strip()


def preflight(pane: str) -> dict[str, Any]:
    if not pane.startswith("%"):
        raise Refusal(f"{pane!r} is not a tmux pane id (expected %N); a session name is not a pane")
    command = pane_command(pane)
    # The helper this tool launches only speaks to a Claude Code pane; typing /compact at a
    # shell prompt or a pi session would put a literal string into the wrong program.
    if command not in ("claude", "node"):
        raise Refusal(
            f"pane {pane} runs {command!r}, not a Claude Code session; "
            "ctl compact drives a Claude Code pane (use the harness's own compaction elsewhere)",
            exit_code=3,
        )
    state = pane_state(pane)
    if not state["ready"]:
        reason = f"busy ({state['busy_marker']})" if state["busy_marker"] else "no idle footer marker"
        raise Refusal(
            f"pane {pane} is not ready for compaction: {reason}; refusing to type into a running turn "
            f"(footer tail: {state['frame_tail']})",
            exit_code=3,
        )
    return state


# ── element writers (each is idempotent-or-refuses, never best-effort) ────────
def read_element_text(path: str) -> str:
    """The CONTENT of a *_text argument. Never the argument itself: a caller passes a PATH."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise Refusal(f"cannot read {path}: {error}") from error


def read_optional_element_text(path: str | None) -> str:
    """The CONTENT of an OPTIONAL *_text argument: `None` and an absent file are both the EMPTY string.

    AGC-39 makes the guidance optional ("omit it for a bare `/compact`"), and the verb's own help
    repeats it -- but the four-file form called `read_element_text` on `args.guidance_text`
    unconditionally, so `Path(None)` raised
        TypeError: argument should be a str or an os.PathLike object where __fspath__ returns a
        str, not 'NoneType'
    and the DOCUMENTED bare path crashed. `--spec` hid it (that branch composes the guidance from its
    GUIDANCE section, `""` when empty), so only the four-file form reached it.

    `None` -> "" and an ABSENT file -> "" are deliberately the same: both mean "no guidance was
    supplied", which is what `guidance_mode == "bare"` records. A file that exists but cannot be
    read still REFUSES -- an unreadable guidance is not an absent one, and silently treating it as
    bare would compact a session with guidance the caller believed it had delivered.
    """
    if path is None:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except OSError as error:
        raise Refusal(f"cannot read {path}: {error}") from error


# ── the ONE-CALL payload (AGC-37) ─────────────────────────────────────────────
# The four elements used to be four separate tool calls, and auto-compaction could fire between
# any two of them: the worst outcome, where a session compacts having written no handover, no
# guidance and no resume prompt because the payload never reached the tool at all. A single
# section-delimited document removes that window, because there is only one call to interrupt.
#
# Text is chosen over JSON deliberately. These are multi-line MARKDOWN documents full of quotes,
# backslashes and shell fragments; JSON is exactly the escaping layer that turns a correct
# handover into a corrupted one, and a corrupted handover is read by a successor who has nothing
# else. A section marker line is the whole format, so the body stays verbatim.
SPEC_SECTIONS = ("HANDOVER", "GUIDANCE", "PROMPT", "STATE")
# OPTIONAL markers: absent means untouched. DECISIONS lists decision ids (one per line, e.g.
# DEC-010) that the same one call archives through `ctl decisions`'s own `archive_entry`
# under the same claim; PLAN has no writer today and is NOT accepted here.
SPEC_OPTIONAL_SECTIONS = ("DECISIONS",)
SPEC_ALL_SECTIONS = SPEC_SECTIONS + SPEC_OPTIONAL_SECTIONS
DECISION_ID_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$")
SPEC_MARKER = re.compile(r"^===\s*([A-Z]+)\s*===\s*$")


def parse_spec(text: str) -> dict[str, str]:
    """Split a payload document into its four required sections (and optional DECISIONS). Refuses
    anything that is not exactly one section per name, in the declared set, each with a body.

    Every ambiguity is an exit-2 refusal decided BEFORE a byte is written: a duplicated marker
    (two authorities for one element is the CTL-126 duplication hazard), an unknown marker, a
    missing section, or prose before the first marker. This is an INPUT FORMAT, not a second
    implementation -- the caller's texts are handed to the same compact() they always were.
    """
    sections: dict[str, str] = {}
    current: str | None = None
    lines: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        match = SPEC_MARKER.match(line)
        if match:
            name = match.group(1)
            if name not in SPEC_ALL_SECTIONS:
                raise Refusal(
                    f"--spec line {number}: unknown section '===' {name} '==='; "
                    f"expected one of {', '.join(SPEC_ALL_SECTIONS)}"
                )
            if name in sections or current == name:
                raise Refusal(
                    f"--spec line {number}: section {name} appears twice; one payload cannot carry "
                    "two authorities for one element"
                )
            if current is not None:
                sections[current] = "\n".join(lines)
            current = name
            lines = []
            continue
        if current is None:
            if line.strip():
                raise Refusal(
                    f"--spec line {number}: text before the first section marker; the payload must "
                    f"begin with '=== {SPEC_SECTIONS[0]} ==='"
                )
            continue
        lines.append(line)
    if current is not None:
        sections[current] = "\n".join(lines)
    missing = [name for name in SPEC_SECTIONS if name not in sections]
    if missing:
        raise Refusal(
            f"--spec is missing {', '.join(missing)}; all four MARKERS are required "
            "(an absent marker is ambiguous; an EMPTY GUIDANCE body is the bare `/compact` and "
            "is the normal case)"
        )
    return sections


def read_spec(path: str) -> dict[str, str]:
    """Read the payload from a file, or from STDIN for `-`, so the whole handover is ONE call:
    `ctl compact --spec - < document`. A caller who cannot pipe may name a file."""
    if path == "-":
        # The reader is the CALLER's stdin, deliberately: a heredoc is the common case, and a
        # document is small. Nothing here buffers unbounded input.
        return parse_spec(sys.stdin.read())
    try:
        return parse_spec(Path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise Refusal(f"cannot read --spec {path}: {error}") from error


def write_atomic(path: Path, text: str) -> None:
    """Write a whole file through a sibling temp file and a rename.

    A half-written guidance or prompt file is worse than none: the helper would type a truncated
    instruction into the session. The rename also preserves the previous file on any failure.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


# ONE MODULE OBJECT PER PROCESS (AGC-60). ctl-decisions.py loads THIS file by path for the
# `Refusal` class, the atomic writer and the clock, exactly as ctl-relaunch-run.py does; this file
# loads ctl-decisions.py for the disposition report. Two loads of one file would define two
# `Refusal` classes, and then `except Refusal` in main() would stop catching a refusal raised
# through the other name. Registering the EXECUTING module under a fixed name is what makes the
# second load a lookup instead of a re-execution.
SHARED_MODULE_NAME = "ctl_compact_helpers"
sys.modules.setdefault(SHARED_MODULE_NAME, sys.modules[__name__])

# The disposition report's module, loaded on FIRST USE rather than at import: ctl-decisions.py loads
# this file back, and a load of this file that is still executing has no `write_atomic` to give it.
DECISIONS_MODULE_NAME = "ctl_decisions_report"


def decisions_module() -> Any:
    """ctl-decisions.py by PATH, one object per process (see SHARED_MODULE_NAME above)."""
    registered = sys.modules.get(DECISIONS_MODULE_NAME)
    if registered is not None:
        return registered
    spec = importlib.util.spec_from_file_location(DECISIONS_MODULE_NAME,
                                                  SCRIPT_DIR / "ctl-decisions.py")
    if spec is None or spec.loader is None:
        raise Refusal(f"cannot load {SCRIPT_DIR / 'ctl-decisions.py'}; the decision disposition "
                      "report needs it (a broken kit, not a decision-file finding)")
    module = importlib.util.module_from_spec(spec)
    sys.modules[DECISIONS_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


def decision_dispositions(state_dir: Path, defaults: Path) -> dict[str, Any]:
    """The decision file's dispositions, from READS ONLY, for the compaction receipt (AGC-60).

    ADVISORY BY CONSTRUCTION. Three things this must never do, each of them a defect the operator
    named: it must never refuse because of what an entry says (a controller "might really need to
    keep more" than the cap); it must never write (the controller decides which entry moves, and
    `ctl decisions archive <ID>` executes that); and it must never act on a byte count, because the
    trigger is the pre-compaction boundary this verb already fires at, and a cap firing at an
    arbitrary moment produces exactly the "invent a shorter wording to fit" rewriting DEC-001 §3.4
    forbids. So a defaults file without the cap key is reported as a note, not raised.
    """
    decisions = decisions_module()
    cap: int | None = None
    cap_note: str | None = None
    try:
        cap = decisions.read_decision_cap(defaults)
    except Refusal as missing:
        cap_note = str(missing)
    return decisions.report(state_dir / "DECISIONS.md", cap, cap_note=cap_note)


def prepend_handover_block(handoff: Path, block: str, *, write: bool = True,
                           role: str = "topic", has_decisions: bool = False,
                           config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Insert a new RESUME HERE block at the top, and say which one it superseded.

    HANDOFF.md is "an orientation, not the record"; the newest block is what a successor reads
    first, so it goes above everything and the number must be the previous number plus one. A
    hand-written number that skipped or repeated is refused: a successor reading "#12" twice
    cannot tell which of the two is current.

    `write=False` plans only; see `append_state_section` for why every element is planned before
    any is applied.
    """
    try:
        current = handoff.read_text(encoding="utf-8")
    except FileNotFoundError:
        current = ""
    except OSError as error:
        raise Refusal(f"cannot read {handoff}: {error}") from error
    numbers = [int(n) for n in RESUME_BLOCK_RE.findall(current)]
    highest = max(numbers) if numbers else 0
    declared = RESUME_BLOCK_RE.search(block)
    if declared is None:
        raise Refusal("the handover block does not start with '## RESUME HERE #N'; a block a "
                      "successor cannot identify is not a block")
    number = int(declared.group(1))
    if number != highest + 1:
        # AN ALREADY-APPLIED PAYLOAD IS NOT A RETRYABLE INPUT ERROR (AGC-62). Re-running the same
        # payload used to read "the next block must be #{highest + 1}", so the caller "fixed" the
        # number and re-ran the verb -- which compacted a pane the first run had just freed (a real
        # incident, 41k rewritten on pane %53). The absorbing state is knowable from CONTENT alone:
        # a block whose number is already present AND whose body is byte-identical to the block at
        # that number has already landed. Say that, and name the evidence (the file's mtime) rather
        # than invite the caller to renumber. A DIFFERENT body at a taken number stays the
        # mis-numbering refusal it always was, so this cannot hide a real mistake.
        if number in numbers:
            if handover_block_at(current, number) == handover_block_at(block, number):
                raise Refusal(already_applied_message(handoff, number, block_bytes=len(block.encode())))
        raise Refusal(f"the block is numbered #{number} but {handoff} already holds up to "
                      f"#{highest}; the next block must be #{highest + 1}")
    anchor = "## RESUME HERE #"
    position = current.find(anchor)
    if position == -1:
        # No prior block: append after the file's own orientation preamble.
        merged = current.rstrip("\n") + "\n\n" + block.rstrip("\n") + "\n"
    else:
        merged = current[:position] + block.rstrip("\n") + "\n\n" + current[position:]
    if write:
        write_atomic(handoff, merged)
    # The cap is on the NEWEST BLOCK, not on the file: resume-read.sh slices exactly that block and
    # truncates it (byte-identical in effect). Measured 2026-08/12: applying the 3000 B block cap to
    # the whole HANDOFF file made a normal handoff (a dozen superseded blocks, ~32 kB) impossible to
    # compact at all, so the verb could not be used on the file it exists to maintain.
    block_bytes = len(block.encode())
    # BOTH caps, because a receipt that names only one hides the other (AGC-71/T1): `cap` stays the
    # DECLARED cap existing callers read, `effective_cap` is what the READER applies, and
    # `within_cap` is decided against the EFFECTIVE one - the declared cap certifies nothing.
    # ADVISORY: no byte count here may refuse a write (DEC-001/DEC-002).
    geometry = read_geometry(block_bytes, "block", role=role, has_decisions=has_decisions,
                             path=str(handoff), config=config)
    declared = read_caps_cache["block"]
    return {
        "path": str(handoff),
        # True when the payload's block was ALREADY in the file byte for byte (CTL-159): the compact
        # proceeds, and this is how a caller SEES that the state was satisfied rather than inferring
        # it from the absence of an error.
        "superseded": highest or None,
        "written": number,
        "bytes": len(merged.encode()),
        "block_bytes": block_bytes,
        "cap": declared,
        "effective_cap": geometry["effective_cap"],
        "within_cap": geometry["within_cap"],
        "within_declared_cap": block_bytes <= declared,
        "served_bytes": geometry["served_bytes"],
        "omitted_bytes": geometry["omitted_bytes"],
        "geometry": geometry,
    }


def append_state_section(state: Path, section: str, archive: Path, decisions: Path | None = None,
                         *, write: bool = True, rotate: bool = True) -> dict[str, Any]:
    """Append a STATE section, rotating the oldest ones out when the file would pass its cap.

    Rotation is by WHOLE section (a section split across the live file and the archive is a section
    a successor cannot read), and the archive receives the exact removed text in order, with a
    pointer left at the top of the live file. Only sections before the newest one are eligible, so
    rotation can never discard the section just written.

    DEC-018 (DECISION-state-front-matter-20261225): the file's DECLARED ORDER (the front-matter
    block at its first bytes) governs every write here. A missing block is added losslessly at
    offset 0 (reported as `front-matter added`); an invalid `state-order` is REFUSED naming the two
    valid values; a `descending` declared file may still APPEND but REFUSES rotation (this verb
    rotates a prefix assuming ascending) and points to `ctl state rotate`; an ascending file rotates
    its prefix exactly as before, keeping the block FIRST and the preamble above the pointer.

    `write=False` plans the result and writes NOTHING. `ctl compact` calls it that way first, for
    every element, and only then applies each plan (A5): a refusal decided from the inputs and a
    rotation would otherwise fire AFTER the handover block had already been written — a partial run
    whose new block number made the retry impossible. The CAP is not such a refusal any more: it is
    ADVISORY (`over_effective_cap`), because the operator forbade a hard boundary on a byte count.
    """
    try:
        current = state.read_text(encoding="utf-8")
    except FileNotFoundError:
        current = ""
    except OSError as error:
        raise Refusal(f"cannot read {state}: {error}") from error
    # DECISION §3 invariants, decided from this ONE read BEFORE any byte is built: an invalid order,
    # a malformed/section-exceeding block, a mixed file (non-monotonic seqs) and a lagging state-seq
    # are refusals naming the file, never a silent guess.
    fm = state_front_matter(current, state)
    added_front_matter = False
    if fm["present"]:
        order = fm["order_raw"]
        refuse_mixed_seqs(current, order, state)
        next_seq = state_seq_for_write(current, fm, state)
        body = body_without_front_matter(current)
    else:
        order = infer_state_order(current)
        next_seq = highest_state_seq(current) + 1
        body = current
        added_front_matter = True
    # CTL-223: stamp this section's heading with the next monotonic `seq`, so the ordering is
    # DECLARED in the data and the reader does not have to infer it from the heading's date. Done
    # BEFORE `merged` is built, so the rotation and the byte measurements below all see exactly the
    # text that gets written -- the same "measurement is what gets written" rule the rotation fix
    # already honours. A section whose first line is not a `## ` heading is left untouched: not
    # every caller passes a heading-first block, and inventing one would change its shape.
    first_line, newline, rest = section.partition("\n")
    if first_line.startswith("## "):
        section = stamp_state_seq(first_line, next_seq) + newline + rest
    else:
        # No heading, so no seq was assigned: the block's state-seq stays the highest heading seq
        # actually in the file (R2: the block must never claim a seq no section carries).
        next_seq -= 1
    # The BODY is what grows and rotates; the front-matter is carried separately and re-emitted
    # FIRST on every path, so a rotation cannot drop it and the seq in it always equals the max
    # heading seq in the SAME file (R2).
    merged_body = body.rstrip("\n") + "\n\n" + section.rstrip("\n") + "\n"
    layout = fm.get("layout") if fm.get("layout") in STATE_LAYOUT_VALUES else "log"
    new_block = render_state_front_matter(order, next_seq, layout)
    merged = compose_with_front_matter(new_block, merged_body)
    cap = read_caps_cache["state"]
    # ROTATE AGAINST THE CAP THE READER APPLIES, NOT THE ONE THIS FILE DECLARES (CTL-148).
    #
    # The section this call writes goes to the END of the file, and the reader serves STATE as a
    # HEAD slice (`whole_file` -> `emit` mode=head). Between the DECLARED cap (15,000) and the
    # EFFECTIVE one (13,125, because a 4,000 B DECISIONS.md slice shares the 28,000 B budget through
    # `fit_caps`) rotation therefore did NOT fire: the file was written whole at, say, 14,000 B, and
    # the reader cut the BOTTOM off — which is exactly where the new section had just landed. Measured
    # live on this controller's own STATE.md at 14,732 B: the newest section sat at line 142 of 159
    # and the reader's omission line named it.
    #
    # The reader prints a within-cap file WHOLE (`resume-read.sh:211-213`), so holding the file to the
    # EFFECTIVE cap is sufficient to make the newest section reachable — no reordering needed, and the
    # rotation pointer stays at the top where it is served. `read_geometry` already computes this
    # number and already decides `within_cap` against it; the defect was that this function used the
    # other one.
    has_decisions = decisions is not None and os.path.exists(decisions)
    rotation_cap = effective_cap("state", "topic", has_decisions)
    if rotation_cap is None:                     # a defaults file missing a key: the declared cap is
        rotation_cap = cap                       # the only number left, and the geometry reports it
    rotated = 0
    archive_bytes = 0
    decision_note: str | None = None
    # `rotate=False` IS SET BY `ctl compact --self`, AND IT IS A CORRECTNESS, NOT A TUNING (CTL-182,
    # F2). The fold in that call has ALREADY rotated to exactly the keep-set the controller named,
    # so this second, independent cap rotation runs with NO knowledge of it -- and because it removes
    # a PREFIX of whole older sections while the fold's `--first` hoists the forward section to the
    # FRONT, the append's rotation archived the very section `--first` exists to protect. Measured:
    # `fold.planned_sections` named the forward section AND `STATE.md` no longer contained it, in one
    # call. The cap stays ADVISORY and the post-append size is still reported (`over_effective_cap`),
    # so nothing is refused; the controller keeps what it said it keeps, and a controller wanting a
    # smaller file folds again deliberately.
    if rotate and order == "descending" and len(merged.encode()) > rotation_cap:
        # DECISION §3 invariant 4 (minimal option): `ctl compact` rotates a PREFIX of sections
        # assuming ASCENDING (newest last). On a declared-descending file that prefix is the NEWEST
        # -- the measured mirror defect -- so this verb REFUSES rotation there and points to the
        # verb that takes an explicit keep-set. The APPEND itself stands (the cap is advisory,
        # DEC-001/DEC-002): the caller is told, never silently handed a wrong rotation.
        raise Refusal(
            f"{state}: state-order is DESCENDING, and `ctl compact` rotates a prefix assuming the "
            "newest section is LAST -- on a descending file that prefix is the NEWEST. It will not "
            "rotate this file; append only (cap advisory), and use `ctl state rotate --keep ...` "
            "to reduce it")
    if rotate and len(merged.encode()) > rotation_cap:
        starts = [match.start() for match in SECTION_RE.finditer(merged_body)]
        # F7 (fresh review 2026-12-25, PRE-EXISTING): a file over the cap with NO `## ` heading at
        # all makes `starts` empty, and `starts[-1]` raised IndexError -- the append crashed on a
        # shape it was handed, when the whole point of the advisory cap is that a file is written
        # ANYWAY (AGC-71/T2). Nothing can be rotated out of a file with no sections, so the plain
        # append stands and `rotated` stays 0, exactly as it does below when there is no older
        # section to move.
        # The newest section is never a candidate for rotation: it is the section this call exists to
        # write. Rotation always removes a PREFIX of whole older sections, which is what makes the
        # live file and the archive each readable on their own. With NO section at all, `newest` is
        # EOF and `keep_from == newest` below leaves the append untouched.
        # DECISION §3 invariant 4 (R1): the newest is the DECLARED-newest -- the highest `seq N`
        # heading in the file (the one this call just stamped), never `starts[-1]` by position.
        newest = newest_section_start(section_seq_list(merged_body), order)
        if newest == -1:
            newest = len(merged_body)
        keep_from = newest
        # THE MEASUREMENT IS WHAT GETS WRITTEN, OR IT IS NOT A MEASUREMENT (REVIEW-2026-12-14
        # holistic A5, reproduced 2026-12-18). The old test built `merged[:c] + merged[c:]`, which
        # is `merged` again: every candidate was tested at the WHOLE FILE's length, so inside this
        # block the condition was always false and the loop could only ever fall through to the
        # `keep_from == newest` refusal. Rotation was therefore all-or-nothing -- one superseded
        # section staying when three belonged to the archive -- and the pointer prepended below was
        # never counted, so a rotation could still land over the cap.
        #
        # The size actually written is `block + pointer + merged_body[candidate:]` (the front-matter
        # is the file's FIRST bytes on every path and is counted here), and the pointer's length is
        # known here, so the test is on exactly that text. `pointer_text` is built from the same
        # values the real pointer uses; a later change to its wording must not silently enlarge the
        # live file past the cap.
        block_prefix = compose_with_front_matter(new_block, "")
        pointer_text = (
            f"# Sections above this line were rotated to {archive.name} by ctl compact at "
            f"{now_utc()} (exact text, in order; the live file is capped at {rotation_cap} B).\n\n"
        )
        # CTL-225: THE PREAMBLE IS NOT A SECTION, AND IT MUST NOT BE ROTATED AWAY.
        #
        # Carried ABOVE the pointer line, by DEFAULT -- the sibling verb's choice, for its reason.
        # F1 (fresh review, 2026-12-25): THE ROTATION POINTER IS NOT PREAMBLE -- IT IS REPLACEABLE.
        # The pointer's wording is regenerated on every pass by the very line that prepends it, so
        # the previous one must be STRIPPED, not carried. Only what is above the pointer belongs to
        # the file. A `while` because a file already damaged by the accumulate bug can carry more
        # than one; stripping them all is what recovers it in a single pass instead of one per
        # rotation. The scan is of `merged_body`, so the front-matter block is never part of the
        # preamble: the block is carried FIRST, separate from it (R9).
        preamble = merged_body[:starts[0]] if starts else ""
        while True:
            preamble, hits = ROTATION_POINTER_RE.subn("", preamble)
            if not hits:
                break
        if not preamble.strip():
            preamble = ""                                   # a file that opens on its first heading
        elif not preamble.endswith("\n"):
            preamble += "\n"
        # The preamble is carried into the live file, so the size measured BELOW must count it --
        # otherwise a rotation chosen as "the smallest that fits" lands over the cap by exactly its
        # length. Computed once, because the preamble does not change across candidates.
        prefix_len = len((block_prefix + preamble).encode())
        # STARTS AT 1, NOT 0, as a guard rather than a fix.
        for index in range(1, len(starts) - 1):       # every section before the newest, OLDEST first
            candidate = starts[index]
            if prefix_len + len((pointer_text + merged_body[candidate:]).encode()) <= rotation_cap:
                keep_from = candidate
                break
        # The preamble is KEPT in the live file (below), so it must NOT also be archived: a rotation
        # writes what it keeps OR archives what it does not, never both (the sibling verb's rule).
        # Everything above the first section is either carried (the title/authority paragraph) or
        # REPLACED (the previous pointer, which `pointer_text` re-emits) -- so the removed text
        # starts at `starts[0]`, never at byte 0. Archiving the pointer block would put this
        # function's own bookkeeping in the archive on every pass.
        removed = merged_body[starts[0]:keep_from] if starts else merged_body[:keep_from]
        kept = merged_body[keep_from:]
        # NOTHING HERE REFUSES ON A BYTE COUNT (AGC-71/T2; DEC-001/DEC-002). The cap is ADVISORY: a
        # state that cannot be reduced (a single newest section larger than the cap) is WRITTEN
        # ANYWAY, and the receipt names it over the cap. Only a REAL rotation (a prefix of OLDER
        # sections leaving) is performed: with no older section to move, the plain append stands
        # and `rotated` stays 0.
        if keep_from != newest and removed.strip():
            header = (
                f"\n\n# Rotated out of {state.name} by ctl compact at {now_utc()} "
                f"(the exact removed text follows, in order; kept only because a live file must stay "
                f"under resume-read.sh's {rotation_cap} B cap).\n\n"
            )
            archive_current = archive.read_text(encoding="utf-8") if archive.exists() else ""
            archive_new = archive_current + header + removed
            # The SAME text that was measured above, never a second construction of it.
            # CTL-225: the PREAMBLE stays at the top, above the pointer; DEC-018: the FRONT-MATTER
            # stays the file's FIRST bytes, above the preamble.
            merged = block_prefix + preamble + pointer_text + kept
            rotated = 1
            archive_bytes = len(archive_new.encode())
            if write:
                archive.parent.mkdir(parents=True, exist_ok=True)
                write_atomic(archive, archive_new)
            # A rotated section is GONE from a successor's read, so a decision it declares belongs
            # in the decision file FIRST. A report, never a refusal: the controller judges.
            decision_note = decision_warning(removed, decisions)
        else:
            decision_note = None
    if write:
        write_atomic(state, merged)
    # The STATE slice is printed by the TOPIC read ONLY (main has no STATE slice, `read_state` is
    # a role's own file), and its effective cap is the one a successor's read of that role gets. A
    # DECISIONS.md beside it spends budget, which is exactly what the reader scales for (T1).
    # `has_decisions` is computed ONCE, above, because rotation now depends on it (CTL-148).
    geometry = read_geometry(len(merged.encode()), "state", role="topic",
                             has_decisions=has_decisions, path=str(state))
    return {
        "path": str(state),
        "bytes": len(merged.encode()),
        "cap": cap,
        "effective_cap": geometry["effective_cap"],
        "within_cap": geometry["within_cap"],
        "within_declared_cap": len(merged.encode()) <= cap,
        "served_bytes": geometry["served_bytes"],
        "omitted_bytes": geometry["omitted_bytes"],
        "over_effective_cap": geometry["over_effective_cap"],
        "geometry": geometry,
        "rotated": rotated,
        "archive": str(archive) if rotated else None,
        "archive_bytes": archive_bytes,
        # DEC-018: the caller SEES the front-matter decision (an added block is reported, never
        # silent) and the block's own statement of the ordering this write produced.
        "front_matter_added": added_front_matter,
        "state_order": order,
        "state_seq": next_seq,
        # DECISION-decisions-vs-state-20261214.md: a section rotated out is gone from a successor's
        # read, so if it declares a decision the controller must move it to the decision file FIRST.
        "decision_warning": decision_note,
    }


DECISION_HEADING = re.compile(r"^#{2,4}\s*(?:.*\b)?(DECIDED|DECISION|DECISIONS|BINDING)\b", re.I | re.MULTILINE)


DEC_ID_RE = re.compile(r"\b[A-Z][A-Z0-9]*-[0-9]+\b")
# A binding decision recorded as a BODY line rather than a heading. Narrow on purpose: only the
# unambiguous forms. The soft terms ("never", "must not") are excluded - they appear in ordinary
# incident prose and a rule that fires on them is noise (measured: 90+ false positives).
DECISION_BODY_RE = re.compile(r"^\s*[-\s]*(?:\*\*)?(DECIDED|DECISION|BINDING)(?:\*\*)?\s*[:=]", re.I | re.M)


def decision_warning(removed: str, decisions_file: Path | None = None) -> str | None:
    """Name the decision text about to leave the live file, or None.

    Cheap and non-blocking on purpose: a false positive costs one sentence the controller ignores, a
    false negative costs a binding rule a successor can no longer read. TWO signals, deliberately
    different in strength: a section HEADING that declares a decision, and a body line that says
    `DECIDED:`/`BINDING:`. A section that already cites an id present in DECISIONS.md is silent -
    the record already lives there, and telling the controller to re-file it would create a duplicate.
    """
    if not (DECISION_HEADING.search(removed) or DECISION_BODY_RE.search(removed)):
        return None
    recorded: set[str] = set()
    if decisions_file is not None:
        try:
            recorded = set(DEC_ID_RE.findall(decisions_file.read_text(encoding="utf-8")))
        except OSError:
            recorded = set()
    if recorded and set(DEC_ID_RE.findall(removed)) & recorded:
        return None
    return (
        f"the rotated text declares a decision; move it to DECISIONS.md (status: binding) before it "
        f"leaves the live STATE file, or cite its decision id in the section"
    )


# ── mechanical checks (step 3): facts an agent used to re-verify by hand ─────
def referenced_path_bases(state_dir: Path) -> list[tuple[str, Path]]:
    """(label, directory) bases a resume-prompt path is resolved against, in order.

    A resume prompt names its files COMMIT-RELATIVE (`docs/design/x.md`, `scripts/controller/y.sh`),
    which is the form every handover in this estate uses (CTL-165). Resolving it against the
    CALLER's cwd made the same, correct `--spec` payload refuse when `ctl compact` ran from
    `scripts/controller/` and pass from the repository root, and the refusal claimed the files
    "do not exist" while they existed. This verb fires at the LAST safety valve before a hard
    context limit, in the session least able to go hunting, so the base must be NAMED, not ambient.

    The bases are a function of the STATE DIR, never of `os.getcwd()`: whichever directory the
    caller happened to stand in cannot change which file a path is judged against. Order:
      1. the path as given (absolute, or `~/`-expanded) -- the caller's own intent wins;
      2. the repository root that owns this state dir (nearest ancestor of the state root holding
         `.git`), because commit-relative paths are relative to the checkout, not to the tool;
      3. the state root's parent, when the state is not inside a repository (a bare fixture or a
         deployed tree), so a path beside the state still resolves.
    """
    bases: list[tuple[str, Path]] = []
    root = state_root(state_dir)
    for candidate in [root, *root.parents]:
        if (candidate / ".git").exists():
            bases.append(("the state dir's repository root", candidate))
            break
    else:
        bases.append(("the state dir's parent", root.parent))
    return bases


def check_texts(texts: dict[str, str], resume_prompt_text: str,
                bases: list[tuple[str, Path]] | None = None) -> None:
    """Refuse BEFORE anything is written. Measured 2026-12-14: these checks ran AFTER the writes,
    so a bad prompt or a duplicated text left a NEW handoff block and a NEW STATE section behind
    and then refused — a partial run whose own block number made the retry impossible (the
    numbering check then saw the block it had just written). Every refusal here is about CONTENT
    the caller supplies, so every one of them can be decided before the first byte changes."""
    seen: dict[str, str] = {}
    for name, text in texts.items():
        if not text.strip():
            raise Refusal(f"{name} is empty; nothing would be recorded")
        digest_key = text.strip()
        if digest_key in seen:
            raise Refusal(
                f"{name} is byte-identical to {seen[digest_key]}; "
                "the guidance and the resume prompt must not be the same text"
            )
        seen[digest_key] = name
    # Every path the prompt names must exist. The pattern must match a path STARTING at a
    # path boundary — a `/`-anchored run, or a bare relative one — or it also matches the
    # tail of a relative path (`agctl/docs/x.md` yielded `/docs/x.md`, tested from /) and
    # refuses a prompt whose every path is correct. Measured 2026-12-14: that refused
    # q25's own prompt. An optional leading `~/` and an optional trailing punctuation are
    # part of the token, not of the path.
    referenced = []
    for match in re.finditer(r"(?<![\w./-])(~?/?[\w][\w./-]*\.(?:md|sh|txt|py))", resume_prompt_text):
        token = match.group(1).rstrip(".,;:")
        # A BARE filename is prose, not a reference: "read STATE.md" names a file by its
        # role, and proving it exists from whichever cwd the caller had is not a fact this
        # check can own. Only an explicit path — one that starts at `/`, `~/` or carries a
        # directory separator — is tested. (Measured 2026-12-14: the first fix matched bare
        # names and refused a correct prompt over `STATE.md`.)
        if "/" not in token:
            continue
        if token.startswith("~"):
            token = str(Path(token).expanduser())
        referenced.append(token)
    # CTL-165: each path is tried against the NAMED bases (no cwd anywhere), so the answer does
    # not depend on the directory the caller stood in, and a refusal can say WHERE it looked.
    named_bases = bases if bases is not None else []
    missing = []
    for ref in referenced:
        if Path(ref).exists():
            continue
        if any((base / ref).exists() for _, base in named_bases):
            continue
        missing.append(ref)
    if missing:
        tried = " (a path as given, then " + "; ".join(
            f"{label} {base}" for label, base in named_bases) + ")" if named_bases else ""
        raise Refusal("the resume prompt names files that do not exist" + tried + ": "
                      + ", ".join(missing))
    if not re.search(r"(?i)first (tool )?call|first action", resume_prompt_text):
        raise Refusal("the resume prompt names no first action; a successor would start adrift")


def file_report(elements: dict[str, Path], resume_prompt: Path,
                in_memory: dict[str, tuple[str, str]] | None = None) -> dict[str, Any]:
    """What landed on disk, for the JSON report. It REFUSES only on a write that did not land
    (an empty file after an atomic write is a failed write, not a caller mistake).

    `in_memory` carries an element whose text came from the `--spec` payload: a payload has no
    element file to read back, and `--spec -` has no path at all, so such an element is reported by
    its SOURCE and its byte count. Reading a placeholder path here was the AGC-46 traceback -- it
    fired in step 3, AFTER all four elements had landed, which turned the atomic verb into four
    manual steps plus a second call.
    """
    checks: dict[str, Any] = {}
    for name, path in elements.items():
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            raise Refusal(f"{name} was written empty: {path}; the write did not land")
        checks[name] = {"path": str(path), "bytes": len(text.encode())}
    for name, (source, text) in (in_memory or {}).items():
        if not text.strip():
            raise Refusal(f"{name} is empty: the {source} payload carried nothing for it")
        checks[name] = {"source": source, "bytes": len(text.encode())}
    prompt_text = resume_prompt.read_text(encoding="utf-8")
    referenced = re.findall(r"(/[\w./-]+\.(?:md|sh|txt))", prompt_text)
    checks["resume_prompt"] = {"path": str(resume_prompt), "bytes": len(prompt_text.encode()),
                               "references": len(referenced)}
    return checks


# ── the operation ────────────────────────────────────────────────────────────
read_caps_cache: dict[str, int] = {}

# The six caller-named WRITE targets. `--handover-block` and the three `--*-text` inputs are
# READ, so they are not here: a read cannot be redirected into a file the caller did not mean to
# change, and refusing one would be a new refusal this finding does not ask for.
WRITE_TARGETS = ("handoff", "state", "archive", "guidance", "prompt", "log")


def resolve_write_targets(state_dir: Path, names: dict[str, str],
                          bases: dict[str, Path] | None = None) -> dict[str, Path]:
    """Resolve every caller-named write target; prove containment AND distinctness (AGC-30 #8).

    "within the state dir", which the help promises for each of these, was only a hope before
    this existed. Measured 2026-12-15 on 3.14: `Path("..") / "/etc/passwd"` IS `/etc/passwd`
    (an absolute name wins the join outright), `../x` is a spelling the next `open` simply
    writes through, and a symlink sitting in the state dir points anywhere it likes. A textual
    prefix test cannot see any of those, so containment is measured on the RESOLVED path —
    the same rule `ctl-session-dir.sh` now applies (`d98eb513a`), for the same reason.

    Distinctness is the second half and is not cosmetic: two names resolving to ONE file let
    the guidance REPLACE the handover, and the command then reports the handover's earlier
    write as landed. `--guidance HANDOFF.md` is the whole defect.

    `bases` names, per field, the directory that field's bare name joins under and the tree it must
    stay within (CTL-215): the HANDOVER is written to `handoff_base` and every other file to
    `role_base`, so a role whose row holds a HANDOFF but not a STATE (main's live shape) gets its
    block in the directory the READER serves, not the role dir the successor never opens. Absent a
    field here, that field joins under `state_dir` and is contained by `root=state_dir` -- the
    original single-base rule, so every existing caller is unchanged. A field whose base is inside
    `state_dir` (the role directory) is still contained by `root`; one whose base is a registered
    session directory (a SIBLING tree) is contained by THAT directory, which is itself part of the
    same state tree (the session dirs live under `<root>/sessions`).

    `Path.resolve()` is NON-STRICT here and that is deliberate: every target may legitimately
    not exist yet (the guidance and prompt are created by this run). Non-strict resolution still
    FOLLOWS a symlink whose target is missing, so a dangling link is measured where the write
    would actually land rather than where its name sits — the case `realpath -e` cannot resolve
    and which changed that half's design. Resolving costs nothing on every target, so every
    target is resolved rather than only the ones that already exist.
    """
    root = state_dir.resolve()
    for field_name, base in (bases or {}).items():
        if field_name not in WRITE_TARGETS:
            raise Refusal(
                f"an internal caller named a base for {field_name!r}, which is not a write target "
                f"({', '.join(WRITE_TARGETS)})"
            )
        # A per-field base must still be part of the state tree. A role at `<root>/<role>` is
        # inside `root`; a registered session dir is the role's OWN tree under `<root>/sessions`,
        # which is a sibling of `<root>/<role>` and so is NOT inside `root` -- but it IS inside the
        # state root that owns the index, so containment is proved against `state_root`, and the
        # per-field tree is that base itself.
        state_tree = state_root(state_dir).resolve()
        origin = base.resolve()
        if origin != state_tree and state_tree not in origin.parents:
            raise Refusal(
                f"a base for --{field_name} ({origin}) is not within the state tree {state_tree}; "
                "targets are file names inside one role's persistence directory"
            )
    resolved: dict[str, Path] = {}
    for field_name in WRITE_TARGETS:
        name = names[field_name]
        # The directory this field joins under and the one it must stay within. Default is the
        # single-base rule every caller used before CTL-215: join under `state_dir`, contained by
        # `root`. A caller that split HANDOVER from the rest passes `bases` for exactly those fields.
        field_base = (bases or {}).get(field_name, state_dir)
        field_root = field_base.resolve() if field_name in (bases or {}) else root
        # A CALLER-RELATIVE PATH IS RE-ROOTED, NOT REJECTED, AND THAT IS THE DEFECT (AGC-63).
        # `state_dir / ".controller-state/wp-aio/prompt.txt"` NESTS the whole path inside the root,
        # so the containment test BELOW passes and the write lands at
        # `<state>/.controller-state/wp-aio/prompt.txt` -- a doubled directory CREATED inside a
        # tracked tree as a side effect, with the caller told nothing. The escape guard is doing its
        # job on the case it was built for; it cannot see this one, because this one does not escape.
        #
        # The predicate is the one the decision chose, "bare filename only": ANY separator in a
        # relative name is refused. That deliberately REVERSES the suite's older
        # `test_a_nested_target_inside_the_state_dir_is_allowed` (`--log sub/helper.log`), and the
        # reversal is the finding, not collateral: the recorded decision required both (A) and that
        # test UNCHANGED, and they cannot both hold, because `sub/helper.log` contains the separator
        # (A) refuses. (A) is the decision, so the test moved with it -- see its docstring for why the
        # older rule survived a release: a bare relative nested target never produced the doubling,
        # so nobody noticed it was the same class until a caller passed a path that repeated the
        # state dir's own component.
        #
        # ORDER IS DELIBERATE: the ESCAPE tests run first, so an absolute name, a `..` component and
        # a symlink keep the refusal and the message callers already know (the suite pins several of
        # them verbatim). Only a name that does NOT escape -- the doubling case, which the escape
        # test cannot see because it stays inside -- reaches the separator refusal below.
        target = (field_base / name).resolve()
        if target == field_root or field_root not in target.parents:
            raise Refusal(
                f"--{field_name} {name!r} resolves to {target}, which is NOT inside the state "
                f"directory {field_root}; these names are file names within the state dir, not paths "
                "(an absolute name, a `..` component or a symlink leaves it)"
            )
        if os.sep in name:
            raise Refusal(
                f"--{field_name} {name!r} is a PATH; these are BARE FILE NAMES within the state "
                f"directory, e.g. --{field_name} {Path(name).name}, which lands at "
                f"{root / Path(name).name}. A relative path is NOT reinterpreted: joining it under "
                f"{root} would silently write {root / name} -- a doubled directory created inside a "
                "tracked tree. Nothing was reinterpreted and nothing was written (AGC-63)"
            )
        resolved[field_name] = target
    # Distinctness: one resolved path may own one element only.
    claim_target = (state_dir / CLAIM_NAME).resolve()
    owners: dict[Path, str] = {}
    for field_name in WRITE_TARGETS:
        target = resolved[field_name]
        # THE CLAIM IS NOT A WRITE TARGET (A5). Naming it as one would write element text into the
        # file the guard holds, and the guard's own `finally` unlink would then delete that element.
        # Refused here, with the other target rules, so it cannot depend on a live tmux server.
        if target == claim_target:
            raise Refusal(
                f"--{field_name} {names[field_name]!r} resolves to {target}, which is this verb's "
                f"own claim file ({CLAIM_NAME}) while it runs; it is not a write target, and "
                "writing it would break the one guard against a concurrent run"
            )
        if target in owners:
            raise Refusal(
                f"--{owners[target]} and --{field_name} both resolve to {target}; writing them "
                "in order would leave the LAST one's text in that file while this command "
                "reported the earlier one's write, so name two different files"
            )
        owners[target] = field_name
    return resolved


# ── the state-dir claim (A5: serialize updates to the state directory) ───────
# A claim FILE, not a held lock: `O_CREAT|O_EXCL` means at most one creator succeeds, and the
# winner's text names its pid so a second caller can say WHO is ahead. `O_NOFOLLOW` is why this
# lives beside `resolve_write_targets`: a symlink planted at the name would make this create (and
# later `unlink`) the LINK, not a file inside the state dir. Dot-prefixed so `resume-read.sh`'s
# glob never reads it as a slot, and unlinked in `finally` so an ordinary refusal leaves the state
# directory as it was -- no leftover claim for the next run to trip on.
CLAIM_NAME = ".ctl-compact.claim"


def claim_owner(pid: int) -> str:
    """`<pid> <kernel start ticks>`, or `<pid> -` when `/proc` cannot identify it.

    The second field is the whole point: a pid alone is not an identity, and a dead holder's pid
    gets recycled. `/proc/<pid>/stat` carries starttime at field 22 (the 20th after `(comm)`).
    """
    try:
        ticks = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[-1].split()[19]
    except (OSError, IndexError):
        ticks = "-"
    return f"{pid} {ticks}"


def holder_is_live(text: str) -> bool:
    """Is the claim's holder STILL that same process? A dead one must not lock the dir out forever.

    The IDENTITY is the FIRST line only -- `<pid> <start ticks>`; `claimed_at` follows it and is
    not part of the comparison. False for an empty claim, a non-numeric or 0 pid, a pid `/proc`
    does not answer for, and a pid whose start ticks differ (a RECYCLED one). Those all mean the
    holder is gone, and a claim left by a killed helper is RECLAIMABLE -- otherwise one kill would
    make the state dir uncompactable, which is worse than the race this prevents.
    """
    pid, _, ticks = text.split("\n", 1)[0].strip().partition(" ")
    return (pid.isdigit() and pid != "0"
            and claim_owner(int(pid)).partition(" ")[2] == ticks)


@contextlib.contextmanager
def claimed(state_dir: Path):
    """One claim file held across plan-and-apply, released in `finally` (A5's serialization clause).

    `compact()` computes every final artefact before applying it, so an unserialized second run
    could plan against a tree the first is halfway through applying: it would then read a block
    number, or write one, that the first is about to use. The window is claimed from before the
    first read of an element until the last write. Not a transaction: no pending files, no journal,
    no rollback. Two `write_atomic` renames are individually atomic and the pair is NOT -- a kill
    between them is the documented residual limit, left as one rather than engineered away.
    """
    claim = state_dir / CLAIM_NAME
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        descriptor = os.open(claim, flags, 0o600)
    except FileExistsError:
        text = claim.read_text(encoding="utf-8") if claim.exists() else ""
        if holder_is_live(text):
            raise Refusal(
                f"another `ctl compact` holds {claim} ({text.split(' ', 1)[0]}); it is planning or "
                "applying this state directory now. Its claim covers the whole operation, so wait "
                "for it and re-run: a second writer would spend a block number the first is about to use"
            )
        # A DEAD HOLDER'S CLAIM IS RECLAIMED, never obeyed: the retry below replaces it, and if two
        # callers do that at once exactly one `O_EXCL` create wins and the loser refuses again.
        try:
            claim.unlink()
        except OSError:
            pass
        try:
            descriptor = os.open(claim, flags, 0o600)
        except OSError as error:
            raise Refusal(f"cannot take the state-dir claim {claim}: {error}; nothing was written"
                          ) from error
    except OSError as error:
        raise Refusal(f"cannot take the state-dir claim {claim}: {error}; nothing was written") from error
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(f"{claim_owner(os.getpid())}\nclaimed_at={now_utc()}\n")
        yield claim
    finally:
        try:
            claim.unlink()   # best effort: a raise here would REPLACE the refusal that got us here
        except OSError:
            pass


ROTATE_MODULE_NAME = "ctl_compact_rotate_source"


def rotate_module() -> Any:
    """`ctl-state-rotate.py` by PATH, loaded LAZILY and only on the `--self` path.

    LAZY AND BY-PATH IS LOAD-BEARING. `ctl-state-rotate.py` -> `ctl-state-edit.py` ->
    `ctl-state-prune.py` -> `ctl-compact.py`; a top-level import here would close that loop and
    load a SECOND `ctl-compact` module object while the first is still executing, which is exactly
    how two `Refusal` classes with two `read_caps_cache` dicts appear in one process (a refusal then
    escapes an `except Refusal`, and a cap read from one cache is judged against another). Measured
    before this was written: loading rotate from inside a function after compact has finished
    importing resolves all three link names onto the ALREADY-LOADED compact module, so there is one
    object of each. Non-self callers never pay for the load at all.

    `importlib.util` is imported HERE rather than at module scope for the same reason the load is
    lazy: the four introducing verbs load `ctl-compact` itself, and a module-scope import would be
    paid for, and pinned, in every one of them. (`importlib.util` itself IS module-scope, because
    this file already needed it for `decisions_module`.)
    """
    if ROTATE_MODULE_NAME in sys.modules:
        return sys.modules[ROTATE_MODULE_NAME]
    spec = importlib.util.spec_from_file_location(ROTATE_MODULE_NAME,
                                                  SCRIPT_DIR / "ctl-state-rotate.py")
    if spec is None or spec.loader is None:
        raise Refusal("cannot load ctl-state-rotate.py (the rotation authority); nothing was written")
    module = importlib.util.module_from_spec(spec)
    sys.modules[ROTATE_MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(ROTATE_MODULE_NAME, None)   # a failed load is not a module
        raise
    return module


def no_pane_message(fold: dict[str, Any] | None) -> str:
    """THE REFUSAL IS THE PRODUCT HERE (operator, 2026-12-23): it must name what LANDED and what
    DID NOT, from the fold that actually ran -- never a promise about writes this call never made.

    Both lists are built from the fold object rather than from the caller's request: on the
    no-pane path the `--self` fold HAS run (rotation is the pane-free half, and it is atomic and
    copy-before-delete), while the handover block, the STATE section, the guidance and the resume
    prompt have NOT been written and nothing was typed anywhere. Saying "compaction complete" for
    the whole path would be the exact lie `ctl hop-off` shipped with (CTL-180): a receipt that
    reports an outcome it did not cause.
    """
    if fold is None:
        landed = "nothing was written and nothing was typed"
    else:
        landed = (
            f"THE FOLD LANDED (the half that needs no pane): {fold['before']['bytes']} B / "
            f"{fold['before']['sections']} sections rotated to {fold['after']['bytes']} B / "
            f"{fold['after']['sections']}, the rest archived, prior file backed up at "
            f"{fold['backup']}. NOT WRITTEN: the new handover block, the new STATE section, the "
            "guidance and the resume prompt"
        )
    return (
        f"the harness-side `/compact` needs a live tmux pane and this call has none (TMUX_PANE is "
        f"unset and no --pane was given), so NEITHER the `/compact` nor the resume prompt was typed. "
        f"{landed}. The successor path needs no pane and covers what is missing: "
        "`scripts/controller/resume-read.sh <role>` reads the state files, "
        "`nyxloom-harness extract --preset readback` supplies the last session's prose, and a later "
        "run WITH a pane can finish the persistence half. A hook can REMIND a session of this; it "
        "cannot type `/compact` for it."
    )


def compact(args: argparse.Namespace) -> dict[str, Any]:
    state_dir = Path(args.state_dir).expanduser()
    operation_id = (getattr(args, "operation_id", "") or "").strip()
    handover_block = Path(args.handover_block) if args.handover_block else None
    for required in (state_dir, handover_block):
        if required is not None and not required.exists():
            raise Refusal(f"missing: {required}")
    if not os.access(state_dir, os.W_OK):
        raise Refusal(f"the state directory is not writable: {state_dir}")
    # WHERE THE WRITE GOES IS THE READER'S ANSWER, NOT THE CALLER'S (CTL-164). `--state-dir`
    # names the STATE, and a role's files are not always in the directory named after it: a
    # registered session directory owns them (`resume-read.sh` prefers it, `ctl persistence`
    # already resolved it through `role_base`). Writing to `--state-dir` directly is how a
    # compaction persisted a handover its successor never read.
    #
    # NO FALLBACK IS NEEDED for a caller who already names the session directory: `role_base` maps
    # a session directory back to its role through `sessions/index.tsv` and returns THAT directory
    # ("session-index"), so the caller's choice is the answer by construction. A `write_base_source
    # == "state-dir"` answer only exists for an EMPTY role, where `role_base` already returns
    # `state_dir` verbatim -- which is why an explicit fallback here was dead code.
    write_role, write_role_source = (args.role, "--topic") if args.role else derive_role(state_dir)
    write_base, write_base_source = compact_write_base(state_dir, write_role)
    if not os.access(write_base, os.W_OK):
        raise Refusal(f"the directory holding this role's files is not writable: {write_base}")
    # A CALLER THAT RELIED ON THE OLD PLACEMENT IS TOLD, not migrated silently (CTL-164). Before
    # the fix these files landed in `--state-dir`; now they land where the reader opens them. For a
    # role with no index row the two are the same directory and nothing changes. For one WITH a row
    # they differ, and a caller going by the old receipt would go on looking in the frozen copy --
    # so the fact is stated here, on stderr, before anything is written.
    if write_base.resolve() != state_dir.resolve():
        print(
            f"ctl compact: this role's files are the READER's, so they land in {write_base} "
            f"({write_base_source}), NOT in --state-dir {state_dir} -- the reader "
            f"(resume-read.sh) opens the {write_base_source} copy, and writing the other one would "
            "leave a successor reading a handover nobody wrote (CTL-164)",
            file=sys.stderr,
        )
    # Every target is resolved, checked and distinct BEFORE the pane preflight and before any
    # write: a redirected write is a caller-mistake refusal (exit 2), not a pane state (exit 3),
    # and it must not depend on a live tmux server to be caught.
    #
    # THE HANDOVER IS WRITTEN WHERE THE READER READS IT, WHICH IS NOT ALWAYS `write_base` (CTL-215).
    # `role_base` (STATE.md-gated) and `handoff_base` (HANDOFF.md-gated) COINCIDE for every role whose
    # registered row is STATE=Y HANDOFF=Y -- but NOT for one whose row holds a HANDOFF and no STATE (main's
    # own live shape: sessions/01a264ab). For that role `role_base` is the role dir (HANDOFF ABSENT -> the
    # block numbered from #1) while the reader serves the session row's existing #95, so a compaction
    # wrote a handover the successor never opened. The WRITE side resolves `handoff_base` from the DURABLE
    # rows (no export), so the destination is a function of the state tree, never of what the PREVIOUS
    # process exported (clause ii). Only a named role splits the bases; a role-less call keeps the one
    # base, since `handoff_base("")` would return junk.
    base_overrides: dict[str, Path] = {}
    if write_role:
        handoff_dir, handoff_source = handoff_base(state_dir, write_role)
        if handoff_dir.resolve() != write_base.resolve():
            base_overrides["handoff"] = handoff_dir
            print(
                f"ctl compact: this role's HANDOVER lands in {handoff_dir} ({handoff_source}), "
                f"NOT in its STATE base {write_base} -- the reader (resume-read.sh:handoff_base) "
                "serves the HANDOFF.md-gated directory, which differs from the STATE.md-gated one "
                "for a role whose session row holds a handoff but no state (CTL-215)",
                file=sys.stderr,
            )
    targets = resolve_write_targets(
        write_base,
        {"handoff": args.handoff, "state": args.state, "archive": args.archive,
         "guidance": args.guidance, "prompt": args.prompt, "log": args.log},
        bases=base_overrides,
    )
    handoff = targets["handoff"]
    state = targets["state"]
    archive = targets["archive"]
    guidance = targets["guidance"]
    prompt_path = targets["prompt"]
    log_path = targets["log"]

    # --pane IS READ FROM THE ENVIRONMENT, ON BOTH FORMS, AND ONLY WHEN THE CALLER GAVE NONE.
    # argparse cannot see TMUX_PANE, so an unset `--pane` used to be a hard usage error; now that
    # the pane is established by this verb (the gate below), the environment is the natural
    # default it always was in practice, and an explicit `--pane` still wins so a test or a hook
    # can name a pane without a live session. It is read ONCE, before anything is decided, so the
    # fold and the gate cannot disagree about whether a pane exists.
    if not args.pane:
        args.pane = os.environ.get("TMUX_PANE", "")
    no_resume = bool(getattr(args, "no_resume", False))
    self_mode = bool(getattr(args, "self_mode", False))

    # ── VALIDATE BEFORE FOLD (2026-12-25) ────────────────────────────────────────────────────────
    #
    # The caller's payload is parsed, validated and checked BEFORE the fold writes a byte. It used
    # to sit AFTER the fold (so a BAD payload with `--self` rotated STATE first and then refused
    # exit 2), on the reasoning that the content checks "needed the write targets"; they do not --
    # the checks take the state dir, and every `--spec` refusal is decidable from the payload
    # alone. A bad payload now leaves STATE/HANDOFF byte-identical: no archive, no backup, no
    # rotation, no claim, and Popen is never reached.
    #
    # The ONE-CALL payload (AGC-37) is parsed BEFORE the pane preflight too: it is caller input, so
    # every refusal it can raise (an unknown, duplicated or missing section) is decidable without a
    # live tmux server. Deciding it after the preflight would make a correct payload with a busy
    # pane report a pane failure when the payload was the thing that was wrong.
    separate = (args.handover_block, args.guidance_text, args.prompt_text, args.state_text)
    spec_sections: dict[str, str] | None = None
    # The payload's SOURCE label when the four elements came from `--spec`: a payload is not an
    # element ON DISK, so it is reported by source and bytes, never as a path (AGC-46).
    spec_source: str | None = None
    if args.spec:
        if any(given is not None for given in separate):
            raise Refusal(
                "--spec cannot be combined with --handover-block/--guidance-text/--prompt-text/"
                "--state-text; the payload is the ONLY authority for those four elements, and two "
                "authorities for one element is how one of them silently wins"
            )
        spec_sections = read_spec(args.spec)
        spec_source = "<stdin>" if args.spec == "-" else args.spec
    elif any(given is None for given in (args.handover_block, args.prompt_text, args.state_text)):
        # THREE are required, not four: --guidance-text is optional (AGC-39), and its absence is
        # the bare `/compact`. Saying "all four" here would refuse the very form the ticket wants.
        raise Refusal(
            "give --spec PATH|- (one payload carrying every element), or ALL THREE of "
            "--handover-block/--prompt-text/--state-text (--guidance-text is OPTIONAL: omit it for "
            "a bare `/compact`); a partial call cannot produce a complete handover"
        )

    if spec_sections is not None:
        # A section marker is a line; the body is everything after it, terminated by that same
        # newline so the file form and the spec form produce the identical text.
        block = spec_sections["HANDOVER"] + "\n"
        guidance_text = spec_sections["GUIDANCE"] + "\n"
        prompt_text = spec_sections["PROMPT"] + "\n"
        section_text = spec_sections["STATE"] + "\n"
        decisions_body: str | None = spec_sections.get("DECISIONS")
    else:
        block = handover_block.read_text(encoding="utf-8")
        # Each *_text argument is a PATH whose CONTENT becomes the element (measured defect
        # 2026-12-14: the first version wrote the path string itself, so the guidance was 19 bytes
        # of filename and the successor was compacted on nothing).
        guidance_text = read_optional_element_text(args.guidance_text)
        prompt_text = read_element_text(args.prompt_text)
        section_text = read_element_text(args.state_text)
        decisions_body = None
    if not block.strip():
        raise Refusal(f"{spec_source or handover_block} is empty; a handover block with nothing in "
                      "it is not a block")
    # GUIDANCE IS OPTIONAL (AGC-39): absent or empty means a BARE `/compact`. The hook re-primes
    # the session already, so a guidance is normally a hand-typed copy of facts it delivers, typed
    # from the context the compaction exists to relieve. `guidance_mode` records which form this
    # run typed, so a reader can tell rather than infer. THE RESUME PROMPT IS NOT OPTIONAL: it is
    # a different mechanism (sent after the compact settles) and it is what stops a session from
    # idling at an empty prompt; dropping it would be a regression, not a cleanup.
    guidance_mode = "bare" if not guidance_text.strip() else "typed"
    if not prompt_text.strip():
        raise Refusal(f"the resume prompt is empty; a compacted session would never "
                      "be re-primed")
    if not section_text.strip():
        raise Refusal(f"the STATE section is empty; nothing would be recorded")

    # OPTIONAL === DECISIONS === section: decision ids to archive through `ctl decisions`'s own
    # archive_entry logic, ALL-OR-NOTHING under the same claim as the other writes. An absent
    # marker leaves DECISIONS.md untouched. Each non-blank line is one id (DEC-010).
    decision_ids: list[str] = []
    if decisions_body is not None:
        for number, raw in enumerate(decisions_body.splitlines(), start=1):
            candidate = raw.strip()
            if not candidate:
                continue
            if not DECISION_ID_RE.fullmatch(candidate):
                raise Refusal(
                    f"--spec line === DECISIONS === + {number}: {candidate!r} is not a decision id "
                    "(expected one per line, e.g. DEC-010)")
            if candidate in decision_ids:
                raise Refusal(
                    f"=== DECISIONS === line {number}: {candidate} appears twice; one payload "
                    "cannot archive the same entry twice")
            decision_ids.append(candidate)
        # An EMPTY === DECISIONS === body is the normal template shape (nothing to archive): it
        # leaves DECISIONS.md untouched, exactly like an absent marker.

    # Step 1b: every CONTENT refusal is decided here, BEFORE the first write (and before the fold).
    # A refusal after the writes is a partial run: the handoff gains a block and STATE gains a
    # section that the caller was told did not happen, and the next attempt is then refused by the
    # block number it wrote. A BARE run has no guidance text, and check_texts refuses an empty
    # element by design (it guards the three that MUST carry content). So the guidance is included
    # only when one was supplied: in bare mode there is nothing to check, and nothing to collide
    # with the prompt.
    texts = {"handover block": block, "resume prompt": prompt_text, "STATE section": section_text}
    if guidance_mode == "typed":
        texts["guidance"] = guidance_text
    # CTL-165: the bases come from the state dir the caller NAMED, never from the cwd this
    # process happens to hold, so `ctl compact` behaves the same from the repo root and from
    # `scripts/controller/`.
    check_texts(texts, prompt_text, bases=referenced_path_bases(state_dir))

    # WHICH ROLE'S READ will print these files decides every EFFECTIVE cap (AGC-71/T1): `main`
    # prints seven slices, a topic nine plus the decision file when it exists. `--topic` wins;
    # otherwise `derive_role` names its source in the receipt, so a caller can see whether the
    # geometry it is reading describes the reader that will actually open these files.
    # ONE DERIVATION, ONE SPELLING (CTL-164): the role and its base were resolved together above,
    # so this reuses them rather than re-deriving -- a second `derive_role` here is how the
    # decisions file drifted from the files the same call wrote.
    role, role_source = write_role, write_role_source
    decisions_path = write_base / "DECISIONS.md"
    decisions_archive_path = write_base / "DECISIONS-archive.md"
    has_decisions = os.path.exists(decisions_path)

    # Validate the requested decision archives BEFORE the fold and before any write: a non-retire
    # entry, an unknown id or a last-entry archive refuses HERE with DECISIONS.md byte-identical
    # and STATE not yet rotated. Planning is read-only; the plan is recomputed under the claim.
    if decision_ids:
        decisions_module().plan_archive_entries(
            decisions_path, decisions_archive_path, decision_ids)

    # Step 1aa: THE HELPER IS A DECIDABLE PRECONDITION, SO IT IS DECIDED BEFORE THE FIRST WRITE
    # (AGC-62b). It used to be checked immediately before `Popen`, i.e. AFTER the fold and the
    # element writes: a run could write files and then refuse because the helper was missing,
    # telling the caller nothing had landed. Every check DECIDABLE without touching the state dir
    # precedes the fold now, so a missing helper leaves STATE/HANDOFF byte-identical. A
    # `--no-resume` run launches nothing, so it neither requires nor checks the helper.
    helper = compaction_helper()
    if not no_resume and not helper.is_file():
        # EXIT 2, NOT 4: exit 4 is documented as "every file was written but the helper could not
        # be launched". A refusal here wrote NOTHING, so returning 4 would say the opposite.
        raise Refusal(f"the compaction helper is missing: {helper}; nothing was written")

    # ── CTL-175 item 4, STEP 1: THE FOLD ─────────────────────────────────────────────────────────
    #
    # WHY ROTATION IS BEFORE PREFLIGHT. The design's order is rotate -> preflight -> `/compact` ->
    # resume prompt, and rotation is the half that needs NO PANE. Putting it after the preflight
    # would mean the one step a pane-less session CAN have is the step its missing pane cancels --
    # and that session is exactly the one whose successor has no pane to lean on either.
    #
    # A PANE-LESS `--self` CALL THEREFORE ASKS FOR SOMETHING UNREACHABLE, and the two facts are kept
    # apart on purpose: the fold HAPPENED (it is the half the design says must complete), and the
    # harness compaction DID NOT (it is the half that cannot). Reporting one word for both is how a
    # successor is told "it failed" about work that is on disk.
    #
    # VALIDATE BEFORE FOLD (2026-12-25): the payload's parse, its required sections, its content
    # checks, the optional DECISIONS ids and the helper's existence are ALL decided above, BEFORE
    # this block writes anything. A bad payload no longer folds first: STATE/HANDOFF stay
    # byte-identical, no archive or backup is written, and no claim is taken. (The former order
    # folded and then refused, which was lossless but not one transaction.)
    fold: dict[str, Any] | None = None
    if self_mode:
        if not args.keep:
            # THE FOLD'S OWN PRECONDITION, decided before it touches anything: rotating with no
            # --keep is this verb choosing to drop everything, which the operator forbade.
            raise Refusal(
                "--self needs at least one --keep selector: the fold keeps exactly what the "
                "controller names and archives the rest. This verb never chooses what leaves "
                "(ctl state rotate refuses an empty --keep for the same reason)"
            )
        rotate = rotate_module()
        try:
            # PLAN, THEN APPLY THE PLAN -- and the second call is not ceremony. `rotate_state`
            # writes ONLY when it is given an `apply_id`; the first version of this bridge called it
            # without one, so the fold was planned against the real bytes, reported in the receipt
            # as LANDED, and silently written nowhere (caught by the witnesses below, not by
            # reading the code: the plan object it returns is fully populated either way). Going
            # through the verb's own plan/apply pair keeps `ctl compact --self` on the same
            # staleness check `ctl state rotate --apply` performs, so a STATE that moved between
            # the two calls refuses rather than rotating bytes the controller never saw.
            # THE FOLD IS IDEMPOTENT, BECAUSE ITS REFUSAL RECOMMENDS A RETRY (CTL-182, F3).
            #
            # The no-pane refusal tells the caller "a later run WITH a pane can finish the persistence
            # half". The first version made that advice IMPOSSIBLE: the fold is not idempotent -- once
            # it has run, the live file holds exactly `--keep`, so the identical retry hit the
            # rotation's own "every section is in --keep, so there is nothing to rotate" refusal and
            # exited 2 at the FOLD, before the pane gate it was trying to reach. Measured
            # end-to-end: run 1 exit 3, run 2 (identical argv + a pane) exit 2. A tool that promises a
            # retry it refuses is the CTL-180 "receipt is a lie" class one level up.
            #
            # So a fold whose keep-set ALREADY is the whole file is a recorded NO-OP, not a refusal:
            # the file is in the state the controller asked for, which is the fold's precondition
            # SATISFIED. Everything else the rotation refuses still refuses.
            preview = rotate.plan_state_rotate(state, list(args.keep), list(args.first),
                                               read_caps_cache["state"], archive)
            if preview["no_op"]:
                plan = preview          # already folded: recorded, NOT rewritten (see the comment above)
            else:
                plan = rotate.rotate_state(state, list(args.keep), list(args.first),
                                           read_caps_cache["state"], preview["plan_id"],
                                           archive_path=archive)
        # BOTH REFUSAL CLASSES, BECAUSE THE LOAD MAKES TWO -- MEASURED, not defensive. In production
        # this file runs as `__main__`, so the chain rotate -> edit -> prune loads ctl-compact.py
        # AGAIN under the name `ctl_compact_state_prune_source`, and that copy defines its OWN
        # `Refusal` class. A `--keep` selector the rotation rejects then raised out of `except
        # Refusal` and reached the caller as a TRACEBACK instead of a refusal message (found by a
        # smoke test against a real STATE, not by any test above: the tests load this module under
        # the name `ctl_compact`, which the chain then REUSES). Catching the loaded module's class
        # alongside ours is what keeps a refusal a refusal. The alternative -- making the chain reuse
        # one object -- is a change to three files' loaders, and this call is the only place the
        # second class can arrive.
        except (Refusal, rotate.Refusal) as error:
            # A REFUSAL FROM THE FOLD IS A STANDALONE MESSAGE ('--self: ...') or the caller reads
            # like the ROTATION VERB (refusals crossing a verb boundary without a name is how one
            # verb's refusal was read as another's). The exception type is the SHARED one, so the
            # wrapping is honest: whichever module raised it, the caller learns which verb refused.
            raise Refusal(f"--self fold refused: {error}") from error
        fold = {
            "already_folded": bool(plan["no_op"]),
            "planned_sections": plan["kept"],
            "rotated_sections": plan["rotated"],
            "before": plan["before"],
            "after": plan["after"],
            "over": plan["over"],
            "archive_bytes": len(plan["archive_text"].encode()),
            "backup": str(plan["backup_path"]),
            "pointer": "the live file now carries the rotation pointer line naming the archive",
        }

    # The pane is preflighted AFTER the bundle above, and that order is load-bearing: every refusal
    # above is about CALLER CONTENT, so it must not depend on a live tmux server. A busy pane used
    # to mask an empty section, and the caller was told to wait on tmux when the payload was wrong.
    #
    # THE ABSENT PANE IS ITS OWN REFUSAL, and it is HERE for a shape reason: argparse cannot tell
    # "no pane in this environment" from "the caller typed `--pane ''`", and `preflight`'s first act
    # is `pane.startswith("%")` on a str -- an empty pane reaches a `''.startswith` true-or-refuse
    # judgement whose message ('not a tmux pane id') is TRUE but useless to the session that has no
    # pane at all. The refusal built above names the successor path. This gate applies to BOTH
    # forms: `--self` is only where the pane is read from the environment and where a fold may
    # already have landed, never where the precondition is dropped. (CTL-175 item 4.)
    # `--no-resume` LAUNCHES NOTHING AND TYPES NOTHING: no pane is needed and the gate (and the
    # preflight, which needs a live tmux server) is skipped entirely.
    facts: dict[str, Any] | None = None
    if not no_resume:
        if not args.pane:
            raise Refusal(no_pane_message(fold), exit_code=3)
        facts = preflight(args.pane)

    # Step 2: PLAN every element and decide every remaining refusal BEFORE the first byte changes (A5).
    # The HANDOFF block number, the STATE cap and its rotation are all decidable from the inputs plus
    # a rotation, so writing the handover first and then refusing on STATE was a partial run: the new
    # block number made the caller's retry fail the "next block must be #N+1" check. Planned first,
    # applied second, so a refusal leaves the tree exactly as it was found.
    #
    # THE CLAIM WRAPS PLAN AND APPLY TOGETHER (A5's serialization clause). It is taken after every
    # refusal that is decidable WITHOUT the state dir (which is why the pane and helper checks above
    # precede it) and released before the launch: the helper is detached and writes only its own log
    # file, while the claim exists to stop a second PLANNER from reading a tree this run is halfway
    # through applying. A refusal inside this block raises through `finally`, so the claim is gone
    # and the state dir is exactly as it was -- the retry then finds the same block number free.
    # THE CLAIM IS TAKEN ON THE DIRECTORY BEING APPLIED, not on `--state-dir`: a session directory
    # is a separate tree, so two compactions aimed at one session were serialized by nothing while
    # each held a claim in a different directory. `ctl persistence` already claims `base`.
    decisions_archived: list[dict[str, Any]] = []
    with claimed(write_base):
        handover = prepend_handover_block(handoff, block, write=False, role=role,
                                          has_decisions=has_decisions)
        state_result = append_state_section(state, section_text, archive, decisions_path,
                                            write=False, rotate=fold is None)
        # The optional DECISIONS ids are re-planned UNDER the claim (so the plan is against the
        # tree this run holds) before anything is written: a refusal there leaves the tree as found.
        archive_plan = None
        if decision_ids:
            archive_plan = decisions_module().plan_archive_entries(
                decisions_path, decisions_archive_path, decision_ids)
        # THE CAP IS ADVISORY AND THESE TWO REFUSALS ARE GONE (AGC-71/T2, operator 2026-12-18).
        # Until this unit `ctl compact` turned an over-cap block or STATE into exit 2, i.e. it left a
        # controller UNABLE TO KEEP ITS OWN HISTORY over a number the operator explicitly made
        # advisory (DEC-001/DEC-002). What replaces them is a REPORT: both caps per file, the share
        # a successor receives, and the file NAMED when it is over its effective cap. The disposition
        # the operator asked for is a MOVE (`ctl persistence --move`), never a refusal.

        # Step 2c: THE DECISION DISPOSITIONS (AGC-60), computed HERE in the planning half and reported
        # in the receipt. Why this boundary: the operator named it ("the right time to do
        # controller-based archiving/pruning/moving things from persistence files is pre-compaction, the
        # most information is present to decide"). `ctl compact` already fires there, and DECISIONS.md is
        # the one persistence file this tool deliberately refuses to rotate — so it is the one file with
        # no lifecycle at all, and the surface belongs beside the rotation that refuses it.
        # Every refusal above is already decided, so this report costs no refusal and cannot move the
        # point at which a caller is turned away; it reads only, and `write=False` semantics hold by
        # construction because `decision_dispositions` has no write path.
        decision_report = decision_dispositions(write_base, Path(args.defaults))

        # Step 2b: APPLY. Re-planning (write=True) recomputes from the same inputs it just validated.
        handover = prepend_handover_block(handoff, block, role=role, has_decisions=has_decisions)
        state_result = append_state_section(state, section_text, archive, decisions_path,
                                            rotate=fold is None)
        # The optional DECISIONS archives, applied after every validation and BEFORE the element
        # files: archive first, then the live decision file (ctl-decisions' own write order).
        if archive_plan is not None:
            decisions_archived = decisions_module().apply_archive_entries(archive_plan)
        # A BARE run writes no guidance file at all: the helper is told, by the EMPTY path, to type
        # `/compact` and nothing after it. Writing an empty file would work too, but it leaves a
        # nothing-file on disk that a later reader would have to interpret.
        if guidance_mode == "typed":
            write_atomic(guidance, guidance_text.rstrip("\n") + "\n")
        write_atomic(prompt_path, prompt_text.rstrip("\n") + "\n")

        # Step 3: checks over what was just written (sizes and the bytes on disk). The CONTENT refusals
        # were decided in step 1b and the CAP refusals in step 2, both before the first write, so nothing
        # here can refuse for a reason the caller could have been told before a byte changed. The
        # cap checks that used to sit here were dead once step 2 planned them: the same predicate, one
        # deciding site.
        # Only elements that EXIST are reported: in bare mode there is no guidance file, and listing
        # a path that was deliberately not written would be a false receipt.
        reported: dict[str, Path] = {"resume_prompt": prompt_path}
        if guidance_mode == "typed":
            reported["guidance"] = guidance
        in_memory: dict[str, tuple[str, str]] = {}
        if spec_source is not None:
            # The handover text came from the payload: no element file holds it, so it is reported by
            # source. A four-file run named its own input file, which is re-read exactly as before.
            in_memory["handover_block"] = (spec_source, block)
        else:
            reported["handover_block"] = handover_block
        checks = file_report(reported, prompt_path, in_memory)

        # THE PRE-COMPACTION READ GEOMETRY (AGC-71/T2.3): per file, the DECLARED and the EFFECTIVE
        # cap and the share a successor receives, with every over-cap file NAMED. This is the
        # planning half the operator asked for - the moment the most information is present to
        # decide what moves - and it is a REPORT: `ctl persistence` is the verb that performs the
        # move the controller names. The plan and the decision file are reported because they are
        # persistence the successor's read TRUNCATES, even though this verb does not write them.
        plan_path = plan_file_for(state_dir, role)
        geometry_entries: list[tuple[str, str, str, int]] = [
            ("handoff_block", str(handoff), "block", handover["block_bytes"]),
            ("state", str(state), "state", state_result["bytes"]),
        ]
        absent: list[str] = []
        try:
            if plan_path.is_file():
                geometry_entries.append(("plan", str(plan_path), "plan",
                                         len(plan_path.read_bytes())))
            else:
                absent.append(str(plan_path))
            if role != "main" and has_decisions:
                geometry_entries.append(("decisions", str(decisions_path), "decision_file",
                                         len(decisions_path.read_bytes())))
        except OSError as error:
            raise Refusal(f"cannot read a persistence file for its read geometry: {error}") from error
        read_geometry_report = geometry_report(role, has_decisions, geometry_entries)
        read_geometry_report["role_source"] = role_source
        read_geometry_report["absent_files"] = absent

    # Step 4: the detached helper. setsid, so closing this harness cannot take it down with it.
    # The helper's EXISTENCE was decided in step 1aa, before the first write (AGC-62b), so there is
    # no post-write refusal here any more: what remains is the launch itself, and its only failure
    # mode (`OSError` below) is one that genuinely cannot be pre-decided.
    # `--no-resume` LAUNCHES NOTHING: the same writes (handover block, STATE section, guidance,
    # prompt, receipt, optional DECISIONS archive) land, no helper is started, nothing is typed,
    # and no pane is needed. The resume prompt file is the recovery an operator can paste later.
    log = log_path
    environment = dict(os.environ)
    environment["COMPACT_RESUME_SESSION_ID"] = args.session_id or environment.get(
        "CLAUDE_CODE_SESSION_ID", ""
    )
    process = None
    command: list[str] = []
    if not no_resume:
        # An EMPTY guidance argument is what selects the bare `/compact` in the helper (AGC-39).
        guidance_arg = str(guidance) if guidance_mode == "typed" else ''
        command = [str(helper), args.pane, guidance_arg, str(prompt_path), str(log)]
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env=environment,
            )
        except OSError as error:
            raise Refusal(f"cannot launch {helper}: {error}; the files are written and are the recovery",
                          exit_code=4)
    launched_at = now_utc() if process is not None else None   # ONE clock reading

    # ── THE PREPARED PUBLICATION RECEIPT (review finding 6) ───────────────────────────────────
    # A `--no-resume` Pi controller persists its handover + STATE here, then ENDS ITS TURN; the
    # pi-ctl extension's `agent_end` must consume THIS publication, not compact on fill alone.
    # The receipt is written where the extension reads it, bound to the session id, the new block
    # number and the caller's operation id, and ONLY AFTER the handover block and STATE section
    # actually landed on disk (a refused write never produces a receipt).
    prepared_receipt_path: str | None = None
    if no_resume:
        sid = (environment["COMPACT_RESUME_SESSION_ID"] or args.session_id
               or environment.get("CTL_SESSION_ID", "") or "")
        if sid:
            proc_dir = write_base / "compact-prepared"
            proc_dir.mkdir(parents=True, exist_ok=True)
            receipt_name = f"{sid}.json" if ROLE_NAME_RE.fullmatch(sid) else "invalid.json"
            prepared_receipt_path = str(proc_dir / receipt_name)
            write_atomic(proc_dir / receipt_name, json.dumps({
                "schema": "agctl-compact-prepared/1",
                "operation_id": operation_id or None,
                "session_id": sid,
                "role": role,
                "prepared_at": now_utc(),
                "handover_number": int(handover.get("written") or 0),
                "handover_path": str(handoff),
                "state_path": str(state),
                "prompt_path": str(prompt_path),
            }, indent=2, sort_keys=True) + "\n")

    if no_resume:
        receipts = {
            "launch": None,
            "restart": {"confirmed": None,
                        "reason": "--no-resume: nothing was launched, so no harness compaction "
                                  "was started and no SessionStart(compact) receipt is expected"},
            "prompt": {"submitted": None,
                       "reason": "--no-resume: the resume prompt was written to disk and NOT typed"},
        }
        next_step = ("--no-resume: files written and NOTHING launched or typed; paste the prompt "
                     "file when reopening, or run resume-read.sh <role> in a fresh session")
    else:
        receipts = {
            "launch": {"at": launched_at, "pid": process.pid, "log": str(log)},
            "restart": {"confirmed": None,
                        "reason": "the helper has not reported a SessionStart(compact) receipt; "
                                  "watch helper.log and this run's own pane"},
            "prompt": {"submitted": None,
                       "reason": "sent only after the helper observes the restart receipt"},
        }
        next_step = ("the helper waits for the pane to be idle, types /compact <guidance>, waits "
                     "for the receipt bound to the session id, then types the resume prompt; "
                     "watch the log")

    return {
        "schema": "agctl-compact/1",
        # THE THREE RECEIPTS ARE SEPARATE FACTS (A7, A8). This object is returned the moment the
        # helper is LAUNCHED, while the restart and the prompt are still in the future; one
        # `completed_at` beside a `next` sentence asked a reader to tell the three apart from the
        # prose. Each is now its own receipt with its own name, so "what has actually happened" is
        # read off a field and not inferred from a sentence.
        #
        # Note what "launched" can and cannot mean: Popen returned a pid, which proves the process
        # was STARTED, not that it reached a pane. `confirmed` is set only by the helper's own
        # receipt (the SessionStart(compact) marker bound to the session id), which this verb never
        # sees — so it is `None` here by construction, not by omission.
        "launched_at": launched_at,
        "receipts": receipts,
        # Kept for the existing readers and for the launch-time meaning they already give it.
        "completed_at": launched_at,
        "pane": facts,
        # WHICH `/compact` WAS TYPED (AGC-39): "bare" means nothing followed the command. A reader
        # must be able to tell that from the report rather than infer it from a missing field.
        "guidance_mode": guidance_mode,
        "elements": checks,
        # WHERE THE WRITE LANDED, AND WHY THAT DIRECTORY (CTL-164). A caller that named one
        # directory and had its files written to another used to be told nothing, so a successor
        # re-primed from a handover nobody wrote. Naming both halves makes the resolution readable
        # instead of inferable, exactly as `ctl persistence` already does with `base`/`base_source`.
        "write_base": str(write_base),
        "write_base_source": write_base_source,
        "caller_state_dir": str(state_dir),
        "handover": handover,
        "state": state_result,
        # THE FOLD, WHEN THE CALLER ASKED FOR ONE (CTL-175 item 4). `None` for a plain compaction,
        # which is a different call and must stay readable as one; on the `--self` path it carries
        # the rotation's before/after, what it kept and what it archived, and the backup path -- so
        # a successor sees the FOLD and the APPEND as the two separate writes they are.
        "fold": fold,
        # The decision file's dispositions (AGC-60): KEEP / FOLD-CANDIDATE / RETIRE per entry, with
        # the advisory cap as a measurement beside them. A successor's DECISIONS read is HEAD
        # truncated, so what leaves the file has to be chosen at the moment the session still knows
        # what retired — which is this one. `ctl decisions archive <ID>` performs the choice.
        "decision_dispositions": decision_report,
        # Decision entries archived by this run's optional === DECISIONS === payload section (one
        # per requested id, in request order); empty when the marker was absent.
        "decisions_archived": decisions_archived,
        # The read geometry (AGC-71): the caps a successor's read ACTUALLY applies, per file. The
        # summary names the files past their effective cap and the ones INSIDE their declared cap
        # but OUTSIDE the effective one - the silent-invisibility case `within_cap` used to certify
        # as fine. Nothing here refuses a write.
        "read_geometry": read_geometry_report,
        "helper": ({"script": str(helper), "pid": process.pid, "log": str(log),
                    "command": command} if process is not None else None),
        "no_resume": no_resume,
        "session_id": environment["COMPACT_RESUME_SESSION_ID"] or None,
        "operation_id": operation_id or None,
        "prepared_receipt": prepared_receipt_path,
        "next": next_step,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctl compact",
        description="The whole self-compaction path as one operation: preflight the pane, persist "
                    "handover + state + guidance + resume prompt, check them, and launch the "
                    "detached helper. Report every fact in one JSON object.",
    )
    # --pane is NOT required at the argparse level any more, and that is the whole point of the
    # --self gate (CTL-175 item 4). A required argument makes argparse refuse FIRST, with argparse's
    # own terse "the following arguments are required" -- so a session with no TMUX_PANE would learn
    # nothing about what to do next. The verb establishes the same precondition itself, AFTER every
    # caller-content refusal and BEFORE the first write, with a message that names the successor
    # path. The four UI markers that carried meaning with an empty pane are closed in compact().
    parser.add_argument("--pane", default="", metavar="%N",
                        help=("the Claude Code pane this session runs in (TMUX_PANE, or --self to "
                              "read it from the environment). REQUIRED in practice: with no pane "
                              "this verb refuses (exit 3) and points at ctl state rotate + "
                              "resume-read.sh, which need no pane. NOT required with --no-resume"))
    parser.add_argument("--state-dir", required=True, metavar="DIR",
                        help="the controller state directory holding the files below")
    parser.add_argument("--handoff", default="HANDOFF.md", metavar="NAME",
                        help="handoff file within the state dir (default HANDOFF.md)")
    parser.add_argument("--state", default="STATE.md", metavar="NAME",
                        help="state file within the state dir (default STATE.md)")
    parser.add_argument("--archive", default="STATE-archive.md", metavar="NAME",
                        help="rotation target within the state dir (default STATE-archive.md)")
    parser.add_argument("--guidance", required=True, metavar="NAME",
                        help="compaction guidance file to write, within the state dir")
    parser.add_argument("--prompt", required=True, metavar="NAME",
                        help="resume prompt file to write, within the state dir")
    parser.add_argument("--log", default="compact-launch.log", metavar="NAME",
                        help="helper log file, within the state dir (default compact-launch.log)")
    parser.add_argument("--spec", metavar="PATH",
                        help="ONE payload document carrying all four elements, section-delimited "
                             "(=== HANDOVER === / === GUIDANCE === / === PROMPT === / "
                             "=== STATE ===, plus OPTIONAL === DECISIONS === listing decision ids "
                             "to archive, one per line); '-' reads STDIN. This is the ONLY form "
                             "that is atomic against auto-compaction, so it is the form to use")
    parser.add_argument("--handover-block", metavar="PATH",
                        help="a file holding the '## RESUME HERE #N' block to prepend "
                             "(four-file form; refused together with --spec). WRITE IT "
                             "FORWARD-ORIENTED: the cap is a TARGET (a block over it is served by "
                             "RESUME_READ_BLOCK_EXTRA=1, never refused), and the block is immutable "
                             "once written, so spend the bytes on (1) the NEXT ACTION imperative and "
                             "exact, (2) a READ ORDER naming which file answers which question, "
                             "(3) every in-flight job/lane/worktree with its identifier and the "
                             "file or verb that checks it, (4) DO-NOT lines with their reason. A "
                             "block naming only what happened is a history, not a handover")
    parser.add_argument("--guidance-text", metavar="PATH",
                        help="a file whose text becomes the /compact guidance; OPTIONAL -- absent "
                             "or empty means a BARE `/compact`, which is the normal path (AGC-39). "
                             "The four-file form; refused together with --spec")
    parser.add_argument("--prompt-text", metavar="PATH",
                        help="a file whose text becomes the resume prompt "
                             "(four-file form; refused together with --spec)")
    parser.add_argument("--state-text", metavar="PATH",
                        help="a file whose text becomes the new STATE section "
                             "(four-file form; refused together with --spec)")
    parser.add_argument("--topic", dest="role", default="", metavar="NAME",
                        help="the topic whose READ will print these files (default: derived - a "
                             "session-index row naming this directory, the state root itself as "
                             "main, else the directory's own name; the receipt names the source). "
                             "It decides the EFFECTIVE caps: main prints seven slices, a topic "
                             "nine plus DECISIONS.md when it exists")
    parser.add_argument("--session-id", default="", metavar="UUID",
                        help="expected compaction receipt session id (default: CLAUDE_CODE_SESSION_ID)")
    parser.add_argument("--operation-id", default="", metavar="ID",
                        help="caller-chosen operation id recorded in the receipt (and in the Pi "
                             "prepared-operation receipt); a Pi controller's agent_end compaction "
                             "consumes only an operation whose receipt matches it")
    parser.add_argument("--defaults", default=str(SCRIPT_DIR / ".env.controller"), metavar="PATH",
                        help="the committed controller defaults the read caps come from")
    # ── CTL-175 item 4: the self-compaction GATE ──────────────────────────────────────────────
    # `--self` is not a second verb: it is this one, told that the caller is the session being
    # compacted and that the FOLD comes first. Without `--self` nothing below changes.
    parser.add_argument("--self", action="store_true", dest="self_mode",
                        help=("self-compaction: VALIDATE the payload first, then ROTATE the state, "
                              "keeping only --keep, then persist the new section and compact. Reads "
                              "--pane from TMUX_PANE. With no pane it REFUSES AUDIBLY (exit 3) after "
                              "the rotation, naming the successor path -- it never does half and "
                              "reports success; a BAD payload refuses BEFORE the fold, leaving "
                              "STATE/HANDOFF byte-identical"))
    parser.add_argument("--keep", action="append", default=[], metavar="SELECTOR",
                        help=("(--self only) a STATE section that SURVIVES the fold verbatim, and is "
                              "never rotated out by the append half either (CTL-182); "
                              "repeatable, at least one required. Everything else is archived. The "
                              "verb never chooses what stays"))
    parser.add_argument("--first", action="append", default=[], metavar="SELECTOR",
                        help="(--self only) hoist a kept section to the top of the rotated STATE")
    parser.add_argument("--no-resume", action="store_true", dest="no_resume",
                        help=("save WITHOUT resuming: run the same fold (with --self), validation "
                              "and writes (HANDOFF block, STATE section, guidance/prompt files, "
                              "optional DECISIONS archive, receipt) but launch NO helper, type NO "
                              "/compact and send NO resume prompt. Needs no --pane (the pane gate "
                              "and preflight are skipped); the receipt has launch: null and "
                              "no_resume: true. Later resume: paste the prompt file or run "
                              "resume-read.sh <role> in a fresh session"))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    global read_caps_cache, read_geometry_cache
    try:
        read_caps_cache = read_caps(Path(args.defaults))
        read_geometry_cache = read_geometry_config(Path(args.defaults))
        result = compact(args)
    except Refusal as error:
        print(f"ctl compact: {error}", file=sys.stderr)
        return error.exit_code
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
