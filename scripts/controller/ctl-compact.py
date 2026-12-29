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
import hashlib
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import types
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent

# AGC-84: the persistence FACTS (path geometry, the sessions/index.tsv writer, the topic marker and
# binding, handoff numbering, the STATE front-matter) live ONCE in the agctl package's shared
# module. This file keeps its public names as aliases so every sibling that loads it by path still
# finds them, and one `Refusal` class identity (`ctl_compact.Refusal is persistence.Refusal`).
# Loaded by PATH as `agctl.controller.persistence` (registered before exec, like every by-path
# load here): importing the `agctl.controller` package would also import handles/lifecycle and
# every package dependency, which a controller script must not need (stdlib only).
def _load_persistence():
    source = SCRIPT_DIR.parents[1] / "agctl/src"
    path = source / "agctl/controller/persistence.py"
    name = "agctl.controller.persistence"
    # The package's `__init__` is EMPTY (the real `agctl.controller.__init__` imports handles and
    # lifecycle): registering it here makes the by-path load first-class without importing them.
    package = sys.modules.setdefault("agctl.controller", types.ModuleType("agctl.controller"))
    package.__path__ = [str(path.parent)]
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"ctl compact: cannot load {path} (the shared persistence module)")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


_persist = _load_persistence()

RESUME_BLOCK_RE = _persist.RESUME_BLOCK_RE
SECTION_RE = _persist.SECTION_RE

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
STATE_SEQ_RE = _persist.STATE_SEQ_RE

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

# CTL-243 (2026-12-29): THE COMPACT WRITE PATH STRIPS EVERY POINTER WORDING, NOT ONLY ITS OWN.
#
# `ROTATION_POINTER_RE` above is kept as the compact-only contract pattern the B1 witness pins
# (test_the_rotation_pointer_STRIP_never_spans_the_title) -- it deliberately matches only COMPACT's
# wording. But a live STATE can carry BOTH wordings: `ctl compact --self` runs `ctl state rotate`
# as its fold, and that verb writes `by ctl state rotate at ... (the live file keeps the sections
# the controller named)`. Stripping only the compact wording leaves the rotate pointers stacked, so
# the strip must cover both. This is the SAME pattern `ctl-state-rotate.py` uses (`PREAMBLE_POINTER_RE`
# is imported from HERE by that module, one definition so the two verbs cannot drift).
#
# One anchored line, `re.MULTILINE`, NO `re.DOTALL` (the B1 trap: `.*?` across lines ate the title
# and the Role: paragraph between two pointers). The stamp field is `[^\n]*?`, so it also matches
# the frozen `PLAN_STAMP` placeholder. The trailing blank line is ACCEPTED, not demanded, so a
# revision of the writer's wording cannot silently make the strip inert.
PREAMBLE_POINTER_RE = re.compile(
    r"^# Sections above this line were rotated to [^\n]*? by ctl (?:state rotate|compact) at "
    r"[^\n]*? \(exact text, in order; the live file (?:keeps the sections the controller named"
    r"|is capped at \d+ B)\)\.(?:\r?\n\r?\n|\r?\n)?",
    re.MULTILINE,
)


def _strip_preamble_pointers(preamble: str) -> tuple[str, list[str]]:
    """Strip EVERY rotation-pointer line from a preamble; return (stripped, pointer lines in order).

    `pointer lines` are the exact matched lines (no trailing newline), first occurrence first.
    Looping rather than one `subn` because a file already damaged by the stacking bug carries many
    pointers (interleaved wordings included) and each must go, while text BETWEEN them -- the file
    title and the `Role:` authority paragraph (B1, CTL-225) -- survives verbatim.
    """
    pointer_lines: list[str] = []
    while True:
        match = PREAMBLE_POINTER_RE.search(preamble)
        if match is None:
            return preamble, pointer_lines
        pointer_lines.append(match.group(0).rstrip("\r\n"))
        preamble = preamble[:match.start()] + preamble[match.end():]


