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
