#!/usr/bin/env python3
"""Controller context hooks: pressure notes, readback building, recovery notes.

Usage: ctx-hooks.py <statusline|post-tool-use|pre-tool-use|pre-compact|session-start|stop|tmux-guard> [options]
       ctx-hooks.py plan-path <role> [--state-dir DIR]   (the ONE plan-path derivation; also
       a subcommand because resume-read.sh and the forced-yield hook must agree on it, AGC-43)

Reads the harness hook JSON from stdin and NEVER raises: a hook failure must
not disturb the session (every error path logs one line, prints nothing that
could block a turn, and exits 0). A hard 20 s cap guards the readback build, so
a slow extract can never hold a compaction.

Subcommands (the Claude Code hook events they serve). The mode words of the
retired untracked `.controller-state/hooks/ctx.py` are kept, so re-pointing
`.claude/settings.local.json` is a path change, plus one new PreToolUse entry:

  statusline     status line text: local time and the context fill.
  post-tool-use  the pressure ladder: a note every 50k estimated tokens from
                 100k on, delivered as PostToolUse `additionalContext`: a free
                 marker (fill, growth since the last marker, calls left to the
                 forced yield) plus the wording of the session's ROLE:
                   controller below 200k: persist at the next semantic boundary
                     and CONTINUE;
                   controller 200k (INFORM) and 250k (URGE): reach a voluntary
                     stop for compaction at the next semantic boundary: write
                     the handover (controller-handover skill) and hand it to
                     `ctl compact --self --keep ... --spec -` as ONE call (its
                     payload carries the handover, the STATE section, the
                     guidance and the resume prompt; `--no-resume` saves
                     without resuming), because auto-compaction can fire
                     between two tool calls; 250k says it more urgently;
                   controller from 300k (FORCE): see pre-tool-use; every tool
                     call prints how many grace calls are left;
                   agent (an Agent-tool subagent or a spawned session) from its
                     soft threshold (CTX_SOFT_AGENT, 200k): at the next
                     semantic boundary finish or return PARTIAL with a handoff
                     report; below it, the marker only.
                 A controller past 200k whose HANDOFF.md is older than 15
                 minutes also gets a stale-state warning.
                 AGC-52: on the SAME event, a batched ESTATE DIGEST (the
                 `agctl estate --digest` collector: the header plus the four
                 "needs a look" trigger rows, each naming its evidence file).
                 The collector's result is cached in
                 `<state>/hooks/estate-<session>-<who>.json` and refreshed at
                 most once per `estate_batch_seconds` bucket (the slice IS the
                 batch); the FIRST successful collection is a silent baseline and
                 only a CHANGED digest is emitted, so silence means "nothing
                 changed since the baseline". A collector that cannot deliver
                 prints `ESTATE FAILED: ...` once per distinct failure. The
                 pressure note and the digest may both fire, bounded to this
                 hook's one cap.
  pre-tool-use   the forced yield (controller kind only; never in a subagent):
                 from FORCE_AT (300k) the first FORCE_GRACE tool calls pass
                 (context.controller.force_grace_calls, today 15);
                 after that every call is DENIED (PreToolUse permissionDecision
                 deny) with the instruction to write the handover, hand it to
                 `ctl compact --self --keep ... --spec -` (or launch
                 compact-resume.sh detached on the session's own pane where the
                 verb cannot run) and end
                 the turn. ALLOW-LIST (always passes, not counted):
                   Write/Edit/MultiEdit of a file under the state directory, of
                   the role's OWN plan file (plan_path: `<state>/<role>/plan.yaml`,
                   main's `<state>/../plan.yaml` -- main's plan is NOT writable by a
                   project role, which is the AGC-43 single-writer rule), or under
                   the hook input's `scratchpad_dir`;
                   Read of a path under the state directory, of ANY plan file
                   (reading another controller's plan is not writing it), or of
                   the hook's own `scripts/controller/` -- the harness refuses an
                   Edit of a file this conversation did not Read, and
                   resume-read.sh prints HANDOFF.md through a Bash call, which
                   registers no Read (review H1);
                   the `Skill` tool for `controller-handover` or `controller-self-compact`;
                   a Bash call that is ONLY this checkout's `ctl compact` (the
                   atomic verb: its `--spec -` payload arrives as a QUOTED
                   heredoc, whose body is data and is NOT scanned for chain
                   operators) or ONE launch of compact-resume.sh or
                   clear-resume.sh (optional `setsid`/`nohup`/`bash` prefix,
                   redirects and one trailing `&`; any `;` `|` `&&` backtick `$(`
                   or newline, any other `&`, and any script path other than the
                   hook's own resolved one refuse the match).
                 Everything else is denied until the fill is below FORCE_AT again.
                 Unreadable fill or state: fail open (nothing is denied).
                 Every deny above (and the tmux guard's) also records ONE
                 content-free `blocked-call` line -- the tool and a bounded reason,
                 never the call's arguments -- which the estate digest reports. The
                 hook NEVER auto-approves a denied call (AGC-52 decision section 2.5).
                 Independently of the fill, an instruction-independent guard refuses
                 tmux commands that would reach the cockpit's default server: `tmux
                 kill-server`, a bare `tmux kill-session`, and any `tmux` command
                 carrying TMUX_TMPDIR (which does NOT override an inherited TMUX).
                 An explicit `-L`/`-S` socket or `lab.sh run -- ...` passes;
                 `env -u TMUX` alone does NOT: without -L/-S tmux falls back to
                 the default socket, which is this cockpit's server.
  tmux-guard     the SAME policy for a harness that calls it as a tool (pi-ctl's
                 bash `tool_call`): reads {"command": "..."} on stdin and prints
                 {"block": bool, "reason": "..."}; never fails (fail open).
  pre-compact    builds the readback into `<state dir>/readback-<session_id>-N.md`
                 (state in `<state dir>/hooks/readback-state-<session_id>.json`:
                 every session has its own files and `--since` marker), DROPS this
                 session's force-<sid>-*.json (the grace count of the fill band that
                 is ending; session-start drops them too, so the reset does not
                 depend on which hook fires), prunes (the newest 3 readbacks per
                 session stay; pressure, force and
                 readback-state files untouched for 14 days go) and prints a note
                 for the SUMMARISER: keep the session's goal and the in-flight
                 list, the age of HANDOFF.md, and the merges to origin/main since
                 it was written. A subagent, or a session with CTX_HOOK_ROLE=agent,
                 builds nothing unless a session kind is named explicitly.
  session-start  after a compaction (`source` compact), a resume or a fresh
                 startup: the role rule with the ONE first command
                 (`scripts/controller/resume-read.sh <role>`), the main
                 controller's handover list TAKEN FROM the newest `RESUME HERE`
                 block of HANDOFF.md (its FIRST ACTION and READ FIRST lines),
                 THIS session's readback path and size when its own last build
                 succeeded, otherwise the failure and the exact manual command.
                 A top-level compact source also atomically writes a
                 session/timestamp/nonce receipt to
                 `$CONTROLLER_HOME/compact-receipts/$TMUX_PANE.json` (default
                 `$HOME/controller/compact-receipts/`); compact-resume uses it
                 to confirm that the session completed compaction.
  stop           a user-visible scrollback marker (time and context fill). For a
                 top-level controller at fill >= force_tokens it is also the
                 mechanical backstop (auto-compaction is disabled): it prints
                 {"decision":"block","reason": ...} naming the ONE `ctl compact
                 --self ... --spec -` call, UNLESS the input carries
                 stop_hook_active true or this session already blocked in the
                 same fill band (once-per-band marker under <state>/hooks/), so
                 it cannot loop; otherwise the plain systemMessage. Fail open.

Thresholds are NOT stated here: the typed controller configuration's `context.controller.*`
keys are the ONE owner (inform/urge/force/grace/agent-soft/arm/step), and the CTX_INFORM_AT,
CTX_URGE_AT, CTX_FORCE_AT, CTX_FORCE_GRACE and CTX_SOFT_AGENT environment
variables override it per session. A missing or invalid policy key refuses the
hook instead of inventing a number.

Configuration (flags or environment; nothing is hard-coded):

  --state-dir / CTX_STATE_DIR      controller state directory. Default: the
                                   nearest `.controller-state` directory at or
                                   above the hook input's `cwd` (so a `cd` into
                                   a worktree keeps the controller's state), else
                                   the `.controller-state` of the repo holding
                                   this script, else none (nothing is written).
                                   Never a fixed checkout path.
  --extract / CTX_EXTRACT_CMD      the extract command. Default:
                                   `nyxloom-harness` resolved on PATH.
  --budget-tokens / CTX_READBACK_BUDGET_TOKENS
                                   30000 (the controller profile).
  --tail-prose-tokens / CTX_READBACK_TAIL_PROSE_TOKENS
                                   10000. This and the two goal options below
                                   exist only on a newer nyxloom-harness: they
                                   are passed ONLY when `extract --help` of the
                                   INSTALLED tool lists them (never a version
                                   number), and a probe that cannot run, times
                                   out or exits non-zero passes none of them,
                                   because the command without them works on
                                   both versions. What was left out is recorded
                                   as `dropped` in the readback log record and
                                   in the session's readback state; the stored,
                                   printed and by-hand command shows what was
                                   really used. `--preset`, `--budget-tokens`,
                                   `--since`, `--no-color` and every
                                   `--redact-pattern` are always passed.
  --goal-file / CTX_READBACK_GOAL_FILE
                                   pin the readback's goal anchor from this file.
  --session-kind / CTX_SESSION_KIND
                                   controller | spawned. Default: a hook fired
                                   inside an Agent-tool subagent (`agent_id` in
                                   the input) is spawned, the main session is
                                   the controller. CTX_HOOK_ROLE=agent|controller
                                   is the same override under the live hook's
                                   name (the flag and CTX_SESSION_KIND win). A
                                   pre-compact fired inside a subagent (and no
                                   explicit kind) builds nothing. An interactive
                                   top-level session that is NOT a controller
                                   (a reviewer, a per-tool session the operator
                                   opens in the same checkout) must export
                                   CTX_HOOK_ROLE=agent with the swapped settings;
                                   otherwise it is forced at FORCE_AT like any
                                   controller (review L3).
  --repo-root / CTX_REPO_ROOT      the checkout `git log` runs in for the
                                   "merges since" list. Default: the state
                                   directory's parent.
  --handoff-file / CTX_HANDOFF_FILE
                                   the controller's handover file. Default:
                                   `<state dir>/HANDOFF.md`.
  --goal-prompt / CTX_READBACK_GOAL_PROMPT
                                   add the session's first prompt as the goal
                                   anchor. Implied by session kind `spawned`;
                                   a controller (anchor: plan.yaml) never gets it
                                   unless asked. --goal-file wins over it.
                                   Dropped, like the tail, when the installed
                                   extract does not list the option.
  --redact-pattern / CTX_READBACK_REDACT_PATTERNS
                                   regex forwarded to the extract as
                                   `--redact-pattern` (flag: repeatable; env: one
                                   per line). Matching paragraphs are replaced in
                                   the whole readback. A pattern can be a secret,
                                   so the hook shows `<REGEX>` in every command it
                                   logs, stores or prints; when patterns are
                                   configured it also withholds the extract's
                                   error text from its records and rewrites the
                                   readback's `[redacted paragraph -- matched`
                                   lines to `[redacted paragraph]`. An invalid
                                   one makes the extract refuse, so the build
                                   fails closed.
  --timeout / CTX_READBACK_TIMEOUT 15 seconds (capped at 20). ONE budget for the
                                   whole build: the `extract --help` probe gets
                                   at most 5 s of it, the extract what is left;
                                   nothing left is the existing
                                   `timeout after ...` failure. The SessionStart
                                   probe is bounded the same way.
  --log / CTX_HOOK_LOG             default `<state dir>/hooks/hook-log.jsonl`
                                   (the per-session pressure files live there too).
  CTX_MAIN_CONTROLLER              the main controller's session name in the
                                   session-start role rule (vbpub-main-controller).

The controller points its own settings at this file; the repository ships the
script and the docs, never a controller's settings.local.json or state files.
"""

from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

# The ladder's numbers are NOT literals here: the typed controller configuration
# (`controller.defaults.toml` shipped with agctl, one host override ~/.config/agctl/controller.toml
# or explicit AGCTL_CONTROLLER_TOML, caller env overriding both) is the ONE owner, read through
# `agctl.controller_config.snapshot` exactly as the other converted consumers read it. These
# module constants are DERIVATIONS of that snapshot, not defaults: a missing or invalid value
# refuses the hook instead of silently choosing a number.
_AGCTL_SRC = Path(__file__).resolve().parents[3] / "agctl/src"
_SNAPSHOT_CACHE: dict[str, object] = {}
_MODULES_CACHE: dict[str, object] = {}


def _agctl_modules():
    """(context_policy, orientation) of the agctl package, or (None, None).

    The thin adapter feed is GUARDED: a deployed `bin/hooks/ctx-hooks.py` has no
    `agctl/src` beside it (the host's installed wheel may be absent too), so an
    ImportError must leave the legacy wording below intact and never stop the hook
    loading (`--help`, a staged mutant, the deployed tree)."""
    cached = _MODULES_CACHE.get("mods")
    if cached is None:
        try:
            source = Path(os.environ["AGCTL_SRC"]) if os.environ.get("AGCTL_SRC") else _AGCTL_SRC
            if (source / "agctl/controller/orientation.py").is_file() and str(source) not in sys.path:
                sys.path.insert(0, str(source))
            from agctl.controller import context_policy, orientation
            cached = (context_policy, orientation)
        except Exception:  # noqa: BLE001 - absence of agctl is the legacy fallback
            cached = (None, None)
        _MODULES_CACHE["mods"] = cached
    return cached


def _policy_engine(limits: tuple[int, int, int, int]):
    """A PolicyEngine whose controller block is `limits` (the CTX_* overrides
    `controller_limits()` already applied), or None when agctl is not importable."""
    context_policy, _orientation = _agctl_modules()
    if context_policy is None:
        return None
    try:
        policy = context_policy.legacy_policy(_controller_snapshot())
        inform, urge, force, grace = limits
        policy = {
            **policy,
            "controller": {
                **policy["controller"],
                "inform_tokens": inform,
                "urge_tokens": urge,
                "force_tokens": force,
                "force_grace_calls": grace,
            },
        }
        return context_policy.PolicyEngine(policy)
    except Exception:  # noqa: BLE001 - a broken feed falls back to the legacy grammar
        return None


def controller_policy_decision(fill: int, limits: tuple[int, int, int, int]):
    """The shared engine's decision for a controller observation at `fill` under
    `limits`, or None when agctl is not importable (the deployed tree, a mutant
    tree). The engine is stateless here: the caller keeps the on-disk grace count."""
    engine = _policy_engine(limits)
    if engine is None:
        return None
    try:
        return engine.decision(
            "claude-hook",
            {
                "session_id": "ctx-hooks",
                "seq": 0,
                "kind": "request_usage",
                "fill": fill,
                "ladder": "controller",
            },
        )
    except Exception:  # noqa: BLE001 - an invalid feed keeps the legacy comparison
        return None

# The snapshot's flattened names -> the schema keys of controller.toml.
_CONTROLLER_TOML = {
    "inform_tokens": "context.controller.inform_tokens",
    "urge_tokens": "context.controller.urge_tokens",
    "force_tokens": "context.controller.force_tokens",
    "force_grace_calls": "context.controller.force_grace_calls",
    "compact_at_tokens": "context.controller.compact_at_tokens",
    "note_every_calls": "context.controller.note_every_calls",
    "compact_hint_percent": "context.controller.compact_hint_percent",
    "arm_tokens": "context.controller.arm_tokens",
    "agent_soft_tokens": "context.controller.agent_soft_tokens",
    "estate_batch_seconds": "context.controller.estate_batch_seconds",
    "pressure_step_tokens": "context.controller.pressure_step_tokens",
    "note_step_tokens": "context.controller.note_step_tokens",
    "compaction_readback_requirement": "context.controller.compaction_readback_requirement",
    "readback_budget_tokens": "readback.budget_tokens",
    "readback_tail_prose_tokens": "readback.tail_prose_tokens",
}


def _controller_snapshot():
    """The typed controller snapshot (agctl.controller_config; stdlib-only)."""
    if "snap" not in _SNAPSHOT_CACHE:
        source = Path(os.environ["AGCTL_SRC"]) if os.environ.get("AGCTL_SRC") else _AGCTL_SRC
        if (source / "agctl/controller_config.py").is_file() and str(source) not in sys.path:
            sys.path.insert(0, str(source))
        try:
            from agctl import controller_config
            _SNAPSHOT_CACHE["snap"] = controller_config.snapshot(warn=lambda _message: None)
        except Exception as error:  # noqa: BLE001 - ConfigError / import failure are the refusal
            raise SystemExit(f"ctx-hooks: cannot read the controller configuration: {error}")
    return _SNAPSHOT_CACHE["snap"]


def _controller_raw(key: str):
    dotted = _CONTROLLER_TOML.get(key)
    if dotted is None:
        raise SystemExit(f"ctx-hooks: unknown controller configuration key {key!r}")
    snap = _controller_snapshot()
    try:
        return snap.value(dotted)
    except KeyError:
        return None


def _controller_value(key: str) -> int:
    value = _controller_raw(key)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise SystemExit(f"ctx-hooks: controller.{key} must be a positive integer (got {value!r})")
    return value


