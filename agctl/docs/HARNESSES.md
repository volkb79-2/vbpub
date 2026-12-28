# Harnesses — the canonical feature comparison

**This table is the ONE place that says what each harness can and cannot do in this estate.**
When a capability, a threshold, a helper or a policy spans both harnesses, the entry here is
the truth and every other doc points at it instead of restating it. A change that moves a
capability MUST move this row in the same commit; a code comment that contradicts a row here
is the defect, not the row.

Measured 2026-12-18 on harness `claude` 2.1.347 and `pi` 1.8.0. Every cell carries its
evidence as a `file:line` or an offset in the installed binary. `MEASURED` = observed in the
installed harness or a real transcript; `INFERRED` = read from strings/code, not executed.

## 0. The estate's standing decision, and the gap that prompted this change

**Operator decision (2026-12-18, verbatim):** "we defined claude as first grade harness to be
supported". Claude Code is the harness the operator talks to, the one every controller session
runs in, and the one that must not be second-class.

**What the shipped code supports now is Pi and Claude Code; Codex still has no enabled pair:**

```python
# agctl/src/agctl/capability.py:36-49
HARNESS_DIALECTS: Mapping[str, frozenset[str]] = {
    "pi": frozenset({"openai-codex", "openai-compatible"}),
    "claude": frozenset({"anthropic", "openai-compatible"}),
}
DIALECT_NAMES: frozenset[str] = frozenset(
    dialect
    for dialects in HARNESS_DIALECTS.values()
    for dialect in dialects
)
```

The old Pi-only comment and refusal are gone. The `accounts` registry already knew `claude`;
this row closes the mismatch by allowing Claude routes with its declared dialects, while
`codex` remains unsupported. `/workspaces/vbpub/scripts/controller/**` still has its own
adapter halves (`h-claude-*.sh` and `h-pi-*.sh`); this change updates agctl's route capability
validation and does not change those launchers or the shipped default route.

## 1. Launch and drive a session

| capability | Claude Code | pi | evidence |
|---|---|---|---|
| launch a new session | yes, `claude-window.sh` / `h-claude-new.sh` | yes, `pi-ctl-launch.sh` / `h-pi-new.sh` | both in `scripts/controller/`; codex controller start: `codex-window.sh` (`ctl -H codex start`, CTL-236; brief-pasting worker: `codex-tmux.sh`) |
| send a prompt into a running session | yes, tmux `send-keys` | yes, `pi-ctl-send.sh` (RPC) | `h-pi-send.sh` |
| resume a prior session | yes, `--resume` / `/clear`+prime | yes, `resume <thread>` | `h-claude-new.sh`, `pi-rpc-driver.py` |
| headless one-shot | yes, `claude -p` | yes, `pi -p` | `docs/design/ctlstat/HARNESS-COMPACTION-CHECKLIST.md:39-40` |
| provider dialect pairs loadable by agctl | `claude/anthropic`, `claude/openai-compatible` (INFERRED) | `pi/openai-codex`, `pi/openai-compatible` (INFERRED) | `agctl/src/agctl/capability.py:36-49`; `agctl/src/agctl/providers.py:50,60` |
| a WRAPPER records the run | yes, `h-claude-job.sh`, `h-claude-review.sh` | yes, `h-pi-job.sh`, `h-pi-review.sh` | — |
| shared placement adapter (`agctl.harnesses`, AGC-84) | **capability-only declared**: no operation claimed, `supported=false` (`claude-window.sh` remains the launch owner); a placement request refuses naming the obstacle | **supported**: launch, steer, state, abort, resume, readiness, compact over `scripts/controller/pi-rpc-driver.py` | `agctl/src/agctl/harnesses/{__init__,pi,claude,codex}.py`; DESIGN §14.3; `codex` is also capability-only (`codex-window.sh`/`codex-tmux.sh` are shell-owned, CTL-236) and `opencode` is unsupported for controller placement |

## 2. Context pressure, the yield, and compaction — the cells that differ most