def _collapse_preamble_pointers(preamble: str) -> str:
    """Drop every rotation-pointer line AFTER the first, keeping the first VERBATIM and in place.

    Used by the compact APPEND when no rotation fires (CTL-243): the preamble must not carry a
    stacked pointer block forward, but a file that has ONE pointer (or none) is left byte-for-byte
    as it was -- the first pointer names the archive the live file already points at, so keeping it
    verbatim is the canonical content (its stamp and archive name are not re-invented).
    """
    seen = False
    parts: list[str] = []
    cursor = 0
    for match in PREAMBLE_POINTER_RE.finditer(preamble):
        parts.append(preamble[cursor:match.start()])
        if not seen:
            seen = True
            parts.append(match.group(0))
        cursor = match.end()
    parts.append(preamble[cursor:])
    return "".join(parts)


Refusal = _persist.Refusal
state_front_matter = _persist.state_front_matter
highest_state_seq = _persist.highest_state_seq
stamp_state_seq = _persist.stamp_state_seq
FRONT_MATTER_HEADER_RE = _persist.FRONT_MATTER_HEADER_RE
FRONT_MATTER_CLOSE_RE = _persist.FRONT_MATTER_CLOSE_RE
FRONT_MATTER_KEY_RE = _persist.FRONT_MATTER_KEY_RE
FRONT_MATTER_TERMINATOR = _persist.FRONT_MATTER_TERMINATOR
FRONT_MATTER_LIMIT = _persist.FRONT_MATTER_LIMIT
STATE_ORDER_VALUES = _persist.STATE_ORDER_VALUES
STATE_LAYOUT_VALUES = _persist.STATE_LAYOUT_VALUES
STATE_ORDER_VALUES_TEXT = _persist.STATE_ORDER_VALUES_TEXT
FRONT_MATTER_SAMPLE_COLUMN = _persist.FRONT_MATTER_SAMPLE_COLUMN
front_matter_header = _persist.front_matter_header
_front_matter_key_line = _persist._front_matter_key_line
render_state_front_matter = _persist.render_state_front_matter
render_decisions_front_matter = _persist.render_decisions_front_matter
parse_front_matter = _persist.parse_front_matter
body_without_front_matter = _persist.body_without_front_matter
compose_with_front_matter = _persist.compose_with_front_matter
state_heading_seqs = _persist.state_heading_seqs
seq_monotonic_violations = _persist.seq_monotonic_violations
refuse_mixed_seqs = _persist.refuse_mixed_seqs
infer_state_order = _persist.infer_state_order
state_seq_for_write = _persist.state_seq_for_write
state_front_matter_for_result = _persist.state_front_matter_for_result
section_seq_list = _persist.section_seq_list
newest_section_start = _persist.newest_section_start


def compaction_helper() -> Path:
    """The helper this run launches. A SEAM, not a constant: a caller (and a witness) can point it
    at another path, so "the helper is missing" is testable without moving `SCRIPT_DIR` -- which the
    decisions module and every other helper lookup also read from, and which a test must leave
    alone. Nothing in production sets the variable; the default is the shipped file.
    """
    override = os.environ.get("COMPACT_HELPER_PATH", "")
    return Path(override) if override else SCRIPT_DIR / "h-claude-compact.sh"


now_utc = _persist.now_utc
STATE_ROOT_NAME = _persist.STATE_ROOT_NAME
ROLE_NAME_RE = _persist.ROLE_NAME_RE
SESSION_FILES = _persist.SESSION_FILES
state_root = _persist.state_root
session_dirs = _persist.session_dirs
derive_role = _persist.derive_role
role_base = _persist.role_base
compact_write_base = _persist.compact_write_base
plan_file_for = _persist.plan_file_for
_registered_row_dir = _persist._registered_row_dir
_index_rows = _persist._index_rows
_prior_bases_from_rows = _persist._prior_bases_from_rows
_prior_snapshot = _persist._prior_snapshot
register_session = _persist.register_session
_owns = _persist._owns
handoff_base = _persist.handoff_base
registered_rows = _persist.registered_rows