def _controller_text(key: str) -> str:
    """A controller-policy STRING, read from the same snapshot as every threshold here (CTL-224).

    The compaction readback requirement is the ONE thing both harnesses must say IDENTICALLY
    (goal clause i: whatever a claude session is given, a pi session must be given, and the
    reverse). It lives in controller.defaults.toml (`context.controller.compaction_readback_requirement`)
    and this function reads it, exactly as `_controller_value` reads the numeric keys.

    REFUSES on absence, like its numeric sibling. A missing key must not fall back to a stale
    literal in this file -- that fallback is the drift the shared file exists to prevent, and it
    is silent. A key that is present but empty or non-string is refused for the same reason.
    """
    value = _controller_raw(key)
    if not isinstance(value, str) or not value.strip():
        raise SystemExit(
            f"ctx-hooks: controller.{key} must be a non-empty string "
            "(the compaction readback requirement the harnesses share)"
        )
    return value


COMPACTION_READBACK_REQUIREMENT = _controller_text("compaction_readback_requirement")


STEP = _controller_value("pressure_step_tokens")      # the ladder's cadence
ARM_AT = _controller_value("arm_tokens")           # first note from this fill on
INFORM_AT = _controller_value("inform_tokens")     # controller: reach a voluntary stop for compaction
URGE_AT = _controller_value("urge_tokens")         # the same reminder, stronger urge
FORCE_AT = _controller_value("force_tokens")       # forced yield afterwards
FORCE_GRACE = _controller_value("force_grace_calls")  # tool calls that still pass once FORCE_AT is reached
AGENT_SOFT_DEFAULT = _controller_value("agent_soft_tokens")
KEEP_READBACKS = 3     # newest readbacks kept per session
PRUNE_DAYS = 14        # pressure/force/readback-state files untouched this long are removed
STALE_FROM = _controller_value("inform_tokens")  # the fill where the ladder first says "plan a stop"
STALE_MIN = 15         # minutes after which HANDOFF.md counts as stale
HARD_TIMEOUT = 20.0    # a compaction must never wait longer than this
# `ctx-hooks extract`'s budgets are DERIVATIONS of the typed controller configuration
# block, like every other token threshold here: this hook is invoked by Claude Code
# directly and never loads `.env.controller`, so a key there would be dead config.
# They used to be Python literals while `docs/CONFIGURATION.md` called them host
# settings -- the defect the policy block's own `_owner` note forbids.
READBACK_BUDGET_TOKENS = _controller_value("readback_budget_tokens")
READBACK_TAIL_PROSE_TOKENS = _controller_value("readback_tail_prose_tokens")
READBACK_TIMEOUT_SECONDS = 15.0
PROBE_TIMEOUT = 5.0    # the `extract --help` probe's share of the ONE build timeout
# Options only a NEWER nyxloom-harness knows. The installed 0.13.0 lists none of
# them and refuses an unknown option with exit 2, so they are passed ONLY when
# `extract --help` names them (a version string records what the tool was; the
# help text records what it does). Order matters: it is the pass order and the
# order of the `dropped` list.
NEWER_OPTIONS = ("--tail-prose-tokens", "--goal-file", "--goal-prompt")
READ_ORDER_LIMIT = 10_000  # the REAL hook stdout/additionalContext cap, per the comment below and
#                           the harness's documented 10,000-char limit. It was 9_000 with this same
#                           comment beside it: 1,000 characters of handover/digest text surrendered for
#                           nothing (CTL-154's separate defect). The test asserts a note sized between
#                           the two is NOT cut, so the boundary is the cap, not the literal.
# AGC-52: the estate digest delivered on the SAME PostToolUse path. The collector argv is the
# caller's (or a derived `agctl estate --digest`), and the batch bucket is a controller-block
# integer -- the one owner -- whose caller override is CTX_ESTATE_BATCH_SECONDS, so no script
# carries a second literal for it.
ESTATE_CMD_ENV = "CTX_ESTATE_CMD"
ESTATE_BATCH_ENV = "CTX_ESTATE_BATCH_SECONDS"
ESTATE_BATCH_SECONDS = _controller_value("estate_batch_seconds")
ESTATE_TIMEOUT = 20.0  # the collector's whole wall clock: a hook call must never hang on it
BLOCKED_EVENT = "blocked-call"  # the closed value agctl/src/agctl/estate.py's digest reads
REASON_LIMIT = 160      # one bounded reason line: a path or a message, never the call's arguments
NOTE_TRUNCATED = "\n~ [truncated at the hook cap]"
HANDOFF_TAIL_BYTES = 400_000  # the newest handover block is read from the file's tail
TAIL_BYTES = 400_000   # the transcript tail the fill and the compact_boundary are read from
ACTIVE_LOG: Path | None = None  # the resolved log, so main() can log an unexpected crash

# Printed after the handover-derived read order. Nothing here names a plan item
# or a file of the controller: the READ FIRST list of the handover does that.
REALITY_CHECK = (
    "Then check reality before acting (git log and worktrees of your scope, running jobs without a .done marker, "
    "your runs' .done files, host campaigns, ListAgents), re-arm ONE Monitor, continue, and write your state file "
    "at the next boundary."
)

MANUAL = (
    "BUILD IT BY HAND (the automatic build did not produce a readback):\n"
    "  {command} > {state}/readback-{sid}-N.md"
)

RESUME_RE = re.compile(r"^## RESUME HERE #\d+", re.MULTILINE)
# CTL-169: the NUMBER of a block heading, so the selection above can take the highest rather than
# the last. Narrow on purpose: only the digits are captured, the rest of the heading is untouched.
RESUME_BLOCK_RE = re.compile(r"^## RESUME HERE #(\d+)")
# A line that starts a new labelled section of a handover block ("AFTER A RESTART ...:").
SECTION_RE = re.compile(r"^(?:[A-Z][A-Z0-9 ()/,'-]{2,}:|\(#\d+|## )")
# CTL-189: the END of a handover block, mirrored in `resume-read.sh:block_end` (ONE rule, two
# consumers -- the CTL-188 class). A bare `## ` is NOT an end: `## FIRST ACTION` and `## READ
# FIRST` are the two labels a handover must carry, and a controller writing them as section
# headings (the documented shape) had a real 4,308 B block read as 295 B. A block ends at the
# next `## RESUME HERE #N` or at the next LEVEL-1 `# ` heading (the `ctl compact` archive
# marker line that closes `ciu`'s block).
BLOCK_END_RE = re.compile(r"^(?:## RESUME HERE #\d+|# )", re.MULTILINE)
# …and the PLAIN-style end set, which keeps the pre-CTL-189 rule verbatim (`## ` included):
# the style is read from the BLOCK (see `block_style_divider` below), never from a list of
# headings, so a controller's own section names never have to be known here.
BLOCK_END_PLAIN_RE = re.compile(r"^(?:# |## )", re.MULTILINE)
# The two labels the block contract REQUIRES, and what a controller writes when it states them
# as section headings instead of bare lines. `read_order` must see BOTH shapes: a block served
# in the documented style carries plain lines, one written with dividers carries `## FIRST
# ACTION`, and neither may silently lose the read order.
LABEL_RE = re.compile(r"^(?:#+\s*)?(?:FIRST ACTION|READ FIRST)\b")
# The same two labels AS HEADINGS -- the signal that a block is written in the DIVIDER style.
LABEL_HEADING_RE = re.compile(r"^## +(?:FIRST ACTION|READ FIRST)\b", re.MULTILINE)
# Where the READ FIRST list begins, in either style.
READ_FIRST_RE = re.compile(r"^(?:#+\s*)?READ FIRST\b")


def block_is_divider(block: str) -> bool:
    """A block's STYLE, read from its own text (mirrored in `resume-read.sh:block_end`).

    The signal is the BLOCK CONTRACT's two mandatory labels -- `FIRST ACTION` and `READ FIRST`,
    which this hook itself parses. Written AS HEADINGS they identify the divider style, in which
    every `## …` is block CONTENT and only the next RESUME block or a LEVEL-1 `# ` ends it. As
    bare `FIRST ACTION:` / `READ FIRST:` lines (the controller-handover template's own shape) the
    block is PLAIN and the next `## …` is a sibling section that ends it.

    Anchoring on the contract's labels rather than on a list of a writer's section names is
    deliberate: `## STATE`, `## IN FLIGHT` and friends are the WRITER's vocabulary and would
    drift out of any list kept here.
    """
    return LABEL_HEADING_RE.search(block) is not None
# The readback marker the extract cuts the next build at. TWO shapes, because nyxloom writes
# both and a hook that knows one silently records none:
#   * `[readback marker: <m>]` -- the layout preset's footer line (session_extract/layout.py:452);
#   * `<!-- nyxloom-extract: format=… marker=<m> … -->` -- the render/lossless footer
#     (session_extract/render.py:315), which is what `--preset readback` emits TODAY.
# Measured defect 2026-12-14: only the first shape was matched, so every readback recorded
# `marker: None`, SessionStart printed "marker unknown", and no build was ever passed `--since`
# -- each compaction re-extracted the whole session instead of the delta. The `<!-- -->` form
# must be tried first: it is the live one.
MARKER_RE = re.compile(
    r"^(?:<!-- nyxloom-extract: format=\S+ marker=(?P<footer>[^\s>]+)|"
    r"\[readback marker: (?P<bracket>[^\]]*)\])"
    r"[^\n]*$",
    re.MULTILINE,
)


def marker_from(text: str) -> str | None:
    """The cut marker a readback document carries, or None. See MARKER_RE for the two shapes."""
    for match in MARKER_RE.finditer(text):
        value = (match.group("footer") or match.group("bracket") or "").strip()
        if value and not value.startswith("none"):
            return value
    return None


# nyxloom 0.13.0 writes `[redacted paragraph -- matched --redact-pattern '<the
# pattern>']` (session_extract/mangle.py), and an invalid pattern is echoed in its
# error text (cli.py). A pattern can itself be a secret, so with patterns
# configured the hook neither copies extract text into its records nor stores that
# placeholder line: it cuts the line back to the bare placeholder.
PLACEHOLDER_RE = re.compile(r"\[redacted paragraph -- matched.*", re.MULTILINE)
WITHHELD = "detail withheld: redaction patterns are configured"

MAIN_CONTROLLER_DEFAULT = "vbpub-main-controller"

# The role rule printed in front of the read order: every top-level session of the
# repo compacts on its own, and only the main controller reads the handover list
# that follows. The ONE first command is resume-read.sh <role>; the files it prints
# are named too (they are what the older hand-edited live text listed), in case the
# script is missing in the checkout.
#
# THE PATHS ARE NOT ENUMERATED HERE ANY MORE (HA-09 / the operator's bar: "the agctl /
# controller scripts skill should be used to do anything needed / derived dynamically. the
# user should not need to know how to call scripts, all in the skill"). This paragraph used
# to list every slice by path, and every one of those paths became a lie the moment the
# reader changed: CTL-167 made a role's OWN `PRIME.md` win over `PROGRAM-*/PRIME-<topic>.md`,
# and the enumeration kept telling every role to read the shared programme file as "the
# rules" -- the same drift class as CTL-171. The reader already prints each slice under a
# header with its size and cap, so the SKILL is told to run it and READ THE HEADERS; a
# restated list is the thing that goes stale. `resume-read.sh <role>` stays named as the
# fallback for a harness with no skill installed, which is why the command is still spelled
# out rather than only described.
ROLE_RULE = (
    "Find your role from your session name (/rename, --name) or from your own last messages. Your FIRST COMMAND is ONE "
    "tool call, which prints exactly your slices (each under a header with its size and cap):\n"
    " MAIN CONTROLLER ({main}): `{rr} main` -- PRIME-main-controller.md (your rules), your plan, the newest "
    "'RESUME HERE #N' block of {state}/main/HANDOFF.md + its (#N) update lines, the last 3 sections of "
    "{state}/main/DECISIONS-FROZEN-ARCHIVE.md (frozen), git log -8 origin/main and the worktree count.\n"
    " SUB-CONTROLLER vbpub-<topic>: `{rr} <topic>` -- (1) {state}/<topic>/STATE.md (your living state), plus "
    "{state}/<topic>/HANDOFF.md's newest RESUME block when that file HAS one -- the file decides, so there is no "
    "list of which topics keep a handover; (2) your plan; (3) your DECISIONS.md when you have one; (4) your "
    "PRIME.md when you have one (A ROLE'S OWN PRIME.md WINS and {state}/PROGRAM-*/PRIME-<topic>.md is only the "
    "fallback); (5) {state}/handovers/vbpub-<topic>-successor.md if newer than STATE.md.\n"
    " INVOKE THE `controller-onboarding` SKILL and let IT drive: it derives your role and reads these slices in one "
    "call, and the skill is kept correct when the reader changes while this greeting is not. The command above is "
    "the FALLBACK, named so a harness without the skill still has a first read. **Read the headers the reader "
    "prints** -- they name the slice, its size and its cap; trust them over any list, including this one.\n"
    # HARNESS PARITY, the PROSE LEG (CTL-201, operator 2026-12-24: "a pi session must be given identically, and
    # the reverse"). pi's start block names the last-session prose verb `ctl resume-prose <role>`; claude's
    # SessionStart named it NOWHERE (it lived only inside the onboarding skill TEXT, which a harness without
    # skills never runs). So a claude controller resumed without its last session's own words while a pi
    # controller got them -- the SAME contract, different by harness. This names it here, the START, for BOTH.
    " THEN run `{ctl} resume-prose <role>` for the last session's OWN WORDS (operator turns, interview answers, "
    "compaction summaries) -- supplementary to the slices, never a replacement: the STATE files win, and where "
    "prose and state DISAGREE that disagreement is the finding to report. If it REFUSES for a role with no "
    "recorded session id, SKIP the leg and continue from the files -- never guess an id.\n"
    # CTL-163 item 2 (the overseer fiction): this used to say "Your main controller is {main}
    # (SendMessage)" to EVERY session, stating a chain of command to a role that has been DEAD
    # since 2026-11-24 (measured: the only two sessions ever titled vbpub-main-controller last
    # wrote on that date, and there is no main/STATE.md). A `main` is "a controller like every
    # other, just having different tasks" (operator 2026-12-23) -- merge coordination is a DUTY
    # in its PRIME, not an authority every project controller must message. The list below is
    # STILL not theirs (that was AGC-41's measured misdirection), so the ownership half stays;
    # only the invented chain of command goes.
    "The handover list below is NOT yours, and no controller is your superior to report to. A\n"
    " `main`, when one exists, is a controller like every other with different TASKS (merge\n"
    " coordination) -- message it as a peer if you need something from it, not as a boss.\n"
    " ANY OTHER SESSION (implementer/reviewer): your brief and your own run records; do not act as a controller and do "
    "not run it.\n"
    "If the command fails, read the files named by ITS OWN ERROR TEXT (they name what is missing) and run it again."
)

# The sentence every pressure note for a role carries (AGENTS.md "Context pressure ladder").
WEIGH = (
    "Weigh the REMAINING EFFORT (how many units are left, and whether they fit), what already lives in tools and files "
    "(commits, state files, logs, gate output) versus only in this conversation's prose, and how well the work would "
    "resume from a prose readback alone."
)


COMPACT_ONE_CALL = (
    "compact in ONE call: `scripts/controller/ctl compact --self --pane \"$TMUX_PANE\" "
    "--state-dir .controller-state/<topic> --topic <topic> --keep 'marker-prefix:## <heading>' "
    "--guidance compact-guidance.txt --prompt compact-prompt.txt --spec -`, with ONE payload on "
    "STDIN (`=== HANDOVER ===`, `=== GUIDANCE ===` (EMPTY is normal), `=== PROMPT ===`, "
    "`=== STATE ===`, optional `=== DECISIONS ===`) -- the verb validates the payload FIRST, then "
    "folds STATE keeping only --keep, writes and checks all four files and launches the helper "
    "itself; add `--no-resume` to save everything WITHOUT resuming (no pane needed, nothing "
    "launched). ONE call, because auto-compaction CAN fire between two tool calls and then "
    "NOTHING is written: the separate writes are the defect AGC-37 closed. "
    "`scripts/controller/compact-resume.sh` is only the FALLBACK, for a harness or a pane where "
    "`ctl compact` cannot run"
)


# ---------------------------------------------------------------- plumbing


