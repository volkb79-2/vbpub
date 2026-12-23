# Per-role state migration — the kit (2026-12-23)

Status: **PREPARED, NOT RUN.** Nothing in this directory's plan has been executed against the
estate. `rollback` is LIVE and is never touched.

## Why a separate phase, and why agents

The operator's bar (2026-12-23): *"before i start successors i would make sense to migrate all
state file to our new agreed controller layout so everything is clean ... migration maybe should be
done per controller with a separate agent, it needs to be done intelligently, reading all state
files, and also project/worktree state to get things right where to pick up from (including
`nyxloom-harness extract` readback)."*

So there are TWO phases and they must not be mixed:

1. **MIGRATION (agents, before any successor is onboarded).** Retire legacy state: generate each
   role's own `PRIME.md` so it stops reading the dead main-era `PROGRAM-*/PRIME-<role>.md`, retire
   files nothing reads, repoint stale path references inside STATE/HANDOFF/DECISIONS, and convert
   each role's `nyxloom-harness extract` readback into the first handover block so a successor
   starts from what the old session actually established.
2. **ONBOARDING (`controller-onboarding` skill, after).** A fresh session derives its role with
   `ctl session`, resumes from the migrated files, and never needs to know a script name.

The onboarding skill deliberately does NOT migrate: a fresh session improvising a migration is
how a half-migrated role happens. If it meets legacy state it should stop and report.

## The measured inventory

`MIGRATION-INVENTORY-2026-12-23.md` in this directory is GENERATED, not written by hand:

```
scripts/controller/migration-inventory.sh          # markdown, one row per role
scripts/controller/migration-inventory.sh --json   # REFUSES: emits markdown only (no JSON yet)
```

Regenerate it immediately before a migration run — it is a snapshot, and the estate moves. The
headline numbers from this snapshot:

- **6 of 13 roles read a STALE shared prime** (`assay`, `core`, `edge`, `hostobs`, `platform`,
  `rollback` — a `PROGRAM-2026-11-24/PRIME-<role>.md` naming a main controller that has not existed
  since 2026-11-24), and a further 3 have NO prime at all
  (`ciu`, `truenas`, `wp-aio` — there is no `PRIME-<role>.md` for them). Only `agctl`,
  `rustdesk` and `cmru` have their own.
- **Five roles have a `plan.yaml`**, and three of those are massively over their read cap
  (`ciu` 35,437 B against 1,312, `truenas` 36,625 B against 1,500, `wp-aio` 15,380 B against 1,500).
- **Three roles keep no `HANDOFF.md` at all** (`core`, `edge`, `hostobs` — hostobs keeps
  `HANDOVER.md` instead), so a successor reading them gets a MISSING slice.
- **HANDOFF sizes are far past any read** for the busiest roles: `rollback` 431,595 B, `platform`
  421,105 B, `agctl` 407,990 B, `ciu` 184,940 B. The reader serves only the newest block (2-7 KB),
  so the rest is unread but must not be deleted blindly — it is the role's only record of what
  happened.

## The layout the migration must produce (already enforced by the tools)

This is measured from the readers, not proposed:

- **STATE / HANDOFF / DECISIONS** live on the base `resume-read.sh` serves. A role registered in
  `sessions/index.tsv` whose session directory has a `STATE.md` keeps them THERE; every other role
  keeps them in `<state>/<role>/`. `ctl compact` writes to the same base (`role_base`), so the
  reader and the writer cannot disagree.
- **`plan.yaml` is ALWAYS `<state>/<role>/plan.yaml`**, including for any `main` (AGC-43, CTL-163).
- **`PRIME.md` is ALWAYS `<state>/<role>/PRIME.md`**, and it WINS over any shared prime (CTL-167).
- A `main` is a role like every other. There is no privileged persistence and no "main controller".

