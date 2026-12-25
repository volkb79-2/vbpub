# Role-state migration — `~/.codex2` → `~/.codex-github2` (2026-12-25, harness-audit role)

> Durable copy of the migration record. `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` CTL-226
> is the entry; this file is the operator-facing detail that would otherwise live only in
> `.controller-state/` (git-ignored, not durable).

The operator's original ask: "migrate and verify existing other controller roles' state files" after
`~/.codex2` was deleted (2.7 GB, `rm -rf`, verified gone). This is the record of what was graded,
what was edited, and why the rest was deliberately left alone.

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
| `platform/HANDOFF.md` | 1038, 1056, 1142, 886, 1163 | the sol review + luna launch/resume forms | HIGH/LOW |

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
- **Unread legacy** — `edge/HANDOVER.md`. The reader itself says so: "HANDOVER.md is legacy and
  unread". Editing it would be a byte change with zero effect on any successor.
- **Not a role** — `c5/HANDOFF.md`: `resume-read.sh c5` refuses it ("'c5' is not a readable role").
- **Own state** — `harness-audit/{STATE,HANDOFF,DECISIONS,STATE-archive}.md`, `block12/13.md`,
  `POST-SUITE-EDIT-LIST.md`, `ctl226-entry.md`: this session's own record of the retirement work.
  `ctl226-entry.md` is a staged backlog entry (CTL-226); its `.codex2` mention is the lineage.

## Verification

```
grep -rn 'CODEX_HOME[A-Z_]*=\$HOME/\.codex2|CODEX_HOME[A-Z_]*=~/\.codex2' .controller-state/*/*.md
```
now returns only the four deliberately-kept classes above (c5, `compact-guidance-vbpub-cmru-{5,6}`,
the archived handovers, and this session's own record). No live instruction remains.

`scripts/controller/tests/*` never reads the live tree for these files (every reference is a
`$S`/`$FAKE`/`$TMP` fixture), so this edit cannot move any suite verdict — verified by the 0.22 s
`pytest test-ctl-compact.py` green run and by inspection of `test-ctl-hygiene.sh`.

## The verify half found its own mistake (and the rule that prevents it)

Checking with the READER, not with `ls`, corrected my own first pass: for `cmru` and `hostobs` the
reader serves a **registered session directory** (`.controller-state/sessions/<id>/…`), not the
central `.controller-state/<role>/STATE.md`. My first two edits landed in the central files, which
for those two roles no successor reads — the CTL-164 "wrote where the reader does not look" class
again. Checked afterwards: the served files carry **zero** `codex2`, so nothing was left hazardous,
only a wasted edit. The rule this re-proves: *verify against `resume-read.sh <role>`, not against the
path you assumed.* Central `STATE.md` is still worth keeping correct -- it is the durable history
copy -- so the edits stand, but they were not the load-bearing ones.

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