| capability | Claude Code | pi | evidence |
|---|---|---|---|
| a live context gauge | harness `[context]` notes driven by the ladder | the same notes, from a pi extension | `ctx-hooks.py`, `pi-ctx-note-extension.js` |
| **a compaction THRESHOLD it honours** | **NONE** — the ladder's first advice is `inform_tokens` **200k**, and no Claude-side file reads `compact_at_tokens` | `force_tokens` **300k** via `pi-ctl` (`compactAt`/`forceAt` = `controllerPolicyValue("force_tokens")`; `PI_CTL_COMPACT_AT` overrides per run). `compact_at_tokens` **150k** is now only the keepalive watcher's idle-compact gate (`ctl-keepalive.sh`), not a compaction trigger | `pi-ctl/core.mjs` `CONFIG_DEFAULTS.compactAt`; `controller.defaults.toml` `context.controller.*` (the retired `context-policy.json`'s `controller` block); DEC-015 |
| self-compaction | the agent calls `ctl compact` at a boundary (ONE call, `--spec -`) | **pi-ctl does it itself** at turn end (`agent_end`) once fill >= `compactAt` (the policy force line) | `pi-ctl/core.mjs` `triggerSelfCompaction` on `pi.on("agent_end")` |
| voluntary yield | n/a — a controller compacts, it does not yield | the YIELD block + priming brief (`/E-021/`) | `implementer-yield-block.md` |
| **harness AUTO-compaction** | **exists**: `autoCompactEnabled` (default true) + `autoCompactWindow`; **disabled in this estate 2026-12-18, restated 2026-12-25 (DEC-015)**, see §3 | **disabled in this estate 2026-12-25 (DEC-015)**: `~/.pi/agent/settings.json` `compaction.enabled false`; pi-ctl compacts at the policy force line at `agent_end`, above | harness strings: "autoCompactEnabled setting + DISABLE_AUTO_COMPACT / DISABLE_COMPACT env"; `~/.pi/agent/settings.json` |
| **harness IDLE compaction** | **exists** (`idleCompaction`, default true) and fires at the WINDOW after **cache expiry**, never on opportunity | n/a | strings `tengu_idle_compact_fired`, `compacted_after_cache_expiry`; two real cases measured in `.claude/projects/` with NO user turn, ~3300 s and ~3107 s after turn end |
| measured auto-compact trigger | preTokens **266,691-267,825** on a 300k window (~33k summary buffer); 580 boundaries, NONE below it | — | transcript scan 2026-12-18 |
| **mechanical backstop at the limit** | **BUILT**: `stop` mode emits `{"decision":"block","reason":...}` naming `ctl compact --self … --spec -` when a top-level controller's turn ends at fill >= `force_tokens` (300k): once per fill band, suppressed by `stop_hook_active: true`, fail open (pre-tool-use deny after the 15-call grace remains the in-turn stop) | **BUILT**: `tool_call` guard at fill >= `force_tokens` (300k) lets `force_grace_calls` (15) calls pass, then blocks every call except the handover path (one bare `ctl compact ...` of this checkout, reads under the state dir / role HANDOFF/STATE/DECISIONS, controller-handover or controller-self-compact skill, write/edit of the role's HANDOFF.md/STATE.md); resets on `session_start`/`session_compact`/below force; fail open; ending the turn is never blocked (`agent_end` compacts) | `pi-ctl/core.mjs` `forceGuardDecision` / `forceBlockReason`; `pi-ctx-note-extension.js`; DEC-015 |
| can an OUTSIDE process compact it? | no CLI subcommand; two routes only: `claude -p --resume <id> "/compact …"` (idle session), or type `/compact` into the pane | `ctx.compact()` in-process | `claude --help` Commands list |