That is why the migration is mostly **RETIRE + REPOINT**, not move: the geometry is already right
for 8 of 13 roles, and for the 5 registered ones the split is the DESIGN (a registered session
directory owns the live files; `<role>/` is frozen durable history), not drift. An earlier draft of
this plan called that split broken and would have damaged working state — do not repeat it.

`PROGRAM-2026-11-24/` is retired only after every role that reads a shared prime has a generated
`<role>/PRIME.md` VERIFIED to win. `PROGRAM.md` is still read by every role for its section 1-3
  headings and section 8 tail, so retiring the DIRECTORY needs that slice served from somewhere
  first — that is a tool change, not a migration step, and it is CTL-163 item 3 (open, deliberately
  deferred).

## The per-role agent contract (ONE role per agent)

Give each agent ONE role name. It must be able to answer these before it writes anything:

1. **Which base does the reader serve?** `scripts/controller/ctl session --role <role>`. Believe
   the printed `state base`, never your own reading of the directory tree.
2. **What is this role's project state?** The project's backlog, its worktree (`git worktree list`,
   branch vs `origin/main`, unpushed commits), and its gate/lane verdicts. A role's successor needs
   to know whether work is green, red, or unmerged — that is the "where to pick up" the operator
   meant.
3. **What did its last session actually establish?**
   `nyxloom-harness extract --successor-brief --format claude-code <session-id>`, using the session
   id from `sessions/index.tsv` (or the pi id in `$HOME/controller/pi-ctl/sessions/<role>.session`).
   This is the authoritative account of in-flight work; the STATE/HANDOFF prose may be older or
   thinner. Convert what matters into ONE handover block (via `ctl handoff --block-file`), never
   into a rewrite of the existing handover.
4. **Which shared files does it depend on?** `grep -cE 'PROGRAM-2026-11-24|PLAN-[a-z]|operator-decisions'`
   across its STATE/HANDOFF/DECISIONS. Repoint a reference only when you know where the content
   went; a ruling that names a removed path is a stale pointer, not a decision.
5. **Then, and only then, write:** render its prime (`ctl prime <role> --owns <path>` — generic,
   never carried forward), retire what nothing reads, and leave one clear statement of what changed
   and what it deliberately did not.

### Refusals the agent must honour

- **`rollback` is LIVE.** Never touch its state, its session dir, or its worktree. Migrate it last,
  or never.
- **Never `git stash`** in the shared checkout; a peer session shares it.
- **Never hand-edit a persistence file** to "save" it: `ctl compact`, `ctl handoff --block-file`,
  `ctl decisions archive <ID>` exist for exactly this. A hand rewrite has already chopped blocks.
- **Do not delete a large HANDOFF/STATE** to make it fit a cap. The cap is advisory and the file is
  the role's record; use `ctl persistence --move` / `ctl state prune` to relocate a named block
  whole, with a pointer left behind.
- **A half-migration is a failure.** If a role cannot be reconciled, leave it untouched and report
  the gap with the measurement that shows it.

## Order of work

1. The five roles whose STATE/HANDOFF/DECISIONS geometry is already right and whose damage is only
   a stale PRIME: `assay`, `core`, `edge`, `hostobs`, `platform`. Prime + stale-reference repoint;
   lowest risk, and it removes the largest class (stale prime) first.
2. `ciu`, `truenas`, `wp-aio`: no prime at all. Prime + the over-cap plan question (a plan 20x its
   read cap is not read; the agent decides what is live and moves the rest to an archive).
3. `agctl`, `rustdesk`, `cmru`: already have own primes. Verify the prime is current, then check for
   stale references only. `agctl` has no stale refs recorded; `cmru`'s role-dir STATE is 144 KB
   against a 7.8 KB session STATE — decide whether it holds content the live one lacks.
4. `rollback`: LAST or never, and only when the operator confirms it is not live.
5. `PROGRAM-2026-11-24/`: retire after step 1-3 are verified, and only after the `PROGRAM.md`
   slice question (CTL-163 item 3) is resolved.