def log(path: Path | None, record: dict) -> None:
    """One JSON object per event; a logging failure is itself never fatal."""
    if path is None:
        return
    try:
        record = dict(record)
        record["t"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    except Exception:
        pass


def write_compact_receipt(args: argparse.Namespace, hook: dict, log_path: Path | None) -> None:
    """Record a top-level compact SessionStart without making the hook fail."""
    pane = os.environ.get("TMUX_PANE", "")
    if (not re.fullmatch(r"%[0-9]+", pane) or hook.get("agent_id")
            or session_kind(args, hook) == "spawned"
            or (os.environ.get("CTX_HOOK_ROLE") or "").strip().lower() == "agent"):
        return
    directory = Path(os.environ.get("CONTROLLER_HOME") or (Path.home() / "controller")) / "compact-receipts"
    path = directory / f"{pane}.json"
    payload = {
        "session_id": str(hook.get("session_id") or ""),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "write_id": time.time_ns(),
    }
    temp_name = None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=f".{pane}.", suffix=".tmp", dir=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception as exc:
        log(log_path, {"ev": "compact-receipt", "error": str(exc)})
        if temp_name:
            try:
                Path(temp_name).unlink(missing_ok=True)
            except Exception:
                pass


def options(argv: list[str]) -> tuple[str, argparse.Namespace]:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", nargs="?", default="")
    # `plan-path <role>`: the ONE consumer-visible derivation, asked by the bash reader.
    parser.add_argument("role", nargs="?")
    parser.add_argument("--state-dir")
    parser.add_argument("--extract")
    parser.add_argument("--budget-tokens", type=int)
    parser.add_argument("--tail-prose-tokens", type=int)
    parser.add_argument("--goal-file")
    parser.add_argument("--session-kind")
    parser.add_argument("--goal-prompt", action="store_true")
    parser.add_argument("--redact-pattern", action="append", default=[])
    parser.add_argument("--timeout", type=float)
    parser.add_argument("--estate-cmd")
    parser.add_argument("--estate-now", type=float)
    parser.add_argument("--log")
    parser.add_argument("--repo-root")
    parser.add_argument("--handoff-file")
    args = parser.parse_args(argv)
    return args.mode, args


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def safe_id(value: object) -> str:
    """A session id usable in a file name."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(value or "x"))[:80] or "x"


def readback_re(session: str) -> "re.Pattern[str]":
    return re.compile(rf"^readback-{re.escape(session)}-(\d+)\.md$")


def readback_state_path(state: Path, session: str) -> Path:
    return state / "hooks" / f"readback-state-{session}.json"


def load_readback_state(state: Path, session: str) -> dict:
    """This session's readback state; a file written by the pre-22a hook (in the
    state directory root) is still read when the new location has none."""
    stored = read_state(readback_state_path(state, session))
    return stored or read_state(state / f"readback-state-{session}.json")


ROLE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*$")
# The names a MAIN session is addressed by: `main` (resume-read's distinguished role) and the
# controller name the hook prints for it (MAIN_CONTROLLER_DEFAULT). Both must resolve to main, or a
# pane carrying the long name would be denied main's own plan file at the forced yield.
PLAN_MAIN_NAMES = ("main", MAIN_CONTROLLER_DEFAULT)


def plan_path(state: Path, role: str) -> Path:
    """THE derived plan path, stated ONCE for both consumers.

    `resume-read.sh` (bash) asks this same function through the `plan-path` mode, so
    the reader that PRINTS a controller's plan and the forced-yield allow-list that
    decides which plan file it may WRITE cannot disagree about which file is the
    role's own -- that disagreement is the defect AGC-43 records (a project
    controller following the handover skill wrote main's plan).

    EVERY role -- including `main` -- keeps its plan beside its own STATE.md, at
    `<state>/<role>/plan.yaml`. `main` is not distinguished: the operator's rule (CTL-163)
    is that a `main` could exist but would be "a controller like every other, just having
    different tasks" -- no deviating persistence. Before this, `main`'s plan was the
    repository's `<state>/../plan.yaml`, an out-of-tree file no per-role migration ever
    moved; that branch is gone so read and write move together (the migration of the
    on-disk file is a separate, preserve-first step).
    """
    return state / role / "plan.yaml"


def register_session_dir(state: Path, role: str, session_dir: Path) -> None:
    """CTL-227: write/refresh this session's `sessions/index.tsv` row when a role session dir exists.

    The Claude launch path (`claude-window.sh:130-133`) UNsets `CLAUDE_CODE_SESSION_ID`, so the
    only place that knows BOTH the harness `session_id` and the role is the SessionStart hook's
    JSON. The row is the same `role<TAB><leaf>` every reader keys on; the WRITER, its ONE-ROW-PER-
    ROLE ordering and the seeding of the previous base STATE/HANDOFF live in ONE place --
    `ctl-compact.py:register_session()`, loaded by path exactly as ctl-session.py does. Only when
    the session dir is a DIRECT child of `<state>/sessions` and the role is a plain name; any
    trouble is logged and swallowed (fail-open: a hook must never fail a session).
    """
    if state is None or not ROLE_NAME_RE.fullmatch(role or ""):
        return
    session = (session_dir.name if session_dir is not None else "")
    if not session or not ROLE_NAME_RE.fullmatch(session):
        return
    try:
        sessions = state / "sessions"
        if not session_dir.is_dir() or session_dir.resolve().parent != sessions.resolve():
            return
    except OSError:
        return
    try:
        spec = importlib.util.spec_from_file_location("ctl_compact_helpers",
                                                      Path(__file__).resolve().parents[1] / "ctl-compact.py")
        module = sys.modules.get("ctl_compact_helpers")
        if module is None and spec is not None and spec.loader is not None:
            module = importlib.util.module_from_spec(spec)
            sys.modules["ctl_compact_helpers"] = module
            spec.loader.exec_module(module)
        if module is None:
            return
        result = module.register_session(state, role, session_dir)
        if not result.get("ok"):
            log(state / "hooks" / "ctx-hooks.log",
                {"ev": "session-index", "ok": False, "reason": result.get("reason")})
    except Exception:
        pass


def resolve_plan_role(hook: dict | None = None, state: Path | None = None) -> tuple[str, str]:
    """(<role>, <source>) for the plan derivation. Carriers, in the order they may decide:
    `CTX_TOPIC`, then a managed pane's `PI_CTL_NAME` (`vbpub-<topic>` alias), then the RECORDED
    TOPIC (`<state>/sessions/<session_id>/topic`). If none is present the answer is
    `("", "default")` -- NO TOPIC -- and never `main`.

    WHY ABSENT IS NOT MAIN (CTL-163, item 1; the half CTL-161 could only DETECT). It used to end
    with `return "main", "default"`, so every carrier-less pane silently BECAME the main
    controller and was handed main's frozen 2026-12-12 handover as its own. Measured three times in
    one morning in production. With CTL-163 step 2 main's handover moved into `<state>/main/`, so
    that guess no longer even reaches the file it used to; it would reach whatever `main` holds
    next, which is worse. An empty role is a ROLE the callers can see and refuse; a guessed `main`
    is a silent cross-role read.

    THE RECORDED ROLE is the durable carrier, and it is what actually covers this estate: measured
    2026-12-23, **6 of 6 live panes carry only `TMUX_PANE`** -- no `CTX_TOPIC`, no `PI_CTL_NAME` --
    because they were all started by hand, so CTL-127's "export the topic on every launch path" has
    no launch path to export on. `<session_id>/topic` is the record `ctl-session-dir.sh` already
    creates per session, and the hook JSON DOES carry `session_id` -- unlike the session NAME, which
    a hook cannot read. `ctl-session-dir.sh <topic>` therefore writes the record for a hand-started
    pane, and it survives the compactions that are exactly when the wrong file gets quoted.

    A CARRIER THAT DECIDED WINS OVER THE RECORD: an explicit `CTX_TOPIC` is a launcher stating a
    fact, and a stale record must not override it. A value that is not a plain topic name (a path,
    `..`) is SKIPPED, not repaired, for the same reason in every source: a malformed record must
    not name a plan outside the state tree.
    """
    # CTX_TOPIC is the controller-namespace carrier; PI_CTL_NAME is the managed-pane alias.
    for source in ("CTX_TOPIC", "PI_CTL_NAME"):
        name = (os.environ.get(source) or "").strip()
        if not name:
            continue
        if name in PLAN_MAIN_NAMES:
            return "main", source
        if source == "PI_CTL_NAME" and name.startswith("vbpub-"):
            name = name[len("vbpub-"):]
        if name and ROLE_NAME_RE.fullmatch(name):
            return name, source
    session = str((hook or {}).get("session_id") or "")
    if state is not None and session and ROLE_NAME_RE.fullmatch(session):
        try:
            recorded = (state / "sessions" / session / "topic").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            recorded = ""
        if recorded in PLAN_MAIN_NAMES:
            return "main", "session-record"
        if recorded and ROLE_NAME_RE.fullmatch(recorded):
            return recorded, "session-record"
    return "", "default"


def resolve_state_dir(args: argparse.Namespace, hook: dict) -> Path | None:
    """The state directory: flag, then environment, then the nearest
    `.controller-state` at or above the hook's cwd (a `cd` into a worktree must
    not move the controller's state), then the `.controller-state` of the repo that
    holds this script, else None (nothing is written anywhere)."""
    explicit = args.state_dir or os.environ.get("CTX_STATE_DIR")
    if explicit:
        return Path(explicit).expanduser()
    cwd = hook.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        base = Path(cwd).expanduser()
        for parent in (base, *base.parents):
            if (parent / ".controller-state").is_dir():
                return parent / ".controller-state"
    try:
        own = Path(__file__).resolve().parents[3] / ".controller-state"
        return own if own.is_dir() else None
    except Exception:
        return None


def resolve_repo_root(args: argparse.Namespace, state: Path | None) -> Path | None:
    explicit = args.repo_root or os.environ.get("CTX_REPO_ROOT")
    if explicit:
        return Path(explicit).expanduser()
    return None if state is None else state.parent


def registered_session_dirs(state: Path, role: str) -> list[Path]:
    """The session directories `sessions/index.tsv` REGISTERS for `role` (empty if none/unreadable).

    `index.tsv` is `role<TAB>dir`, dir relative under `sessions/` or absolute. This is the ONE
    reader of the ownership table: a registered dir belongs to its role by definition, which is
    what makes a launcher export of a foreign dir (pi exports `CTL_SESSION_DIR` on EVERY pane)
    unable to supply another role's material (the CTL-187 hazard, reopened as CTL-206).
    """
    registered: list[Path] = []
    try:
        lines = (state / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines()
    except OSError:
        return registered
    for line in lines:
        registered_role, sep, directory = line.partition("\t")
        if not sep or registered_role.strip() != role or not directory.strip():
            continue
        candidate = Path(directory.strip())
        if not candidate.is_absolute():
            candidate = state / "sessions" / directory.strip()
        registered.append(candidate)
    return registered


def dir_belongs_to_role(directory: Path, role: str, state: Path) -> bool:
    """TRUE iff `directory` IS one of `role`'s registered `sessions/index.tsv` rows -- OWNERSHIP BY
    REGISTRATION, never by a `<dir>/topic` marker and never by an export.

    The marker names a SESSION's recorded topic, and pi's `recordRoleForSession()` writes it into
    WHATEVER `CTL_SESSION_DIR` was exported. So a foreign or stale export gets THIS role's marker
    stamped into it at session start, and a marker-based check then trusts the very directory it
    must refuse (MEASURED 2026-12-25: the pi CTL-206 arm named the foreign dir until this marker
    branch was removed). `sessions/index.tsv` is the authoritative ownership table -- CTL-187's
    precedent, one dir belongs to a role only when the INDEX registers it -- so a launcher export
    is honoured only when it IS this role's own row. Any other dir never supplies this role's
    handover (CTL-206). Symlink aliases compare by `resolve()`.
    """
    try:
        target = directory.resolve()
    except OSError:
        target = directory
    for registered in registered_session_dirs(state, role):
        try:
            if registered.resolve() == target:
                return True
        except OSError:
            if registered == target:
                return True
    return False


def resolve_handoff(args: argparse.Namespace, state: Path | None, role: str | None = None) -> Path | None:
    """The handover file THIS session is entitled to read (AGC-41).

    Explicit wins. Otherwise, when `sessions/index.tsv` registers a directory for THIS role that
    HOLDS a `HANDOFF.md`, that directory's handover is returned (see below, CTL-200/205/206); the
    role's own `<state>/<role>/HANDOFF.md` is the FALLBACK when no registered dir holds one. (The
    older rule -- EVERY role, `main` included, reads `<state>/<role>/HANDOFF.md`) still describes
    that fallback. Before the `role == "main"` branch was removed, main's handover was the state ROOT
    `<state>/HANDOFF.md`; that was the OLD layout the per-role migration superseded, and
    CTL-163 removes it so a `main` is a controller like any other. Before THIS function
    existed at all, the hook returned MAIN's path for EVERY session, so a fresh project
    controller was handed the main controller's FIRST ACTION -- another project's gate
    work. Measured 2026-12-16 on a new `wp-aio` controller whose first instruction was
    "isolate the AGC-33 gate failure". That is active misdirection, not a doc gap.

    A role's path is returned whether or not the file exists: `read_order` then reports
    "no handover yet", which is the truth, instead of substituting another project's
    material. With the root branch gone there is no role-specific fallback to reach: an
    unconfigured session resolves through `resolve_plan_role()` like any other.

    NO ROLE MEANS NO HANDOVER (CTL-163): `resolve_plan_role()` returns `""` when no carrier
    exists, and `""` must NOT become `<state>//HANDOFF.md` (which realpaths to the STATE ROOT --
    the old main location, the exact silent substitution CTL-161 caught). None is returned, so
    `read_order` says "no handover yet" and the summariser note cites no file at all.

    SESSION-DIR FIRST WHEN ONE IS REGISTERED FOR THIS ROLE (harness parity, CTL-200, 2026-12-25).
    `ctl compact` WRITES the handover to the role's session directory when `sessions/index.tsv`
    registers one (`ctl-compact.py:session_dirs`, keyed by ROLE), `resume-read.sh`'s `session_dir()`
    READS it there first (keyed by ROLE, `awk '$1==r'`), and pi's `handoverPointer` now names it there
    first (also keyed by ROLE). THIS hook was the only resolver that used a DIFFERENT key: it gated on
    `candidate.name == session_id`, so a session whose id differed from the registered dir's name
    (a HARNESS SWITCH, the headline case for the operator's "resume with pi or claude regardless of
    what harness ran the last session") fell to `<state>/<role>/HANDOFF.md` -- a file nobody writes --
    and was told "NO HANDOVER YET" while its handover sat in the registered dir. The rule is now the
    SAME key the writer and reader use: by ROLE, not by session id. `CTL_SESSION_DIR` (a launcher
    export) is honoured only when it is the role's OWN registered index row (CTL-206 -- a foreign
    export must not supply another role's handover). There is no `session` argument: a session id is
    never how a role's handover is found (the role IS the key).
    """
    explicit = args.handoff_file or os.environ.get("CTX_HANDOFF_FILE")
    if explicit:
        return Path(explicit).expanduser()
    if state is None:
        return None
    role = role or resolve_plan_role()[0]
    if not role:
        return None
    # ONE HANDOVER RULE, KEYED BY ROLE (CTL-200). The registered session dir owns this role's
    # handover, and it is found by the ROLE row in `sessions/index.tsv` -- the SAME key the writer
    # (`ctl-compact.py:session_dirs`, `found[role]=...`) and the reader (`resume-read.sh:session_dir`,
    # `awk '$1==r'`) use. Do NOT gate it on `candidate.name == session_id`: that was the OUTLIER and
    # it FAILS THE GOAL'S "resumed on a different harness must lose nothing" CLAUSE (operator
    # 2026-12-24). A harness switch (or any resume on a new session id that is not the id the
    # registered directory happens to be named after) made `candidate.name == session` FALSE, so this
    # resolver fell to `<state>/<role>/HANDOFF.md` -- a file nobody writes for a migrated role -- and
    # the session was told "NO HANDOVER YET" while its handover sat in the registered dir. MEASURED
    # 2026-12-25: `resolve_handoff(role=assay, session=<a claude uuid>)` returned the absent
    # `<state>/assay/HANDOFF.md` although `sessions/<the registered dir>/HANDOFF.md` exists; the
    # recorded-id case returned the real file, so the SAME role+state resolved differently depending
    # on which harness ran the last session (CTL-200).
    #
    # ONE HANDOVER RULE, KEYED BY ROLE, WITH AN OWNERSHIP CHECK (CTL-200 + CTL-205 + CTL-206). A
    # directory owns THIS role's handover iff (a) it BELONGS to this role -- it IS one of the role's
    # registered `sessions/index.tsv` rows (NOT a `<dir>/topic` marker: pi stamps that into the exported
    # dir, so a marker check trusts a foreign export) -- AND (b) it HOLDS a HANDOFF.md. The
    # ownership check is what makes the launcher's export safe: pi exports `CTL_SESSION_DIR` on EVERY
    # pane, and the old code trusted it unconditionally, so a stale/misdirected export could supply
    # ANOTHER role's handover (CTL-206, the CTL-187 class). `RESUME_HANDOFF_DIR` stays an explicit,
    # UNCHECKED override -- a caller naming a file it wants read must not be second-guessed. `RESUME_SESSION_DIR`
    # is a view-only override and is checked like any export. Presence (is_file), NOT a RESUME-block
    # validity, selects the file -- so pi and claude agree even before the first block is written (CTL-207).
    explicit_hdir = os.environ.get("RESUME_HANDOFF_DIR")
    if explicit_hdir and (Path(explicit_hdir) / "HANDOFF.md").is_file():
        return Path(explicit_hdir) / "HANDOFF.md"
    candidates: list[Path] = []
    exported = os.environ.get("CTL_SESSION_DIR")
    if exported:
        candidates.append(Path(exported))
    view_dir = os.environ.get("RESUME_SESSION_DIR")
    if view_dir:
        candidates.append(Path(view_dir))
    candidates.extend(registered_session_dirs(state, role))
    for directory in candidates:
        if not (directory / "HANDOFF.md").is_file():
            continue
        if dir_belongs_to_role(directory, role, state):
            return directory / "HANDOFF.md"
    return state / role / "HANDOFF.md"


def resolve_extract(args: argparse.Namespace) -> list[str]:
    """The extract command: flag/env may name an executable or a command line."""
    raw = args.extract or os.environ.get("CTX_EXTRACT_CMD") or "nyxloom-harness"
    return raw.split()


def resolve_log(args: argparse.Namespace, state: Path | None) -> Path | None:
    raw = args.log or os.environ.get("CTX_HOOK_LOG")
    if raw:
        return Path(raw).expanduser()
    return None if state is None else state / "hooks" / "hook-log.jsonl"


def transcript_of(hook: dict) -> str:
    """The transcript this event concerns.

    Measured 2026-11-14 (live controller session): INSIDE A SUBAGENT
    `transcript_path` is the PARENT's transcript; the subagent's own file is
    `<parent dir>/<session_id>/subagents/agent-<agent_id>.jsonl`. Reading the
    parent's size as the subagent's caused a false "past 200k" note that made a
    subagent stop early, so the subagent's own file is used whenever it exists.
    """
    path = hook.get("transcript_path") or ""
    if not path or not isinstance(path, str):
        return ""
    agent_id = hook.get("agent_id")
    if agent_id:
        own = Path(path).parent / str(hook.get("session_id") or "") / "subagents" / (
            f"agent-{agent_id}.jsonl"
        )
        return str(own) if own.exists() else ""
    return str(path)


def last_assistant(path: str) -> tuple[int | None, str | None]:
    """(fill, model) of the last assistant message that carries usage, read from
    the transcript's tail; (None, None) when it cannot be read. The fill is the
    estimated context size: input + cache read + cache creation tokens
    (measured in E4).

    The backward scan stops at a `{"type":"system","subtype":"compact_boundary"}`
    record and returns None: after a compaction the tail still holds the
    PRE-compaction fill (the new assistant record is not flushed yet when the hooks
    run, measured 2026-11-24), and reading it as the current fill let a stale grace
    count deny the first post-compaction call (review M2). A `<synthetic>` record or
    one whose usage is all zero is not a context reading and is skipped (review L1)."""
    if not path:
        return None, None
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as handle:
            handle.seek(max(0, size - TAIL_BYTES))
            tail = handle.read().decode("utf-8", "replace").splitlines()
        for line in reversed(tail):
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if not isinstance(rec, dict):
                continue
            if rec.get("type") == "system" and rec.get("subtype") == "compact_boundary":
                return None, None
            if rec.get("type") != "assistant":
                continue
            message = rec.get("message") or {}
            if not isinstance(message, dict):
                continue
            usage = message.get("usage")
            if not isinstance(usage, dict):
                continue
            model = message.get("model")
            fill = (
                int(usage.get("input_tokens", 0) or 0)
                + int(usage.get("cache_read_input_tokens", 0) or 0)
                + int(usage.get("cache_creation_input_tokens", 0) or 0)
            )
            if fill <= 0 or (isinstance(model, str) and model.startswith("<synthetic")):
                continue
            return fill, (model if isinstance(model, str) and model else None)
    except Exception:
        return None, None
    return None, None


def ctx_size(path: str) -> int | None:
    """Estimated context fill of a transcript, or None."""
    return last_assistant(path)[0]


def soft_threshold() -> int:
    """The agent's soft threshold: CTX_SOFT_AGENT, default 200000."""
    value = env_int("CTX_SOFT_AGENT", AGENT_SOFT_DEFAULT)
    return value if value > 0 else AGENT_SOFT_DEFAULT


def controller_limits() -> tuple[int, int, int, int]:
    """(inform, urge, force, grace) of the controller policy, each from its
    CTX_* variable; a non-positive or non-numeric value keeps the default. The
    thresholds are kept in order (inform <= urge <= force), so a variable that
    inverts them cannot produce contradictory wording (review nit2)."""
    def positive(name: str, default: int) -> int:
        value = env_int(name, default)
        return value if value > 0 else default
    inform = positive("CTX_INFORM_AT", INFORM_AT)
    urge = max(inform, positive("CTX_URGE_AT", URGE_AT))
    force = max(urge, positive("CTX_FORCE_AT", FORCE_AT))
    return (inform, urge, force, max(0, env_int("CTX_FORCE_GRACE", FORCE_GRACE)))


def read_state(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def write_state(path: Path, payload: dict) -> None:
    """Write via a temporary sibling and a rename, so a reader never sees half
    a state file."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        pass


def bounded_line(value: object, limit: int) -> str:
    """One whitespace-collapsed line, cut to `limit` characters with a tail marker."""
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "~"


def bounded_note(text: str, limit: int = READ_ORDER_LIMIT) -> str:
    """Injected text cut to `limit` characters with a marked tail (never mid-line silence)."""
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(NOTE_TRUNCATED))].rstrip() + NOTE_TRUNCATED


def estate_command(args: argparse.Namespace) -> tuple[list[str] | None, str]:
    """`(collector argv, why it is unusable)`.

    No inline default: an explicit `--estate-cmd`/`CTX_ESTATE_CMD` is the caller's choice, and
    otherwise the argv DERIVES from PATH (`agctl estate --digest`, the collector AGC-52 built).
    An absent collector is a FAILURE the note reports -- silence must be earned -- never
    a silently skipped collection.
    """
    explicit = (args.estate_cmd or os.environ.get(ESTATE_CMD_ENV) or "").strip()
    if explicit:
        try:
            argv = shlex.split(explicit)
        except ValueError as error:
            return None, f"{ESTATE_CMD_ENV} is not a runnable command: {error}"
        return (argv, "") if argv else (None, f"{ESTATE_CMD_ENV} is empty")
    found = shutil.which("agctl")
    if not found:
        return None, f"no collector: set {ESTATE_CMD_ENV} or put agctl on PATH"
    return [found, "estate", "--digest"], ""


def collect_estate(command: list[str], state: Path | None) -> tuple[str | None, str]:
    """`(digest text, failure reason)`. The digest text is the collector's whole stdout."""
    env = dict(os.environ)
    if state is not None:
        # The digest resolves the caller's hook log (blocked calls) through this variable.
        env["CTX_STATE_DIR"] = str(state)
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=ESTATE_TIMEOUT, check=False, env=env,
        )
    except subprocess.TimeoutExpired:
        return None, f"the collector did not finish within {int(ESTATE_TIMEOUT)}s"
    except Exception as error:
        return None, f"could not run the collector: {error}"
    if done.returncode != 0:
        detail = bounded_line(done.stderr, 200)
        return None, f"the collector exited {done.returncode}" + (f": {detail}" if detail else "")
    text = done.stdout.strip("\n")
    if not text.strip():
        return None, "the collector printed nothing"
    return text, ""


def _epoch(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def estate_note(args: argparse.Namespace, state: Path | None, session: str, who: str,
                now: float | None = None) -> str | None:
    """The batched estate digest note, or None when it must stay silent.

    The hook runs on EVERY tool call, so the collector's result is CACHED in
    `<state>/hooks/estate-<session>-<who>.json` and refreshed at most once per
    `estate_batch_seconds` bucket: the slice IS the batch, so detection latency is at most one
    bucket and no second timer is kept. The FIRST successful collection records a silent
    BASELINE (the session has seen nothing yet, so nothing changed), and thereafter a digest is
    emitted only when its text differs from what was last emitted. A collector that cannot
    deliver is SPOKEN (`ESTATE FAILED: ...`), once per distinct failure, because an unchanged
    estate and a dead collector must never look the same. Never raises: a hook must not
    disturb the session.
    """
    if state is None:
        return None  # nothing persists, so there is no baseline to compare against
    key = state_key(state, "estate", session, who)
    if key is None:
        return None
    stored = read_state(key)
    moment = time.time() if now is None else float(now)
    batch = env_int(ESTATE_BATCH_ENV, ESTATE_BATCH_SECONDS)
    digest = stored.get("digest") if isinstance(stored.get("digest"), str) else None
    emitted = stored.get("emitted") if isinstance(stored.get("emitted"), str) else None
    collected = _epoch(stored.get("collected_at"))
    reported = _epoch(stored.get("failed_at"))
    failure = stored.get("failure") if isinstance(stored.get("failure"), str) else ""
    cached = digest is not None and collected is not None and moment - collected < batch
    if not cached:
        if failure and reported is not None and moment - reported < batch:
            return None  # this failure was already spoken in its bucket; retry at the next slice
        command, why = estate_command(args)
        text, reason = (None, why) if command is None else collect_estate(command, state)
        if text is None:
            write_state(key, {**stored, "failed_at": moment, "failure": reason})
            if reason == failure:
                return None
            return "ESTATE FAILED: " + bounded_line(reason, REASON_LIMIT)
        digest = text
        stored = {"collected_at": moment, "digest": text, "failure": "",
                  "emitted": emitted if emitted is not None else text}
        emitted = stored["emitted"]  # the first collection IS the baseline: it must stay silent
    if digest is None or digest == emitted:
        if not cached:
            write_state(key, stored)
        return None
    write_state(key, {**stored, "emitted": digest})
    return bounded_note(digest)


def record_blocked(log_path: Path | None, hook: dict, reason: str) -> None:
    """Record ONE content-free blocked call: the tool and a bounded reason, never arguments.

    The estate digest reports these rows. Nothing here -- or anywhere in this hook -- may
    approve a denied call (AGC-52 decision section 2.5).
    """
    log(log_path, {"ev": BLOCKED_EVENT, "tool": bounded_line(hook.get("tool_name") or "?", 40),
                   "reason": bounded_line(reason, REASON_LIMIT)})


# ---------------------------------------------------------------- modes


def session_kind(args: argparse.Namespace, hook: dict) -> str:
    """`controller` (an interactive session: persist and continue) or
    `spawned` (a worker: self-terminate at a boundary). Explicit flag/env
    first; otherwise a hook fired inside an Agent-tool subagent (`agent_id`
    present) is spawned and the main session is the controller."""
    explicit = (args.session_kind or os.environ.get("CTX_SESSION_KIND") or "").strip().lower()
    if explicit in ("controller", "spawned"):
        return explicit
    role = (os.environ.get("CTX_HOOK_ROLE") or "").strip().lower()
    if role in ("controller", "agent"):
        return "spawned" if role == "agent" else "controller"
    return "spawned" if hook.get("agent_id") else "controller"


def handoff_age(path: Path | None) -> tuple[str, int] | None:
    """(HH:MMZ of the last write of the handover file, minutes since) or None.
    Operator 2026-11-18: there is always a previous state on disk; the question
    is whether it is the current one."""
    if path is None:
        return None
    try:
        written = path.stat().st_mtime
        return time.strftime("%H:%MZ", time.gmtime(written)), int((time.time() - written) // 60)
    except Exception:
        return None


def merges_since(repo: Path | None, minutes: int) -> list[str]:
    """Merge subjects first-parented on origin/main in the last `minutes`
    minutes (mechanical, no model involved)."""
    if repo is None:
        return []
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "log", "--first-parent", "origin/main",
             f"--since={minutes + 1} minutes ago", "--format=%h %s"],
            capture_output=True, text=True, timeout=5, check=False,
        ).stdout.splitlines()
        return [line[:140] for line in out]
    except Exception:
        return []


def growth_marker(fill: int, stored: dict, calls: int, target: int, label: str) -> str:
    """The free context marker: size, growth since the last marker and the
    extrapolated number of tool calls left to `target` (named `label`).

    Delegates to `agctl.controller.orientation.growth_note` (the one builder for
    this wording) when agctl is importable, keeping the legacy wording below as
    the deployed/mutant fallback."""
    try:
        prev = int(stored.get("at") or 0)
    except Exception:
        prev = 0
    _context_policy, orientation = _agctl_modules()
    if orientation is not None:
        try:
            return orientation.growth_note(fill, prev or None, calls, target, label)
        except Exception:  # noqa: BLE001 - malformed legacy args keep the legacy wording
            pass
    k = fill // 1000
    if not prev:
        return f"[ctx {k}k]"
    per_call = (fill - prev) / calls if calls else 0
    text = f"[ctx {k}k | +{(fill - prev) // 1000}k over {calls} tool calls since the last marker"
    if per_call > 0 and fill < target:
        text += (f" (~{int(per_call)} tokens/call) | ~{int((target - fill) / per_call)} "
                 f"calls to the {target // 1000}k {label} at this rate")
    return text + "]"


def state_key(state: Path | None, prefix: str, session: str, who: str) -> Path | None:
    """`<state>/hooks/<prefix>-<session>-<who>.json`, or None without a state dir."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{session}-{who}")
    return None if state is None else state / "hooks" / f"{prefix}-{safe}.json"


def controller_wording(
    fill: int, marker: str, limits: tuple[int, int, int, int],
    left: int | None = None,
) -> str:
    """The controller's note: persist-and-continue below INFORM_AT, then the
    voluntary-stop reminder (INFORM, stronger from URGE), then the forced yield.
    `left` is the grace still unused (`grace - force_count`), because the current
    call was already counted by pre-tool-use before this note is printed (review L4)."""
    inform, urge, force, grace = limits
    remaining = grace if left is None else left
    # The ATOMIC verb is the instruction (AGC-46), and the old helper is named only as the
    # fallback: the path an agent follows is the path the note prints, and a note that printed
    # `launch compact-resume.sh` produced four separate writes (measured twice).
    launch = COMPACT_ONE_CALL + ", then end the turn"
    if fill < inform:
        return (
            f"{marker} [controller] Context pressure is rising: prefer to finish the current unit of work and record "
            f"its outcome in the state files before starting a new one; from {inform // 1000}k on, plan a voluntary "
            f"stop for compaction at a good compaction point. {WEIGH}"
        )
    if fill < force:
        # Slice 3 is advisory/mirrored only: the shared engine's decision is
        # available through controller_policy_decision() for parity tests, while
        # the live comparison below stays the one that picks the wording.
        urgent = fill >= urge
        return (
            f"{marker} [controller] Past {(urge if urgent else inform) // 1000}k"
            + (f" (second reminder, more urgent): at the next semantic boundary STOP voluntarily and compact. "
               f"At {force // 1000}k a yield is FORCED. " if urgent else
               ": reach a voluntary stop for compaction at the next semantic boundary, a good compaction point "
               "(a unit of work finished, its outcome durably recorded, nothing half-edited). ")
            + f"There draft the handover (controller-handover skill) and sync the plan, then {launch}. {WEIGH}"
        )
    return (
        f"{marker} [controller] FORCED YIELD: past {force // 1000}k. {remaining} more tool calls pass, then every tool "
        "call is DENIED except the handover writes (Write/Edit under the state directory, the role's OWN plan "
        f"file, your scratchpad dir) and the `ctl compact` call. Finish your unit of work now, write the "
        f"handover, then {launch}. {WEIGH}"
    )


def force_files(state: Path | None, session: str) -> list[Path]:
    """This session's force files (one per `who`), and never another session's."""
    if state is None:
        return []
    try:
        return sorted((state / "hooks").glob(f"force-{session}-*.json"))
    except Exception:
        return []


def drop_force_files(state: Path | None, session: str) -> None:
    """Forget this session's grace count and its stop-block marker: the fill band they
    belonged to has ended. Called by pre-compact AND by session-start, so the reset does
    not depend on which of the two hooks fires (review M2)."""
    for entry in force_files(state, session):
        try:
            entry.unlink(missing_ok=True)
        except Exception:
            pass
    for entry in stop_block_files(state, session):
        try:
            entry.unlink(missing_ok=True)
        except Exception:
            pass


def stop_block_files(state: Path | None, session: str) -> list[Path]:
    """This session's stop-block once-per-band markers (one per `who`), never another's."""
    if state is None:
        return []
    try:
        return sorted((state / "hooks").glob(f"stopblock-{session}-*.json"))
    except Exception:
        return []


def stop_block_decision(
    hook: dict, state: Path | None, session: str, who: str, fill: int | None,
    limits: tuple[int, int, int, int],
) -> str | None:
    """The Stop hook's mechanical backstop (DEC-015): the block reason for a top-level
    controller whose fill is at or above FORCE_AT, or None to leave the plain marker.

    Auto-compaction is disabled in this estate, so a session that ignores the ladder
    and ends its turn above the force threshold would sit there with nothing acting.
    `{"decision":"block","reason":...}` makes the harness continue the turn with that
    reason (`Stop hook feedback: ...`), which forces the `ctl compact --self` call.
    Loop guards: the harness sets `stop_hook_active: true` once a block has been
    delivered, and a once-per-fill-band marker under `<state>/hooks/` makes a second
    Stop in the same band print the plain marker, so the hook can never block twice."""
    _inform, _urge, force, _grace = limits
    if state is None or fill is None:
        return None
    key = state_key(state, "stopblock", session, who)
    if key is None:
        return None
    if fill < force:
        # Below FORCE the band is over: clear the marker (no `try` directly after this line,
        # so the force-below mutant anchor in mutate-sources.py stays unique).
        reset = key
        try:
            reset.unlink(missing_ok=True)
        except Exception:
            pass
        return None
    if truthy(str(hook.get("stop_hook_active") or "")):
        return None
    if read_state(key).get("blocked"):
        return None
    write_state(key, {"blocked": True, "at": fill, "force": force})
    role = resolve_plan_role(hook, state)[0]
    now = time.strftime("%H:%MZ", time.gmtime())
    plan_note = f" Your own plan file is {plan_path(state, role)}." if role else ""
    return (
        f"[{now} ctx {fill // 1000}k] STOP BACKSTOP: auto-compaction is disabled and the context is "
        f"{fill // 1000}k (forced-yield limit {force // 1000}k), so this turn must not end without "
        "the handover. Do this now, in ONE call: (1) COMPOSE the handover text (controller-handover "
        "skill) -- do NOT write files for it; the verb writes the handoff block, the STATE section, "
        "the guidance and the resume prompt. (2) Give it ONE payload on STDIN, markers in this order: "
        "=== HANDOVER ===, === GUIDANCE === (EMPTY is normal), === PROMPT === (starts with a FIRST "
        "ACTION), === STATE === (the NEW state section to APPEND; prior sections stay). Start from "
        f"this line, append your payload, then a line that is only SPEC:\n"
        f"{controller_dir()}/ctl compact --self --pane \"$TMUX_PANE\" --state-dir {state} "
        "--keep <selector> --guidance compact-guidance.txt --prompt compact-prompt.txt --spec - <<'SPEC'\n"
        "(--keep is REQUIRED, repeatable: the fold keeps exactly the sections you name and archives "
        f"the rest, with a backup, before the helper launch).{plan_note} "
        "(3) end the turn; do not start new work."
    )



def force_count(state: Path | None, session: str, who: str) -> int:
    """Tool calls already counted against the grace in this fill band."""
    key = state_key(state, "force", session, who)
    try:
        return int(read_state(key).get("used", 0)) if key is not None else 0
    except Exception:
        return 0


def bump_force_count(state: Path | None, session: str, who: str, fill: int) -> int:
    """Count one tool call against the grace and return the new count. The
    read-increment-write runs under an exclusive lock on the key file, because
    parallel tool calls of one message run their PreToolUse hooks concurrently: an
    unlocked sequence loses increments and more than FORCE_GRACE calls pass (L2).
    A lock or write failure falls back to the unlocked path rather than denying."""
    key = state_key(state, "force", session, who)
    if key is None:
        return 0
    try:
        key.parent.mkdir(parents=True, exist_ok=True)
        with open(key.with_suffix(key.suffix + ".lock"), "a", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                used = force_count(state, session, who) + 1
                write_state(key, {"used": used, "at": fill})
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
        return used
    except Exception:
        used = force_count(state, session, who) + 1
        write_state(key, {"used": used, "at": fill})
        return used


def pressure_note(
    fill: int | None, state: Path | None, who: str, kind: str = "controller", *,
    soft: int | None = None, handoff: Path | None = None, session: str = "x",
    limits: tuple[int, int, int, int] | None = None,
) -> str | None:
    """The pressure ladder: a note every STEP from ARM_AT on; the marker is the
    same for every role, the wording follows the role (`kind`): the controller's
    by `limits` (inform, urge, force, grace; default `controller_limits()`), the
    agent's by its soft threshold (`soft`, default CTX_SOFT_AGENT)."""
    if fill is None:
        return None
    step = fill // STEP
    limits = limits or controller_limits()
    key = state_key(state, "pressure", session, who)
    stored = read_state(key) if key is not None else {}
    try:
        recorded = int(stored.get("step", 0))
        calls = int(stored.get("calls", 0)) + 1
    except Exception:
        recorded, calls = 0, 1
    if step < recorded:
        # The context shrank (a compaction happened): re-arm the ladder.
        if key is not None:
            write_state(key, {"step": step, "at": fill, "calls": 0})
        return None
    if step <= recorded or step < ARM_AT // STEP:
        if key is not None:  # tool calls since the last marker are counted for free
            write_state(key, {**stored, "calls": calls})
        return None
    if key is not None:
        write_state(key, {"step": step, "at": fill, "calls": 0})
    controller = kind != "spawned"
    soft = soft if soft else soft_threshold()
    marker = growth_marker(fill, stored, calls, limits[2] if controller else soft,
                           "forced yield" if controller else "wrap-up threshold")
    if not controller:
        if fill < soft:
            return marker
        return (
            f"{marker} [agent] Past {soft // 1000}k: at the next semantic boundary (a unit of work "
            "is finished, its outcome is durably recorded, nothing half-edited) finish or return "
            "PARTIAL with a handoff report: what is done and verified, what is half-known, the exact "
            "next step, and which facts exist only in this conversation. If your dispatch brief sets "
            f"a context rule, that rule wins. {WEIGH} The controller decides who continues."
        )
    note = controller_wording(
        fill, marker, limits,
        None if fill < limits[2] else max(0, limits[3] - force_count(state, session, who)),
    )
    age = handoff_age(handoff) if fill >= STALE_FROM else None
    if age and age[1] >= STALE_MIN:
        # Naming the FILE, not a bare "HANDOFF.md" (CTL-161): when the pane carries no topic carrier the
        # hook resolves to main, so this line can measure MAIN's frozen handover while the session's
        # own file is fresh. A path makes that a fact the controller can check instead of a number
        # it trusts -- it is the same class of fix as the pre-compact note's. (`handoff` is never
        # None here: `handoff_age(None)` returns None, so `age` would be falsy.)
        note += (
            f" STALE STATE: the handover you would carry is {handoff}, last written at {age[0]} ({age[1]} min ago). Compaction "
            "can land at any tool call and no model turn is given before it: append the update now "
            "(operator turns, merges, runs in flight with names, open branches with heads, next "
            "steps), then continue."
        )
    return note


def readback_number(state: Path, recorded: int, session: str) -> int:
    """The next readback number of this session: one past the highest of its files
    on disk, so a state file lost to a crash cannot re-use a number."""
    highest = recorded
    pattern = readback_re(session)
    try:
        for entry in state.iterdir():
            match = pattern.match(entry.name)
            if match:
                highest = max(highest, int(match.group(1)))
    except Exception:
        pass
    return highest + 1


def readback_command(
    extract: list[str],
    transcript: str,
    budget: int,
    tail: int | None,
    marker: str | None,
    flags: list[str],
) -> list[str]:
    """The extract argv. `tail` is None when the installed extract does not list
    `--tail-prose-tokens`; `flags` is the goal and redaction part that was found
    to be allowed (see `readback_commands`)."""
    command = [
        *extract, "extract", transcript,
        "--preset", "readback",
        "--budget-tokens", str(budget),
    ]
    if tail is not None:
        command += ["--tail-prose-tokens", str(tail)]
    command.append("--no-color")
    if marker:
        command += ["--since", marker]
    return command + flags


def option_listed(name: str, text: str) -> bool:
    """Whether a help text lists THIS option, whole: `--tail-prose-tokens` never
    matches inside a longer option name such as `--tail-prose-tokens-extra`."""
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text) is not None


