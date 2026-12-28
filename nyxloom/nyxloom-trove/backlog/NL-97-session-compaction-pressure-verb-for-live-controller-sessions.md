---
kind: backlog-entry
schema_version: 1
id: NL-97
title: "Session compaction-pressure verb for live controller sessions"
status: open
type: enhancement
severity: medium
component: harness
context_estimate: medium
provenance: "Operator steering 2026-12-13/14 (agctl DECISION-route-selection-and-roles §13.2, AGC-16); controller measurement 2026-12-14"
filed_by: "controller"
priority: 2
filed_date: "2026-12-14"
---

## Problem

Compaction in this estate is triggered by coarse, model-blind thresholds —
the typed `context.controller.inform_tokens` / `urge_tokens` / `force_tokens` in
`agctl/src/agctl/controller.defaults.toml` (`200000 / 250000 / 300000`; the
`context-policy.json` that used to hold them is RETIRED, Step 7C C1) applied by
`scripts/controller/hooks/ctx-hooks.py`. None of
them measures the session that is running. The operator's framing
(2026-12-13): *"if we want some analysis (and we do, e.g. for estimating the
optimal compaction point, so we can dynamically inform on compaction pressure
towards self-compaction), we want dynamic analysis of the session file
(currently territory of `nyxloom-harness` but might need new features for
this)"*, and on 2026-12-14: *"it actually depends on the cost model of the
used model, different optimal compaction points! why agctl should analyse
live controller sessions and report on it to the controller"*.

The same day's measurement shows why the threshold alone cannot work: a
claude-od session resolves to model id `deepseek-v4.1-flash-eco`, whose
`autoCompactWindow` is 300000, while Claude Code displays `sonnet[1m]` (an
alias plus a 1M guess for an unknown id). The operator saw `1% until
auto-compact` at ctx 263k. Two denominators were in play at once, and the
absolute ladder had no way to know which one was real.

## Wanted

`nyxloom-harness` gains the measurement; the controller consumes it and
**does not grow a second transcript parser** (record §13.2).

1. A **`pressure`** output over an existing verb family — `jsonl-metrics.py`
   already has `curve`, `orient`, `boundaries`, `threshold`, and
   `nyxloom-harness extract` already reads Claude / pi / codex sessions —
   reporting, for one live session:
   - current fill (the harness's own token count, not an estimate),
   - growth per tool call (the hook already computes this over the session's
     own last 20 calls),
   - projected tool calls to a caller-supplied ceiling,
   - the ceiling actually in force **and where it came from** (per-model
     setting, top-level setting, or the unknown-model guess), because
     reporting a percentage against an unstated denominator is the defect
     above.
2. A **"good compaction point"** signal: the last checkpoint/boundary
   (`extract`'s `boundaries`, `compact_boundary` rows) plus whether the
   session is at a semantic boundary. The tag half of this is AGC-25 —
   without a session state tag this signal remains a heuristic.
3. **Follow mode** so the controller is informed without polling a whole
   file: `extract --follow` already reads only appended payload plus bounded
   fingerprints; the pressure reader should share that shape.
4. The reader is **harness-generic** (Claude `.jsonl`, pi session, codex
   rollout) and reports `unknown` when a harness's file cannot be read; the
   coarse typed `context.controller.*` thresholds remain the declared fallback.

## Why it belongs here and not in `scripts/controller`

`nyxloom/tools/jsonl-metrics.py` is the measured tool for exactly this
(Claude usage projection, per-call growth, boundary detection), and the
user-global rule is that a tool finding about a tool is filed in the tool's
own backlog. A second parser in the controller kit would drift from this one
the way NL-96 records two sanitizers drifting.

## Acceptance sketch

- `jsonl-metrics.py pressure <session.jsonl> --ceiling 300000` prints one
  small aggregate block (fill, growth/call, calls-to-ceiling, ceiling source,
  last boundary age) and no transcript text.
- A fixture test with a synthetic transcript whose usage rows and
  `compact_boundary` rows are known proves the four numbers.
- `ctx-hooks.py` can call it instead of recomputing growth itself, and its
  note names the denominator it used.

Related: AGC-16 (agctl backlog, the consumer request), AGC-25 (session state
vocabulary), NL-95 (one closed cell-state model for usage-report tokens — the
same "state the denominator" discipline in the rendering layer).
