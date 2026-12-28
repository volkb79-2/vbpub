---
name: controller-self-compact
description: Controller sessions (claude, pi, or codex). Persist the handover and STATE and compact in ONE call with `ctl compact --self` (or save everything without resuming with `--no-resume`). Use at a semantic boundary past 200k, when the pressure note says compact, or when the forced-yield deny appears. Not for implementers or reviewers.
---

# Controller self-compact — ONE call, then END THE TURN

Auto-compaction is off on controllers. You compact yourself at a boundary; the hook ladder only reminds
(200k), urges (250k), forces (force threshold + 15-call grace, then denies non-handover calls).

## The ONE call

```
scripts/controller/ctl compact --self --pane "$TMUX_PANE" --state-dir .controller-state/<role> \
  --topic <topic> --keep 'marker-prefix:## <heading>' --guidance compact-guidance.txt --prompt compact-prompt.txt \
  --spec - <<'SPEC'
=== HANDOVER ===
## RESUME HERE #<next> (<UTC stamp>, <role>) SUPERSEDES #<prev>
FIRST ACTION: <the next imperative step, exact>
READ FIRST: <file> — <what question it answers>
<in-flight work with ids / checks; DO-NOT lines with reasons>
=== GUIDANCE ===
<empty is normal — this types a bare /compact>
=== PROMPT ===
FIRST ACTION: read .controller-state/<role>/HANDOFF.md (newest block) in full, then run scripts/controller/resume-read.sh <role>.
<continue from FIRST ACTION; check in-flight work; report back>
=== STATE ===
## <dated heading> — <this boundary's section>
SPEC
```

- Run this Bash call ONLY, then END THE TURN. Never write HANDOFF.md, STATE.md, guidance or prompt by hand.
- `--keep 'marker-prefix:## <heading>'` (repeatable): the STATE sections that survive the fold whole. Every
  other section is MOVED (not deleted; backup written first) to STATE-archive.md. The verb never chooses;
  the controller names what stays. The payload is validated BEFORE the fold: a bad payload changes nothing.
- Required markers: `=== HANDOVER ===` (#N+1; a skipped number is refused), `=== GUIDANCE ===` (empty = bare
  `/compact`), `=== PROMPT ===` (begins with `FIRST ACTION`), `=== STATE ===` (APPENDED as one section — the
  file is NOT replaced). OPTIONAL `=== DECISIONS ===`: decision ids to archive, one per line (e.g. `DEC-010`).
- The receipt is one JSON object: `fold`, `handover`, `state`, `elements`, `write_base`, `helper`, `no_resume`.

## Save without resuming — `--no-resume`

Add `--no-resume` (with or without `--self`) to write the HANDOFF block, STATE section and guidance/prompt
files and launch NOTHING and type NOTHING. It needs no `--pane` (preflight skipped); the receipt has
`helper: null`, `receipts.launch: null`, `no_resume: true`. Use it on a pi controller before ending the turn,
or on claude when the operator will reopen the pane later. Resume later by pasting the prompt file or running
`scripts/controller/resume-read.sh <role>` in a fresh session.

### The prepared publication receipt (Pi normal path)

On Pi, a `--no-resume` run with a known session id — pass `--session-id <sid>` (it also falls back to
`CTL_SESSION_ID`/`COMPACT_RESUME_SESSION_ID`) and `--operation-id <op>` — writes
`<write_base>/compact-prepared/<sid>.json` ONLY AFTER the handover block and STATE section actually landed
on disk. Schema `agctl-compact-prepared/1`: `session_id`, `operation_id`, `role`, `prepared_at`,
`handover_number`, `handover_path`, `state_path`, `prompt_path`. Its path is echoed as `prepared_receipt`
in the verb's JSON receipt.

The pi-ctl extension's `agent_end` consumes ONLY that receipt: it must be bound to this session
(`CTL_SESSION_ID`), carry a non-empty `operation_id`, a positive `handover_number`, and a handover file that
still contains the named `## RESUME HERE #N` block. Without one, the normal path REFUSES to compact and
injects `[Self-compaction withheld]` naming the exact `ctl compact --self --no-resume --session-id … --operation-id …`
call — fill alone never triggers compaction. On success the receipt is unlinked (an ineffective reset
leaves it for a retry).

- **Confirmation**: success is declared only when the post-reset fill was MEASURED and is `< compactAt`;
  unknown fill or fill still at/above the threshold is a failure (`[Compaction INEFFECTIVE]`, backoff),
  never "Compaction completed".
- **Emergency**: `PI_CTL_EMERGENCY_COMPACT=1` runs an explicit `emergency` outcome with NO prepared receipt
  (`EMERGENCY COMPACTION: no prepared publication receipt`, `[Resume after EMERGENCY compaction]`); it is the
  operator-authorized bypass, never the default.
- One threshold derivation: `compactAt`, `forceAt` and the note all read `PI_CTL_COMPACT_AT` else
  `context.controller.force_tokens` in `controller.defaults.toml` (the legacy
  `context-policy.json` `force_tokens` field is RETIRED, Step 7C C1).

## Per harness
- claude: the call above is all. The helper types `/compact`, waits for the session's compact receipt, then
  pastes the prompt.
- pi: pi-ctl compacts IN PROCESS at `agent_end` at the shared force threshold (pi `compaction.enabled=false`).
  Persist first with `--self --no-resume --session-id "$CTL_SESSION_ID" --operation-id <fresh>`, then end the
  turn; pi-ctl consumes the prepared receipt and its own resume prompt does the rest.
- codex: no in-harness `/compact` helper or `resume` launcher (the CLI accepts no launch-time
  session id). Use the SAVE path `ctl compact --self --no-resume --spec -` (writes HANDOFF block,
  STATE section, guidance/prompt files; launches nothing), then hand over to a FRESH session:
  `ctl -H codex start --topic <topic> --prose-from <your-session-id>` (or resume on claude/pi).
  Never fake a `/compact`.

## Resume flows (no helper resumed)
- Fresh session: SessionStart prints the first command and the newest block's FIRST ACTION + READ FIRST.
- Reopened compacted pane (no SessionStart fires): operator types one line —
  `resume work — first read .controller-state/<role>/HANDOFF.md (newest block at top), then run scripts/controller/resume-read.sh <role>.`