handover_block_at = _persist.handover_block_at
newest_handoff_block = _persist.newest_handoff_block
already_applied_message = _persist.already_applied_message
enumerated_numbers = _persist.enumerated_numbers
contiguity_gaps = _persist.contiguity_gaps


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


write_atomic = _persist.write_atomic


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
        preamble, _old_pointers = _strip_preamble_pointers(preamble)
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
    if rotated == 0:
        # CTL-243: the append path NEVER rotated, so the preamble was carried verbatim including
        # EVERY stacked rotation-pointer line (both wordings) -- `ctl compact --self` passes
        # rotate=False, so this is the path it ALWAYS takes. Strip the stack down to the ONE pointer
        # that names the archive the live file already points at (kept verbatim, in place, never
        # re-stamped); a clean file with 0 or 1 pointer is unchanged by this.
        first_section = SECTION_RE.search(merged_body)
        if first_section is not None:
            body_preamble = _collapse_preamble_pointers(merged_body[:first_section.start()])
            merged = compose_with_front_matter(new_block,
                                               body_preamble + merged_body[first_section.start():])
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


# A heading DECLARES a decision when the decision word is the heading's NAME near its start
# (after an optional ordinal `2.` and an optional date/time stamp), or opens a parenthetical
# qualifier: `## Decisions (binding)`, `## BINDING deployment rule`, `## 2. MY DECISIONS — ...`,
# `## 0. Read this first (binding)`, `## Boundary (DECIDED, U1 accepted)`. The previous pattern
# `^#{2,4}\s*(?:.*\b)?(...)` matched the word ANYWHERE on the line, so a long boundary heading
# that merely MENTIONS it in prose (`## 2026-12-29T05:23Z — #146 boundary: ... (rotate refused:
# #130 declares a binding decision)`) counted as a decision section — measured 2026-12-29 (HA-48):
# 7 of 9 live harness-audit sections warned and `ctl state rotate` could not drop any of them.
DECISION_HEADING = re.compile(
    r"^#{2,4}[ \t]+(?:[0-9]+[a-z]?[.)]?[ \t]+)?"
    r"(?:(?:[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?(?:Z)?)?"
    r"|[0-9]{1,2}:[0-9]{2}Z?)[ \t]*[—–\-:|~]?[ \t]*)?"
    r"(?:[^ \t\n—–]+[ \t]+){0,4}"
    r"(?<![\w-])(DECIDED|DECISION|DECISIONS|BINDING)\b"
    r"|^#{2,4}[ \t]+[^\n]*?\([ \t]*(DECIDED|DECISION|DECISIONS|BINDING)\b",
    re.I | re.MULTILINE,
)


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


def _compact_legacy(args: argparse.Namespace) -> dict[str, Any]:
    state_dir = Path(args.state_dir).expanduser()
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

    # STEP 7B/7E: the operation id is derived from the payload it will write, through the ONE
    # derivation both executors use (--operation-id, else per-boundary random-hex-<session>-<digest>).
    # Reading the payload first is what makes a second compaction in the same session a fresh
    # operation while a retry of the same payload still replays.
    operation_id = _executor_operation_id(
        args, _executor_session_id(args),
        _canonical_payload_text(block, guidance_text, prompt_text, section_text, decisions_body))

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
            "pointers_collapsed": int(plan.get("pointers_collapsed", 0)),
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
        # The legacy flow has no per-operation receipt and never replays: same shape key as the
        # compaction executor's receipt (Step 7E) so a caller reads one field on either path.
        "replayed": False,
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
        # STEP 7B: the legacy flow writes the handover/state/guidance/prompt files (and, under
        # --no-resume, the prepared receipt); it writes NO per-operation receipt, so the report
        # names the landed steps of the publication that DID happen.
        "landed_steps": ["handover", "state"]
                        + (["decisions_archive"] if decisions_archived else [])
                        + (["guidance"] if guidance_mode == "typed" else [])
                        + ["prompt"],
    }




