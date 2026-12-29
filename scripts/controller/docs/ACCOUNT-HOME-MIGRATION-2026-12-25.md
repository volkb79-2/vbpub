# Role-state migration — `~/.codex2` → `~/.codex-github2` (2026-12-25, harness-audit role)

> Durable copy of the migration record. `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` CTL-226
> is the entry; this file is the operator-facing detail that would otherwise live only in
> `.controller-state/` (git-ignored, not durable).

The operator's original ask: "migrate and verify existing other controller roles' state files" after
`~/.codex2` was deleted (2.7 GB, `rm -rf`, verified gone). This is the record of what was graded,
what was edited, and why the rest was deliberately left alone.

## The operator ruling (2026-12-25, verbatim — the durable home for harness-audit DEC-010)

> "ensure there are no more references to `~/.codex2` - and also remove the now unsed direcotry.
> ` both variables in ~/.controller/.env.controller.local` - for openai subscription use the
> default should be pi (not codex) , and use account github2 now."

Asked what to do with the 2.7 GB of unique data in the directory: **"Delete it outright now"**; on
the references: **"Functional + non-history docs"**.

Rule as it stands: the openai subscription default is harness PI and account `github2`; `~/.codex2`
is DELETED and no live reference may point at it; account homes live in
`agctl/src/agctl/accounts.defaults.toml` (codex: github2 `~/.codex-github2`, volker
`~/.codex-volker`; pi: `~/.pi-codex-github2`, `~/.pi-codex-volker`); the default route is
`impl-github2-luna` (pi, github2, gpt-6-luna) in `agctl/src/agctl/routes.defaults.toml`; dated
`.codex2` mentions in history stay. `harness-audit` DECISIONS DEC-010 pointed here for the wording.

## The grading rule (measured, not assumed)

A stale `.codex2` is NOT one hazard — it is three, and they differ by HOW the line is consumed.
Measured against `scripts/controller/h-codex-job.sh`:

| shape | what happens | grade |
|---|---|---|
| `CODEX_HOME_LUNA=…` / `CODEX_HOME_REVIEW=…` | the wrapper READS these (`.env` precedence) and inherits a stale value as its own input → its fail-loud auth guard `exit 2` | **HIGH — hard refusal** |
| `CODEX_HOME=… codex exec …` (direct, no wrapper) | bypasses the wrapper entirely → codex starts on a nonexistent home | **HIGH — hard failure** |
| `CODEX_HOME=… codex-impl.sh …` (env-fed wrapper) | wrapper OVERRIDES `CODEX_HOME` from the route (`h-codex-job.sh:490`); the stale value is inert but misleading | **LOW — cosmetic** |
| prose / dated record mentioning `.codex2` | history | **NONE — leave** |

So the migration targets the *assignment shapes a successor would re-run*, not every occurrence of
the string. Editing 30 files' prose would destroy dated evidence and leave the hazard untouched.

## Files edited (5 lines in 3 files — all another role's LIVE state)

| file | line | what | grade |
|---|---|---|---|
| `cmru/STATE.md` | 143 | `CODEX_HOME_REVIEW=$HOME/.codex2` → `~/.codex-github2` | HIGH |
| `hostobs/STATE.md` | 123 | `CODEX_HOME=~/.codex2 codex exec …` → `~/.codex-github2` | HIGH |
| `platform/HANDOFF.md` | 886, 1034, 1038, 1044, 1056, 1142, 1163, 1165, 1178, 1352, 1357, 1366, 1367 | **EVERY `.codex2` token in the file (21 replaced, 0 left)** — see CORRECTION 2: the first pass fixed 5 and MISSED 8 | HIGH/LOW |

