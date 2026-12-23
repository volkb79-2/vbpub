---
kind: backlog-entry
schema_version: 1
id: NL-31
title: "Extract tool-call/error/ledger/stop-state/successor-brief features are Claude-Code-only (Codex and OpenCode adapters)"
status: open
type: "feature"
severity: "medium"
component: "session_extract"
provenance: "nyxloom SUCCESSOR package 2026-10 (E-020)"
filed_by: "Claude Sonnet (SUCCESSOR implementer)"
filed_date: "2026-10-06"
---

**Observed mechanism.** The SUCCESSOR package (nyxloom-successor-2026-10) added `--tool-calls`, `--tool-errors`, `--stop-state`, `--successor-brief`, the whole-session ledger and the external-effects bucket to `nyxloom extract`. They are implemented for the Claude Code adapter only (`src/nyxloom/session_extract/adapters/claude_code.py`, `ledger.py`, `stopstate.py`, `successor.py`); the guards in `cli.py` `_extract_guard` refuse the options for other formats. Codex and OpenCode subagent/session transcripts get none of it.

**Why nyxloom owns it.** The extract is nyxloom's own mechanical-handoff surface (E-009, E-015, E-020); a successor from a stopped Codex or OpenCode agent has the same need (what was run, what failed, what was in flight).

**Proposed contract.** Per adapter, map the harness's tool-call and tool-result records onto the shared `toolresult.py` helpers (`tool_intent`, `summarize_call`, `is_failed`), emit STOP events for the harness's own interrupt records, and let `ledger.session_ledger()` read Bash-equivalent commands. Until an adapter does, the CLI keeps refusing the option with a message naming the format.

**Oracles.** One anonymised fixture per harness with a failed tool result, an interrupt, and an external-effect command; the extract shows the error line, the STOP marker and the ledger effect. A controlled wrong implementation (adapter that ignores `is_error`) must fail the error test.

**Spec owner.** `src/nyxloom/session_extract/README.md`, `docs/CLI-REFERENCE.md` option matrix.

## Updates

**2026-12-23** — SECOND REPRODUCTION, MEASURED 2026-12-23 on 0.13.1.dev7954+g61e67476f, from the controller migration: the gap is NARROWER than 'all Codex extract' and the plain path DOES work. (1) extract --successor-brief --format codex => REFUSED: 'does not support codex yet -- supported formats: claude-code'. (2) extract --preset readback --format codex => REFUSED: 'supported formats: claude-code, pi'. (3) extract --format codex --prose-only --max-words 300 --max-checkpoints 2 => WORKS, 2618 B on the SAME transcript. Source-confirmed mechanism: cli.py:1273-1281 gates per-preset, with --successor-brief hardcoded to ('claude-code',) at cli.py:1276 (its first section IS a Claude Code user record), and presets.py:132 gives readback formats=('claude-code','pi'). So the readback and successor layouts, not the adapter, are what exclude codex. Why it matters: --successor-brief emitted 1.8 MB and readback 87 KB on a 692 MB / 133,522-record codex thread, so neither bound is usable for priming a successor anyway; the bounded prose form above (~2-5 KB) is the practical path a controller needs, and it already works. The remaining ask is narrow: let readback accept codex (its delta/prose layout is format-agnostic), and keep successor-brief's claude-code-only gate unless its Claude-Code-shaped first section gets a codex equivalent. Witness a wrong implementation cannot satisfy: a codex fixture whose bounded prose extract is non-empty AND whose readback either succeeds or refuses with a reason naming the codex-specific layout gap, not just the format list.
