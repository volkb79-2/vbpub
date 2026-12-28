---
name: controller-self-compact
description: Controller sessions (claude or pi). Persist the handover and STATE and compact in ONE call with `ctl compact --self` (or save everything without resuming with `--no-resume`). Use at a semantic boundary past 200k, when the pressure note says compact, or when the forced-yield deny appears. Not for implementers or reviewers.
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

## Per harness
- claude: the call above is all. The helper types `/compact`, waits for the session's compact receipt, then
  pastes the prompt.
- pi: pi-ctl compacts IN PROCESS at `agent_end` at the shared force threshold (pi `compaction.enabled=false`).
  Persist first with `--no-resume`, then end the turn; pi-ctl's own compaction + resume prompt do the rest.
- codex: NOT a controller harness (implementers/reviewers only). No self-compact.

## Resume flows (no helper resumed)
- Fresh session: SessionStart prints the first command and the newest block's FIRST ACTION + READ FIRST.
- Reopened compacted pane (no SessionStart fires): operator types one line —
  `resume work — first read .controller-state/<role>/HANDOFF.md (newest block at top), then run scripts/controller/resume-read.sh <role>.`
