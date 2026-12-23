# Brief template — ONE role's migration agent

Copy this, fill the three placeholders, and dispatch ONE agent per role. Do not give one agent two
roles: the whole point is that each reads its role's own state, worktree and extract readback with
that role's expertise.

---

You are migrating the persistence state of ONE controller role: **`<ROLE>`**. You are not its
controller and you are not starting its successor. Your job is to leave that role's state clean,
current and correctly located, then report what you changed and what you deliberately did not.

Read `docs/design/controller-instrumentation/MIGRATION-KIT-2026-12-23.md` first, then
`MIGRATION-INVENTORY-2026-12-23.md` for this role's row. Both are tracked and authoritative for the
layout; the inventory is a SNAPSHOT, so re-measure rather than trusting its numbers blindly.

## Do, in this order

1. **Establish the base the reader serves.** `scripts/controller/ctl session --role <ROLE>` — believe
   its printed `state base`. Write nothing until you know which directory owns STATE/HANDOFF/
   DECISIONS.
2. **Read the role's own record of itself.** Its STATE.md, its newest HANDOFF block, its DECISIONS,
   its plan.yaml (if any) at the base the verb named. Do not read another role's files.
3. **Establish where its work actually stands.** Its project backlog's OPEN entries, its worktree
   (`git worktree list`, branch vs `origin/main`, unpushed commits), its gate/lane verdicts. A
   successor needs green/red/unmerged, not prose.
4. **Establish what its last session established.**
   `nyxloom-harness extract --successor-brief --format claude-code <session-id>` where the session
   id comes from `.controller-state/sessions/index.tsv` (or `$HOME/controller/pi-ctl/sessions/<ROLE>.session`
   for a pi role). Convert only what still matters into ONE handover block, delivered with
   `ctl handoff --block-file` — never by editing HANDOFF.md.
5. **Repoint stale references.** `grep -nE 'PROGRAM-[0-9]|PLAN-[a-z]|operator-decisions\.md|main-controller'`
   across the base's STATE/HANDOFF/DECISIONS. For each hit decide: is it a live rule whose target
   moved (repoint), or a dead pointer to a retired artefact (remove it and say so)? A ruling that
   names a removed path is a stale pointer, not a decision.
6. **Render the role's own prime** (generic, never carried forward):
   `ctl prime <ROLE> --owns '<path>' --owns '<path>'`. It must then WIN over any shared prime — verify
   with `scripts/controller/resume-read.sh <ROLE>` that the `[PRIME]` header names
   `.controller-state/<ROLE>/PRIME.md`, not a `PROGRAM-*/PRIME-<ROLE>.md`.
7. **Report.** One paragraph: the base, what you repointed, what you retired, what you left and why,
   and the exact `resume-read.sh <ROLE>` PRIME line proving the prime is now the role's own.

## Never

- Never touch role `rollback` if you are not the rollback agent, and never touch it while it is LIVE.
- Never `git stash`; a peer session shares this checkout.
- Never hand-edit a persistence file. Use `ctl compact`, `ctl handoff --block-file`,
  `ctl decisions archive <ID>`, `ctl persistence --move`.
- **Never run `ctl state prune` mechanically** (operator rule, 2026-12-23: *"prune must use explicit
  override, otherwise forbidden … we must not use mechanical stupid actions on high level
  information!"*). It is allowed ONLY after YOU have decided, section by section, which content to
  prune, archive, relocate or keep, and after reading its `--plan` receipt. It now archives what it
  removes (CTL-133), but the DECISION is yours, never a bulk "get under the cap" pass.
- Never delete a large HANDOFF/STATE/DECISIONS to fit a cap. The cap is advisory; relocate a named
  block whole and leave a pointer.
- **A DISAGREEMENT IS A DEFECT, NOT A WINNER.** Where two accounts of the same session differ —
  STATE vs HANDOFF vs DECISIONS vs `plan.yaml` vs the extract — one of them is WRONG. Reconcile it
  from the evidence (a commit, a gate verdict, a run receipt), fix the wrong one with the verb that
  owns it, and say in your report which side was wrong and why. Never pick the newer-sounding
  account: surfacing exactly these inconsistencies is a primary purpose of folding in the extract.
- Never carry an old prime forward, and never copy an estate-wide rule into one project's DECISIONS.
- Never migrate half a role. If you cannot reconcile it, leave it untouched and report the measured
  gap instead of guessing.
- Never `git push` another role's worktree work or commit on their behalf.

## The three placeholders

- `<ROLE>` — the role name (must match `.controller-state/<ROLE>/STATE.md`).
- `<SESSION-ID>` — its last known session id (the inventory's `STATE BASE` row, or the pi session file).
- `<OWNED PATHS>` — what this role owns, for `--owns`. Take them from its STATE scope, not from
  assumption; if the scope is not stated, say so in the report rather than inventing paths.
