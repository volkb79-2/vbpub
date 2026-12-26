# RESEARCH 2026-12-26 — subagent context lifecycle (measured) and the self-compaction / self-yield / forward-handoff combination

Status: research record, operator-directed 2026-12-26. No code change. Backlog item: `AGC-88`.
Related: `docs/design/agctl/CONTEXT-ECONOMY.md`, `agctl/docs/CONTEXT-ECONOMICS.md`,
`scripts/controller/hooks/ctx-hooks.py`, `scripts/controller/context-policy.json`,
`docs/design/agctl/DESIGN.md` §11 ("Non-controller sessions — context-economy rule"),
`agctl/docs/DESIGN-GUIDE.md` ("Non-controller session context economy").

## 1. What was measured (session `nginx-mariadb-cx`, 2026-12-25/26)

### Runs

- **Research subagent `abc09bd8d74733a5a`** (built-in `Explore`, read-only), spawned
  2025-12-25T21:43:48Z, resumed twice via SendMessage (round 2 ~00:47Z, round 3
  02:16Z), finished 02:20Z. Model `deepseek-v4.1-flash-eco-1214` (provider Open
  Design, account volker — same tuple as the parent session; subagents inherit).
  Transcript: `~/.claude/projects/-workspaces-vbpub--worktrees-tls-edge-nginx-mariadb/3b9a3f96-1ebc-4786-a422-2a03ff3b45fa/subagents/agent-abc09bd8d74733a5a.jsonl`
  (5,356,335 bytes at the end; 734 lines after round 2, ~ up to the end).
  - 333 assistant usage rows. First usage 21:43:51Z: 7,567 input. First over
    200k at 21:51:12Z: 6,613 input + 196,992 cache_read = 203,605 total.
    **Max total input 527,989** (cache_read 521,472) at 02:19:03Z.
  - PostToolUse hook notes actually delivered (`hook_additional_context`, counted):
    21:45 "ctx 101k", 21:47 "ctx 151k", 21:51 "ctx 203k", 22:24 "ctx 254k",
    22:24 "ctx 305k", 00:47 "ctx 352k", 00:49 "ctx 401k", 00:55 "ctx 451k",
    02:18 "ctx 508k" — every ~50k, exactly as designed. Subagent wording:
    `[ctx Nk] [agent] Past 200k: at the next semantic boundary (a unit of work is
    finished, its outcome is durably recorded, nothing half-edited) finish or
    return PARTIAL with a handoff report: what is done and verified, what is
    half-known, the exact next step, …`.
  - The agent kept working through **every** note (200k→250k→300k→350k→400k→450k→508k,
    across three SendMessage resumes). Nothing stopped it; it ended only when it
    returned its report. Each resume re-read an already 350k–500k context.