def probe_extract(extract: list[str], timeout: float) -> tuple[frozenset[str], float]:
    """Ask the INSTALLED extract which of the newer options it takes, by running
    `extract --help` (never a version number: a version records what the tool
    was, a help text records what it does). Returns (offered option names,
    seconds left for the real call). A probe that cannot run, times out or exits
    non-zero offers NOTHING -- the command without those three options works on
    both versions -- and the time it spent is still taken out of the build
    timeout, so a hanging probe cannot buy the build a second budget. Never
    raises."""
    budget = min(PROBE_TIMEOUT, float(timeout))
    started = time.monotonic()
    offered: frozenset[str] = frozenset()
    try:
        completed = subprocess.run(
            [*extract, "extract", "--help"], capture_output=True, text=True,
            timeout=budget, check=False,
        )
        if completed.returncode == 0:
            text = (completed.stdout or "") + "\n" + (completed.stderr or "")
            offered = frozenset(name for name in NEWER_OPTIONS if option_listed(name, text))
    except Exception:
        offered = frozenset()
    return offered, max(0.0, float(timeout) - (time.monotonic() - started))


def extra_flags(
    goal_file: str | None, goal_prompt: bool, patterns: list[str],
) -> tuple[list[str], list[str], list[str], list[str], list[str]]:
    """The optional extract flags: (goal_real, goal_shown, rest_real, rest_shown,
    newer). `goal` is a NEWER nyxloom's goal anchor (at most one flag); `newer`
    names the newer options this call asks for, only the goal one today (the tail
    is always asked for). `rest` is what is ALWAYS passed -- today only the
    redaction patterns, which are shown only as a `<REGEX>` placeholder (a pattern
    can itself be a secret)."""
    goal_real: list[str] = []
    goal_shown: list[str] = []
    newer: list[str] = []
    if goal_file:
        goal_real = ["--goal-file", goal_file]
        goal_shown = ["--goal-file", goal_file]
        newer = ["--goal-file"]
    elif goal_prompt:
        goal_real = ["--goal-prompt"]
        goal_shown = ["--goal-prompt"]
        newer = ["--goal-prompt"]
    rest_real: list[str] = []
    rest_shown: list[str] = []
    for pattern in patterns:
        rest_real += ["--redact-pattern", pattern]
        rest_shown += ["--redact-pattern", "<REGEX>"]
    return goal_real, goal_shown, rest_real, rest_shown, newer


