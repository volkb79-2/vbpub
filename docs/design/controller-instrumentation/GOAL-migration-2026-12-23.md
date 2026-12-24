# GOAL — controller state migration, end to end (set 2026-12-23)

Set this as the goal. It supersedes the PREPARE-only ask: this goal CARRIES THROUGH to a finished
migration. `rollback` is LIVE — never touched until the operator says so.

## Definition of done

1. **Every pre-migration issue folded.** Any CTL/AGC/DR ticket that would make a successor act on a
   stale path, a stale prime, or a wrong directory is FIXED or explicitly WAIVED with a reason —
   not left open behind the migration.
2. **Every role migrated** on the layout the tools already enforce:
   - STATE / HANDOFF / DECISIONS on the base `ctl compact` writes (`compact_write_base`) — which for
     an `index.tsv` role is its SESSION dir, and for every other role is `<state>/<role>/`.
   - `plan.yaml` always `<state>/<role>/plan.yaml` (asked of `ctx-hooks plan-path`, never restated).
   - `PRIME.md` always `<state>/<role>/PRIME.md`, GENERIC and freshly rendered — never carried
     forward — VERIFIED to win over any shared prime.
   - No stale reference to `PROGRAM-2026-11-24`, `PLAN-<role>.md`, `operator-decisions.md` or a
     "main controller" survives in any role's live files.