# ── STEP 7B: the shared agctl.controller.compaction EXECUTOR ─────────────────────────────────
# Review row 7 (retire legacy sources by cohort): `ctl compact` EXECUTES THROUGH the shared
# operation (one operation id, one per-session receipt, the refusal matrix, DEC-017 recovery and
# save-only) while keeping this verb's reader-facing `agctl-compact/1` contract. Rollback is the
# env gate AGCTL_COMPACT_EXECUTOR (`legacy` = the inline flow `_compact_legacy`; `compaction` =
# this path; unset defaults to `compaction`; any other value refuses exit 2).

LEGACY_EXECUTOR = "legacy"
COMPACTION_EXECUTOR = "compaction"
EXECUTOR_ENV = "AGCTL_COMPACT_EXECUTOR"


def compact_executor(default: str = COMPACTION_EXECUTOR) -> str:
    """Which executor runs this call: the rollback switch and a test seam. A typo REFUSES."""

    raw = os.environ.get(EXECUTOR_ENV, "").strip()
    chosen = raw or default
    if chosen not in (LEGACY_EXECUTOR, COMPACTION_EXECUTOR):
        raise Refusal(
            f"{EXECUTOR_ENV} must be {LEGACY_EXECUTOR!r} or {COMPACTION_EXECUTOR!r} (got {chosen!r}); "
            "unset = compaction (the shared agctl.controller.compaction operation); 'legacy' = the "
            "former inline flow"
        )
    return chosen


def _compaction_module() -> Any:
    """`agctl/src` beside this kit, loaded as a package; None when this checkout has no agctl."""

    source = SCRIPT_DIR.parents[1] / "agctl" / "src"
    if not (source / "agctl" / "controller" / "compaction.py").is_file():
        return None
    text = str(source)
    if text not in sys.path:
        sys.path.insert(0, text)
    try:
        from agctl.controller import compaction as shared_compaction
    except Exception as error:
        raise Refusal(f"cannot import agctl.controller.compaction from {source}: {error}") from error
    return shared_compaction


def _executor_spawn(argv: list[str], env: dict[str, str], timeout: int = 0) -> int:
    """The detached launch seam: THIS module's `subprocess` (a test shim stays confined here)."""

    process = subprocess.Popen(
        argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True, env=env,
    )
    return int(process.pid)


def _executor_operation_id(args: argparse.Namespace, session_id: str,
                           canonical_payload: str) -> str:
    """The ONE operation id: caller --operation-id, else deterministic
    random-hex-<session>-<payload digest>.

    PER BOUNDARY, NOT PER SESSION: the digest of the canonical payload text the operation will
    write makes a retry of the SAME boundary (same payload, no --operation-id) hit the same id and
    replay, while the NEXT block (a different payload) gets a fresh id and runs as a new
    operation. A per-session-only id replayed the first run's receipt forever for the second
    compaction.

    `canonical_payload` is the `_canonical_payload_text()` form (identical on both executors for
    the same elements), never the raw file text, so an extra trailing newline in a `--spec` file
    does not change the id.
    """

    given = (getattr(args, "operation_id", "") or "").strip()
    if given:
        return given
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", session_id or "no-session") or "no-session"
    digest = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()[:12]
    return f"random-hex-{sid}-{digest}"


def _executor_session_id(args: argparse.Namespace) -> str:
    """The session id the shared operation binds: --session-id or the harness/session env."""

    return (getattr(args, "session_id", "") or os.environ.get("COMPACT_RESUME_SESSION_ID", "")
            or os.environ.get("CLAUDE_CODE_SESSION_ID", "")
            or os.environ.get("CTL_SESSION_ID", ""))


def _canonical_payload_text(block: str, guidance_text: str, prompt_text: str,
                            section_text: str, decisions_body: str | None = None) -> str:
    """THE canonical text one compaction payload is identified by (the default operation id hashes
    it). Both executors build it from the SAME elements, so an identical payload hashes identically
    whatever form it arrived in, and the NEXT block's payload hashes differently."""

    sections = [("HANDOVER", block), ("GUIDANCE", guidance_text),
                ("PROMPT", prompt_text), ("STATE", section_text)]
    if decisions_body is not None:
        sections.append(("DECISIONS", decisions_body))
    parts = []
    for name, body in sections:
        parts.append(f"=== {name} ===")
        parts.append(body.rstrip("\n"))
    return "\n".join(parts) + "\n"