**The numbers, never to be collapsed (DEC-015, 2026-12-25 — ONE policy):** both controllers
share `force_tokens` **300k**; Claude's ladder first advises a stop at `inform_tokens` **200k**
and urges at `urge_tokens` **250k**, and pi-ctl's notes carry the same ladder. At 300k both
harnesses have a mechanical stop after a `force_grace_calls` **15** grace (Claude:
PRE-TOOL-USE deny + Stop `decision:block`; pi: `tool_call` block, then `agent_end` compaction).
`compact_at_tokens` **150k** is only the keepalive watcher's idle-compact gate, not a
compaction trigger. Native auto-compaction is DISABLED in both harnesses (§3), so the harness
no longer acts by itself at the ~267k WINDOW.

## 3. Auto-compaction is DISABLED in this estate (operator decision 2026-12-18; restated 2026-12-25, DEC-015)

**Decision, verbatim:** "auto-compact is not the right approach. and we should remove the
auto-compaction window for that model. (a) actually it is larger, (b) does it bring
auto-autodetect in the first place, (c) we want self-compaction."

Three reasons, each checked:
- **(a) it is larger.** The window that was pinned for `deepseek-v4.1-flash-eco-1214` (300 000) is a
  guess at a model's maximum; the measured effective trigger is ~267k, and the harness's own
  string warns the limit "isn't enforced for" a model whose real window it does not know. A
  configured number that the harness may not enforce is worse than no number.
- **(b) autodetect.** `autoCompactWindow` accepts the STRING `"auto"` (and 10 of 11
  `modelSettings` entries carried it before this change). "auto" asks the harness to learn the
  real window; a pinned integer does not, and hides the fact that the window is unknown.
- **(c) we want self-compaction.** This estate's whole context doctrine is that the AGENT
  compacts at a semantic boundary with a written handover (`ctl compact`), not that a summariser
  fires mid-turn and the session continues with a summary. An auto-compaction that lands
  between two tool calls is exactly the hazard `AGC-37`/`AGC-46` closed by making the handover
  and the launch ONE call.