def readback_commands(
    extract: list[str],
    transcript: str,
    budget: int,
    tail: int,
    marker: str | None,
    flags: tuple[list[str], list[str], list[str], list[str], list[str]],
    offered: frozenset[str],
) -> tuple[list[str], list[str], list[str]]:
    """(real, shown, dropped): the extract argv, the same command safe to log,
    store and print, and the newer option names LEFT OUT because the installed
    extract does not list them (`--tail-prose-tokens` first, then the goal
    anchor). `--preset`, `--budget-tokens`, `--since`, `--no-color` and every
    `--redact-pattern` are always passed: a redaction must never be dropped, so
    an extract that refuses the pattern has to fail the build instead."""
    goal_real, goal_shown, rest_real, rest_shown, newer = flags
    requested = ["--tail-prose-tokens", *newer]
    dropped = [name for name in requested if name not in offered]
    tail_ok = "--tail-prose-tokens" in offered
    goal_ok = all(name in offered for name in newer)
    real = readback_command(
        extract, transcript, budget, tail if tail_ok else None, marker,
        (goal_real if goal_ok else []) + rest_real,
    )
    shown = readback_command(
        extract, transcript, budget, tail if tail_ok else None, marker,
        (goal_shown if goal_ok else []) + rest_shown,
    )
    return real, shown, dropped


def truthy(raw: str | None) -> bool:
    return (raw or "").strip().lower() in ("1", "true", "yes", "on")


