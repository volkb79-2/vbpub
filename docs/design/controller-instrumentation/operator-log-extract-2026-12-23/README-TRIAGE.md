# Operator-log extract — per-project triage sheets (2026-12-23)

## What this is

The old `.controller-state/operator-decisions.md` (152,249 B, 123 sections) was an
**estate-wide operator log from the main-controller era**, not main's own decisions. The
main controller has been dead since **2026-11-24** (29 days). The log is therefore stale as
a *role's* state, but it holds operator rulings that are still binding for individual
projects — rulings nobody re-derived anywhere else.

This directory splits it per project so each project controller can triage with its own
expertise and move the still-binding rules into its own `DECISIONS.md`.

**Attribution is complete: 0 of 51 previously-undecided sections remain unassigned.**
There is NO hand-review for the operator. The audit is attached.

## Read this FIRST

`../../agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md` — the tracked
index: status (`binding` / `done` / `superseded` / `operational`) and the operator's own
wording per decision. **These files are the verbatim text that index cites.** The index is
the authority for *whether a decision still binds*; these files are the authority for *what
was actually said*.

## How to triage your file (per-role controller)

For each section in YOUR file:

1. **Is it a ruling or a narrative?** A ruling ("never X", "always Y because Z") belongs in
   `DECISIONS.md` if it still binds. A narrative (events, tests, results) belongs in STATE
   or nowhere — it was never a decision.
2. **Still binding?** Check the index's status, then check reality: the code/tool may have
   superseded it, or it may name a flag/path that no longer exists. A ruling that names a
   removed path is a **stale pointer**, not a decision — file it as a defect rather than
   copying it forward.
3. **Whose rule is it?** If it binds every role, it is NOT yours to copy — put it in the
   PROGRAM template (`estate.md` here lists those). Copying an estate-wide rule into one
   project's DECISIONS is how this contamination happens again.
4. **Write it where a tool reads.** `<state>/<role>/DECISIONS.md`. NOT
   `<state>/<role>/OPERATOR-DECISIONS.md` — nothing reads that file, and a rule written
   there is invisible to your successors (corrected in the controller-handover skill
   2026-12-23).

## The files, per project

Counts are `## ` sections attributed to that project. Files marked **+** also received
re-attributed sections from the intelligent second pass.

| File | Sections | Role that owns it | LIVE home (write here first) | PROMOTION target (once it must outlive the role) |
|---|---|---|---|---|
| `agctl.md` + | 21 | `agctl` | `.controller-state/agctl/DECISIONS.md` | `agctl/KNOWN_ISSUES_TODO_BACKLOG.md` / `docs/design/agctl/` |
| `platform.md` + | 36 | `platform` | `.controller-state/platform/DECISIONS.md` | `docs/design/platform/DECISION-*.md` (none yet) |
| `rollback.md` + | 20 | `rollback` | `.controller-state/sessions/bd4e7b45-…/DECISIONS.md` (its SESSION dir is what the reader serves; LIVE) | `docs/design/debian-rollback/` |
| `assay.md` + | 15 | `assay` | `.controller-state/sessions/vbpub-assay-20261209T204625Z-573920/DECISIONS.md` (its SESSION dir) | `assay/nyxloom-trove/decisions.md` |
| `core.md` + | 10 | `core` | `.controller-state/core/DECISIONS.md` | `docs/design/ciu/` |
| `ciu.md` + | 7 | `ciu` | `.controller-state/ciu/DECISIONS.md` | `ciu/KNOWN_ISSUES_TODO_BACKLOG.md`, `ciu/docs/` |
| `hostobs.md` | 6 | `hostobs` | session-dir `DECISIONS.md` (registered role) | `docs/design/hostobs/DECISIONS-2026-11-07.md` |
| `estate.md` + | 6 | **ALL roles** | *(not a project's — see the next row)* | `PROGRAM-*/` template — NEVER a project's DECISIONS |
| `cmru.md` + | 5 | `cmru` | `.controller-state/cmru/DECISIONS.md` | `cmru/KNOWN_ISSUES_TODO_BACKLOG.md`, `cmru/nyxloom-trove/decisions.md` |
| `edge.md` + | 5 | `edge` | `.controller-state/edge/DECISIONS.md` | `docs/design/tls-edge/` |
| `netcup.md` | 4 | `netcup` | `.controller-state/netcup/DECISIONS.md` | `docs/design/netcup/` |
| `run_gate.md` + | 4 | **`run-gate` / `ci` lane owners** | *(not a controller role)* | `ci/` or `run-gate` backlog |
| `rustdesk.md` | 2 | `rustdesk` | `.controller-state/rustdesk/DECISIONS.md` | `docs/design/rustdesk/` |
| `truenas.md` | 1 | `truenas` | `.controller-state/truenas/DECISIONS.md` | `truenas/tnt/BACKLOG.md`, `truenas/unchained/` |
| `vm_lab.md` | 1 | `rollback` (vm-lab is its inspector) | `.controller-state/rollback/DECISIONS.md` | `docs/design/debian-rollback/` |
| `vbpro.md` + | 1 | **`dstdns` (a DIFFERENT repo)** | *(not this repo)* | hand to dstdns |

**Why two columns (the operator's rule, 2026-12-23).** Controller decisions are intentionally NOT
git-tracked: `.controller-state/` is git-ignored and holds live WIP that changes every session. The
committed canonical record is the project backlog and the design docs, and a decision moves there
only when it is PROMOTED — i.e. when it must bind after the role's own state is gone. `ctl decisions`
already implements this split: an entry that names a tracked path is a `FOLD-CANDIDATE`, and the
CONTROLLER decides, never the tool. So write a still-binding ruling into the LIVE home first, and
promote deliberately; do not dump it straight into tracked docs, and never write
`OPERATOR-DECISIONS.md` (nothing reads it).

`00-UNATTRIBUTED-REVIEW.md` is the **AUDIT TRAIL**, not a work item: it holds all 51
sections with the reasoning for where each went. Read it only to check a specific
attribution.

## Sizing note for a controller's read budget

`platform.md` (36 sections, 33 KB) and `rollback.md` (20 sections, 25 KB) are larger than
one read slice. A controller triaging them should take `##` sections in batches — each
section is self-contained and carries its own timestamp.

## Provenance

- Source: `.controller-state/main/DECISIONS-FROZEN-ARCHIVE.md` (frozen copy,
  md5 `ee2d75fe9cf48fb5793080f53e6a2cda`).
- Untouched original: `.controller-state/archive/operator-decisions-2026-12-23/`.
- The state root's live `operator-decisions.md` was **removed 2026-12-23** on operator
  instruction, after proving it had no production and no test reader.
- This directory is a **copy** into a tracked path: the git-ignored
  `.controller-state/main/operator-log-extract/` would not survive a `git clean`.
- Reassembly verified byte-exact: 133,477 B = 133,477 B across all 123 sections.