3. **An extract folded in per role.** The role's last session (`nyxloom-harness extract
   --successor-brief`) becomes ONE handover block via `ctl handoff --block-file`, so the successor
   resumes from what the old session actually established.
4. **`origin/main` green.** Full controller suite green (read `^FAIL`, never the wrapper exit) and
   mutation suite green, with zero unwired tests (`test-suite-coverage.sh`).
5. **`PROGRAM-2026-11-24/` retired** — only after every reader of it has a verified alternative, and
   only after CTL-163 item 3 (the `PROGRAM.md` slice) is served from somewhere.
6. **A report per role** naming the base, what was repointed, what was retired, what was left and why.

## Roles and their session ids

| Role | Session id | Notes |
|---|---|---|
| ciu | `4f8dada8-e58e-4aed-8b76-cda49bae7029` | no own prime; plan 35 KB vs 1,312 B cap |
| rustdesk | `aa585003-8524-473f-86be-b6792580db18` | own prime — verify, don't replace |
| agctl | `5c5f14c4-9d9b-486b-9e9e-f8d693a6b7ee` | own prime; HANDOFF 408 KB |
| wp-aio | `9bc98e6b-b3c1-4883-aa5b-d0e7a0f31427` | no prime; plan 15 KB vs 1,500 B cap |
| cmru | `1b51f133-6891-457d-a531-323b611404ef` | own prime; role STATE 144 KB vs session 7.8 KB — decide |
| rollback | `bd4e7b45-184e-48a6-9f3b-506bfdd0b2c6` | **LIVE — LAST or never** |
| truenas | *(none)* | `RESUME-PROMPT-manual-restart.md` to refactor |
| assay (pi) | `vbpub-assay-20261209T204625Z-573920` | **167** commits not in main (the earlier "27" was hostobs' number carried across rows; measured on `assay-20261130_152055-v21design` head `abf9785ea`) |
| hostobs (pi) | `vbpub-hostobs-20261128T213401Z-3581770` | 27 commits not in main (its own count); review/gate recheck |
| core, edge, platform | *(no session given)* | role-dir roles; stale shared prime is the main defect |
| main | `01a264ab-bb99-7119-bd56-0d96e84c45c5` | dead since 2026-11-24; frozen archive only |

Pi ids live at `$HOME/controller/pi-ctl/sessions/<role>.session`; transcripts `$HOME/.pi/agent/sessions`.

## The Codex thread (fold-in decision)

`01a25971-ce77-7fe0-a5b5-a91b997b74cd`, started 2026-12-09, cwd `mdt-cockpit` (which is
`/workspaces/vbpub/mdt-cockpit`). MEASURED: its transcript EXISTS at
`~/.codex/sessions/2026/12/09/rollout-2026-12-09T06-16-00-01a25971-…jsonl`; the only controller-state
reference is `handovers/pi-tmux-guard-20261214.md`.

**MEASURED 2026-12-23 (resolved — it is NOT running, and there is nothing live to fold in):**
- Transcript `~/.codex/sessions/2026/12/09/rollout-2026-12-09T06-16-00-01a25971-….jsonl` is **691,982,587 B
  (692 MB), 133,522 records**, and its **last write is 2026-12-14T05:12:39Z — nine days ago**. The
  `pi-tmux-guard` handover (2026-12-14) said it "was still writing at 02:09Z"; it stopped at 05:12Z
  that day.
- So **no app-server thread is live for it**: nothing to kill, and no reason to touch the managed
  daemons. **Do NOT kill `app-server` pids 50775/55544** — they are the MANAGED daemons shared by
  every `.codex`/`.codex2` lane, not one per thread.
- **`nyxloom-harness extract --successor-brief` REFUSES `--format codex`**: "does not support 'codex'
  yet — supported formats: claude-code". So this thread cannot be folded in by the shipped tool.
- It served no controller role: cwd is `/workspaces/vbpub/mdt-cockpit`, and the only controller-state
  mention is the tmux-layout note above.

**CORRECTED 2026-12-23 by the operator and then by measurement: `--format codex` IS SUPPORTED.**
My first conclusion ("cannot be folded in by tool") was WRONG, and wrong by exactly the amount that
matters. Measured on the live binary (`NYXLOOM 0.13.1.dev7954+g61e67476f`):

| form | result |
|---|---|
| `extract --successor-brief --format codex` | **refused** — "does not support 'codex' yet — supported formats: claude-code" |
| `extract --preset readback --format codex` | **refused** — "does not support 'codex' yet — supported formats: claude-code, pi" |
| `extract --format codex --prose-only --max-words 600 --max-checkpoints 4` | **WORKS** — 4,666 B of prose |

**CORRECTED AGAIN 2026-12-23 after the independent review — the "ONLY" above was wrong too.** The
refusal surface is WIDE: `--successor-brief`, `--preset review`, `--preset ledger`, `--preset
readback`, `--tool-calls`, `--agent-comms` and `--strip-cd-prefix` all refuse codex; only
`--preset watch`, `--stop-state` and `--show-tool-calls` accept it. The gate is in
`nyxloom/src/nyxloom/cli.py:1273-1276` plus `session_extract/presets.py` (readback
`("claude-code","pi")` at :132) — **not in agctl**, which an earlier version of this file named.
What survives: the bounded `--prose-only` form reads codex fine, which is exactly the "few KB of
prose" a successor wants. **Decision: fold in the extract with that form**, and turn its result
into one handover block with `ctl handoff --block-file`.

**WHAT THE EXTRACT SHOWS THE THREAD ACTUALLY DID — it was not a stray, it finished a delivered
package.** NL-70 (nyxloom) completed: the `tester-unified` gate passed on candidate `28229727`
(2,974/2,974 changed executable lines, 628/628 branches), local `main` advanced to `118484fb`, the
round-9 Volker review passed with no blockers, both NL-70 worktrees were removed with their branches
retained, and nothing was pushed or released. **Verified 2026-12-23 in this checkout: `118484fb`,
`f64c21e4` and `28229727` all exist and all three ARE ancestors of `origin/main`.** So the work is
already landed — what a successor needs is the RECORD, not a repair.

The only follow-up worth filing is the two-form codex gap (readback/successor-brief), against
nyxloom — a tool limitation, not this migration's blocker. Do NOT re-extract 692 MB into a handover;
use the bounded prose form.

## Order

1. Fix the outstanding defects in this session's own work (CTL-170: `CTL_SESSION_DIR`, kit counts,
   `--json`; plus the `mutate-sources.py` retarget already applied).
2. Wave A — stale-prime roles, lowest risk: `assay`, `core`, `edge`, `hostobs`, `platform`.
3. Wave B — no-prime roles: `ciu`, `truenas`, `wp-aio` (+ their over-cap plans).
4. Wave C — verify-only: `agctl`, `rustdesk`, `cmru`.
5. Codex thread fold-in.
6. `rollback` — last, only on operator confirmation that it is idle.
7. Retire `PROGRAM-2026-11-24/` after CTL-163 item 3.
8. Final report + full suite + mutation suite green.

## PROGRESS LEDGER (updated 2026-12-24T00:0xZ, `origin/main` = `d0761ff4e`)

| step | state |
|---|---|
| 1. own defects (CTL-170 + mutation retarget) | **DONE** (`fb1ecfa40`) |
| 2. Wave A primes | **DONE** — assay, core, edge, hostobs, platform (+ ciu, truenas, wp-aio, harness-audit) rendered and VERIFIED WINNING; every owned path exists |
| 3. Wave B primes | **DONE** (same render pass); the over-cap plans are NOT touched — `plan.yaml` is a separate open item (`PLAN;` in the inventory for 8 roles) |
| 4. Wave C verify | **DONE** — agctl, rustdesk, cmru all read their own prime; cmru's double-STATE needs no decision (session dir owns STATE, role dir is frozen history) |
| 5. Codex fold-in | **INVESTIGATED + RULED**: thread delivered NL-70, landed on main; extract works via the bounded prose form. The handover block recording it is WRITTEN (#14); folding the extract text in is the remainder |
| 6. rollback | **NOT TOUCHED** — LIVE pane `%68` |
| 7. PROGRAM-2026-11-24 retirement | **NOT STARTED** — needs CTL-163 item 3 |
| 8. suite green | **RE-RUN CLEAN** (`/tmp/suite21.log`) after every fix this round; earlier runs were stopped mid-flight because they pre-dated the changes and I had edited `run-suite.sh` under them |
| CTL-171 (new) | **FILED + FIXED** (`6d30f68f9`) — `ctl prime` shipped a guessed `docs/design/<role>/` |
| **REPOINTING** | **CLOSED — BUILT AND USED IN PRODUCTION.** `ctl state edit` (`f88ec52c5`, `0f95b16f5`) + `ctl state rotate` (`08a8fc8ec`) + CTL-178's clock fix (`693df8a76`). The `core`, `edge` and `platform` controllers repointed their OWN STATE with `--role`; old text is in each role's `STATE-archive.md`, and their HANDOFF blocks that said "STATE is UNCHANGED / apply at the next compaction" were superseded by new blocks (`edge` #5, `platform` #70) |
| **SEQUENCE STEP 3 (stop warming)** | **SHIPPED** `d0761ff4e` — `ctl hop-off` (CTL-179), with CTL-180's two silent defects fixed (anchor UNIT, name-vs-id coverage) |
| **SELF-COMPACT ON IDLE** | The mechanical half is BUILT (`edit`, `rotate`, `hop-off`); what remains is the CONTROLLER's decision of what to fold, which is deliberately not automated |
| **SELF-COMPACT WITH PANE** | **OPEN** — item 4 of CTL-175; the pieces exist, the gating verb does not |


### PER-ROLE MIGRATION — SIX AGENTS REPORTED (2026-12-23T22:1x–22:3xZ)

| role | base | what the agent found | handoff delivered |
|---|---|---|---|
| core | role dir | STATE:16 "only main merges" is false (own PRIME + AGENTS.md), STATE:12/3 dead pointers; FD-074 7 commits undecided | **#1 created** (`created: true`, 3968 B) — the CTL-173 fix proven in production |
| edge | role dir | STATE:3 "sub-controller of vbpub-main-controller" false on four claims; HANDOVER.md is frozen history, bootstrapped HANDOFF.md | #1–#4, contiguous |
| platform | role dir | STATE:13's main socket DEAD (`kill -0` fails); 34a/29 ARE merged (STATE said not); blocks were stored OLDEST-FIRST | #67–#69, contiguous |
| rustdesk | role dir | `operator-decisions.md` deleted 2026-12-23; plan.yaml one commit stale; HANDOFF #14's byte figure wrong | #15 + #16 erratum |
| assay (pi) | session dir | **"27 commits not in main" is WRONG — 167**; V5b review FIX-FIRST with B1/B2 still open at the tip; no DECISIONS.md | #1 |
| hostobs (pi) | session dir | in flight | pending |

**The pi rows' "27 commits not in main" was carried across rows** (hostobs' number applied to assay).
166/167 is measured on `assay-20261130_152055-v21design` head `abf9785ea`. GOAL:39 corrected below.

Measured contaminated lines still awaiting that decision: core `STATE:16`, edge `STATE:3`,
platform `STATE:7`+`:13`, assay `STATE:8`; plus `../PROGRAM-2026-11-24/PLAN-<role>.md` and
`../operator-decisions.md` pointers in core/edge.

## How each agent must work

One role per agent. Read `MIGRATION-AGENT-BRIEF.md`, `MIGRATION-KIT-2026-12-23.md`, and regenerate
`migration-inventory.sh` before acting (it is a snapshot). Believe `ctl session --role <role>`'s
printed base over your own reading of the tree. Never `git stash`, never hand-edit a persistence
file, never delete a large file to fit a cap, never migrate half a role.

## Known obstacles

- `/tmp` is 95% full (38 G free) and that is what broke the mutation run with
  `could not write result` — clear space BEFORE the mutation suite, or it will fail for the wrong reason.
- `mutate-sources.py`'s `read-order-newest` mutant targeted a line CTL-169 replaced; it is retargeted
  but NOT yet proven to be killed.
- Every agent must scrub `CTX_ROLE`/`PI_CTL_NAME`/`CTL_SESSION_DIR` from its own environment before
  judgement, or the tests it runs will judge the agent's pane instead of the fixture.
