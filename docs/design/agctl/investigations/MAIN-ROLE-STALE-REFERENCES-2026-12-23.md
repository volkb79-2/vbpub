# The `main` controller role — stale special-casing inventory (2026-12-23)

Question: a `main` session MAY exist, but it is a controller like every other (different TASKS,
not different PERSISTENCE or RULES). Historically one existed to coordinate merges; it does not now.
Find stale references that encode `main` as a special role and remove them.

## Liveness: there is NO main controller today

- Two sessions ever held the title: `2bd3b531` (`vbpub-main-controller`) and `a94bc0e7`
  (`vbpub-main-controller-old`). **Both last wrote 2026-11-24** (~29 days stale). Neither is live.
- The live peer set is project roles only (`vbpub-ciu`, `vbpub-rollback`, `vbpub-f4/…`), no `main`.
- `.controller-state/` has **12 derived project roles with a `STATE.md`** (agctl, assay, ciu, cmru,
  core, edge, hostobs, platform, rollback, rustdesk, truenas, wp-aio). **No `main/STATE.md`.**

The two main sessions predate the per-role `<state>/<role>/` contract (the roles are Nov-29/Dec-13;
main sessions died Nov-24). So `main`'s persistence is the OLD layout that the per-role migration
superseded but never removed.

## Category A — SPECIAL PERSISTENCE (main's state/plan/handover at a different location)

These are the real "deviating persistence" the operator objects to.

| # | file:line | what it does | deviation |
|---|---|---|---|
| A1 | `hooks/ctx-hooks.py:510` `plan_path()` | `return state.parent / "plan.yaml" if role == "main" else state / role / "plan.yaml"` — main's plan is `<state>/../plan.yaml` = repo-root `plan.yaml` (85 KB, untracked), OUTSIDE the state tree | every other role: `<state>/<role>/plan.yaml`. Comment at :508: "`main` is the distinguished coordinator: it has no `<role>/` directory" |
| A2 | `hooks/ctx-hooks.py:589` `resolve_handoff()` | `return state / "HANDOFF.md" if role == "main" else state / role / "HANDOFF.md"` — main's handoff at state ROOT (`.controller-state/HANDOFF.md`, 248 KB, frozen 2026-12-12) | every other role: `<state>/<role>/HANDOFF.md` |
| A3 | `hooks/ctx-hooks.py:536` `resolve_plan_role()` | `return "main", "default"` — an UNCONFIGURED session IS main | this is the fallback that made CTL-161 fire: a carrier-less project controller was handed main's frozen HANDOFF. The "default role is main" assumption is the root of the misfire |
| A4 | `hooks/ctx-hooks.py:1392` `derived_project_roles()` | skips `candidate.name == "main"` when enumerating on-disk roles | main is excluded from the very enumeration that defines "a project controller" |
| A5 | `hooks/ctx-hooks.py:493,510,1775` | `PLAN_MAIN_NAMES = ("main", MAIN_CONTROLLER_DEFAULT)`; forced-yield allow-list adds `plan_path(state,"main")` as readable | a role named main is granted read of the root plan specially |
| A6 | `resume-read.sh:455-470` `read_main()` | a whole separate read path for main: `PROGRAM-*/PRIME-main-controller.md`, root `plan.yaml`, own handoff at `session_dir main`, plus `PROGRAM.md §8`, `operator-decisions.md` tail, `git log -8 origin/main`, worktree count | a distinct persistence READ shape no project role has |
| A7 | `resume-read.sh:587` `role_names()` | `local -a roles=(main)` — main is advertised as a role prefix | |
| A8 | `resume-read.sh:655-661` | `--prime` refused for main ("main already has a handover and a PRIME file"); `read_main` when role==main | main exempted from the project-role prime flow |
| A9 | `ctl-hygiene.sh:365-370` | main's DECISIONS read prints `operator-decisions.md` instead of a `<role>/DECISIONS.md`; its cap is "declared" specially | main has a different decision-file surface |

**On-disk evidence of the special layout (all stale):**
- Root `.controller-state/HANDOFF.md` (main's, 248 KB, **2026-12-12 05:31**, 11 days dead).
- Root `plan.yaml` (main's plan, 85 KB, **2026-12-13**, untracked).
- Root `.controller-state/operator-decisions.md` (152 KB, **2026-12-18**) — main's decision surface.
- `PROGRAM-2026-11-24/` (PRIME-main-controller.md, PROGRAM.md, PLAN-*.md, …) — a whole PROGRAM
  tree read only by main's read path; last touched 2026-12-12.
- `.controller-state/main/` exists as a dir but holds only `accept19g/ briefs/ logs/ reports/` —
  **no STATE.md, no HANDOFF.md**. A fossil of the old main, not a live role dir.

## Category B — SPECIAL DUTY (main is an overseer that coordinates merges)

| # | file:line | what it says | problem |
|---|---|---|---|
| B1 | `hooks/ctx-hooks.py:353-361` `ROLE_RULE` | every session is told: "Your main controller is {main} (SendMessage). The handover list below is NOT yours." And "MAIN CONTROLLER … = PRIME-main-controller.md; … git log -8 origin/main; worktree count" | tells every project controller it has a MAIN boss to message. **There is no such session** — a controller gets told to coordinate with a dead role |
| B2 | `hooks/ctx-hooks.py:1461` `read_order()` | `"HANDOVER LIST OF THE MAIN CONTROLLER ({main}) ONLY:"` printed on a session whose role resolved to main | the "main's list" concept |
| B3 | `resume-read.sh:26,84-119,455` | main's read is a "distinguished coordinator read"; `MAIN sums to 16,700 B` budget allocated in the cap table | a special budget for a role nobody holds |
| B4 | `ctl-hygiene.sh:21` | "the DECLARED value for main, whose read prints operator-decisions.md instead" | |

The merge-coordination the operator mentions is **not** encoded as a distinct main *mechanism*
in code — merges are `--no-ff` to main and gated by lanes for every role. The "coordination" was a
DUTY of the main session, carried in prose/PRIME (`PROGRAM-*/PRIME-main-controller.md`), not a
special persistence contract. So removing the special persistence (Category A) is the real fix; the
duty text (Category B) should name main only as "a controller that happens to own merge coordination,"
not as an overseer everyone must report to.

## Category C — BENIGN (leave alone)

- `git log -8 origin/main`, `refs/heads/main`, "merge to main" — the git BRANCH `main`, unrelated.
- `MAIN_CONTROLLER_DEFAULT` used only as the default NAME string is benign once A3/B1 stop treating
  the default as an overseer; it is the constant name, not the concept.
- `hook.get("agent_id") or "main"` (`:2058,2105`) — "main" here means "the main agent, not a
  spawned subagent", a different sense; do not conflate.

## Recommendation (not built — filed)

Retirement of the special role is a real refactor, not a string delete: `plan_path`/`resolve_handoff`
are the ONE derivation shared by the reader (`resume-read.sh plan-path`) and the forced-yield
allow-list, so moving main's plan/HANDOFF to `<state>/main/` must change both together, plus migrate
the on-disk files (root `plan.yaml` → `<state>/main/plan.yaml`; root `HANDOFF.md` → `<state>/main/HANDOFF.md`),
and decide the fate of `PROGRAM-*/` and `operator-decisions.md` (are they main's, or estate-wide?).

Filed as **AGC-87** (agctl) and **CTL-163** (scripts/controller) with the witness requirements.