def build_readback(
    extract: list[str],
    transcript: str,
    state: Path,
    budget: int,
    tail: int,
    timeout: float,
    log_path: Path | None,
    flags: tuple[list[str], list[str], list[str], list[str], list[str]],
    session: str = "x",
    redacted: bool = False,
) -> dict:
    """Build `<state>/readback-<session>-N.md` and record its marker in this
    session's own state file. Never raises. `flags` is `extra_flags(...)`. The
    probe and the extract share the ONE `timeout`: the probe gets at most
    PROBE_TIMEOUT seconds, the extract what is left of it. With `redacted`
    (redaction patterns are configured) no extract text reaches the reason of a
    failure -- nyxloom 0.13.0 echoes an invalid pattern there -- and the
    placeholder line it writes for a matched paragraph is cut back to
    `[redacted paragraph]` before the file is written."""
    stored = load_readback_state(state, session)
    marker = stored.get("marker") or None
    if isinstance(marker, str) and marker in ("", "none"):
        marker = None
    number = readback_number(state, int(stored.get("n") or 0), session)
    target = state / f"readback-{session}-{number}.md"
    result = {
        "ok": False, "n": number, "path": str(target), "marker": marker,
        "command": [], "reason": "", "dropped": [],
    }
    if not os.path.isfile(transcript):
        # No command is built (and nothing is probed): the manual command of the
        # next session probes then.
        result["reason"] = f"no readable transcript at {transcript}"
        return _failed(state, log_path, result, None, session)
    offered, left = probe_extract(extract, timeout)
    real, shown, dropped = readback_commands(
        extract, transcript, budget, tail, marker, flags, offered,
    )
    result.update(command=shown, dropped=dropped)
    if left <= 0:
        result["reason"] = f"timeout after {timeout:g}s"
        return _failed(state, log_path, result, None, session)
    try:
        completed = subprocess.run(
            real, capture_output=True, text=True, timeout=left, check=False,
        )
    except subprocess.TimeoutExpired:
        result["reason"] = f"timeout after {timeout:g}s"
        return _failed(state, log_path, result, None, session)
    except Exception as exc:
        if redacted:
            result["reason"] = f"could not run: {type(exc).__name__} ({WITHHELD})"
        else:
            result["reason"] = f"could not run: {exc!r}"[:200]
        return _failed(state, log_path, result, None, session)
    if completed.returncode != 0:
        if redacted:
            result["reason"] = f"extract exited {completed.returncode} ({WITHHELD})"
        else:
            # Both streams, because a tool that prints its help after an error
            # leaves the cause on one and the usage text on the other; the last
            # line is then help, not the reason. Prefer the line that is marked
            # as an error, then any line that is not help text.
            output = "\n".join(part for part in (completed.stderr, completed.stdout) if part)
            detail = [line.strip() for line in output.splitlines() if line.strip()]
            diagnostic = next((
                line for line in detail
                if re.match(r"(?i)^(?:\[error\](?:\s|:|$)|error:)", line)
            ), None)
            if diagnostic is None:
                diagnostic = next((
                    line for line in detail
                    if not line.lower().startswith(("usage:", "options:")) and not line.startswith("--")
                ), None)
            result["reason"] = (
                f"extract exited {completed.returncode}: "
                f"{diagnostic[:300] if diagnostic else 'no diagnostic output'}"
            )
        return _failed(state, log_path, result, completed.returncode, session)
    text = completed.stdout or ""
    if redacted:
        text = PLACEHOLDER_RE.sub("[redacted paragraph]", text)
    if not text.strip():
        result["reason"] = "extract printed nothing"
        return _failed(state, log_path, result, 0, session)
    new_marker = marker_from(text) or marker
    try:
        state.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".md.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)
    except Exception as exc:
        result["reason"] = f"could not write {target}: {exc!r}"[:200]
        return _failed(state, log_path, result, 0, session)
    result.update(ok=True, marker=new_marker, bytes=len(text),
                  estimated_tokens=max(1, len(text) // 4))
    write_state(readback_state_path(state, session), {
        "n": number, "path": str(target), "marker": new_marker,
        "bytes": len(text), "ok": True, "command": shown, "dropped": dropped,
    })
    log(log_path, {"ev": "readback", **result, "rc": 0})
    return result


def _failed(state: Path, log_path: Path | None, result: dict, rc: int | None, session: str = "x") -> dict:
    """Record a failed build: the next session must be told to build it by
    hand, so the failure is durable state, not only a log line."""
    log(log_path, {"ev": "readback", **result, "rc": rc})
    write_state(readback_state_path(state, session), {
        "n": int(load_readback_state(state, session).get("n") or 0),
        "path": result["path"], "marker": result.get("marker"), "ok": False,
        "reason": result.get("reason", ""), "command": result.get("command", []),
        "dropped": result.get("dropped", []),
    })
    return result


def tokens_k(tokens: int) -> str:
    """A token count as the ONE unit the note prints: thousand-tokens with one decimal.

    Measured defect 2026-12-14: `estimated_tokens` is a raw token COUNT (len(text) // 4), and the
    note appended `k` to it, so a 29,770-token readback printed as `29770k estimated tokens`
    -- off by 1000x, in the one line a controller uses to decide whether a full read is affordable.
    The unit is applied HERE, once, so the count stays a count in the state and the log.
    """
    value = max(0, int(tokens)) / 1000
    return f"{value:.1f}" if value < 100 else f"{value:.0f}"


def summariser_note(result: dict, state: Path, handoff_note: str = "") -> str:
    """The short instruction PreCompact prints into the summariser prompt."""
    if result.get("ok"):
        anchor = (
            f"The readback for the continuation is {result['path']} "
            f"({tokens_k(result.get('estimated_tokens', 0))}k estimated tokens); it is read AFTER the "
            "state files, not instead of them."
        )
    else:
        anchor = (
            "The readback could not be built automatically "
            f"({result.get('reason') or 'unknown reason'}); the next session must build it "
            "by hand (the SessionStart hook prints the exact command)."
        )
    return (
        # CTL-224: the requirement clause is NOT a literal here any more. It is read from
        # the typed controller configuration's `context.controller.compaction_readback_requirement` (see
        # `_controller_text` above) and is byte-identical to the clause pi-ctl/core.mjs renders,
        # which `tests/test-pi-prime-parity.sh` asserts by full equality -- a token scan passed a
        # partial copy once, and that is how claude came to name four in-flight categories while
        # pi named seven (CTL-214 fixed pi only). What stays claude-specific is appended BELOW the
        # shared clause: `anchor` (this hook's readback path and size, a fact the summariser must
        # act on) and `handoff_note` (which handover this session read and how stale it is).
        "READBACK FOR THE CONTINUATION: " + COMPACTION_READBACK_REQUIREMENT
        + " " + anchor + handoff_note
    )


def handoff_note(handoff: Path | None, repo: Path | None, role: str = "main",
                 role_source: str = "default") -> str:
    """For the summariser: WHICH handover this session read, how old it is, and what merged since,
    because everything after its last write exists only in the conversation.

    Naming the path and the role is not decoration (CTL-161). `resolve_plan_role()` returns "main"
    whenever the pane carries no `CTX_TOPIC`/`PI_CTL_NAME`, so a controller launched without the
    carrier is handed MAIN's handover by this very hook: on 2026-12-22 a project controller whose
    own handoff was two minutes fresh was told `HANDOFF.md was last written at 05:31Z (15391 min
    before this compaction)`, and 05:31Z was main's file, frozen ten days earlier. The wrong file
    was invisible BECAUSE the note named no path. It now says which file it read, so a wrong role
    (or a stale main handover) is a fact the summariser can act on rather than a trusted number.

    THE CARRIER HALF (CTL-161(c)). Naming the file still leaves the CASE indistinguishable from a
    real main controller: `role_source == "default"` means NO carrier was set, so the role was not
    derived but ASSUMED. This estate has no main controller (dead since 2026-11-24), so a
    "default" answer is far more likely to be an unconfigured pane than a real main -- and the note
    must say so, or the summariser carries main's frozen handover forward as its own. A pane WITH
    a carrier must not carry the mark, or it would mean nothing."""
    # CTL-163 item 1: an unconfigured session has NO handover (`resolve_handoff` returns None), so
    # the age check below would return "" and the reader would never learn the role is unresolved.
    # That is the one case where the absence IS the fact, so it is reported first, and the mark is
    # printed even though there is no file to describe.
    age = handoff_age(handoff)
    if not age:
        if role_source != "default":
            return ""
        return (
            " ROLE NOT CONFIGURED: no topic carrier (CTX_TOPIC/PI_CTL_NAME, or the recorded "
            "<state>/sessions/<session>/topic) was set, so THIS SESSION HAS NO ROLE and NO handover "
            "was read on its behalf -- nothing from another role's material was substituted. The "
            "summary must carry this fact explicitly: set the topic before relying on any handover "
            "(`CTX_TOPIC` on the launch line, or `ctl-session-dir.sh <topic>`, which RECORDS it for "
            "this session and survives every later compaction)."
        )
    merged = merges_since(repo, age[1])
    where = f" {handoff}" if handoff is not None else ""
    # `default` is the hook's name for "no carrier at all" (see `resolve_plan_role`). It is the
    # ONLY source string that is an assumption rather than a derivation; every other value names
    # the environment variable that carried the role.
    # CTL-161(c) as a DETECTION, then CTL-163 item 1 as the REMEDY. The mark used to explain the
    # ASSUMPTION ("`main` was ASSUMED"); the derivation no longer assumes anything, so the mark now
    # reports that NO role was resolved at all and there is no handover it can honestly name.
    assumed = (
        " ROLE NOT CONFIGURED: no topic carrier (CTX_TOPIC/PI_CTL_NAME, or the recorded "
        "<state>/sessions/<session>/topic) was set, so THIS SESSION HAS NO ROLE and no handover was "
        "read on its behalf. Nothing below is another role's material: set the topic before relying "
        "on any handover -- `CTX_TOPIC` on the launch line, or `ctl-session-dir.sh <topic>`, which "
        "RECORDS it for this session and survives every later compaction."
        if role_source == "default" else ""
    )
    return (
        assumed
        + f" This session's role is `{role or 'UNRESOLVED'}` and the HANDOVER IT READ is{where}; last written at "
        f"{age[0]} ({age[1]} min before this compaction). Everything after that exists only in this "
        "conversation, so the summary must carry it explicitly: operator turns, decisions, runs "
        "started or finished, open branches with heads, and the exact next steps."
        + (f" Merges to origin/main since then: {' | '.join(merged)}." if merged else "")
    )


def derived_project_roles(state: Path) -> list[str]:
    """Every role resume-read can resolve: a readable, regular, non-symlink `STATE.md`.

    ONE PREDICATE, NO NAME SPECIAL-CASE (CTL-163 item 2). This used to begin with
    `if candidate.name == "main": continue`, so `main` was excluded BY NAME from the list a
    session uses to find its own role. The operator's rule is that a `main` "would be a
    controller like every other, just having different tasks" -- different TASKS are stated in
    its PRIME and its plan, never in the membership test. So the test here is the FILE, exactly
    as `resume-read.sh:project_role` and `ctl-hygiene.sh:controller_roles` test it, and a `main`
    with a `STATE.md` is listed like any other role. A `main` WITHOUT one is not listed, which
    is the same answer every other role-less directory gets -- and it is the answer this estate
    currently gets for `main`, whose directory has no STATE.md (measured 2026-12-23).

    The state ROOT itself is never a candidate: it is `<state>/` and this loops over its
    CHILDREN, so "being the root" cannot mean "being a role" (that was B' in the inventory)."""
    roles: list[str] = []
    try:
        candidates = sorted(state.iterdir(), key=lambda path: path.name)
    except OSError:
        return roles
    for candidate in candidates:
        if candidate.is_symlink() or not candidate.is_dir():
            continue
        state_file = candidate / "STATE.md"
        try:
            if state_file.is_symlink() or not state_file.is_file() or not os.access(state_file, os.R_OK):
                continue
        except OSError:
            continue
        roles.append(candidate.name)
    return roles


def read_order(handoff: Path | None, state: Path, repo: Path | None = None,
               session: str = "") -> str:
    """The role rule with the one first command (resume-read.sh <role>), then
    the read order taken from the newest `## RESUME HERE #N` block of the
    handover file (its FIRST ACTION and READ FIRST lines); nothing about the
    controller's plan items is hard-coded here. A file without a READ FIRST
    list gets a pointer, said to be a fallback."""
    block = ""
    try:
        if handoff is not None:
            size = handoff.stat().st_size
            with handoff.open("rb") as handle:
                handle.seek(max(0, size - HANDOFF_TAIL_BYTES))
                text = handle.read().decode("utf-8", "replace")
            heads = list(RESUME_RE.finditer(text))
            # THE HIGHEST-NUMBERED BLOCK, NOT THE LAST ONE IN THE FILE (CTL-169). `heads[-1]` is the
            # newest block only in a handover that APPENDS. This estate PREPENDS (newest first): the
            # reader `resume-read.sh:resume_block` selects the highest `#N` and says so in its own
            # comment ("a handover that lists newest-first is as legitimate as one that appends"),
            # so the two readers answered DIFFERENTLY for the same file. MEASURED on this session
            # 2026-12-23: `.controller-state/harness-audit/HANDOFF.md` holds #10 newest-first, and
            # this line handed the pane "## RESUME HERE #2" -- a block from that morning -- while
            # `resume-read.sh harness-audit` served #10. A successor following the hook's own
            # read order starts from the OLDEST handover it has.
            numbered: list[tuple[int, re.Match[str]]] = []
            for head in heads:
                number = RESUME_BLOCK_RE.match(head.group(0))
                if number is not None:
                    numbered.append((int(number.group(1)), head))
            chosen = max(numbered)[1] if numbered else (heads[-1] if heads else None)
            if chosen is not None:
                # CTL-189: the block is BOUNDED. Before this the slice had NO end bound at all
                # (`text[chosen.start():]` ran to EOF), so `lines` was the whole rest of the file
                # and the READ-FIRST scan below stopped on the first bare `## ` -- the
                # `## FIRST ACTION` line itself.
                after = (BLOCK_END_RE if block_is_divider(text[chosen.start():])
                         else BLOCK_END_PLAIN_RE).search(text, chosen.end())
                block = text[chosen.start():after.start()] if after is not None else text[chosen.start():]
            else:
                block = ""
    except Exception:
        block = ""
    lines = block.splitlines()
    header = lines[0][:200] if lines else ""
    first: list[str] = []
    for line in lines[1:]:
        # `first` is the READ FIRST LIST and nothing else: it BEGINS at the first READ FIRST line
        # (bare, or as a `## READ FIRST` heading -- CTL-189) and collects continuation lines until
        # a blank line or the next section. It must NOT begin at FIRST ACTION: in the divider
        # style the block carries prose between the two labels, so starting at FIRST ACTION broke
        # at the first blank line and the READ FIRST list was never printed to the pane.
        if first and (not line.strip() or (SECTION_RE.match(line) and not LABEL_RE.match(line))):
            break
        if first or READ_FIRST_RE.match(line):
            first.append(line)
    main = os.environ.get("CTX_MAIN_CONTROLLER") or MAIN_CONTROLLER_DEFAULT
    resume_read = (repo or state.parent) / "scripts" / "controller" / "resume-read.sh"
    ctl = (repo or state.parent) / "scripts" / "controller" / "ctl"
    role_rule = ROLE_RULE.format(main=main, state=state, rr=resume_read, ctl=ctl)
    project_roles = derived_project_roles(state)
    if project_roles:
        names = ", ".join(f"{role} (vbpub-{role})" for role in project_roles)
        role_rule += (
            "\n DERIVED PROJECT CONTROLLER roles (from on-disk state): " + names + ". If your session name "
            "matches one of these role names or its `vbpub-<role>` alias, you are a project controller: "
            f"run `{resume_read} <role>` as your first command. A role is present only while "
            f"{state}/<role>/STATE.md is a readable regular file (symlinks are refused)."
        )
    out = ["CONTROLLER RESUME (printed by the SessionStart hook).", role_rule]
    # AGC-41: the handover list belongs to MAIN, so it is labelled with main's name for every
    # session -- but its CONTENT may only be main's. When this session's own handover is a
    # different file, main's first action must never appear here: that is how a fresh project
    # controller was told to run another project's gate work.
    # CTL-163 item 1: the role can be EMPTY now (no carrier, no record). Empty is not `main`, so it
    # takes the same branch a project role does -- which is the point: an unconfigured session must
    # not be shown main's list, and it has no handover of its own to substitute.
    #
    # `session` is threaded through because the RECORDED-TOPIC carrier lives at
    # `<state>/sessions/<session>/topic`: resolving this line WITHOUT the hook JSON while the caller
    # resolved WITH it would let the two disagree, and a disagreement here is exactly how an
    # unconfigured pane ends up reading main's list after the other half of the code stopped
    # guessing. One derivation, one answer.
    role = resolve_plan_role({"session_id": session} if session else None, state)[0]
    own_main_handoff = state / "main" / "HANDOFF.md"
    if role != "main" and (handoff is not None or not role) and Path(handoff or "") != own_main_handoff:
        who = role or "UNCONFIGURED (no role carrier)"
        out.append(f"HANDOVER FOR YOUR ROLE ({who}) -- main's list is NOT yours:")
        if handoff is not None and Path(handoff).is_file() and block:
            out.append(f"Newest handover: {handoff} -- {header}")
            out.append("\n".join(lines[1:])[:3000])
        elif not role:
            out.append(
                "NO ROLE CARRIER, so this session has NO handover to read and none may be substituted. "
                "Set one before relying on anything here: `CTX_TOPIC` on the launch line, or run "
                f"`{(repo or state.parent) / 'scripts' / 'controller' / 'ctl-session-dir.sh'} <topic>`, "
                f"which RECORDS the topic for this session at {state}/sessions/<session>/topic so it "
                "survives every later compaction. Find the topic in your STATE.md or your plan; do NOT "
                "read the main controller's list."
            )
        else:
            out.append(
                f"NO HANDOVER YET for {role}: {handoff} does not exist, so this session has never been "
                "handed over. Read your STATE.md and your plan, then write one (`controller-handover` skill "
                "or `ctl compact`). Do NOT substitute another role's handover (including `main`'s): it "
                "describes a different role's work."
            )
        return "\n".join(out + [REALITY_CHECK])
    # CTL-163 item 2: this is the `main` ROLE's own handover list, not a superior's. The label says
    # whose file it is; it no longer presents `main` as the estate's commanding controller. (The
    # text is only reached when the session IS main, so "yours" is accurate.)
    out.append(f"HANDOVER LIST OF THE {main} ROLE (this session's own) ONLY:")
    action = next((line for line in lines[1:] if LABEL_RE.match(line) and "FIRST ACTION" in line), "")
    if action:
        out.append(action[:600])
    if first:
        out.append(f"Newest handover: {handoff} -- {header}")
        out.append("It supersedes older blocks; later '(#N HH:MMZ)' lines extend it. Read in this order and nothing else first:")
        out.append("\n".join(first)[:3000])
    else:
        out.append(
            f"FALLBACK (no READ FIRST list found in {handoff}): read the newest 'RESUME HERE #N' block "
            f"of {state / 'main' / 'HANDOFF.md'} (the last one) first, then {plan_path(state, role or 'main')} "
            f"and {state / 'main' / 'DECISIONS-FROZEN-ARCHIVE.md'}."
        )
    return "\n".join(out + [REALITY_CHECK])


def hop_off_reminder(session_name: str, session: str) -> str | None:
    """The reminder to STOP warming after a compaction, or None when it does not apply (CTL-185).

    WHY THIS IS A REMINDER AND NOT AN ACTION (operator rule, 2026-12-23; design doc § Still open).
    The operator's sequence is keepalive -> idle-compact -> stop warming, and three shipped verbs
    now serve steps 1-3. What nothing did was TELL the controller that step 3 exists. A hook may not
    run it: whether a session is finished or merely parked is a CONTROLLER's call, and the whole
    reason `ctl hop-off` is anchor-scoped is that the tool cannot know. So this prints a line and
    runs nothing -- the hook's own contract ("never decide for the session") held.

    THE TRIGGER IS THE EVENT, NOT A TIMER. A compaction is exactly what makes a context cheap, and
    SessionStart carries its source in the hook JSON, so no clock is needed and none is invented.
    (The readback record carries no timestamp, so "built recently" was not measurable; the compact
    source IS the fact.)

    THE COVERAGE ANSWER IS THE VERB'S, NOT A RESTATEMENT. `ctl hop-off` refuses a session the
    watcher does not warm, because a marker there would record an action that changes nothing. The
    watcher decides coverage by the session NAME, and a hook reads a session ID -- so rather than
    copy the rule (the drifted-list failure CTL-174/CTL-180b both shipped), this ASKS the verb
    with `--dry-run`, which writes nothing by its own contract.

    A REFUSAL IS SILENCE, and that is the whole point of asking. Most sessions on this estate are
    NOT warmed (the watcher covers seven role names, and measured 6 of 6 live panes carry only
    TMUX_PANE), so a session it would refuse has nothing to stop: printing "not warmed" on every
    compaction would be noise in the one text a resumed controller always reads, and the verb's
    own refusal already teaches whoever runs it. Only a receipt with `"changed": true` -- a warmed
    session whose marker would actually MOVE -- earns a line.
    """
    if session_name != "compact":
        return None
    ctl = Path(__file__).resolve().parents[1] / "ctl"
    if not ctl.is_file():
        return ("HOP OFF? After this compaction the context is cheap: if you are parking, stop the "
                "cache-warmth watcher with `ctl hop-off` (the CLI was not found at this tree's "
                "controller directory, so coverage was NOT checked).")
    # `--cwd ""` = search EVERY project directory, and that is deliberate: the verb's default is
    # `CLAUDE_PROJECT_DIR` or the CALLER's cwd, but the caller here is a HOOK running in whatever
    # directory the session last cd'd into -- measured: a controller that cd's into a worktree made
    # this search `<projects>/-workspaces-vbpub` and refuse a session whose transcript sat under
    # `-workspaces-x`. The session's id is the fact the hook actually has; guessing a project from
    # the hook's own cwd would hand the verb a wrong one. An ambiguous hit stays a REFUSAL in the
    # verb rather than "take the first", which is the behaviour wanted here too.
    argv = ["bash", str(ctl), "hop-off", "--session-id", session, "--cwd", "",
            "--dry-run"]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=5.0, check=False)
        payload = json.loads(proc.stdout or "{}")
    except Exception:
        return None   # an unasked question is not a fact about this session
    if not isinstance(payload, dict) or proc.returncode != 0 or "changed" not in payload:
        return None   # a refusal: nothing is warming this session, so nothing to stop
    # `changed: false` means the marker ALREADY holds this anchor: warming is already off for this
    # stretch, and saying "hop off" would describe work already done -- the lie class CTL-183 fixed
    # in the verb's own dry-run receipt, in the reminder this time.
    if payload.get("changed") is False:
        return ("WARMING IS ALREADY OFF for this anchor (a marker at the current anchor skips "
                "this session); it resumes by itself on your next assistant record.")
    return (f"HOP OFF? After this compaction the context is cheap, so every further ping regrows "
            f"what was just trimmed. If you are PARKING, stop the watcher now: `ctl hop-off` "
            f"(it writes the abort marker at anchor {payload.get('anchor')}; warming resumes by "
            f"itself on your next turn, and `ctl hop-off --stop` resumes it at once).")


def session_start_text(
    state: Path, log_path: Path | None, extract: list[str], transcript: str,
    budget: int, tail: int, flags: tuple[list[str], list[str], list[str], list[str], list[str]],
    session_name: str,
    handoff: Path | None = None, session: str = "x", repo: Path | None = None,
    timeout: float = 15.0,
) -> str:
    """The read order, THIS session's readback (only when its own last build
    succeeded) and -- otherwise -- the failure and the manual command. Capped so
    the harness's 10,000-character hook cap never truncates the read order.

    The manual command is built for the INSTALLED extract: only when it is about
    to be printed is `extract --help` probed (bounded like the build: at most
    PROBE_TIMEOUT, and only where `timeout` leaves room), so the command a
    controller pastes works on the version that is really installed."""
    stored = load_readback_state(state, session)
    lines = [read_order(handoff, state, repo, session)]
    hop = hop_off_reminder(session_name, session)
    if hop is not None:
        # THE ONE THING NOTHING REMINDED (design doc § Still open): after a compaction the context
        # is CHEAP, so every further keepalive ping regrows what was just trimmed. The DECISION
        # (which content to fold, and whether to stop warming at all) stays the controller's --
        # this is a reminder, never an action, and no verb is run from a hook.
        lines.append(hop)
    newest = None
    if stored.get("ok") is True:
        candidate = Path(str(stored.get("path") or ""))
        newest = candidate if candidate.is_file() else None
    if newest is not None:
        size = newest.stat().st_size
        lines.append(
            f"NEWEST READBACK: {newest} ({size} bytes, about {max(1, size // 4)} estimated "
            "tokens; marker "
            f"{stored.get('marker') or 'unknown'}). Read it IN FULL after the list above."
        )
    else:
        offered, _left = probe_extract(extract, timeout)
        _real, shown, _dropped = readback_commands(
            extract, transcript or "<session.jsonl>", budget, tail,
            stored.get("marker") or None, flags, offered,
        )
        manual = MANUAL.format(
            command=" ".join(shown), sid=session, state=state,
        )
        reason = stored.get("ok") is False and stored.get("reason")
        if reason:
            lines.append(f"LAST BUILD FAILED: {reason}.")
        lines.append(manual)
    text = "\n".join(lines)
    log(log_path, {
        "ev": "SessionStart", "source": session_name, "readback": str(newest) if newest else "",
        "failed": newest is None,
    })
    if len(text) > READ_ORDER_LIMIT - 1:
        # One short of the cap: `print()` appends the trailing newline, and SessionStart's stdout as a
        # WHOLE is measured against the same 10,000 characters (tests/test-ctx-hooks.sh asserts the
        # printed bytes). `bounded_note` keeps the full cap because its newline sits OUTSIDE the JSON
        # value the harness bounds. Same budget, two delivery shapes -- so the arithmetic differs by one.
        return text[:READ_ORDER_LIMIT - 1]
    return text


def prune(state: Path, session: str) -> None:
    """Bound the files the hook accumulates: the newest KEEP_READBACKS readbacks of
    this session, and pressure/force/readback-state files untouched for PRUNE_DAYS.
    Never raises."""
    try:
        pattern = readback_re(session)
        found = sorted(
            (int(m.group(1)), entry) for entry in state.iterdir() if (m := pattern.match(entry.name))
        )
        for _number, entry in found[:-KEEP_READBACKS] if KEEP_READBACKS > 0 else found:
            entry.unlink(missing_ok=True)
        cutoff = time.time() - PRUNE_DAYS * 86400
        for prefix in ("pressure", "force", "readback-state"):
            # `.json*` also matches the `force-<sid>-<who>.json.lock` of the grace counter (L2).
            for entry in (state / "hooks").glob(f"{prefix}-*.json*"):
                if entry.stat().st_mtime < cutoff:
                    entry.unlink(missing_ok=True)
    except Exception:
        pass


# The launch the forced yield lets through is ONE bare command: optional setsid/nohup/bash words,
# then the script of THIS checkout, its arguments, redirects and exactly one trailing `&`.
# Any remaining `&` refuses the match (a lone `&` is a bash command separator and chains a
# second command), as do `;` `|` backtick `$(` `<(` `>(` newline and `&&`. The only legal `&`
# uses are the redirects `&>`/`&>>` and the file-descriptor duplications `2>&1`/`>&2`.
CHAIN_RE = re.compile(r"[;|`\n\r]|&&|\$\(|<\(|>\(")
RESUME_SCRIPT_NAMES = ("compact-resume.sh", "clear-resume.sh",
                                 "h-claude-compact.sh", "h-claude-new.sh")
# The atomic self-compaction verb (AGC-46), on the same allow-list for the same reason the helpers
# are: at the forced yield the ONE call that persists every element must pass. This list is the
# VERB, not the helper it launches; RESUME_SCRIPT_NAMES above stays exactly as it was, because
# widening a launch allow-list to make a launch look permitted is how a deny stops denying.
COMPACT_VERB_NAMES = ("ctl", "ctl-compact.py")
COMPACT_VERB_SUBCOMMAND = "compact"
COMPACT_VERB_SCRIPT = "ctl-compact.py"
# `ctl` takes these GLOBAL flags BEFORE the verb (`ctl -H claude compact ...` is the documented
# spelling, `ctl compact ...` the bare one), and `--` ends them. Not skipping them is a superset
# refusal: a deny that also refuses an ordinary, legitimate spelling of the very command it exists
# to permit is how a gate gets switched off.
CTL_GLOBAL_FLAGS = ("-H", "--harness", "-r", "--role")
HEREDOC_RE = re.compile(r"<<(-?)([\'\"\\]?)([A-Za-z_][A-Za-z0-9_]*)\2")
LAUNCH_PREFIXES = ("setsid", "nohup", "bash")
FD_DUP_RE = re.compile(r"^[0-9]*>&[0-9]+$")
FD_DUP_ANY_RE = re.compile(r"[0-9]*>&[0-9]+")
REDIRECT_RE = re.compile(r"^(?:&>>?|[0-9]?>>?)")
AMP_RE = re.compile(r"&>>?")
HANDOVER_SKILL = "controller-handover"
# The self-compact skill is the one-call procedure's own skill; a controller at the forced yield
# must be able to load it exactly as it can load the handover skill.
HANDOVER_SKILLS = (HANDOVER_SKILL, "controller-self-compact")
SAFE_REDIRECT_TARGETS = ("/dev/null", "/dev/stdout", "/dev/stderr")


def controller_dir() -> Path:
    """The `scripts/controller` directory of THIS hook's checkout: the launch
    allow-list is anchored to its own compact-resume.sh/clear-resume.sh."""
    return Path(os.path.realpath(Path(__file__).resolve().parents[1]))


def under(target: Path, roots: list[Path]) -> bool:
    """True when `target` is one of `roots` or inside one of them."""
    return any(root == target or root in target.parents for root in roots)


def strip_safe_amps(text: str) -> str:
    """`text` without the legal `&` uses (`&>`/`&>>` redirects and `2>&1`/`>&2`
    file-descriptor duplications). Every other `&` stays, so the caller can refuse it."""
    return AMP_RE.sub("", FD_DUP_ANY_RE.sub("", text))


def command_before_heredoc_body(text: str) -> str | None:
    """`text` with the BODY of its heredoc removed, or None when the body could run.

    The `ctl compact --spec -` payload IS a heredoc (`--spec - <<'SPEC' ... SPEC`), and its body is
    a HANDOVER: markdown that quotes shell commands and their output, so it routinely contains
    `;`, `|`, `$(...)` and backticks. Scanning that body for shell control operators would deny the
    ONE call this allow-list exists to let through (AGC-46) -- and scanning it would not even be
    right, because the body is DATA, not command text.

    A QUOTED delimiter (`<<'SPEC'`, `<<"SPEC"`, `<<\\SPEC`) makes the body literal. An unquoted
    one expands it, so its body runs when it carries `$` or a backtick; a body with neither is
    literal too and is accepted. Everything else returns None (refused): an unterminated heredoc
    (bash would swallow the rest of the script as its body), and a heredoc operator AFTER the
    terminator (a second body bash would read, which this does not model). A terminator line that is
    not alone never matches the delimiter, so such a heredoc reads as unterminated and is refused.
    """
    match = HEREDOC_RE.search(text)
    if match is None or "\n" not in text:
        # No heredoc, or a `<<` inside a single-line command (`--guidance "a<<b"`): the operator
        # can only begin a body at a newline, so a one-line `<<` is a word, not a heredoc.
        return text
    start = text.find("\n", match.end())
    if start < 0:
        return None
    dash = match.group(1) == "-"
    quoted = bool(match.group(2))
    lines = text[start + 1:].split("\n")
    for number, line in enumerate(lines):
        if (line.lstrip("\t") if dash else line) != match.group(3):
            continue
        body = "\n".join(lines[:number])
        if not quoted and ("$" in body or "`" in body):
            return None
        rest = "\n".join(lines[number + 1:])
        if HEREDOC_RE.search(rest):
            return None
        return text[:start + 1] + rest
    return None


def compact_verb_ok(words: list[str], index: int, base: Path) -> bool:
    """True for this checkout's OWN `ctl compact`, or its `ctl-compact.py` backend called directly.

    Narrow on purpose: `ctl` also carries start/restart/job/review/send, whose effects the forced
    yield has no business permitting, so only the `compact` verb word (after ctl's own GLOBAL flags)
    is accepted. The path identity is the same check the launch helpers get (M1): a copy under the
    state directory or in another checkout is refused.
    """
    allowed_verbs = {os.path.realpath(str(controller_dir() / name)) for name in COMPACT_VERB_NAMES}
    resolved = os.path.realpath(os.path.join(base, words[index]))
    if resolved not in allowed_verbs:
        return False
    if os.path.basename(resolved) == COMPACT_VERB_SCRIPT:
        # The Python backend IS the verb: there is no subcommand word to require of it.
        return True
    position = index + 1
    while position < len(words):
        if words[position] == "--":
            position += 1
            break
        if words[position] not in CTL_GLOBAL_FLAGS:
            break
        position += 2
    return position < len(words) and words[position] == COMPACT_VERB_SUBCOMMAND


def launch_ok(command: str, state: Path, base: Path, scratch: Path | None = None) -> bool:
    """True only for the one bare launch of this checkout's restart helper, or the atomic
    `ctl compact` verb: no chain, no second command after an `&`, no copy of the script under the
    state directory, no redirection outside the state directory (review M1).

    The script of the live idiom is often written relative to the cwd
    (`scripts/controller/compact-resume.sh`) or below the repo root: both are
    accepted when they resolve to this checkout's own file, so the template works
    from a worktree as well."""
    text = command.strip()
    # BEFORE the chain scan, and that order is the point: a `--spec -` heredoc's body is the
    # handover, and a control operator inside it is data (see command_before_heredoc_body).
    stripped = command_before_heredoc_body(text)
    if stripped is None:
        return False
    text = stripped.strip()
    if text.endswith("&"):
        text = text[:-1].rstrip()
    if "&" in strip_safe_amps(text):
        return False
    if CHAIN_RE.search(text):
        return False
    try:
        words = shlex.split(text)
    except ValueError:
        return False
    index = 0
    while index < len(words) and words[index] in LAUNCH_PREFIXES:
        index += 1
    if index >= len(words):
        return False
    # The script word is resolved the way bash would resolve it (against the hook
    # input's cwd) and must be exactly this checkout's own file: a copy under the
    # state directory, a copy in another checkout and a symlink elsewhere are all
    # refused (review M1). The deny template prints the absolute path.
    # The legacy names are MIGRATION symlinks; resolve each allowed script and
    # each command word, or a symlink spelling fails the identity check.
    allowed_scripts = {
        os.path.realpath(str(controller_dir() / name)) for name in RESUME_SCRIPT_NAMES
    }
    if os.path.realpath(os.path.join(base, words[index])) not in allowed_scripts:
        if not compact_verb_ok(words, index, base):
            return False
    allowed = [Path(os.path.realpath(state))]
    if scratch is not None:
        # Resolve the scratch path too: an unresolved symlink there would widen
        # the allow-list, the same shape the C-1 fix closed for the scripts.
        allowed.append(Path(os.path.realpath(scratch)))
    for position in range(index + 1, len(words)):
        word = words[position]
        if FD_DUP_RE.match(word):
            continue
        match = REDIRECT_RE.match(word)
        if not match:
            continue
        raw = word[match.end():]
        if not raw and position + 1 < len(words):
            raw = words[position + 1]
            position += 1
        if not raw:
            return False
        target = os.path.realpath(os.path.join(base, raw))
        if target not in SAFE_REDIRECT_TARGETS and not under(Path(target), allowed):
            return False
    return True


def is_handover_call(hook: dict, state: Path, role: str) -> bool:
    """True for the calls the forced-yield deny must let through (documented in
    the module docstring): the handover writes, the reads they need (the harness
    refuses an Edit of a file this conversation did not Read, and resume-read.sh
    prints HANDOFF.md through a Bash call that registers no Read), the
    controller-handover skill, and the ONE atomic `ctl compact` call (or the
    detached launch of compact-resume.sh / clear-resume.sh where the verb cannot
    run).

    `role` decides WHICH plan file is a handover write (plan_path): a role may write only its
    OWN `<state>/<role>/plan.yaml` -- the AGC-43 single-writer rule. CTL-163 moved `main`'s
    plan from `<state>/../plan.yaml` INTO the state tree (`<state>/main/plan.yaml`), and a plain
    `under(state)` root would then let a project role write MAIN's plan -- the very incident
    AGC-43 names. So a plan-file write is admitted ONLY when it is the role's own; every other
    plan under the state root is the documented cross-role residual (`test-ctx-hooks.sh:1405`),
    not a plan write. A Read is wider on purpose: reading another controller's plan is not
    writing it."""
    tool = hook.get("tool_name")
    data = hook.get("tool_input")
    if not isinstance(data, dict):
        return False
    base = hook.get("cwd") if isinstance(hook.get("cwd"), str) else os.getcwd()

    def target_of(value: object) -> Path | None:
        if not isinstance(value, str) or not value:
            return None
        return Path(os.path.realpath(os.path.join(base, value)))

    if tool == "Bash":
        command = data.get("command")
        return isinstance(command, str) and launch_ok(
            command, state, base, target_of(hook.get("scratchpad_dir")))
    if tool == "Skill":
        return data.get("skill") in HANDOVER_SKILLS
    if tool in ("Read", "Write", "Edit", "MultiEdit"):
        target = target_of(data.get("file_path"))
        if target is None:
            return False
        # A PLAN FILE is judged by the SINGLE-WRITER rule, before the broad state root: the only
        # plan a role may WRITE is its own. Without this, moving main's plan into the state tree
        # would hand every role the right to overwrite it (AGC-43, re-armed by CTL-163).
        if target.name in PLAN_FILE_NAMES and tool != "Read":
            # NO ROLE -> NO PLAN (CTL-163 item 1). `plan_path(state, "")` collapses to
            # `<state>/plan.yaml`, which is the FROZEN pre-migration main plan -- the one file this
            # ticket is moving to `<state>/main/`. Without this guard a carrier-less session would
            # be granted a write to it by accident, on the strength of an empty role string.
            if not role:
                return False
            return target == Path(os.path.realpath(plan_path(state, role)))
        roots = [Path(os.path.realpath(state)), Path(os.path.realpath(plan_path(state, role)))]
        if tool == "Read":
            # Read is read-only; it is what the harness needs before an Edit or an
            # overwriting Write of HANDOFF.md/STATE.md/plan.yaml, and the resume flow
            # prints those through resume-read.sh (a Bash call), not a Read (H1).
            # main's plan stays readable for every role: checking what the main
            # controller is doing is not editing it.
            roots.append(Path(os.path.realpath(plan_path(state, "main"))))
        if under(target, roots):
            return True
        if tool == "Read":
            return under(target, [controller_dir()])
        scratch = target_of(hook.get("scratchpad_dir"))
        return scratch is not None and (target == scratch or scratch in target.parents)
    return False


# ------------------------------------------------------- tmux host-server guard
# The Bash tool runs inside a tmux pane, so it inherits TMUX (the socket of this
# cockpit's ONE default server). TMUX_TMPDIR does NOT override that: tmux consults
# it only when it CREATES a server. On 2026-12-13T14:57:16Z a
# `TMUX_TMPDIR=... tmux kill-server` probe, meant to be private, killed the
# default server and every agent/session in this devcontainer. Destructive verbs
# are therefore refused unless the command runs in the lab or binds its own
# socket explicitly. `env -u TMUX` alone is NOT a pass either: it removes the
# inherited hint, then tmux falls back to the SAME default socket path; only
# -L/-S names another server. Both Claude (the PreToolUse hook) and pi (the
# pi-ctl extension) call THIS policy: pi runs `ctx-hooks.py tmux-guard`.
_TMUX_SOCKET = re.compile(r"(?:^|\s)(?:-L|-S|--socket)\s+\S+")
# The lab wrapper is matched only at the START of a segment: `tmux kill-server
# # lab.sh run` must not inherit the exemption, and `lab.sh run -- true; tmux
# kill-server` must still check the second segment.
_TMUX_LAB = re.compile(
    r"^\s*(?:[A-Za-z_][A-Za-z0-9_]*=(?:\"[^\"]*\"|'[^']*'|\S+)\s+)*"
    r"(?:sudo\s+)?(?:[^\s;&|]*/)?lab\.sh\s+run\b"
)
# A reader is not an executor when it only READS the words. Command
# substitution, process substitution, backticks and a reader's own exec hooks
# execute; find/sed/awk/less/more/man themselves can execute, so they are not
# in the benign set.
_TMUX_SUBST = re.compile(r"\$\(|`|<\(|>\(")
_TMUX_READER_EXEC = re.compile(r"--pre(?:\s|=)|--compress-program(?:\s|=)")
_TMUX_BENIGN = {
    "echo", "printf", "grep", "rg", "cat", "head", "tail", "ls", "wc", "sort",
    "uniq", "test", "[", "true", "false", "diff",
    # These target ANOTHER environment (the host or a container), not this
    # cockpit's default server; the supported lab path is `lab.sh run` anyway.
    "mdt", "docker",
}


def _tmux_first_word(segment: str) -> str:
    """The command word of a shell segment, after leading VAR=value assignments."""
    for word in segment.split():
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", word):
            continue
        return word.strip("()'\"")
    return ""


def tmux_guard_reason(hook: dict) -> str | None:
    """A deny reason for a tmux command that could reach the cockpit's default
    server, or None. Fail open: anything unreadable or not a Bash call passes."""
    if str(hook.get("tool_name") or "") != "Bash":
        return None
    data = hook.get("tool_input")
    if not isinstance(data, dict):
        return None
    command = data.get("command")
    if not isinstance(command, str) or not command.strip():
        return None
    if not re.search(r"\btmux\b", command):
        return None
    lab = "scripts/controller/lab.sh"
    has_tmpdir = "TMUX_TMPDIR" in command
    # Split on EVERY shell control operator, including a single `&`: otherwise
    # `true & tmux kill-server` keeps a benign first word in the same segment.
    for segment in re.split(r"[;&|\n]", command):
        # The lab wrapper runs its payload inside the lab, but a command
        # substitution is expanded by THIS shell before lab.sh starts, so a
        # lab-prefixed segment that substitutes is checked normally.
        if not segment.strip() or (_TMUX_LAB.search(segment)
                                   and not _TMUX_SUBST.search(segment)):
            continue
        if not re.search(r"\btmux\b", segment):
            continue
        if has_tmpdir and not _TMUX_SOCKET.search(segment):
            return (
                "TMUX_TMPDIR is NOT isolation here: this Bash tool inherits $TMUX (the default "
                "server's socket) from its pane, and tmux prefers $TMUX over TMUX_TMPDIR, so this "
                f"command would reach the cockpit's real server. Run it in the lab (`{lab} run -- "
                "<command>`), or bind a real private socket: `env -u TMUX tmux -L <unique-name> ...`."
            )
        word = _tmux_first_word(segment)
        if (word in _TMUX_BENIGN and not _TMUX_SUBST.search(segment)
                and not (word in ("rg", "sort") and _TMUX_READER_EXEC.search(segment))):
            continue
        socket = _TMUX_SOCKET.search(segment)
        if re.search(r"\bkill-server\b", segment) and not socket:
            return (
                "`tmux kill-server` is refused in the cockpit: it ends the container's ONE "
                "default server and every session and agent in it (exactly the "
                "2026-12-13T14:57:16Z incident). Run it in the lab "
                f"(`{lab} run -- <command>`), or bind a private socket: "
                "`env -u TMUX tmux -L <unique-name> kill-server`."
            )
        if (re.search(r"\bkill-session\b", segment) and not re.search(r"\s-t\s*\S", segment)
                and not socket):
            return (
                "A bare `tmux kill-session` ends the CURRENT session (and everything in it). "
                "Name the target (`tmux kill-session -t <session>`), run it in the lab "
                f"(`{lab} run -- <command>`), or bind a private socket with `-L`/`-S`."
            )
    return None


PLAN_FILE_NAMES = ("plan.yaml", "plan.yml")


def plan_refusal_note(hook: dict, state: Path, role: str, source: str) -> str:
    """The refusal's plan sentence: the plan file this call NAMED when it named one
    that is not the role's own, then the role's OWN derived path and where the role
    came from. A project controller writing main's `<state>/../plan.yaml` is the
    AGC-43 incident, so the refusal says which file it refused and where that
    session's own plan is (never a bare `plan.yaml` that both roles could read as
    "mine")."""
    own = plan_path(state, role)
    data = hook.get("tool_input")
    target = data.get("file_path") if isinstance(data, dict) else None
    named = ""
    if isinstance(target, str) and target and os.path.basename(target) in PLAN_FILE_NAMES:
        base = hook.get("cwd") if isinstance(hook.get("cwd"), str) else os.getcwd()
        resolved = os.path.realpath(os.path.join(base, target))
        if resolved != os.path.realpath(str(own)):
            named = f" This call named {resolved}, which is NOT your plan file. "
    return f"{named}Your own plan file is {own} (topic {role}, from {source})."


def force_decision(
    hook: dict, state: Path | None, session: str, who: str, fill: int | None,
    limits: tuple[int, int, int, int],
) -> str | None:
    """pre-tool-use of a controller: the deny message, or None to let the call pass.
    Below FORCE_AT the counter is cleared; at or above it the first `grace`
    calls that are not handover calls pass and count, the rest are denied."""
    _inform, _urge, force, grace = limits
    key = state_key(state, "force", session, who)
    if key is None or fill is None:
        return None
    if fill < force:
        try:
            key.unlink(missing_ok=True)
        except Exception:
            pass
        return None
    if state is None:
        return None
    # `hook` and `state` are passed so the RECORDED role can decide (CTL-163 item 1): the session
    # id lives in the hook JSON, and the record lives under the state directory.
    role, role_source = resolve_plan_role(hook, state)
    if is_handover_call(hook, state, role):
        return None
    used = bump_force_count(state, session, who, fill)
    if used <= grace:
        return None
    own = plan_path(state, role)
    # WHERE a scratch file may go, NAMED. The message used to tell the agent "Write/Edit under your
    # scratchpad dir" passes without ever saying where that is, so an agent that did not know guessed
    # `/tmp`, was denied, and lost the compaction (CTL-140, operator-reported 2026-12-18). A deny that
    # names a permission must name the path it grants, or the permission is unusable.
    scratch = hook.get("scratchpad_dir")
    scratch_note = (
        f"and under your scratchpad dir ({scratch})"
        if isinstance(scratch, str) and scratch
        else "and a scratchpad dir was NOT supplied by this harness, but you need none (the payload is STDIN)"
    )
    return (
        f"FORCED YIELD: the context is {fill // 1000}k (limit {force // 1000}k) and the {grace}-call grace is used, so "
        "this tool call is denied. Do this now and nothing else: (1) COMPOSE the handover TEXT -- the "
        "controller-handover skill (or your own judgement) tells you what belongs in it -- and DO NOT WRITE "
        "FILES for it. The `ctl compact` call below WRITES the handoff block, the STATE, the guidance and "
        "the resume prompt itself, so you create NO file. Its `--guidance`/`--prompt` arguments are bare "
        f"file names INSIDE {state} that it writes from your payload: nothing needs to exist beforehand. "
        f"Writing to /tmp or anywhere else is denied. {plan_refusal_note(hook, state, role, role_source)} "
        f"These pass and are NOT counted: Write/Edit under {state}, of {own}, {scratch_note}, "
        "Read under the state dir, any plan file and scripts/controller/, the Skill tool for "
        "controller-handover or controller-self-compact, and this ONE `ctl compact` call. "
        "(2) Give it ONE payload on STDIN, four required section markers in this order: one "
        "'=== HANDOVER ===' block, which must be a NEW '## RESUME HERE #N' where N is the NEXT number "
        "(the verb REFUSES one that is already applied), so read the handoff first if you are unsure; "
        "one '=== GUIDANCE ===' (EMPTY is the normal case); one '=== PROMPT ===' that begins with a "
        "FIRST ACTION; and one '=== STATE ===' holding the NEW state section to APPEND -- prior "
        "sections STAY, and rotation happens only at the FOLD (`--keep` names the sections that "
        "survive it; every other section is MOVED to the archive with a backup, never deleted). "
        "Optional '=== DECISIONS ===' lists decision ids to archive (one per line). Start from this "
        "line, append your payload, then a line that is only SPEC:\n"
        f"{controller_dir()}/ctl compact --self --pane \"$TMUX_PANE\" --state-dir {state} "
        f"{'--topic ' + role + ' ' if role else ''}"
        "--keep 'marker-prefix:## <heading>' "
        "--guidance compact-guidance.txt --prompt compact-prompt.txt --spec - <<'SPEC'\n"
        "(3) end the turn. Every other tool call is denied until the context is below the limit again. "
        "FALLBACK only where the verb cannot run (another harness, or no `ctl` there), launched DETACHED:\n"
        f"setsid nohup {controller_dir()}/compact-resume.sh \"$TMUX_PANE\" {state}/compact-guidance.txt "
        f"{state}/compact-prompt.txt {state}/compact-launch.log >/dev/null 2>&1 &"
    )


def must_keep_note(
    hook: dict, state: Path | None, mode: str, log_path: Path | None, extra: dict | None = None,
) -> None:
    """Log one event's shape (never its content: no secrets, no env values)."""
    log(log_path, {
        "ev": mode, "keys": sorted(k for k in hook if k), "state": str(state or ""), **(extra or {}),
    })


# ---------------------------------------------------------------- entrypoint


def run(mode: str, args: argparse.Namespace) -> int:
    try:
        hook = json.load(sys.stdin)
        if not isinstance(hook, dict):
            hook = {}
    except Exception:
        hook = {}
    if mode == "tmux-guard":
        # A harness-facing CLI (pi-ctl's bash tool_call): one policy, one owner.
        command = hook.get("command")
        if command is None:
            data = hook.get("tool_input")
            command = data.get("command") if isinstance(data, dict) else None
        reason = tmux_guard_reason({"tool_name": "Bash", "tool_input": {"command": command}})
        print(json.dumps({"block": reason is not None, "reason": reason or ""}))
        return 0
    state = resolve_state_dir(args, hook)
    if mode == "plan-path":
        # The derived plan path, printed for the bash reader (resume-read.sh): ONE
        # function answers both, so the plan a controller is SHOWN and the plan it
        # may WRITE cannot become two different files (AGC-43). Refuse rather than
        # guess when the state directory or the role name is unusable: the caller
        # prints what it could not learn instead of a plan path that may be wrong.
        if state is None:
            print("plan-path: no state directory (pass --state-dir or set CTX_STATE_DIR)", file=sys.stderr)
            return 2
        name = (args.role or "").strip()
        if name and not ROLE_NAME_RE.fullmatch(name):
            print(f"plan-path: not a plain role name: {name!r}", file=sys.stderr)
            return 2
        # NO ROLE -> NO PLAN PATH, and say so (CTL-163). `plan_path(state, "")` would
        # realpath to `<state>/plan.yaml`, a file no role owns any more; printing it would be a
        # path the caller cannot justify. The reader (`resume-read.sh plan-path <role>`) always
        # names a role, so this branch is the FORCED-YIELD line's own case: it names `--state-dir`
        # and no topic name, and used to be resolved to `main` by `derive_role`'s old identity rule.
        role = name or resolve_plan_role(hook, state)[0]
        if not role:
            print("plan-path: no topic carrier (CTX_TOPIC/PI_CTL_NAME/<session>/topic) was set and no "
                  "topic was named, so a topic's plan path cannot be derived; pass --topic", file=sys.stderr)
            return 2
        print(plan_path(state, role))
        return 0
    log_path = resolve_log(args, state)
    global ACTIVE_LOG
    ACTIVE_LOG = log_path
    transcript = transcript_of(hook)
    fill = last_assistant(transcript)[0]
    repo = resolve_repo_root(args, state)
    # The role decides WHICH handover: a project controller must not be handed main's (AGC-41).
    # The SOURCE is carried too (CTL-161(c)): "default" means NO role carrier was set, which the
    # summariser note must say out loud rather than present as a real role. CTL-163 item 1: the
    # role can now be EMPTY, and empty is not `main`.
    role_name, role_source = resolve_plan_role(hook, state)
    handoff = resolve_handoff(args, state, role_name)
    budget = args.budget_tokens or env_int("CTX_READBACK_BUDGET_TOKENS", READBACK_BUDGET_TOKENS)
    tail = args.tail_prose_tokens
    if tail is None:
        tail = env_int("CTX_READBACK_TAIL_PROSE_TOKENS", READBACK_TAIL_PROSE_TOKENS)
    goal_file = args.goal_file or os.environ.get("CTX_READBACK_GOAL_FILE") or None
    kind = session_kind(args, hook)
    # The goal anchor (the session's first prompt) is for SPAWNED/targeted
    # sessions or an explicit flag; a controller's anchor is its plan.yaml.
    goal_prompt = (
        args.goal_prompt or truthy(os.environ.get("CTX_READBACK_GOAL_PROMPT"))
        or kind == "spawned"
    )
    patterns = [p for p in (
        *args.redact_pattern,
        *(os.environ.get("CTX_READBACK_REDACT_PATTERNS") or "").splitlines(),
    ) if p.strip()]
    flags = extra_flags(goal_file, goal_prompt, patterns)
    timeout = args.timeout
    if timeout is None:
        timeout = float(env_int("CTX_READBACK_TIMEOUT", int(READBACK_TIMEOUT_SECONDS))) if os.environ.get(
            "CTX_READBACK_TIMEOUT"
        ) else READBACK_TIMEOUT_SECONDS
    timeout = max(1.0, min(float(timeout), HARD_TIMEOUT))
    extract = resolve_extract(args)
    now = time.strftime("%H:%MZ", time.gmtime())

    if mode == "statusline":
        print(f"{now} ctx {fill // 1000}k" if fill is not None else f"{now} ctx ?")
        return 0

    if mode == "stop":
        must_keep_note(hook, state, "Stop", log_path)
        who = str(hook.get("agent_id") or "main")
        session = str(hook.get("session_id") or "x")
        limits = controller_limits()
        reason = (
            None if session_kind(args, hook) == "spawned"
            else stop_block_decision(hook, state, session, who, fill, limits)
        )
        if reason is not None:
            log(log_path, {"ev": "stop-block", "ctx": fill, "force": limits[2]})
            print(json.dumps({"decision": "block", "reason": reason}))
            return 0
        note = f"[{now} ctx {fill // 1000}k]" if fill is not None else f"[{now} ctx ?]"
        print(json.dumps({"systemMessage": note}))
        return 0

    if mode == "post-tool-use":
        who = str(hook.get("agent_id") or "main")
        kind = session_kind(args, hook)
        session = str(hook.get("session_id") or "x")
        limits = controller_limits()
        soft = soft_threshold()
        must_keep_note(hook, state, "PostToolUse", log_path, {
            "ctx": fill, "kind": kind, "soft": soft, "inform": limits[0], "urge": limits[1], "force": limits[2],
        })
        note = pressure_note(fill, state, who, kind, soft=soft, handoff=handoff, session=session, limits=limits)
        if note is None and kind != "spawned" and fill is not None and fill >= limits[2] and state is not None:
            # Between the 50k notes: how many grace calls are left before the denies start.
            left = max(0, limits[3] - force_count(state, session, who))
            note = (f"[ctx {fill // 1000}k] FORCED YIELD: {left} grace tool calls left, then every call except the "
                    "handover writes and the `ctl compact` call is denied. Write the handover and hand "
                    "it to `ctl compact --self --keep 'marker-prefix:## <heading>' --spec -` in ONE call now "
                    "(`--no-resume` saves without resuming).")
        # The estate digest rides the SAME delivery (AGC-52): a different class of information
        # from the pressure ladder, so both may fire; the pair is bounded to the one cap.
        digest = estate_note(args, state, session, who, now=args.estate_now)
        if digest is not None:
            note = digest if note is None else note + "\n\n" + digest
        if note is not None:
            note = bounded_note(note)
        if note is None:
            return 0
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse", "additionalContext": note,
            },
        }))
        return 0

    if mode == "pre-tool-use":
        # The tmux host-server guard runs for EVERY Bash call, including spawned
        # agents and below the forced-yield threshold. Fail open on its own errors.
        tmux_reason = tmux_guard_reason(hook)
        if tmux_reason is not None:
            record_blocked(log_path, hook, tmux_reason)
            log(log_path, {"ev": "tmux-deny", "tool": hook.get("tool_name")})
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny",
                "permissionDecisionReason": tmux_reason,
            }}))
            return 0
        # The forced yield. Fail open: any trouble reading the fill or the state denies nothing.
        if session_kind(args, hook) == "spawned":
            return 0
        reason = force_decision(hook, state, str(hook.get("session_id") or "x"),
                                str(hook.get("agent_id") or "main"), fill, controller_limits())
        if reason is None:
            return 0
        record_blocked(log_path, hook, reason)
        log(log_path, {"ev": "force-deny", "tool": hook.get("tool_name"), "ctx": fill})
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason,
        }}))
        return 0

    if mode == "session-start":
        source = str(hook.get("source") or "startup")
        if source == "compact":
            write_compact_receipt(args, hook, log_path)
        if state is None:
            log(log_path, {"ev": "SessionStart", "source": source, "error": "no state dir"})
            return 0
        # A compaction or a restart starts a new fill band: this session's grace
        # count is dropped, so the first post-resume call cannot be denied on a stale
        # pre-compaction count (review M2; the fill itself is re-derived from the new
        # transcript, whose backward scan stops at the compact_boundary).
        drop_force_files(state, safe_id(hook.get("session_id")))
        # CTL-227: the launch path unsets CLAUDE_CODE_SESSION_ID, so this hook is where the
        # harness session_id and the role meet -- refresh the session's sessions/index.tsv row
        # (via ctl-compact.register_session, fail-open) when its directory exists under sessions/.
        # REVIEW FINDING 5: a managed launch (claude-window.sh, the Pi launcher) owns the
        # registration and commits it only after confirmed readiness; its panes export
        # CTL_REGISTER_DEFERRED=1, the SAME deferred ownership contract Pi's recordRoleForSession
        # honours (core.mjs). With it set this hook must NOT write sessions/index.tsv: a startup or
        # resume hook firing before the launch waiter commits would publish a prepared session the
        # launch has not confirmed. Direct/legacy wiring (variable unset) keeps the refresh.
        deferred = (os.environ.get("CTL_REGISTER_DEFERRED") or "").strip() == "1"
        if (not deferred and role_name
                and ROLE_NAME_RE.fullmatch(safe_id(hook.get("session_id")))):
            register_session_dir(state, role_name, state / "sessions" / safe_id(hook.get("session_id")))
        if deferred:
            log(log_path, {"ev": "session-index", "deferred": True, "topic": role_name,
                           "session": safe_id(hook.get("session_id"))})
        # Every source (compact, resume, startup) gets the same text: a resumed
        # session needs the artifact as much as an automatically compacted one.
        # The settings matcher (`compact`) decides which events fire at all.
        print(session_start_text(
            state, log_path, extract, transcript, budget, tail, flags, source, handoff,
            safe_id(hook.get("session_id")), repo, timeout,
        ))
        return 0

    if mode == "pre-compact":
        must_keep_note(hook, state, "PreCompact", log_path)
        # The grace counter belongs to the fill band that is ending: drop it now, so a
        # stale count is gone even if the SessionStart hook is skipped or arrives late
        # (review M2).
        drop_force_files(state, safe_id(hook.get("session_id")))
        explicit = args.session_kind or os.environ.get("CTX_SESSION_KIND")
        role_env = (os.environ.get("CTX_HOOK_ROLE") or "").strip().lower()
        if (hook.get("agent_id") or role_env == "agent") and not explicit:
            # A compaction inside an Agent-tool subagent, or in a spawned
            # top-level session (CTX_HOOK_ROLE=agent), builds no readback; an
            # explicit CTX_SESSION_KIND / --session-kind still does.
            log(log_path, {"ev": "readback", "skipped": "subagent compaction",
                           "agent_id": str(hook.get("agent_id"))})
            return 0
        if state is None or not transcript:
            result = {"ok": False, "path": "", "reason": "no transcript or state directory",
                      "command": [], "n": 0, "estimated_tokens": 0}
            log(log_path, {"ev": "readback", **result, "trigger": hook.get("trigger")})
            print(summariser_note(result, state or Path("."), handoff_note(handoff, repo, role_name, role_source)))
            return 0
        session = safe_id(hook.get("session_id"))
        result = build_readback(
            extract, transcript, state, budget, tail, timeout, log_path, flags, session,
            bool(patterns),
        )
        prune(state, session)
        print(summariser_note(result, state, handoff_note(handoff, repo, role_name, role_source)))
        return 0

    # Unknown or missing mode: log and stay silent.
    log(log_path, {"ev": "unknown-mode", "mode": mode})
    return 0


def main(argv: list[str]) -> int:
    try:
        mode, args = options(argv)
    except SystemExit:
        return 0  # a bad flag must not fail the session
    except Exception:
        return 0
    try:
        return run(mode, args)
    except Exception as exc:  # never disturb the session
        try:
            log(ACTIVE_LOG, {"ev": "hook-error", "mode": mode, "err": repr(exc)[:200]})
            if mode == "session-start":
                # The recovery read must never go silent: say how to build it.
                print(
                    "The controller hook failed unexpectedly; build the readback by hand: "
                    "nyxloom-harness extract <session.jsonl> --preset readback "
                    "--budget-tokens 30000 > readback-N.md"
                )
        except Exception:
            pass
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