Each edit changed ONLY the assignment token; the surrounding dated record ("failed at start with
`CODEX_HOME_REVIEW=$HOME/.codex2`") keeps its narrative and is still readable. No file was rewritten
wholesale, and no other role's prose was touched — those STATEs are their owner's.

## Files deliberately NOT edited, and why

- **Archives / frozen logs** — `*/STATE-archive.md`, `*/STATE-history-*.md`, `archive/**`,
  `main/DECISIONS-FROZEN-ARCHIVE.md`, `design-review-2026-11-24/**`. Dated records of what ran.
  `DECISIONS-FROZEN-ARCHIVE.md` is explicitly frozen history; it is not a live write target.
- **Successor snapshots** — `handovers/vbpub-{core,cmru,assay,29,rollback}-successor.md`. Verified by
  mtime that **none is current**: each is OLDER than the role's own `STATE.md`, and the reader
  prefers STATE. They are snapshots of a past session, not live recipes. (Re-check if any future role
  STATE goes backwards; the rule is "the file the reader serves" decides liveness.)
- **Unread legacy** — `edge/HANDOVER.md`. It IS unread, but the phrase "legacy and unread" is
  `edge/STATE.md:3`'s own words, NOT the reader's (CORRECTION 5); the reader prints
  `HANDOVER.md [successor handover] SKIPPED (not newer than STATE.md)`. The conclusion (leave it)
  is right; the attribution was wrong.
- **Not a role** — `c5/HANDOFF.md`: `resume-read.sh c5` refuses it ("'c5' is not a readable role").
- **Own state** — `harness-audit/{STATE,HANDOFF,DECISIONS,STATE-archive}.md`, `block12/13.md`,
  `POST-SUITE-EDIT-LIST.md`, `ctl226-entry.md`: this session's own record of the retirement work.
  `ctl226-entry.md` is a staged backlog entry (CTL-226); its `.codex2` mention is the lineage.

## Verification

**THIS SECTION WAS FALSE AS FIRST WRITTEN (CORRECTION 1).** The command I recorded —
`grep -rn 'CODEX_HOME[A-Z_]*=\$HOME/\.codex2|CODEX_HOME[A-Z_]*=~/\.codex2' .controller-state/*/*.md` —
put two alternatives inside a BRE pattern with no `-E`, so `|` is a LITERAL character: it matched
nothing and exited 1. I read that empty result as "clean", i.e. I certified a grep that could not
match. It ALSO used a 2-level glob that cannot reach `prompts/` or `*.txt`. The honest command, run
and with its exit status checked:

```
grep -rEn 'CODEX_HOME[A-Z_]*=\$HOME/\.codex2|CODEX_HOME[A-Z_]*=~/\.codex2|CODEX_HOME_OVERRIDE=[^ ]*\.codex2' .controller-state/
```

After CORRECTIONS 2-4 below, no LIVE recipe remains in any role's SERVED state. What the command still
matches is, exactly (measured, not summarised):

- `.controller-state/HANDOFF.md:101,121,685` — the central HANDOFF, **frozen pre-migration lineage**
  (not any role's read target; `resume-read.sh <role>` never serves it).
- `.controller-state/main/operator-log-extract/*.md` — frozen operator log extracts.
- `.controller-state/handovers/compact-guidance-vbpub-cmru-{5,6}.md` — guidance files already consumed
  by a past compaction.
- `.controller-state/handovers/vbpub-*-successor.md` — dated snapshots, each older than its role STATE.
- `*/archive/**`, `*/STATE-history-*.md`, `sessions/*/runs/STATE-ARCHIVE-*.md`, `main/DECISIONS-FROZEN-ARCHIVE.md`.
- `c5/HANDOFF.md` — `c5` is not a readable role.
- `.controller-state/readback-<id>.md` — a GENERATED context readback that quotes the pre-migration
  text verbatim; regenerated each session, never authored.

None of these is a file a successor acts on. They stay byte-identical because they are the record of
what the estate ran BEFORE the retirement, and rewriting history to look consistent is the failure
this record exists to avoid. Do not trust an empty grep: re-run it, check the exit status, and include
a POSITIVE CONTROL (a string you know is present) before believing a clean result.

`scripts/controller/tests/*` never reads the live tree for these files (every reference is a
`$S`/`$FAKE`/`$TMP` fixture), so this edit cannot move any suite verdict — verified by the 0.22 s
`pytest test-ctl-compact.py` green run and by inspection of `test-ctl-hygiene.sh`.

## The verify half found its own mistake (and the rule that prevents it)

Checking with the READER, not with `ls`, corrected my own first pass: for `cmru` and `hostobs` the
reader serves a **registered session directory** (`.controller-state/sessions/<id>/…`), not the
central `.controller-state/<role>/STATE.md`. My first two edits landed in the central files, which
for those two roles no successor reads — the CTL-164 "wrote where the reader does not look" class
again for those two files. But the sharper statement (CORRECTION 7) is that `cmru`'s session dir was
NOT clean: its `SESSION.md:4272` carried `CODEX_HOME_OVERRIDE=/home/vscode/.codex2` — a LIVE recipe in
the very directory the reader serves, which my 2-level `*/…/*.md` glob never reached. The rule this
re-proves: *verify against `resume-read.sh <role>`, and walk the whole served directory, not the path
you assumed.* Central `STATE.md` is still worth keeping correct — it is the durable history copy — so
those edits stand, but they were not the load-bearing ones.

## The bigger consequence: the per-account separation is GONE

`platform/HANDOFF.md:1038` records that a sol review **failed** on `~/.codex` and had to be relaunched
with `CODEX_HOME_REVIEW=$HOME/.codex2`, "(use this form for sol)". Both `luna` and `sol` now resolve to
`~/.codex-github2`, so `sol` on `luna`'s home is the DEFAULT rather than an override — the failure the
recipe worked around cannot recur, and the recipe is repointed to the same home it now defaults to.

`main`'s served session HANDOFF carries 15 dated 2026-11 records about which home refused `sol` and
which held a weekly limit. Those are records and stay as written; the separation they describe no
longer exists, so any **live** guidance written from them must name `~/.codex-github2`, never a
per-route home.

## Not mine to fix (filed, not edited)

`cmru/STATE.md` is 144,558 B — 10× its 14,000 B target. That is the cmru owner's judgement, applied
through a compaction verb, never a byte shave by a foreign role.

## CORRECTIONS after an adversarial re-review (2026-12-25)

A fresh reviewer attacked this record and found several cases where I recorded "done" for work that
was not done or not verified. The substance, ranked, with what was actually changed:

1. **The verification command was a FALSE GREEN (worst of the set).** A BRE `grep -rn` with `|` matches
   literally, so it returned nothing and exited 1, and I read "nothing" as "clean". Corrected above.
   Lesson: after writing a verification command into a durable record, RUN IT and check its exit
   status and a POSITIVE CONTROL (a string you know is there).

2. **`platform/HANDOFF.md`: 8 re-runnable forms were left behind.** First pass fixed 5 and implied
   coverage. The file now has **every** `.codex2` token repointed (21 replaced, 0 remaining); the
   remaining mentions are the ordinary word `github2`, no dead home.

3. **The grading rule omitted `CODEX_HOME_OVERRIDE`** — the HIGHEST-precedence home variable, read
   before `CODEX_HOME_LUNA`/`CODEX_HOME_REVIEW`. It is the same hard-refusal shape. Repointed: the
   served `sessions/1b51f133-…/SESSION.md:4272` recipe (no tool reads `SESSION.md`, but a human does).
   Archives with it stay (history).

4. **Two same-text live recipes outside the 2-level glob** were repaired:
   `hostobs/prompts/agctl-session-info-20261209.prompt.md:59` (the IDENTICAL "working invocation"
   sentence already fixed in `hostobs/STATE.md:123`) and
   `hostobs/reviews/p5b3/hostobs-p5b3-contract-sol-xhigh-v5.invocation.txt:3`.

5. **Wrong attribution, corrected:** "HANDOVER.md is legacy and unread" is `edge/STATE.md:3`'s own
   sentence, not the reader's.

6. **Reviewer finding REJECTED:** the claim that the `cmru/STATE.md` route sits on line 144. Measured
   (`grep -n`): it is on **143**, exactly as the record says. A line number is tree-anchored — here the
   tree agreed with the record and the reviewer drifted.

7. **The self-correction was UNDERSTATED**, not overstated: see the verify-half paragraph above.

8. **Shipped defaults/docs that current behaviour contradicts, now fixed** (this is the "codified"
   gap in CTL-226, not covered by `9fadddef1`):
   - `.env.controller.local.example:31` shipped `CODEX_HOME_REVIEW="$HOME/.codex"` — the AUTHLESS
     home the new guard refuses (`exit 2`). Any operator copying the example broke every sol launch.
     Now `~/.codex-github2`, with the reason stated inline.
   - `README.md`: the luna table row (`~/.codex2`) and the interactive-helper sentence ("forces
     `CODEX_HOME=$HOME/.codex2`") both named the deleted home; both now name `~/.codex-github2`.

10. **Disk figure:** the CTL-226 entry says "95%/38 G free" at filing; it now measures 96%/33 G.
    Accurate at filing, drifted since — recorded here rather than rewritten, because a dated
    measurement is a record of that moment.
