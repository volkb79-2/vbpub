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

---

## Appendix — full VERIFIED code inventory (exhaustive search, 2026-12-23)

The three instances above are the ones found first by hand. An exhaustive search of
`scripts/controller/**` and `agctl/src/agctl/**` found the deviation is **pervasive across the verb
family**, not limited to the hooks. Grouped:

**A2′. The out-of-tree plan is implemented in SIX places, not one** (all must move together):
`hooks/ctx-hooks.py:510` (`plan_path`); `ctl-compact.py:173-178` (`plan_file_for`);
`ctl-hygiene.sh:135-139`; `ctl-persistence.py:412-414` and `:455-460` (archive lands beside root
`plan.yaml` for main); `resume-read.sh:462` (`plan_slice main`). A single `main`→`<role>` move in
ctx-hooks alone leaves the other five pointing at the old root plan.

**B′. "Being the state ROOT is being main"** — `ctl-compact.py:131-132`
(`if resolved == root.resolve(): return "main","state-root"`), `:160-164` (main base = root, topic
base = `root/role`; main's session-dir predicate is `HANDOFF.md`, a topic's is `STATE.md` — two
selection rules), `:528` (receipt `shape = "main" if role=="main" else "topic"`),
`resume-read.sh:463-471` (main's handoff falls back to the STATE ROOT; a topic's to `$base/HANDOFF.md`).

**C′. A main-only SLICE SET** — `ctl-compact.py:353-355,414-421`
(`MAIN_SLICES` vs `TOPIC_SLICES`; `if role=="main" or has_decisions`),
`ctl-persistence.py:389-393` and `ctl-compact.py:1572-1574` (`if role != "main" and has_decisions`),
`resume-read.sh:461` (`PRIME-main-controller.md` hard-coded), `:472` (PROGRAM.md §8), `:473`
(`operator-decisions.md`, read ONLY for main), `:441-446` (`git log -8 origin/main` + worktree count,
main only).

**D′. main admitted to the role set WITHOUT the `STATE.md` contract** —
`ctl-hygiene.sh:107` excludes a `main/` dir from `controller_roles()`, `:129`
(`for role in ["main"] + controller_roles()`), `:294-296` (P2 skips main), `:311-316` (main measured
as ONE file, topics THREE); `resume-read.sh:661` (main dispatches before `project_role`, never
validated by an on-disk `STATE.md`); `ctl-new.py:251-257` (`ctl new` REFUSES project `main` —
"'main' is reserved… resume-read.sh main selects its own special slices").

**E′. Hook identity/allow-list** — `ctx-hooks.py:1446-1473` (`own_main_handoff = state/"HANDOFF.md"`;
fallback names root `operator-decisions.md`), `:1768-1775` (main's plan is READABLE by every role but
writable only by main), and `:1359` `def handoff_note(..., role: str = "main")` — a default that names
main when a caller omits the role (the same fallback class as `resolve_plan_role`, at signature level).

**F′. agctl models main as "own", every role as a "peer"** — `agctl/src/agctl/sources.py:549-557`
`read_own_handover` = `repo_state_dir/HANDOVER_FILE` (root); `estate.py:481-492` `_own_handover_field`
(labelled *"own handover (pre-migration input: the repository's .controller-state)"*) vs
`_peer_handover_field` `:495-509` (peers read `<state>/<peer>/`); `estate.py:758` the `HANDOVER own`
header field; `sources.py:453-480` `scan_peers` cannot derive main (files at root, not a subdir), which
is WHY the separate own-handover reader exists.

**G′. main as default SENDER/RECIPIENT of peer messages** — `pi-ctl-send.sh:26,45` +
`.env.controller:62` (`PI_CTL_SEND_FROM=main` — every shell-sent peer message defaults FROM main);
`pi-ctl/core.mjs:833,1029,2006,2015` (`writePeerMessage("main", …)` — stall/compact alerts go TO
main; `sendWindow(guard,"main")`); `core.mjs:493,513-518` + `bridge.mjs:133-151` — `to==="main"` is the
only recipient with an acked/claimed bridge. A session that is not main is the default sender to a
recipient that no longer exists.