def _canonical_payload_from_text(text: str) -> str:
    """The `_canonical_payload_text()` form of a raw `=== SECTION ===` payload text: parse it and
    rebuild the canonical form, so the default operation id is the same whatever the raw newline
    shape of the spec file was. A parse refusal is the same exit-2 Refusal `plan()` would raise."""

    sections = parse_spec(text)
    return _canonical_payload_text(
        sections["HANDOVER"], sections["GUIDANCE"], sections["PROMPT"], sections["STATE"],
        sections.get("DECISIONS"))


def _executor_payload(args: argparse.Namespace, state_dir: Path,
                      handover_path: str | None) -> tuple[str, str | None]:
    """(payload text, spec source) exactly as `--spec` or the four-file form hands it over."""

    separate = (args.handover_block, args.guidance_text, args.prompt_text, args.state_text)
    if args.spec:
        if any(given is not None for given in separate):
            raise Refusal(
                "--spec cannot be combined with --handover-block/--guidance-text/--prompt-text/"
                "--state-text; the payload is the ONLY authority for those four elements, and two "
                "authorities for one element is how one of them silently wins"
            )
        if args.spec == "-":
            return sys.stdin.read(), "<stdin>"
        try:
            return Path(args.spec).read_text(encoding="utf-8"), args.spec
        except OSError as error:
            raise Refusal(f"cannot read --spec {args.spec}: {error}") from error
    if any(given is None for given in (args.handover_block, args.prompt_text, args.state_text)):
        raise Refusal(
            "give --spec PATH|- (one payload carrying every element), or ALL THREE of "
            "--handover-block/--prompt-text/--state-text (--guidance-text is OPTIONAL: omit it for "
            "a bare `/compact`); a partial call cannot produce a complete handover"
        )
    if handover_path is None:
        raise Refusal("missing: --handover-block")
    block = Path(handover_path).read_text(encoding="utf-8")
    guidance_text = read_optional_element_text(args.guidance_text)
    prompt_text = read_element_text(args.prompt_text)
    section_text = read_element_text(args.state_text)
    sections = [("HANDOVER", block), ("GUIDANCE", guidance_text),
                ("PROMPT", prompt_text), ("STATE", section_text)]
    parts = []
    for name, body in sections:
        parts.append(f"=== {name} ===")
        parts.append(body.rstrip("\n") if name != "HANDOVER" else body.rstrip("\n"))
    return "\n".join(parts) + "\n", None


def _executor_self_fold(args: argparse.Namespace, state: Path, archive: Path,
                        write_role: str) -> dict[str, Any] | None:
    """The `--self` FOLD before publication: validate-before-fold is the caller's guarantee."""

    if not getattr(args, "self_mode", False):
        return None
    if not args.keep:
        raise Refusal(
            "--self needs at least one --keep selector: the fold keeps exactly what the "
            "controller names and archives the rest. This verb never chooses what leaves "
            "(ctl state rotate refuses an empty --keep for the same reason)"
        )
    rotate = rotate_module()
    try:
        preview = rotate.plan_state_rotate(state, list(args.keep), list(args.first),
                                           read_caps_cache["state"], archive)
        if preview["no_op"]:
            plan = preview
        else:
            plan = rotate.rotate_state(state, list(args.keep), list(args.first),
                                       read_caps_cache["state"], preview["plan_id"],
                                       archive_path=archive)
    except (Refusal, rotate.Refusal) as error:
        raise Refusal(f"--self fold refused: {error}") from error
    return {
        "already_folded": bool(plan["no_op"]),
        "planned_sections": plan["kept"],
        "rotated_sections": plan["rotated"],
        "pointers_collapsed": int(plan.get("pointers_collapsed", 0)),
        "before": plan["before"],
        "after": plan["after"],
        "over": plan["over"],
        "archive_bytes": len(plan["archive_text"].encode()),
        "backup": str(plan["backup_path"]),
        "pointer": "the live file now carries the rotation pointer line naming the archive",
    }