**What was changed (2026-12-18), in `~/.claude/settings.json` — and restated 2026-12-25 (DEC-015, operator):**
- `autoCompactEnabled = false` — the model-INDEPENDENT switch (harness strings: "Whether
  auto-compact is enabled on the worker (autoCompactEnabled setting + DISABLE_AUTO_COMPACT /
  DISABLE_COMPACT env; DISABLE_COMPACT also disables manual /compact)"). This is the switch
  that actually turns it off; removing a window alone does not.
- the per-model `modelSettings.deepseek-v4.1-flash-eco-1214.autoCompactWindow` was REMOVED (it held
  a pinned 300 000). **It was re-added TEMP as a manual workaround (400000, above the 328k
  window; operator 2026-12-25: "setting 400.000 was just a temp manual workaround to prohibit
  unwanted auto-compact") and is REMOVED again** under DEC-015.
- the top-level `autoCompactWindow: 800000` is REMOVED too (2026-12-25, DEC-015): auto-compact
  is disabled in every harness config and no `autoCompactWindow` value belongs in harness
  settings. The shipped `mdt-cockpit/customization/claude-od.d/settings.json` carries
  `autoCompactEnabled: false` and no window; the manual-setup guide is
  `mdt-cockpit/docs/AI-HARNESSES.md` § "Disable auto-compact in each harness" (Claude Code
  settings, Pi `compaction.enabled: false`, Codex UNVERIFIED).
- pi: `~/.pi/agent/settings.json` `"compaction": { "enabled": false }` (2026-12-25, DEC-015);
  manual `/compact` still works.

**Two consequences that must be stated, not discovered later:**
1. **Settings are read at process START** (`docs/AGENT-FACTS.md` §0 has the `stat`/`ps`
   verification recipe). The change reaches sessions started AFTER 04:36Z on 2026-12-18 (and
   again after the 2026-12-25 removal of the window values) — not the session that made it. A
   pane's footer and a "N% until auto-compact" reading still describe the OLD value until it
   restarts.
2. **With auto-compaction off, the ramp above the window is unbounded unless a decision
   intervenes.** The ladder is the only stop for a Claude controller: INFORM 200k advisory,
   URGE 250k, FORCE 300k with a 15-call grace (`force_grace_calls`, DEC-015) then a
   PRE-TOOL-USE deny, and the Stop hook `decision:block` at >= 300k when a turn ends (once per
   fill band; `stop_hook_active` suppresses it). A session that ignores the ladder hits the
   provider's context error at the 328k window. Idle compaction was the only thing that could
   previously act with no turn; it is now off with it. **This makes `ctl compact --self` at
   200k-250k the load-bearing habit.**

**Do NOT re-enable auto-compaction to "fix" a long session.** The correct responses are: compact
at a boundary with `ctl compact --self … --spec -`; the Stop hook `decision:block` backstop now
forces one turn at >= 300k; or `DISABLE_COMPACT` awareness — note that `DISABLE_COMPACT` also
disables MANUAL `/compact`, so it is the wrong lever for this estate.

## 4. Prompt cache — lifetime and who tracks it

| fact | value | evidence |
|---|---|---|
| the harness KNOWS the cache TTL and the request time | yes: `promptCacheTtl`, `lastMainThreadRequestAt`, `lastMainThreadCacheTtlMs`, `prompt_cache_ttl_reason` | harness strings (2.1.347) |
| idle compaction is timed by cache expiry | yes, telemetry `compacted_after_cache_expiry` | harness strings; two measured cases ~3300 s / ~3107 s |
| our keepalive uses ONE hard-coded pair | Claude 3300/3540 s, applied to EVERY session | `ctl-keepalive.sh:29-31,38` |
| our DeepSeek pair | 110/100 min, **DEAD CODE** (no code path) | `ctl-keepalive.sh:19-22` |
| persisted per provider/model? | **NO** | `providers.py:62` refuses unknown keys; `RoleProfile` is pricing, not lifetime |
| the operator's observed DeepSeek TTL | cache still alive after ~3 h; a safe read ~1 h55 m | operator, 2026-12-18 |

Filed as **AGC-65**. The harness's own fields are the model to copy: a TTL that is a per-model
fact, a last-REQUEST timestamp, and unknown distinguishable from short.

## 5. Gates, records and state — identical for both

| capability | both harnesses | evidence |
|---|---|---|
| run a registered lane | `scripts/controller/remote-gate.sh <host> <project> <lane> <sha>` | lane-independent |
| write a run record with a bound verdict | yes (`.done`, `result.json`, `binding`) | `job-check.sh`, `h-*` wrappers |
| `resume-read.sh <topic>` slices | yes, both roles | `resume-read.sh` |
| STATE / HANDOFF / DECISIONS persistence | yes, both | `.controller-state/<topic>/` |
| `ctl compact` | yes — it drives a PANE, so it works for either | `ctl-compact.py` |
| skills (`controller-handover`, …) | yes, both | packaged in `agctl skills` |

## 6. What this table decides for open questions

- **Should an implementer still run through pi until Claude is first-grade in agctl?** Look at
  §1-§2: pi's advantages are its own compaction threshold and in-process `ctx.compact`. agctl
  can now configure both Pi and Claude routes (with the dialect pairs in §0); Codex has no
  enabled pair. Claude's advantages are that it is
  the harness the operator talks to, it has `ctl compact`, and it is the one with a documented
  compaction HABIT rather than an automatic one. **For an IMPLEMENTER, pi remains the right
  harness today** — not because Claude is worse, but because pi's self-compaction is wired and
  Claude's is a habit plus a forced-yield deny, and an implementer that must not be interrupted
  is better served by the harness that acts itself. A controller stays on Claude because the
  handover IS its product.
- **AGC-66 closes the Claude route-capability blocker.** The capability row and derived
  dialect names let a route load with `harnesses = ["claude"]` when its provider declares
  `anthropic` or `openai-compatible`; `openai-codex` remains unsupported for Claude, and Codex
  still has no enabled row. The shipped route defaults are unchanged.
</content>
