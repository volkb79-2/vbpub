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

**2026-12-24** — THIRD reproduction, MEASURED 2026-12-24 on 0.13.1.dev7954+g61e67476f at tree `ff9bd7f09`, independently reached by the controller-migration session that also needed a bounded codex extract. Nothing has moved: `presets.py:132` is still `formats=("claude-code", "pi")` and `cli.py:1276` still hardcodes `("--successor-brief", ("claude-code",) if successor else ())`, so the 2026-12-23 note's anchors are still exact.

Live arms, one codex rollout jsonl (51,477 B, `~/.codex/sessions/2026/12/23/rollout-…01a2a066….jsonl`): (1) `--successor-brief --format codex` => rc=1, "does not support 'codex' yet -- supported formats: claude-code"; (2) `--preset successor --format codex` => rc=1, same gate; (3) `--preset readback --format codex` => rc=1, "supported formats: claude-code, pi"; (4) `--format codex --profile operator-review` => rc=0, 10,788 B, header `format=codex marker=11`. Installed `presets.py` and the tree file are byte-identical (md5 c4e54eb0264ad74e1bdab967847ea24c), so the read is of the code the CLI runs.

TWO CORRECTIONS TO THE PREVIOUS NOTE, both measured, both matter to whoever implements this:

(a) "The readback and successor layouts, not the adapter, are what exclude codex" is only true of the FIRST gate. Readback refuses codex on THREE independent gates, and the preset's own `formats` is just the first to fire: it sets `tool_calls='intent'` (blocked by `TOOL_CALL_FORMATS = ("claude-code", "pi")`, `cli.py:965`, gate at 1290) and `agent_comms='full'` (blocked by `AGENT_COMMS_FORMATS = ("claude-code", "pi")`, `cli.py:966`, gate at 1294). Measured in isolation: `--format codex --tool-calls intent` => rc=1; `--format codex --agent-comms full` => rc=1. So widening `Preset.formats` ALONE changes nothing user-visible — a fix has to decide each of the three, and the honest options differ (tool-call rendering for readback is the `intent` line the codex adapter may well be able to produce; agent-comms=full is a pi/claude record type). This is a REASON the narrow ask should be scoped to the layout, not to the format tuple.

(b) The refusal hint is shared and names ONE file for TWO presets. `cli.py:1281` prints `(see session_extract/stopstate.py)` for both the `--preset <name>` and the `--successor-brief` arms alike. For successor that is accurate; for readback it is wrong — `grep -c readback stopstate.py` = 0, and the readback layout lives in `select.py` (`readback_select`, `_readback_category`, `readback_candidate_count`) and `render.py` (`readback_footer`). The hint sends an implementer to the module that does NOT own the gate's subject, which is the same wrong-pointer class as a refusal naming a placeholder that does not exist. Cheap fix, and it should ride along with this entry.

REMAINING ASK unchanged otherwise: let readback accept codex once the delta/prose layout and the two downstream value gates are settled; keep `--successor-brief` claude-code-only while its first section IS a Claude Code `user` record. Oracle that a wrong implementation cannot satisfy: a codex fixture whose bounded prose extract is non-empty (already proven above, arm 4) AND whose readback either succeeds or refuses naming the codex-specific LAYOUT/RECORD gap — never merely the supported-formats list, and never with a hint pointing at a module that does not implement it.
