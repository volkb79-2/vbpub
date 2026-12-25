# DECISION 2026-12-09 (SUPERSEDED 2026-12-22/23) — controller state outside the checkout, one dir per CONTROLLER_NAME

Status: **SUPERSEDED by the 2026-12-22/23 layout** (role directories under `.controller-state/<role>/` and
session directories registered in `.controller-state/sessions/index.tsv`). Kept as a canonical record of
the 2026-12-09 operator decision, its freeze/copy/verify/swap protocol, and the reason the formula was
replaced. Recovered 2026-12-25 from the old `agctl` controller state
(`.controller-state/agctl/DECISION-controller-state-20261209.md`, now archived in
`.controller-state/archive/agctl-20261225/`).

## The 2026-12-09 decision (operator, verbatim)

> "Controller working state lives at `$CONTROLLER_STATE_ROOT/<CONTROLLER_NAME>/`, one directory per
> controller, serving every worktree that controller uses. Keyed by `CONTROLLER_NAME`, never by
> checkout path. `CONTROLLER_STATE_ROOT` defaults to `$HOME/controller-state`."

It implemented DESIGN §3 ("`~/controller-state/<name>/` holds `HANDOFF.md`, `handoffs/`, `plan.yaml`,
`operator-decisions.md`, `READY`, hook state. Outside every worktree.") and was recorded but unbuilt
since 2026-12-05. Measured then: 8 topic state directories under `.controller-state/`; a shared
`plan.yaml` (82,568 B) last written 2026-11-24, archived as evidence rather than split.

## The freeze/copy/verify/swap protocol (why a migration needs one)

State is gitignored and outside the checkout, so there is no git merge to reconcile; the hazard is
concurrent writes to one shared file while it is copied and swapped:

1. **Freeze** — a `FROZEN-<utcstamp>` marker written by `ctl-state-migrate.sh` makes a controller's first
   state write refuse until the marker is cleared.
2. **Copy, never move** — `ctl-state-migrate.sh <name>` copies STATE.md, HANDOFF.md,
   operator-decisions.md, handoffs/, hooks/ and the legacy plan.yaml into the target, records a
   `STATE-SOURCE` file (origin path, timestamp, sha256 per file, tool version), and creates a fresh
   `plan.yaml` from the schema's template (legacy snapshot to `archive/plan-progress-2026-11.yaml`).
3. **Verify before swap** — print resolved paths, diff every copied file's sha256 against the source;
   a mismatch aborts and removes nothing.
4. **Swap** — export `CONTROLLER_NAME` and relaunch; the new resolution finds the migrated directory first.
5. **Retire** — legacy paths removed later, in a separate dated change (`--retire-legacy`).

## What superseded it

On 2026-12-22/23 the layout became: **role state at `.controller-state/<role>/`** (STATE.md, HANDOFF.md,
DECISIONS.md, plan.yaml), with **session directories** `.controller-state/sessions/<session-id>/`
registered per role in `.controller-state/sessions/index.tsv` (`role<TAB>dir`). A session dir owns a
role's handover **by its index ROW**, never by a `<dir>/role` marker (memory
`ownership-by-registration-not-marker`, CTL-206); `ctl compact` writes to the session dir when one is
registered for the role, else the role dir. `$CONTROLLER_STATE_ROOT/<CONTROLLER_NAME>/` no longer
exists in the tools; `ctl-state-migrate.sh` never shipped.

**The durable ideas that survive the supersession and remain binding:** (a) state lives outside every
worktree, so one controller serves all its worktrees; (b) state is keyed by ROLE (controller name), not
by checkout path; (c) a state migration is freeze/copy/verify/swap, never a move under a live writer;
(d) a legacy shared `plan.yaml` is a snapshot, not live truth.