**H′. main's artifacts baked into housekeeping** — `ctl-state-backup.sh:69-74` backs up root `plan.yaml`
(main's) plus `.controller-state`; `ctl-keepalive.sh:37` hard-codes `vbpub-main-controller` as the first
keepalive name.

**CONCRETE BUG (fix on its own, not just a main special-case):** `ctl-compact.py:1499` reads
DECISIONS as `state_dir/"DECISIONS.md"` (root-literal) while `ctl-persistence.py:461` reads
`base/"DECISIONS.md"`. For `main` both are the root file (correct); for a TOPIC invoked with a
session dir, `ctl compact` silently targets the ROOT decision file while `ctl persistence` targets the
topic's — the SAME receipt reports two different decision surfaces. This is the root-vs-role fault
line leaking into a verb that otherwise resolves topics; it is a real correctness defect for any
non-main role with a session dir. Filed separately as **CTL-164**.

**Verbs that take NO role and assume a bare `<state_dir>/<file>`** (`ctl-handoff.py:117`,
`ctl-decisions.py:492`, `ctl-state-prune.py:348`) — correct for main, silently wrong for a topic
unless the caller passes `<state>/<role>`. Same fault line, opposite failure mode; folds into CTL-163.

**Confirmed NON-deviations (do NOT touch):** `ctl-doctor.sh:324,326` "main" is a host-table MODE
label; `pi-ctl-launch.sh:242` `MAIN_ROOT` is the git main checkout applied uniformly to every role;
`git log -8 origin/main` / `refs/heads/main` are the git BRANCH; `agctl/estate.py:211` skipping
`branch == "main"` is the integration branch, not the role. `hook.get("agent_id") or "main"`
(`ctx-hooks.py:2058,2105`) means "the main agent, not a spawned subagent" — a different sense.

**No main special-casing in:** `ctl-status.sh`, `ctl-session-dir.sh`, `ctl-state-prune.py`,
`resume-lib.sh`, `pi-ctx.sh`, `build-readback.py`, `ctl-relaunch*`, `route-relaunch.sh`,
`ctl-restart-check.sh`, `h-claude-compact.sh`, `h-claude-new.sh`, or any agctl module other than
`estate.py`/`sources.py`.

**Scale:** ~35 sites across 13 files. This is a retirement refactor with an enumeration witness,
not a find-and-replace.

---

## Appendix B — on-disk findings (verified 2026-12-23)

**`main`'s designated plan path is confirmed exactly:** the only per-role plan OUTSIDE
`<state>/<role>/` is `/workspaces/vbpub/plan.yaml` (there is NO `.controller-state/plan.yaml`),
85,032 B, mtime 2026-12-13, **untracked AND git-ignored (`.gitignore:389 /plan.yaml`)** — exactly
`$state/../plan.yaml`, what `plan_path("main")` returns. Stale: no live writer since 2026-12-13.

**A registered main SESSION dir exists and is what the reader would prefer.**
`.controller-state/sessions/index.tsv` maps `main -> 01a264ab-bb99-7119-bd56-0d96e84c45c5`; that dir
holds a `HANDOFF.md` (248,572 B, 2026-12-12, same size as the root = a COPY) and `PLAN.md` (15,032 B),
`session.json` `topic: wpsalvage, handover: .controller-state/HANDOFF.md#95`. `resume-read.sh
read_main()` reads `sessions/<main>/HANDOFF.md` when a main session is registered and only falls
back to the root `HANDOFF.md` otherwise — so a "main read" today reads a **2026-12-12 session copy**,
and the root file is labelled "frozen lineage from before the migration."

**`PROGRAM-2026-11-24/` is wired in for EVERY role, not just main — stale content, LIVE wiring.**
`.env.controller:384` sets `RESUME_READ_PROGRAM=PROGRAM-2026-11-24`; every role's `read_topic` and
`read_main` read `$state/$PROGRAM/PRIME-<role>.md` and `$state/$PROGRAM/PROGRAM.md` (tail of §8).
So this is NOT a main-only artifact to delete — it is the estate's current programme dir, whose
CONTENT is stale (PROGRAM.md 197 KB, 2026-12-05). Do not remove it as "main debris"; re-point or
refresh it.

**No main successor exists** in `handovers/` (no `vbpub-main-controller-successor.md`), while role
successors do (`vbpub-core-…` 750 KB, `vbpub-rollback-…` 447 KB, etc., all stale).

**A misplaced NON-main handoff at the root:** `.controller-state/HANDOFF-a-truenas.md` (73,560 B,
2026-12-22) is a `vbpub-truenas` controller's handoff sitting at the STATE ROOT (a second copy lives
correctly at `truenas/HANDOFF-a-truenas.md`). It is not a main artifact — but its presence at the root
is the SAME root-vs-role misplacement this ticket is about, for a different role. Fold the cleanup in.

**`operator-decisions.md` has per-role equivalents that already exist:** `ciu/DECISIONS.md`,
`agctl/DECISIONS.md`, `rustdesk/DECISIONS.md`, `sessions/<id>/DECISIONS.md`, etc. So the root
`operator-decisions.md` (152 KB, 2026-12-18) is main's-central-decisions file by convention only;
roles already keep theirs under `<role>/`.