- **Fork subagent `a41dbaee965209f45`** (`fork`, model inherit) spawned 2026-12-26T02:17:36Z
  for the E2′ implementation in `/workspaces/vbpub/.worktrees/cmru-e2-optional-root`.
  Its **first** assistant usage (02:18:03Z) was 235,201 input + 6,144 cache_read:
  a fork starts at the parent's context size, i.e. already above the 200k agent
  soft threshold at its first call. It ran ~226 tool calls to the harness's
  **200-turn limit** at 03:32Z (paused ~6 h), was resumed at 09:32Z, and
  finished 09:41Z (47 tool uses, 509,663 subagent tokens).
  - Hook notes: 02:18 "ctx 241k", 02:20 "ctx 251k", 02:32 "ctx 300k",
    02:58 "ctx 350k", 03:31 "ctx 400k", 04:12 "ctx 453k", 09:36 "ctx 500k".
    **Max total input 506,329** (cache_read 504,192 at 09:41:03Z).
  - Its own thinking acknowledged the note ("I'm past 200k now. … I should
    reach a boundary quickly") and it continued to 500k. Prose alone did not stop it.
- **Provider usage log rows at 10:31–10:36Z** (~495–500k input, ~499k cache read,
  $0.003–0.005 per call; one non-cached row 485,278 input / 0 cache = $0.1461 at
  10:32Z) are these subagent continuation calls: cache-read dominated re-reads of
  a 500k context.
- Model/account facts (answered for the operator): provider Open Design
  (`https://amr-link.open-design.ai`, openai-compatible, reached through the
  Claude Code session's `ANTHROPIC_BASE_URL`), account volker (session token
  sha256[:12] `f108aa032678` == `OPENDESIGN_API_KEY_VOLKER`), model
  `deepseek-v4.1-flash-eco-1214`; the research agent's meta.json and all 392/500+
  assistant records carry that model. The C fork `a00ca71e1389d5f2b` was a fork
  (model inherit).

### Mechanism facts (verified in the transcripts, not assumed)

- **The context size IS injected** to subagents: `ctx-hooks.py` appends the note
  as a `PostToolUse` `additionalContext`; each subagent JSONL contains
  `hook_additional_context` / `hookSpecificOutput.additionalContext` records
  (`agent-a41dbaee…`: 8 notes incl. one estate header; `agent-abc09bd…`: 11).
  Role detection: `agent_id` in the hook input marks an Agent-tool subagent →
  agent wording; a top-level session starts as controller.
- **No mechanical consequence for subagents.** The `PreToolUse` forced-yield
  deny (`CTX_FORCE_AT` 300k + `CTX_FORCE_GRACE` 15) and the Stop-hook
  `decision:block` backstop exist only for the top-level controller session.
  Subagents get marker-only notes; the harness has no hard context cap for a
  subagent (and auto-compaction is disabled for every harness per DEC-015).
  The only actual stop measured was the harness's **200-turn limit** on the fork
  — not a context mechanism. A subagent has no `/compact`; its designed exit is
  "return PARTIAL at a semantic boundary" (agent wording), which both agents
  ignored for hours while their reported context rose to 500k+.
- **Fork inheritance.** A `fork` subagent inherits the parent's full context, so
  a fork from a large controller starts at ~235k here (above the agent soft
  threshold at its first call) and every call thereafter reads 250k–500k. A
  fresh subagent with a brief starts at ~10k. For long subtasks a fork is the
  most expensive option in cache reads and burns the agent's budget from call 1.
- **`nyxloom-harness extract`** reads prose / agent-comms from a session JSONL and
  builds a readback; this applies to a subagent transcript too (path
  `<parent session dir>/subagents/agent-<id>.jsonl`, sidecar `.meta.json`).
- The subagent transcript is independently persistent and resumable by SendMessage
  (the controller stopped/resumed `abc09bd…` three times and `a41dbaee…` once).

## 2. Finding

Context size *is* injected (every 50k) and the wording is right, but for a
subagent it is guidance with no consequence: an agent that does not feel
"finished" runs on. Combined with (a) fork inheritance (starts at parent size)
and (b) SendMessage resumes of an already-large subagent (352k→508k), this
produced ~500k-context calls that were cache-read dominated.

## 3. The operator's rule for non-controller sessions (2026-12-26, verbatim summary)

Non-controller sessions should make smart use of the self-compaction feature or
the tool can use it, knowing `nyxloom-harness extract` can extract prose: a
session can emit probe/measurement results as prose (e.g. every ~20 tool calls)
and it gets picked up in a prose extract later, giving lossless information.
And/or self-yield (return PARTIAL with the exact next step) so a successor can
resume on a sub-goal. The **forward-oriented successor prompt/handoff** must
contain what will **not** be contained otherwise, given the information a
successor starts with; writing it just before the old session ends is the trick
to know what will be needed for future work based on current knowledge.
Combining these mechanisms in a smart way is needed and is the trick for
efficient token usage with almost-lossless resume or fresh continuation.

The three levers, stated so a session can apply them:

1. **Prose checkpoints (self-compaction via prose).** Because a prose extract
   later reads the transcript's assistant/user prose, the session writes a
   compact "measurements / probes / decisions" prose block at a cadence (e.g.
   at each sub-goal boundary or every ~20 tool calls): facts, paths, line
   numbers, exact commands, verdicts — the lossless content that a summary would
   otherwise compress away. The prose extract then carries it.
2. **Self-yield at a sub-goal boundary.** The session ends with PARTIAL + a
   finalization that names the exact next step; the controller compacts it
   externally or starts a fresh successor scoped to the next sub-goal. Long
   work is sequenced into sub-goals that each end in a handoff.
3. **Forward-oriented successor prompt/handoff, written at the end.** Content =
   only what the successor would NOT otherwise have, given its starting
   information (repo files, state files, readback, prior prose): the
   in-flight identifiers, the traps already hit, the operator turns received, the
   next action. Written just before the old session ends, because only then does
   the session know what was learned and what will be needed; written at the
   start of a task it would guess wrong.

## 4. Consequences to implement (filed as AGC-88)

For agctl / `ctx-hooks.py`:
1. Give subagents a mechanical force line too (a subagent-specific deny at a
   force threshold, or a controller-side watch on subagent usage), not only
   notes; at minimum stronger wording at the 2nd/3rd note ("return PARTIAL
   NOW").
2. Flag or discourage `fork` when the parent context is above the soft
   threshold (the fork offsets the budget); prefer a fresh agent with a brief.
3. Treat a SendMessage resume of a subagent whose last recorded input is near
   the window as a new cost decision: either resume deliberately or extract its
   prose and start a fresh successor.
4. Add a "prose checkpoint" convention for subagents (write measurement/probe
   prose every N tool calls so `nyxloom-harness extract` picks it up).
5. Keep the forward handoff contract in `AGENTS.md` / `AUTHORING.md` (LESSONS
   L23) and the controller-handover skill: the handoff is written at the end and
   lists what the successor will NOT find elsewhere.