def _compact_with_operation(args: argparse.Namespace, state_dir: Path) -> dict[str, Any]:
    """The `compaction` executor: ONE `agctl.controller.compaction.compact()` and its
    `agctl-compact/1` reader-facing receipt rebuilt from THAT result."""

    module = _compaction_module()
    if module is None:
        return _compact_legacy(args)
    handover_block = Path(args.handover_block) if args.handover_block else None
    for required in (state_dir, handover_block):
        if required is not None and not required.exists():
            raise Refusal(f"missing: {required}")
    if not os.access(state_dir, os.W_OK):
        raise Refusal(f"the state directory is not writable: {state_dir}")
    write_role, _write_role_source = ((args.role, "--topic") if args.role
                                      else derive_role(state_dir))
    write_base, write_base_source = compact_write_base(state_dir, write_role)
    if not os.access(write_base, os.W_OK):
        raise Refusal(f"the directory holding this role's files is not writable: {write_base}")
    if write_base.resolve() != state_dir.resolve():
        print(
            f"ctl compact: this role's files are the READER's, so they land in {write_base} "
            f"({write_base_source}), NOT in --state-dir {state_dir} -- the reader "
            f"(resume-read.sh) opens the {write_base_source} copy, and writing the other one would "
            "leave a successor reading a handover nobody wrote (CTL-164)",
            file=sys.stderr,
        )
    if write_role:
        handoff_dir, handoff_source = handoff_base(state_dir, write_role)
        if handoff_dir.resolve() != write_base.resolve():
            print(
                f"ctl compact: this role's HANDOVER lands in {handoff_dir} ({handoff_source}), "
                f"NOT in its STATE base {write_base} -- the reader (resume-read.sh:handoff_base) "
                "serves the HANDOFF.md-gated directory, which differs from the STATE.md-gated one "
                "for a role whose session row holds a handoff but no state (CTL-215)",
                file=sys.stderr,
            )
    if not args.pane:
        args.pane = os.environ.get("TMUX_PANE", "")
    no_resume = bool(getattr(args, "no_resume", False))
    self_mode = bool(getattr(args, "self_mode", False))
    payload_text, spec_source = _executor_payload(args, state_dir,
                                                  str(handover_block) if handover_block else None)
    operation_id = _executor_operation_id(args, _executor_session_id(args),
                                          _canonical_payload_from_text(payload_text))
    if self_mode and not args.keep:
        # decided before any write: a fold with nothing kept is never chosen here
        raise Refusal(
            "--self needs at least one --keep selector: the fold keeps exactly what the "
            "controller names and archives the rest. This verb never chooses what leaves "
            "(ctl state rotate refuses an empty --keep for the same reason)"
        )
    session_id = _executor_session_id(args)
    defaults = Path(args.defaults) if getattr(args, "defaults", "") else None
    shared_ctl = sys.modules.get(SHARED_MODULE_NAME, sys.modules[__name__])
    names = {"handoff": args.handoff, "state": args.state, "archive": args.archive,
             "guidance": args.guidance, "prompt": args.prompt, "log": args.log}
    try:
        # 1. VALIDATE BEFORE FOLD: a bad payload/target/decisions plan refuses before a byte.
        module.plan(shared_ctl, state_dir, payload_text, operation_id=operation_id,
                    role=getattr(args, "role", ""), session_id=session_id or None,
                    names=names, ctl_defaults=defaults, rotate=not self_mode)
    except module.CompactionError as error:
        raise Refusal(str(error)) from None
    helper = compaction_helper()
    if not no_resume and not helper.is_file():
        raise Refusal(f"the compaction helper is missing: {helper}; nothing was written")
    targets = resolve_write_targets(
        write_base, names,
        bases=({"handoff": handoff_base(state_dir, write_role)[0]}
               if write_role and handoff_base(state_dir, write_role)[0].resolve()
               != write_base.resolve() else None),
    )
    fold = _executor_self_fold(args, targets["state"], targets["archive"], write_role)
    facts: dict[str, Any] | None = None
    if not no_resume:
        if not args.pane:
            raise Refusal(no_pane_message(fold), exit_code=3)
        facts = preflight(args.pane)
    try:
        result = module.compact(
            shared_ctl, state_dir, payload_text, operation_id=operation_id, harness="claude",
            pane=args.pane, role=getattr(args, "role", ""), session_id=session_id or None,
            save_only=no_resume, names=names, ctl_defaults=defaults, helper=helper,
            detached=not no_resume, spawn=_executor_spawn, rotate=not self_mode,
            payload_source=spec_source,
            handover_path=None if spec_source is not None else str(handover_block),
            fold=fold,
        )
    except module.CompactionError as error:
        raise Refusal(str(error)) from None
    native = result.get("native") or {}
    if native.get("launch_error") is not None and native.get("launched_pid") is None:
        raise Refusal(f"cannot launch {helper}: {native.get('launch_error')}; the files are "
                      "written and are the recovery", exit_code=4)
    receipt_path = Path(result["receipt_path"])
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    launched_pid = native.get("launched_pid")
    replayed = bool(result.get("replayed"))
    if replayed:
        # A REPLAY IS NOT A NEW LAUNCH: the old receipt's own clock, never now_utc(), and the pid
        # is the one recorded by the run that actually launched the helper. A save-only replay
        # (no pid recorded) launched nothing, so its `launched_at` stays None.
        launched_at = ((receipt.get("completed_at") or receipt.get("started_at"))
                       if launched_pid is not None else None)
    else:
        launched_at = now_utc() if launched_pid is not None else None
    log_path = targets["log"]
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
    elif replayed:
        receipts = {
            "launch": {"at": launched_at, "pid": launched_pid, "log": str(log_path)},
            "restart": {"confirmed": None,
                        "reason": "this operation id already ran; nothing was re-applied and no "
                                  "second helper was launched"},
            "prompt": {"submitted": None,
                       "reason": "this operation id already ran; nothing was re-applied"},
        }
        next_step = ("this operation id already ran (same session and payload); nothing was "
                     "re-applied and no second helper was launched -- watch the original log, or "
                     "write the NEXT handover block with different content to start a new operation")
    else:
        receipts = {
            "launch": {"at": launched_at, "pid": launched_pid, "log": str(log_path)},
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
        "launched_at": launched_at,
        "receipts": receipts,
        "completed_at": launched_at,
        # Whether this call REPLAYED a prior operation id instead of applying anything; a caller
        # can tell a fresh operation from a replay without inferring it from native.kind.
        "replayed": replayed,
        "pane": facts,
        "guidance_mode": receipt["guidance_mode"],
        "elements": result.get("elements", {}),
        "write_base": result["write_base"],
        "write_base_source": result.get("write_base_source", write_base_source),
        "caller_state_dir": str(state_dir),
        "handover": receipt.get("handover"),
        "state": receipt.get("state"),
        "fold": result.get("fold"),
        "decision_dispositions": result.get("decision_dispositions", {}),
        "decisions_archived": result.get("decisions_archived", []),
        "read_geometry": result.get("read_geometry", {}),
        "helper": ({"script": str(helper), "pid": launched_pid, "log": str(log_path),
                    "command": native.get("argv", [])} if launched_pid is not None else None),
        "no_resume": no_resume,
        "session_id": session_id or None,
        "operation_id": operation_id,
        "prepared_receipt": result.get("prepared_receipt"),
        "next": next_step,
        "operation": {"schema": result.get("schema"), "landed_steps": result.get("landed_steps"),
                      "receipt_path": str(receipt_path), "native": native},
    }


def compact(args: argparse.Namespace) -> dict[str, Any]:
    """Dispatch to the gate-selected executor (compaction default; legacy rollback)."""

    if compact_executor() == LEGACY_EXECUTOR:
        return _compact_legacy(args)
    return _compact_with_operation(args, Path(args.state_dir).expanduser())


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
