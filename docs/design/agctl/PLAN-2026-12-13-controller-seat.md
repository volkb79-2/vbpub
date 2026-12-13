# agctl/controller seat plan — started 2026-12-13

Tracked home for the controller plan for the `scripts/controller` + `agctl` seat. The live
machine form is `plan.yaml` at the repo root, which `.gitignore:389` ignores; this file is the
**authoritative** copy across a devcontainer rebuild, and `plan.yaml` is kept in sync from it.

Reasons, measurements and the operator's turns: `DECISION-route-selection-and-roles-20261213.md`
beside this file.

## Binding decisions

1. **CTL-40 REJECTED.** The "bash frozen" rule was never enforced (346 commits, +25,665/−7,274
   lines to non-test files since it was filed; 54 files over the 50-line budget; no test). It is
   replaced by: *no new cross-cutting logic in bash; a file may stay bash only while it is ONE
   harness's execution shim that owns no decision (route, role, mode, default, allowance
   interpretation)*.
2. **`AGENT_ROLE` is one cross-harness concept** (`implementer | reviewer | series-reviewer |
   controller`). `PI_RUN_MODE`/`CODEX_RUN_MODE` are one-release aliases. The role decides the
   appended rule paragraph, the write capability, and the verdict class — the same way on every
   harness.
3. **Role templates are tracked files, wrapper-appended, fail-closed**, and carry the operator's
   workflow contract: implementer self-reviews; a separate review follows a non-trivial package;
   a separate **series** review when a series completed and a distinct model exists; the reviewer
   may always make **easy fixes under its own trailer** and must report bad choices, code quality,
   performance/efficiency and non-DRY — not only correctness. A harness that cannot grant partial
   write authority says so **to the reviewer** rather than silently promising it.
4. **The controller owns policy; agctl resolves deterministically** and explains. agctl never
   decides policy, never spends a generation probe, and never gates a launch on usage.
5. **Skills ship as package data** (`src/agctl/skills/<name>/SKILL.md`,
   `cli_extended.register_skills_verbs`) and `agctl` becomes a released project
   (`agctl/cmru.toml` already carries `prefix = "agctl-v"`). The release is gated on the wheel
   installing its skills.
6. **The `controller-handover` skill is stale** (AGC-13, record §9). The authoritative
   self-compaction path is the one the `ctx-hooks.py` PreToolUse message enforces: write the
   handover, write the guidance and prompt files under the state dir, then launch
   `scripts/controller/compact-resume.sh` (now `h-claude-compact.sh`) DETACHED.

## Package order

| # | Package | State | Gate / next |
|---|---|---|---|
| 1 | CTL-40 rejected + plan filed (this record) | **merged** `4c565f8a1`, `35a698627` | local only, unpushed |
| 2 | AGC-9: merge `codex-review-ephemeral-20261212` (Codex review appends implementer rules) | awaiting merge | its lane; the test must drive the review WRAPPER |
| 3 | AGC-10: `AGENT_ROLE` + role templates + AGC-14 template gaps | planned | docs-only first, then wrapper wiring + suite |
| 4 | AGC-13: skills as package data, rewritten handover, new self-compaction skill | planned | `agctl skills install|check|list` proven from a wheel |
| 5 | AGC-11: `agctl accounts` + `agctl limits` read-only ports (no Pi route has a reader today) | planned | agctl `tests` lane, 100% line+branch |
| 6 | AGC-12: selector — eligibility, policy in, rank inside a class, explanation out | planned | P2 catalogue folds in; P3 |
| 7 | Deferred (rev 5 unchanged): Pi adapter, OD usage reader (1b), Claude adapter, Codex adapter | planned | |

## Known facts a successor must not re-learn

- `~/controller/routes.toml`, `~/controller/providers.toml`, `~/controller/agctl.toml` are **absent**;
  no `agctl` on `PATH`. The registries exist in-tree only (`agctl/src/agctl/*.sample.toml`).
- `agctl skills`, `agctl backlog`, `agctl handover` **do not exist**. `docs/BACKLOG-FORMAT.md`
  documents them as the intended interface; only `scripts/controller/tests/test-ctl-hygiene.sh`
  scans backlogs today.
- `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` has **not** migrated to `BACKLOG-FORMAT` (no
  `archive/`, no `INDEX.md`, still a status table). `BACKLOG-FORMAT.md:141` makes migration
  one-commit-on-first-touch and P-plat-16 owns it — so CTL-40 is marked REJECTED in place rather
  than closed by migrating a 3,000-line file as a side effect.
- `plan.yaml` (repo root) is gitignored and contains a **pre-existing duplicate id**
  (`PROGRESS-44` twice, lines 129/133). Not introduced by this seat; not fixed here.
- `resume-read.sh agctl` works via the derived `STATE.md` fallback (RC 0) although its usage line
  lists only `main|platform|core|assay|hostobs|edge|rollback|cmru`.
- The `.claude/skills/controller-handover` copy exists in ~140 worktrees; they are copies of one
  tracked file, not independent skills.
