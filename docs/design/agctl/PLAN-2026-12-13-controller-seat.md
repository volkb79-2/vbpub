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
7a. **A role is a PROMPT, not a sandbox (record §12.1).** Reviewers may run validation and make
   small correctness fixes because the brief says so; nothing narrows the harness's tools to
   enforce a role. Every harness carries every role; *impossible* is a last resort, not a design
   position.
7b. **Rate-limit snapshots are a lower bound, not an allowance (record §12.2).** A recorded turn's
   window cannot attribute consumption across shared accounts, and is stale anyway. Allowance is
   **live** (the provider's own channel — Codex's app-server RPC, which costs no inference),
   **stale snapshot** (tie-break only, labelled), or **unknown**. Pi/Claude/OpenDesign are
   per-provider work, not written off.
7c. **Prompt text is shared data; skills are pointers (record §12.3).** One tracked role-template
   set read by both the scripts and agctl; a skill points at the live source instead of restating
   it (restating is how `controller-handover` went stale).
7d. **A series is a whole-diff review at the merge point (record §12.4).** Six packages of two
   backlog items merge to main together, and *that* is the review scope. The controller declares
   the series at the merge point; it is never inferred.
7. **Trust before rigor (operator 2026-12-13, record §11.1).** The framework states the rule and
   the controller decides placement; it does not hash a reviewer's tree to prove it behaved.
   The 474-line ephemeral/atomic-report rewrite was deleted unmerged and is **not** to be
   rebuilt. A mechanism justified only for Codex does not exist — design once, cross-harness.
8. **A controller launch hint outranks the config default (record §11.6).** Resolution is
   hint → controller policy → default-for-availability, and a route suggestion never overrides
   the hint.
9. **Agents must outlive the controller's pane (record §14.3).** Agents start in separate tmux
   panes, detached; the operator can read and follow them directly, and closing the controller's
   harness costs only the controller.
10. **Fail loudly (record §14.2).** A check that cannot establish its fact fails with a message
    naming what it tried and what it needed — never a silent fallback, never `2>/dev/null || true`
    around a precondition.

## Package order (corrected 2026-12-13 — supersedes the earlier order; see record §11.8)

Phase A = fix the existing scripts and get core features working. Phase B = CTL-40 declared in
force for new development, after Phase A holds. The interim bridge is allowed: a bash script may
call agctl where that is cheaper than porting it.

| # | Package | State | Gate / next |
|---|---|---|---|
| 1 | CTL-40 rejected + plan filed (this record) | **merged** `4c565f8a1`, `35a698627` | local only, unpushed |
| 2 | AGC-9: merge `codex-review-ephemeral-20261212` | **merged** `0d5763a57` | merge product's lane still owed (pool was full) |
| 3 | AGC-10 + the review-rules rewrite: `AGENT_ROLE`, role templates on ALL THREE harnesses, remove `review-prompt-rules.md`'s "execute nothing" ban, add self-review / per-package review / series review / easy-fixes / suggestions | next | docs first, then wrapper wiring on claude+codex+pi + suite |
| 3a | **AGC-17: `h-claude-job.sh` / `h-claude-review.sh`** | next (with 3) | without it "every harness carries every role" is false on day one; detached, own tmux pane. **First grade = claude + pi; codex second grade; opencode REMOVED** (§16.2) |
| 3b | **AGC-13 skills as package data** (pointers into the shared template set) | moves ahead of the sweep | nearly free once the templates are shared data, and makes the contract durable at once |
| 4 | **Phase A consistency sweep** | planned | the three launchers must agree on observable behaviour; no new rigor |
| 4a | **AGC-21 atomic-vocabulary verbs** (state/handover rotate, verified edit, archive-and-point) **and the whole self-compact as ONE call** | planned — moved UP | §16.1: pane preflight + persist all elements + in-tool checks + `/compact` + receipt, one call, tmux state returned. Every agent pays the antipattern cost on every handover |
| 4b | **AGC-20 self-restart onto another account/harness** (informed by live allowance, executed in the persistent pane by a detached helper) | planned — above monitors | almost lossless via the persisted STATE/HANDOFF/guidance/resume prompt; self-compaction one level up |
| 4c | **AGC-19 cross-harness send/read over tmux**; **AGC-18 tracked monitors + subscribe + bounded wait** (medium); **AGC-16 session-file compaction pressure** (nyxloom-harness) | planned | simple first; loud failures, never swallowed (§14.2) |
| 5 | **Core features** | planned | self-compaction reliable; all harnesses reachable; providers/accounts incl. `pi:openai-codex-*`; `routes check` + availability + suggestion |
| 6 | AGC-13 skills as package data + agctl release | planned | release gated on the wheel installing skills |
| 7 | AGC-11 `agctl accounts` / `agctl limits` | planned | must present **measured / hint / unknown**, never fake a number (§11.7) |
| 8 | AGC-12 selector | planned | order is **hint → policy → default** (§11.6); suggestion never overrides a hint |
| 9 | **Phase B: CTL-40 in force** | planned | after Phase A holds |
| 10 | Deferred (rev 5 unchanged): Pi adapter, OD usage reader (1b), Claude adapter, Codex adapter | planned | |

## Known facts a successor must not re-learn

- `~/controller/routes.toml`, `~/controller/providers.toml`, `~/controller/agctl.toml` are **absent**;
  no `agctl` on `PATH`. The registries exist in-tree only (`agctl/src/agctl/*.defaults.toml`,
  renamed from `*.sample` by AGC-45).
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
