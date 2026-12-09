---
kind: backlog-entry
schema_version: 1
id: NL-84
title: "Recover lost controller state (HANDOFF/STATE blocks) from Claude Code session transcripts"
status: open
type: "enhancement"
severity: "medium"
component: "successor-recovery"
provenance: "vbpub-cmru, 2026-12-05, after a peer session overwrote .controller-state/HANDOFF.md"
filed_date: "2026-12-05"
---

## Observed mechanism and reproduction

A controller's living state file can be destroyed by a concurrent session writing to the wrong
file. Measured 2026-12-05: a `vbpub-rollback` sub-controller appended its own block into the MAIN
controller's `.controller-state/HANDOFF.md`, shrinking it from 587,716 B to 197,543 B and losing
blocks #26-#92. The file carries the peer's own DAMAGE NOTICE at its head.

Nothing in the shipped toolchain recovers this. `nyxloom extract` does **not** exist in 0.13.0
(the CLI offers only lint/init/onboard/backlog/usage), so the `nyxloom-successor` skill's
`extract --successor-brief` documented in repo memory cannot run against this install.

## What actually works (manual, verified 2026-12-05)

Claude Code persists each session at `~/.claude/projects/<project>/<sessionId>.jsonl`. A block
appended to a state file appears there TWICE: as the text the model SENT (tool_use input) and as
the file content echoed back (tool_result). An overwritten block is therefore recoverable from the
transcript of the session that wrote it.

Recipe used: parse each jsonl line; walk every string value; match `^## RESUME HERE #(\d+)`; take
the text from that header to the next `\n## ` or `\nSTATE_EOF`; keep the LONGEST match per block
number; write one file per block. Result: 11/11 blocks of one session recovered verbatim
(32,594 chars).

## The trap that makes a naive cross-session grep WRONG

Block numbers are NOT unique across handover files. `core/STATE.md`, `platform/HANDOFF.md` and the
main `HANDOFF.md` each have their own `RESUME HERE #84`. A sweep across all transcripts returned 67
"blocks #26-#92" of which most belonged to OTHER controllers. Recovery MUST key on
(handover file, block number); the writing session is the only trustworthy donor for that file's
blocks. Offer the recovered text as evidence, never as a silent reconstruction.

## Wanted

A supported command, e.g. `nyxloom extract --state-recovery <file> [--block N] [--session ID]`:
- scan `~/.claude/projects/**/*.jsonl` for the text of the named state file, matching the ABSOLUTE
  PATH in the tool_use/tool_result pair rather than the block header alone,
- emit blocks keyed by (file, number), preferring the session that authored them,
- print a coverage report (recovered N of M, and which numbers remain absent),
- NEVER fabricate a block that was not found; report the gap.

## Prevention (worth more than the recovery)

The root cause is ownership, not recovery: sub-controllers must write
`.controller-state/handovers/vbpub-<role>-successor.md` and never the main HANDOFF.md. A guard
refusing an append to HANDOFF.md from a session whose role is not `vbpub-main-controller` would
prevent the loss rather than repair it. Until that exists, every controller brief should say
explicitly which file is the sub-controller's own.

## Updates

**2026-12-05** — DATED UPDATE 2026-12-05 — the supported search base exists: `nyxloom-harness` (SEPARATE CLI from `nyxloom`).
`nyxloom-harness search` indexes Claude/Codex/OpenCode transcripts and prints session ids + file mtime +
matched words, NEVER transcript text; `nyxloom-harness extract SESSION_ID` returns the text (with
successor/readback/watch presets, and `--since`/`--until`/`--max-time-minutes` bounds).

Because `search` has no date filter, a per-block sweep must bound itself. The working shape (measured 2026-12-05,
PID 3924515, still running): one invocation per block number —

    nyxloom-harness search "RESUME HERE <n>" --client claude --fast --progress quiet --no-color

~2-3 h for 67 blocks because each call re-indexes the corpus. Results are tab-separated
`block<TAB>session-ids` and the run ends with a `COMPLETE` line so a watcher can wait on it.

MEASURED COVERAGE — do not over-promise recovery. Pairing each Read/Bash tool_use with its matching
tool_result and filtering to reads of the real `.controller-state/HANDOFF.md` recovered only **5 of 67**
lost blocks (#26, #65, #67, #70, #71). Claude Code truncates large tool results, so no single session read
held the whole file. A sweep that ignores the tool_use/tool_result pairing reports 67/67 and is WRONG: those
blocks come from `assay/HANDOFF.md`, `platform/HANDOFF.md` and `core/STATE.md`, which carry the same numbers.

CONCLUSION for the tool design: `search` alone is not recovery. Recovery needs (a) per-block search to
candidate sessions, then (b) `extract` those sessions and (c) a pairing-aware scan for text that actually
came from the target file, then (d) a coverage report that STATES the gap. Step (c) is what stops the
collision from being reported as success.

**2026-12-05** — DATED UPDATE 2026-12-05T10:00Z — SEARCH-ONLY RECOVERY IS A FALSE POSITIVE; measured twice.

Attempt 1 (67 harness invocations, one per block, PID 3924515): every block number 26..92 returned the IDENTICAL
20-session list. `nyxloom-harness search --fast` is approximate raw-token matching, so 'resume', 'here' and any
number token match every transcript containing the controller wrapper template. It reported 67/67 found and every
hit was wrong.

Attempt 2 (trustworthy tie): accept block text ONLY when the same jsonl record also names
/workspaces/vbpub/.controller-state/HANDOFF.md. Result: 0 of 67 recovered. Paired tool_use/tool_result scanning
gives a ceiling of 5 of 67 fragments (#26, #65, #67, #70, #71).

Plain `grep -l 'RESUME HERE #<n>\\b' *.jsonl` DOES discriminate (different session sets per block) and is a
good CANDIDATE FINDER — but bodies found there mostly belong to assay/HANDOFF.md, platform/HANDOFF.md and
core/STATE.md, which carry the same block numbers.

DESIGN CONSEQUENCE for the proposed command: --fast/token search must NOT be the recovery primitive. A recovery
tool needs literal whole-header matching for candidate finding, then extraction, then a PATH-TIE requirement (the
record must name the target file), then a stated coverage gap. Without the path tie the tool will confidently
report success on a total loss. Add that as an acceptance test: a fixture where the block exists only under a
DIFFERENT file's numbering must be reported MISSING, not recovered.
