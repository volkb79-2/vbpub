# GOAL — controller tooling: bug-free, and harness-pluggable (2026-12-24)

The operator's standing goal for the controller/agctl toolchain. Supersedes the wording of
`GOAL-migration-2026-12-23.md` by ADDING the harness-parity requirement; the migration's own
definition of done still applies.

## The goal

Bring the controller/agctl toolchain to a state where controllers stop shooting themselves in the
foot — and where **a controller is the same controller whichever harness runs it.**

## Harness parity is a FIRST-CLASS requirement

Operator, 2026-12-24, verbatim:

> we aim for pluggable harnesses so it should not matter if i resume a controller with pi or
> claude regardless of what harness was used on the last session. it might be time to get parity.

Claude and pi are interchangeable executors of ONE controller contract:

- whatever a claude session is given at start — role derivation, the ONE first command, its slices,
  the last-session prose leg, the compaction readback with its in-flight and original-goal
  requirements — a pi session must be given identically, **and the reverse**;
- **no code path, default or state file may depend on which harness ran the previous session**; a
  session resumed on a different harness must lose nothing;
- the rules a role runs under come from **ONE content source** (the rendered `PRIME.md` +
  `resume-read.sh` slices), never one file per harness;
- every parity claim is pinned by a **test that fails when the two diverge** — never by a commit
  message.

Measured basis for the requirement (2026-12-24, `85d51eb5a` / `aad6c8b8b`): claude received its
rules from the SessionStart hook and never read `PROGRAM-2026-11-24/`; pi received ONE baked-in
file, defaulted to that retired directory, and named its first command only at COMPACTION, not at
start. So the two harnesses began a controller from different rules, from different sources, with
different instructions.

## The toolchain itself

Fix defects where you find them; file the rest in
`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` with a measured reproduction. Prefer a real root
cause over a workaround: a filed issue with a witness beats a silent patch, and an unfiled
workaround is itself the defect.

## The migration (still unfinished)

Finish the per-project/role state migration — **one agent per controller role, using the recorded
Claude and pi session ids.** Every role's STATE/HANDOFF/DECISIONS live where the reader actually
reads them, `plan.yaml` at `<state>/<role>/plan.yaml` within the cap the reader prints, PRIME
rendered by `ctl prime` (generic framework; the role fills only its paths), and no stale
`PROGRAM-2026-11-24` / `PLAN-<role>.md` / `operator-decisions.md` / main-controller references.
**`PROGRAM-2026-11-24/` may be retired only after every reader has a verified alternative AND its
content has been triaged and moved** — not deleted blind (operator, 2026-12-24: "ensure all content
is triaged and incorporated in other files/plans/docs as needed before").

## The prose leg

On resume a role gets its last session's own words — operator turns, interview answers, compaction
summaries — in ONE call: `ctl resume-prose <role>`, which resolves the recorded id itself. This is
**supplementary** to persisted state, never a replacement: the state files win, and where prose and
state disagree, **the disagreement is the finding to report**. `nyxloom-harness extract` supplies
it, and the `controller-onboarding` skill must instruct how — including what to do when a role
predates the session index (skip the leg, never guess an id; CTL-194).

## Rules that bind

- State files win.
- What to keep, prune or archive is the controller's **judgement**, never mechanical byte-shaving
  (`ctl state prune` is prune-only and off by default).
- Publish product decisions to the project's canonical docs, not only controller state.
- One suite per resulting head, and the operator decides when.
- "Pushed" is never a status word — quote `merge-base --is-ancestor` and `ls-remote`.

## When done

Run a **separate** review — a fresh session, never a fork of the authoring one — of the whole
change set: give the intent it was reviewed against, the check against each clause, and the
recommendations ranked. Then a self-review, then a suite.

## Status at hand-off

`origin/main = aad6c8b8b` (2026-12-24).

Done: CTL-191 keepalive cap and CTL-193 verb defects, each fixed with a witness proven to fail
without the fix; harness parity parts 1 (launcher resolution) and 2 (pi start context), both
test-pinned; 8 roles migrated, with the per-role report at
`REPORT-role-migration-2026-12-24.md`.

Open: the `ciu`, `rollback` and `agctl` migrations (`agctl` LAST); `PROGRAM-2026-11-24/` content
triage; the `RESUME_READ_PROGRAM` setting in `.env.controller`; suite32; the agents' collected
findings are filed nowhere yet.