**The `-main` suffix on hook files is EVIDENCE of the default, not of a live main.**
`.controller-state/hooks/estate-<sid>-main.json` / `pressure-<sid>-main.json` appear for ANY session
without `CTX_ROLE` (`resolve_plan_role` → "main"). `bd4e7b45` (rollback's live session) has a `-main`
file dated today — proof the suffix tags the FALLBACK. This is the same mechanism as CTL-161.

**Legacy main debris at the root** (safe to archive, preserve before delete): `archive/HANDOFF-before-43-*.md`
(411 KB) + `archive/HANDOFF-history-*.md` (305 KB) + `archive/plan-history-*.yaml` (28 KB) — frozen
main lineage; `pi-implementer-rule-*.md`, `impl-run-and-selfcheck-block.md`, `compact-launch.log`,
`gate-suite-*.log`, `venv-freeze-*.txt`, 60+ `readback-*.md`. `.controller-state` totals 6.0 GB.

**Confirmed per-role plans exist for:** ciu, agctl, rustdesk, truenas, wp-aio (only); no `main/plan.yaml`.

---

## Appendix C — docs & skills prose inventory (verified 2026-12-23)

The code is the persistence; the PROSE is what tells a fresh controller to behave as if a main
exists. The most operationally harmful hits (an instruction pointing at a dead role):

**SPECIAL-DUTY that is actively misleading** (tells sessions to obtain authority from a non-existent main):
- `scripts/controller/BRIEF-TEMPLATE.md:458-461` "a VM guest, which needs a **lease from the main
  controller**"; `:466-467` "ONE final review before its hand-over to **the main controller**";
  `:478-479` the main controller reads any delta; `:483-487` "tell main in one line when it starts …
  at most **2 main-wide**; ask main first … **Opus still needs main's GO**". A reviewer/implementer
  following this waits on nobody.
- `scripts/controller/dev:485,490,498` + `docs/DEV.md:38` + `docs/design/agent-dev/DESIGN.md:43` —
  "ask the main controller for a **push grant**" / image push "needs the main controller's grant".
- `scripts/controller/AGENTS.md:197` (one final review before hand-over to the main controller),
  `:1224,1230` "run in the main controller's monitor", `:1214` "use `to=main` to reach the Claude
  main controller".
- `agctl/docs/CONTROLLER-PRIMER.md:178-181` — "read your project's backlog and **tell MAIN** (one
  line) the first unit …"; `:31-32` "`main` is the coordinator (the distinguished read)"; `:39-40`
  "a bare `plan.yaml` is MAIN's".

**SPECIAL-PERSISTENCE documented as the RULE** (must change with CTL-163):
- `scripts/controller/docs/DESIGN-GUIDE.md:75-77` "**main's plan is `<state>/../plan.yaml`** … a
  project role's is `<state>/<role>/plan.yaml`"; `:31-34` "`main` is reserved for the distinguished
  coordinator … `ctl new main` refuses".
- `scripts/controller/docs/CONSUMERS.md:42,52-53` — `ctl new` refuses "the distinguished `main` name";
  the hook permits a role's plan "instead of main's".
- `scripts/controller/README.md:148-150` "`main` selects the distinguished coordinator slices"; `:1392`.
- **The `controller-handover` SKILL (packaged `agctl/src/agctl/skills/controller-handover/SKILL.md:12,
  88`; installed `~/.claude/skills/controller-handover/SKILL.md:18,94`; `~/.agents/skills/…:18,94` — all
  three byte-identical apart from the install banner): "for the main controller it is its OWN session
  directory … the central `.controller-state/HANDOFF.md` is **frozen pre-migration lineage**" and
  "`.controller-state/../plan.yaml` … for the main controller". A successor reads THIS skill and is
  taught the special paths. It contradicts its own next line ("decides from the file, not from a list").

**BENIGN (leave; or update only when the wording naturally changes):** `DESIGN-GUIDE.md:107-110`
default-role fallback note; `CONSUMERS.md:656-658` default session-kind; `CONFIGURATION.md` has NO
main-controller text (only the shared `RESUME_READ_PROGRAM` default); `CONTROLLER-PRIMER.md:26-28`
shared program slices; historical measurements in `CONTEXT-ECONOMY.md`, `no-time-budgets/DESIGN.md`
(attribution), `netcup/…BACKLOG:2111` (provenance). `CLAUDE.md` (both) name only the git BRANCH
`main` / the "shared main checkout".

**Note the asymmetry a fix must remove:** the packaged skill and its two INSTALLED copies are
currently identical; a change to the packaged `SKILL.md` must be ROLLED OUT (`agctl skills install`
then `skills check` → both paths `current`), or the installed copies keep teaching the old rule.
