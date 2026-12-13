# DECISION D-002 — route selection, cross-harness roles, and the fate of CTL-40

Written 2026-12-13 by the `vbpub-agctl` controller on taking over controller-script and
agctl work. Every claim below was measured in this checkout on 2026-12-13 unless it cites
a file:line or a command. Supersedes nothing wholesale; it is additive to DESIGN rev 5
(approved at `689e043d6`) and to `scripts/controller/docs/ROUTE-SELECTION-FINDINGS-AND-PLAN-2026-12-13.md`
(which stays valid as the *findings*, and is corrected in §6 where its premise was wrong).

## 1. Authority taken (operator 2026-12-13)

The operator asked this session to "be the controller to take over controller scripts/agctl
work", to finalize the plan, and to adopt self-compaction. Concretely derived:

- The seat is `vbpub-agctl`. Its pre-existing authority (`PRIME.md`, operator 2026-12-09)
  already grants `scripts/controller/**` edits with registered-lane evidence, merging to
  `main` `--no-ff`, and self-review in place of an independent reviewer. The operator's
  2026-12-13 turn extends that to **finalizing the route-selection plan** and to the
  **cross-harness role/prompt contract**.
- Therefore AGC-6's "`scripts/controller` remains rollback-owned until a cutover" rule is
  **superseded in fact**: `scripts/controller` is being edited continuously (see §2) and
  this controller owns it now. A separate rollback cutover agreement is no longer a
  precondition; the lane evidence is.
- Recording: `.controller-state/agctl/PRIME.md` gains this, and the operator's own words are
  appended verbatim to `.controller-state/operator-decisions.md`.

## 2. CTL-40 is REJECTED and closed — the freeze was never in force

The entry ("Put controller logic in a stdlib Python package on cli-extended; keep bash
frozen"). The *package* half is right and already exists. The *freeze* half is measurably
false, so a rule nothing enforces must stop being cited as a constraint.

Measured on `scripts/controller`, non-test files, since the 2026-11-24 filing:

- `+25,665 / −7,274` lines over **346 commits**; **82 distinct non-test files** touched in
  December alone (`+10,141/−4,598`).
- **54 files exceed the "~50-line entry point" budget**; **15 exceed 500 lines**
  (`pi-ctl/core.mjs` 2,328, `h-pi-job.sh` 1,878, `pi-rpc-driver.py` 1,287, `lib.sh` 884).
- New bash/mjs/py files *added after* the freeze: `ctl`, `account-home.py`,
  `pi-ctl/{core,bridge,extension}.mjs`, `pi-rpc-driver.py`, `codex-tmux.sh`,
  `pi-pidns-bash-worker.sh`, `resume-read.sh`, ten `h-*.sh` launchers.
- Nothing enforces it: `tests/test-entrypoints.sh` checks mode bits, not line counts.
  `scripts/controller/README.md:27` states the "freeze" as fact; it is aspiration.

**Replacement rule (binding):** no line budget. Instead, per change:
(a) new cross-cutting logic goes into `agctl` Python, not into another bash heredoc;
(b) a bash launcher may stay bash only while it is *one harness's execution shim* — it may not
own a decision (route, role, mode, default, allowance interpretation);
(c) every changed file keeps its registered-lane evidence (the controller `suite` lane).

**How it is closed here (measured, not assumed):** `scripts/controller` has NOT migrated to
`docs/BACKLOG-FORMAT.md` — there is no `archive/` dir and no `INDEX.md`, and the file is still a
status table with `## CTL-NN` sections. `docs/BACKLOG-FORMAT.md:141` says a file migrates **on
first touch, in one commit for that file**, and names `scripts/controller` as a P-plat-16 pilot.
So closing CTL-40 would otherwise mean migrating a 3,000-line backlog as a side effect of a one-line
decision — which is exactly the kind of unrelated churn this controller should refuse.

Decision: **mark CTL-40 `REJECTED` in place with a dated reason and a pointer to this record**, and
do the `BACKLOG-FORMAT` migration as its own package (P-plat-16 already owns it). The status table
row and the section both change in one commit, so a reader sees one answer in two places.

## 3. The role is a CROSS-HARNESS concept, and the variable names are wrong

The operator's question — "how is e.g. `CODEX_RUN_MODE` used … wouldn't the role be used for
claude or pi in the same way?" — is correct, and the measurement confirms it is inconsistent.
A *role* is one of `implementer | reviewer | series-reviewer | controller`. It is harness
independent. Today it is spelled per harness and implemented in three different degrees:

| entry point | role selector | rule paragraph appended | reviewer write access |
|---|---|---|---|
| `h-pi-job.sh` | `PI_RUN_MODE` (implementer\|review) + yield block + self-check block | `implementer-prompt-rules.md` | writable |
| `h-pi-review.sh` | exports `PI_RUN_MODE=review` | `review-prompt-rules.md` | **none**: `--tools read,grep,find,ls` |
| `h-codex-job.sh` | `CODEX_RUN_MODE`, default `implementer` (`.env.controller:195`) | either | writable |
| `h-codex-review.sh` | **sets none** → inherits `implementer` | *wrong rule set* | `danger-full-access` + `--ephemeral` |
| `h-opencode-job.sh` | none | none | writable, unconstrained |
| `h-claude-*` | none | none | interactive only; no job/review entry point at all |

**Decision.** Rename the concept, not each instance:

- The selector is **`AGENT_ROLE`** for every harness (`implementer`, `reviewer`,
  `series-reviewer`, `controller`). `PI_RUN_MODE` / `CODEX_RUN_MODE` remain accepted
  *aliases* for one release (they appear in `.env.controller`, `CONFIGURATION.md`, tests and
  operator habit), then retire. The names describe the role, not the product.
- The role decides **three things, not one**: (1) which rule paragraph(s) the prompt carries,
  (2) which write/tool capability the launch has, (3) which run record / verdict class it
  emits. Today only (1) is partly wired, and (2) diverges silently between harnesses.
- **A reviewer's write capability is a policy choice with one answer per role**, not a
  per-harness accident: `reviewer` may make *easy fixes in the reviewed branch under its own
  trailer* (operator 2026-11-13/14, `rules.md:91-93`), which today is **impossible for pi**
  (no write tool) and **unbounded for codex** (`danger-full-access`). See §4.

**New defect found (unfiled, now filed as AGC-9):** `h-codex-review.sh` does not set
`CODEX_RUN_MODE=review`, so a Codex review through the documented review entry point appends
`implementer-prompt-rules.md` + the E-021 yield block and omits `review-prompt-rules.md` — the
same wrong-toolset failure recorded for pi on 2026-12-09. It is already fixed on the **unmerged**
branch `codex-review-ephemeral-20261212` (`6370cf3ce` + `d10a4e015` + `aac604bf3` + `9a4f28e85`);
this is a **merge decision**, not a new fix. It also disproves "the 2026-12-11 review's findings
are closed": F2/F4 centralisation findings remain open too (`.env.controller` declares **zero**
`CTX_*` keys while `context-policy.json` owns them).

## 4. The role's prompt template must carry the workflow contract

The operator's second requirement. Four statements must be part of the **role template** (not
prose in `rules.md`, which an agent may not be given):

1. **The implementer self-reviews after its work** — exists (`implementer-prompt-rules.md`
   final paragraph, wrapper-appended so a brief cannot omit it). Keep as a contract of the
   `implementer` role, owned by the role template.
2. **A separate review follows a non-trivial package** — today prose (`rules.md:43-45`,
   `BRIEF-TEMPLATE.md` 9i). Must become the `reviewer` role's template preamble.
3. **If a series of packages was done and a separate model is available, run a separate series
   review** — today prose only (`BRIEF-TEMPLATE.md` 9i: "ONE final review per series"). Must
   become the `series-reviewer` role, distinct from `reviewer` because its scope is the series
   delta to a bound head and it may use a stronger model.
4. **The reviewer may always make easy fixes itself and must also report bad choices / code
   quality / performance / efficiency / non-DRY — not only correctness.** TODAY CONTRADICTED:
   `review-prompt-rules.md` says "execute nothing … there is nothing to write, install, build,
   format, clean up or verify"; `rules.md` permits Sol reviewers to fix small things. Two
   statements, one role, opposite answers.

**Decision.** The role templates are **tracked files, one per role**, and the wrapper appends
them (fail-closed if missing — the existing pi/codex behaviour). Each carries the workflow
contract above plus quality-scope text. `reviewer` and `series-reviewer` carry write authority
for *easy fixes only*, under their own trailer, and report anything larger; `controller` and
`implementer` carry the definitions they already have. Where a harness cannot grant partial
write authority (pi review has no shell), the template says so **explicitly to the reviewer**
rather than silently promising a capability ("you may fix nothing in this harness; report and
recommend instead"), so the reviewer never believes it did an edit it could not do.

## 5. The selection program (finalized shape)

The findings doc's four-stage plan stands, with two corrections:

- **P1/P2 first, and they are ports, not new design**: `opendesign-accounts.py` account state
  and `ctl-limits.sh` Codex allowance evidence become `agctl accounts` / `agctl limits`. The
  live `ctl-limits` route table still covers **exactly four Codex routes** and never names pi
  (`grep` for `pi`/`openai-codex` returns nothing), so Pi routes have **no** allowance reader
  today — CTL-42's gap is confirmed post-restore.
- **P3 is a selector that reads, never decides policy**: controller policy (role→task class,
  quality floor, independence, cost posture) is *configuration* in `agctl.toml`; agctl ranks
  deterministically inside an accepted class and explains. This is what the operator means by
  "the controller should decide actual usage" — the controller supplies the policy and the
  override; agctl supplies the deterministic resolution and the audit line.
- **owner-account logic** = the `model-defaults.json` `accounts` labels (7 today: 2 codex
  ChatGPT homes, 2 codex Open Design homes, 2 pi Open Design providers, Anthropic; **no
  `pi:openai-codex-*` entry**, which is CTL-120's second gap) plus `account-home.py`, folded
  into `agctl accounts` and the route registry as the *account registry*, with the wrapper route
  names retained as pins/audit keys.

## 6. What this corrects in the findings doc

The doc's Recommendation (exec summary 5, §§8-9) says "keep `scripts/controller/**` untouched
under the active bash freeze and ownership boundary". Both premises are false (§2, §1). The
selection *mechanism* still belongs in agctl; a **harness shim and the role templates** belong
in `scripts/controller` and are edited there. The doc's own gap table is otherwise accurate and
is adopted as the work list.

## 7. Open operator decisions (my defaults stated)

1. Role-selection variable: rename to `AGENT_ROLE` with per-harness aliases for one release
   (**default: yes**); alternative — keep `PI_RUN_MODE`/`CODEX_RUN_MODE` as the permanent names
   (rejected: two names for one concept is the defect).
2. Reviewer write authority: `easy fixes under own trailer, everything else reported`
   (**default: yes**); alternative — read-only everywhere, and a fix run does the edits (safer,
   but loses the operator's 2026-11-13 allowance and the fixes are the cheap half).
3. Series-review model: separate route, `strongest available` when one exists
   (**default: yes**); alternative — same route as the per-package reviewer.
4. Where task-suitability policy lives: controller-owned `agctl.toml` policy read by agctl
   (**default: yes**, per findings doc Q1).
5. "Resets first" ranks **within a suitability class** only (**default: yes**, findings Q2).

## 8. Skills ship with the package; the package becomes a release (operator 2026-12-13)

The skills are part of the product, not loose files in `.claude/skills/`:

- agctl ships `src/agctl/skills/<skill-name>/SKILL.md` (+ any files) as **package data** and
  registers the shared verb group with `cli_extended.register_skills_verbs(registry,
  package="agctl")`. Measured contract (`libraries/cli-extended/src/cli_extended/skills.py:1-8,
  :727`): install/uninstall/check/list, with installed copies **stamped** (frontmatter metadata,
  a visible banner and an integrity sidecar), so stale, locally modified, foreign and orphaned
  skills are told apart and **never clobbered** (`:446-449`: default target `~/.claude`, plus
  `~/.agents/skills`). That is the mechanism the operator means by "a mini cli that installs the
  skills automatically".
- Skills to ship, in order: `controller-handover` (exists, `.claude/skills/controller-handover`),
  `controller-self-compaction` (new — the launch/guidance/prompt/verify contract currently lives
  only in prose), `nyxloom-successor` (successor recovery for a user-stopped run), plus the
  role-template installer if the templates are to be user-visible.
- **Retire** `.claude/skills/controller-handover` once `agctl skills install` is proven, and delete
  the ~140 stale worktree copies (they are copies of a tracked file, not independent skills).
- **agctl is a released project**: `agctl/cmru.toml` already carries `prefix = "agctl-v"`,
  `artifacts = ["wheel"]`, SCM versioning and the `tests` release step. The FIRST `agctl-v*` release
  waits for slice 1 (DESIGN §8). Shipping skills is a precondition of that release, because a
  wheel that installs code but not the skills leaves the agent contract unshipped.
- Earlier AGC-6's "skills move in later" is superseded: skills ship with the first release.

## 9. The controller-handover skill is STALE — audit (operator: "question everything")

Audited against the live code on 2026-12-13 (Claude Code **2.1.346**; the skill's own text cites
2.1.331). Five claims are wrong in ways that misdirect a successor:

1. **Location.** The skill says "Append to `HANDOFF.md` (today `.controller-state/`)". The session
   directory factory (`ctl-session-dir.sh` + `.controller-state/sessions/index.tsv`) makes the
   authored handover **`<session-dir>/HANDOFF.md`**; the central `.controller-state/HANDOFF.md`
   (248 KB) is described by `resume-read.sh:222` as **"frozen lineage from before the migration"**.
   A successor following the skill writes to the frozen file and is never read.
2. **`agctl handover archive/header/check/ready` do not exist.** `grep handover agctl/src/agctl/`
   finds only estate-field mentions; there is no handover module and no registered verb. The
   skill's step 3 tells the controller to run three commands that will fail. The real rotation is
   manual (append the newest `## RESUME HERE #N` block, newest supersedes).
3. **`READY` marker unimplemented.** No `READY` writer anywhere in the kit or agctl, while
   DESIGN §6/§3 specifies atomic-rename `READY` with name/path/sha256/head/session/UTC.
4. **Block cap contradicts the code.** The skill says "at most 8,000 characters". The measured
   contract is **`RESUME_READ_CAP_BLOCK=3000`** (`.env.controller:300`) and
   `RESUME_READ_TOTAL=26500`; a 12,376-byte newest block is **truncated** by `resume-read.sh:217`.
   The skill must say "3,000 bytes, measured", and the `FIRST ACTION`/`HEADLINE`/`OPEN QUESTIONS`
   lines must survive truncation (put them first).
5. **Index section wrong.** "DESIGN sections 4-5" — the handover sections are **§3, §6, §6a**.

Also stale/unsafe: `reset with compact-resume.sh` is `h-claude-compact.sh` behind a deprecation
symlink (correct command, retired name); the footer markers are tied to 2.1.331 while this host
runs 2.1.346 (unverified for 2.1.346); the `resume-read.sh <role>` usage string
(`scripts/controller/resume-read.sh` usage line) is **stale** — it lists `main|platform|core|assay|
hostobs|edge|rollback|cmru` and omits `agctl`, while `agctl` *works* by the `STATE.md`-derived
fallback (`RC=0`, printed STATE). The usage line should derive, not enumerate.

**Decision:** the skill is rewritten as part of the skills package (item 8), and the rewrite is
evidenced by the same cold-read test the skill already prescribes (§3 step 8) — every path exists,
every command runs. Filing this as AGC-13.

## 10. First package order (for plan.yaml)

1. **Merge `codex-review-ephemeral-20261212`** after its lane (closes AGC-9's measured defect).
2. **Role vocabulary + role template files** (`AGENT_ROLE` + role templates carrying §4), in
   agctl where mechanism lives and the wrappers where the append lives (AGC-10).
3. **Skills as package data + a rewritten `controller-handover` + `controller-self-compaction`**
   (AGC-13), with `agctl skills install` (§8). This is what makes this controller's own
   self-compaction contract correct rather than prose.
4. **P1 port**: `agctl accounts` + `agctl limits` read-only, four Codex routes + Pi coverage (AGC-11).
5. **P2**: one machine catalogue; fold `model-defaults.json` facts; add Pi subscription accounts;
   fix stale `codex:github2` entitlement (CTL-120's registry half).
6. **P3**: selector with policy input and explanation (AGC-12).
7. Deferred per rev 5 unchanged: Pi adapter, OD usage reader (1b), Claude, Codex adapters.
8. **Release**: first `agctl-v*` after slice 1, now also gated on the skills installing from the
   wheel (`cmru.toml` already carries the SCM contract).

## Appendix — the operator's turns, verbatim (2026-12-13)

Recorded here because `.controller-state/` is gitignored: the local workflow keeps them in
`.controller-state/operator-decisions.md`, and this tracked copy is the one that survives.

1. "get oriented and read `scripts/controller/docs/ROUTE-SELECTION-FINDINGS-AND-PLAN-2026-12-13.md`
   to get oriented what we want to work on, also question `CTL-40 bash freeze`. you should work in a
   worktree. lets finalize the plan/goals. the challenge is this work entails work with providing
   capabilities for different harnesses, the unification, the owner account logic and defaults,
   changing availability, controller should decide actual usage, and the high level prompt use"
2. "lets make CTL-40 rejected and closed. how is e.g. `CODEX_RUN_MODE` used? my questions aim at why
   codex? wouldnt/shoolndt the role be also used for claude or pi in the same way? (question all var
   names). and if role prompt templates are used, we need to have some things in there / relevant to
   the controller workflow : implementer self-reviews after its work; separate review after a
   non-trivial package; if series of packages was done and separate model is available, run separate
   series review; the reviewer should always be allowed to make easy fixes iteself, make suggestions
   on discovered bad choices, code quality, performance/efficiency, non-DRY. it is not only about
   correctness."
3. "you will be the controller to take over controller scripts/agctl work. persist our insights and
   decisions, adopt the self-compaction. your questions again didnt come through. maybe write context
   and recommendation in text as well, i can answer"
4. "check the handover skill - the skill itself might be stale - question everything ;)"
5. "the relevant skills (controller, self-compaction, ...?) should be part of the controller scripts
   project / agctl. and controller scripts project / agctl should eventually become a released
   project as well, including a mini cli that installs the skills (agctl based on `cli-extended`
   could do this automatically)."

## 11. OPERATOR REDIRECTION 2026-12-13 — trust first, framework before rigor (supersedes §5's rigor)

The operator redirected the scope after §10. This section overrides the parts of §5 named below;
where they disagree, this section wins.

### 11.1 The target is a small, trustworthy framework — not proof machinery

Operator's words: *"we just aim at a little framework of script(s) (single agctl python later) that
allows to start harnesses using our config/auths, provide self-compact, estate information, shared
monitors. the template/prompt work holding guideline and policies. we have to rely somewhat on
agents adhering to given rules e.g. where they write their plan.yaml, state, handover prompt,
... thus the `ephemeral review wrapper` seems the wrong direction, delete if you dont want to
salvage things."*

Consequence: the worktree-invariance / atomic-report machinery described in §5's neighborhood was
**deleted** (`wip/codex-review-ephemeral-suspend-20261213`, 474 lines, never merged) and never
filed. It was the wrong direction: it tried to *prove by measurement* what the framework should
*state as policy*. A review's report location is a **controller placement decision** (§11.3), and a
reviewer that has been told where to write does not need its tree hashed to enforce it.

Standing principle, replacing "verify everything mechanically":
- **State the rule, ask for adherence, and design so the honest path is the easy one.**
- Mechanical enforcement is for contracts that cannot be stated usefully (e.g. "which account
  did this turn actually use" — the operator cannot see it and the launcher can). Everything else
  is guidance plus a check that a *declared* fact is true, never a hunt for undeclared evidence.
- Anything that must apply to all harnesses must be designed **once and cross-harness**. A
  mechanism justified only for Codex does not exist (§11.2).

### 11.2 Harness parity is a precondition, not a detail

Operator: *"why specific to codex? we always have to consider all our targeted harnesses claude,
codex and pi."* Every capability is specified against **all three**: Claude, Codex, Pi. A package
that improves one launcher and leaves the other two inconsistent is the defect this seat exists
to remove — it is exactly what produced AGC-9 (Codex review briefed as an implementer while Pi
did it correctly).

### 11.3 Where files go is the CONTROLLER's decision

Operator: *"usually our agents should work in worktrees. it is the controllers decisions where to
place files, a review could be temporary (then place in a controller's owned territory) or to be
persisted with repo/project then thats the place to put it."*

So placement has exactly two classes, and the controller states which one applies:
- **Temporary** (a review result, a run log, an intermediate report) → controller-owned territory
  (`$CONTROLLER_RUNS_DIR` or the controller's state dir), never inside the reviewed worktree.
- **Persisted with the change** (design decision, backlog entry, a plan that outlives the run) →
  the repo/project, tracked, in the worktree that carries the change.

This replaces the §5 assumption that reports must be *proven* out-of-tree; they are *placed*
out-of-tree because the controller says so.

### 11.4 Feature-first; the freeze becomes real AFTER it

Operator: *"get core features working (self-compaction, access to all harnesses,
providers/accounts, route check/suggestion/availability presentation, ...). once that is done we
then want to freeze (aka CTL-040) and further dev only with agctl. we could also decide to move
new important functionality to agctl and existing scripts would call agctl if that is cheaper
interim."*

CTL-40's *status* stands (withdrawn as a claim about the past — it was never enforced; §2
unchanged). But its *forward intent* is reinstated as a goal with a trigger, not as a constraint
now:

- **Phase A (now):** fix the existing scripts until they are consistent and predictable to
  consumers — no surprises. Core features working: self-compaction, all three harnesses reachable,
  providers/accounts resolvable, routes checkable/inspectable with availability and a suggestion.
- **Phase B (freeze):** once Phase A holds, CTL-40 is declared in force for *new development*;
  new functionality goes to agctl.
- **Interim bridge, explicitly allowed:** an existing bash script may call agctl where that is
  cheaper than porting it. That is *forward* adoption, not the old "bash frozen" rule.

### 11.5 Decision-by-decision disposition of §7

| §7 item | Operator answer | Effect |
|---|---|---|
| 1. `AGENT_ROLE` cross-harness | **accepted** | AGC-10 proceeds as written |
| 2. Reviewer write authority | **accepted, and the contradiction is removed** | `review-prompt-rules.md`'s "execute nothing … nothing to write, install, build, format, clean up or verify" **goes away**. Reviewers **may run things to validate** and **may make small correctness fixes themselves**, and **must report suggestions** beyond correctness (bad choices, quality, performance/efficiency, non-DRY). |
| 3. Series-review model | **modified — not "strongest available"** | "**Reasonably stronger**, cost-efficient for the task." A difficult project/task may get different impl/review models than the default. The scripts/config propose a default for *current availability*; **the controller decides whether to deviate**. |
| 4. Policy location | **accepted** | controller-owned `agctl.toml`, agctl ranks inside a class and explains |
| 5. "Resets first" ordering | **accepted** | ranks within a suitability class only |

### 11.6 The controller's hint outranks the config default

Operator: *"a controller could be started e.g. with a hint to use 'openai github luna model' for
impl even though the scripts config default would be 'opendesign github2 deepseek-eco'. then the
controller should honor that while running."*

So the launch hint is **binding policy for the controller's lifetime**, not a suggestion to be
re-derived. Concretely, the resolution order is:

1. An explicit controller/operator hint (e.g. `impl = openai/github/luna`) — honoured as given.
2. Otherwise controller policy in `agctl.toml` (role → task class, quality floor, cost posture).
3. Otherwise the script/agctl default for current availability.

A route suggestion (`agctl routes check` / the availability presentation) **never overrides 1**;
it may report that the hint's route is unavailable or over cost, and the controller decides.
This is what "the controller should decide actual usage" means in practice.

### 11.7 What "allowance" evidence actually exists today (plain answer)

The three levels are not equal, and this is the whole reason `agctl limits` is a genuine port:

- **Codex** — *recorded*. Each Codex run leaves `rate_limits` snapshots (five-hour and weekly
  windows with reset timestamps) in its own rollout/stream. `ctl-limits.sh` reads them by first
  attributing a run to an account via that run's `<run>.route` and `<run>.thread` records, then
  reading that thread's rollout (`ctl-limits.sh:6-11,278,344`). It knows the numbers **for
  routes that have already run**, not for the provider in general.
- **Open Design** — *local state only*. There is no provider-side remaining-allowance fact. The
  reader has local blocking/fairness state with a `blocked_until` epoch, and the provider's
  HTTP 402 carries a reset. `blocked_until` is therefore an **ordering hint**; the 402 is
  authority (`ctl-limits.sh:448-460`).
- **Pi subscription routes and Claude plans** — *nothing*. No supported reader exists, so no
  remaining-allowance figure can be shown at all. The operator's own measured fact applies:
  routes run until the limit with no preflight refusal.

Consequence for the design: `agctl limits` must distinguish **"measured"**, **"hint"**, and
**"unknown"** rather than presenting three unequal facts as one column. An unknown is reported
as unknown; it is never rendered as a number, and it never silently ranks a route first.

### 11.8 The corrected package order

§10's order is replaced. Phase A is *features and consistency first*; rigor packages move behind
the functionality they would otherwise block.

| # | Package | Why now |
|---|---|---|
| 1 | AGC-9 merged (done: `0d5763a57`) | unblocks review correctness on one harness |
| 2 | **AGC-10 + §11.5 item 2**: `AGENT_ROLE`, role templates cross-harness, rewrite `review-prompt-rules.md`, add self-review/series/suggestion contract | the operator's contract; touches all three harnesses |
| 3 | **Phase A consistency sweep**: make the three harness launchers agree on *observable* behaviour (where the prompt comes from, what is appended, where output goes, what the marker says). No new rigor. | "no surprises to consumers" |
| 4 | **Core features**: self-compaction made reliable and documented; all-harness reachability; `providers`/`accounts` resolution incl. `pi:openai-codex-*`; `routes check` + availability presentation + suggestion | the operator's Phase A list |
| 5 | **AGC-13 skills as package data** + agctl release (gated on the wheel installing skills) | ships the contract with the tool |
| 6 | **AGC-11 `agctl accounts` / `agctl limits`** with measured/hint/unknown (§11.7) | after the scripts agree on what a route *is* |
| 7 | **AGC-12 selector**: hint → policy → default (§11.6) | last; consumes 4-6 |
| 8 | **Phase B: declare CTL-40 in force** for new development | after Phase A holds |

## 12. OPERATOR CORRECTIONS 2026-12-13 (second round — overrides §11.5/§11.7 where they differ)

The operator corrected three claims in §11. Those claims were mine, not the operator's, and they
were wrong. This section supersedes them.

### 12.1 A role is a PROMPT, not a harness capability (§11.5 item 2 corrected)

Operator: *"review is not a setting on the harness, its only about the prompt assigned, the rules
given."*

So the pi review tool set (`--tools read,grep,find,ls`) is a **policy decision I encoded as a
capability restriction**. It is wrong and must be reversed: a reviewer is given the prompt that
permits validation runs and small correctness fixes, and its tools follow that role — the harness
is not narrowed to enforce the role.

**Every harness must be able to carry every role.** That is not enforced by a setting or a
sandbox, unless a setting explicitly activates it. The framework may decline a combination as
*impossible*, but that is a last resort to be named when it occurs, not a design position — and we
cannot name such a case today. Nothing in the role design may invent one.

### 12.2 Rate-limit snapshots are not an allowance figure (§11.7 corrected)

Operator: *"which numbers? if we have several sessions using an account the usage is deducted from
their sum and even potential other consumers of that account/API key. how are rate limit snapshots
useful? querying the current limit and avail models is possible with a dummy codex instance (or you
queried some server/api i think)"*

Correct on every point. A recorded `rate_limits` snapshot is written when that turn reached the
server; it says what the window looked like **then**, for that account, and it:
- **cannot attribute consumption** — several controllers on one account drain the window by their
  sum, plus any other consumer of the account or key;
- is **stale by construction**, so a "remaining" read from it is meaningless.

Therefore the §11.7 taxonomy is **wrong**. It is replaced by:

| Class | Meaning | May it rank? |
|---|---|---|
| **live** | queried now from the provider's own channel (Codex: the app-server JSON-RPC that `codex-models.sh` already speaks — `model/list`, `account/read`; costs no inference) | yes |
| **stale snapshot** | a recorded turn's window, a **lower bound at a stated time**, never "remaining" | only as a tie-break, labelled |
| **unknown** | no supported reader yet | yes, labelled; never first by default |

**Per-provider work is required, not written off** (operator): Pi subscription routes and Claude
plans must be investigated through their own surfaces (provider sites / the harness's own API),
Open Design through its site plus `opendesign-accounts.py`. "No supported reader exists" was a
claim about *readers* that I wrongly stated as a claim about *facts*.

### 12.3 Prompt text is SHARED DATA; skills are pointers, not copies (§11.3-§11.4 extension)

Operator on where templates live: *"if we talk about text/data, we could share this data between
scripts and agctl? maybe skills should just be small and pointers?"*

Yes, and this is the stronger design:
- **One tracked role-template set is the single source**, read by both `scripts/controller` and
  agctl. Prompt text is data, not code, so there is no port to do and no freeze to survive.
- **A skill is a pointer**, never a duplicated paragraph: "the contract is at `<path>`". This is
  exactly how `controller-handover` went stale — it embedded facts instead of pointing at the
  live source (§9 is the evidence, not a prediction).
- A shipped skill may add *how to operate this tool*, but it must not restate policy text that
  the templates own.

### 12.4 A "series" is a review SCOPE with a controller-declared trigger (§11.5 item 3 corrected)

Operator: *"a implementation streak of several implementers, several tasks being implemented in
several rounds, a overall complex bigger change/feature that makes a additional review useful. lets
say you group 2 backlog items each into 3 packages, when all 6 backlog items are done you would
merge to main, thats when you get a whole diff review over all 6"*

So a series review is **not** a per-package review with a stronger model. It is:
- **scope:** the WHOLE diff of the completed group (all 6 backlog items / all 6 packages), reviewed
  once;
- **trigger:** before the group merges to main, and **declared by the controller** — nothing in the
  tree can know that six packages constitute one series, so the controller states it;
- **model:** reasonably stronger and cost-efficient (operator, §11.5 item 3) — chosen *because* the
  scope is the whole change, not because "series" is a special role.

Consequence for AGC-10: the role set needs a distinct `series-reviewer` whose **prompt states a
whole-diff scope**, and whose **trigger is an explicit controller declaration at the merge point**.
It is not inferred from a hook or a plan.yaml grouping.

## 13. OPERATOR STEERING 2026-12-13 (third round) — drop the snapshots; analyse the SESSION, not a scraped number

### 13.1 Snapshot-derived "remaining" is removed, not merely downgraded (§12.2 corrected again)

Operator: *"snapshot-derived 'remaining' is not an allowance figure at all. plain useless to be
removed."*

So the `rate_limits` rollout scraping goes **out of the product**, not into a "stale snapshot"
class. It is not a lower bound worth a column, a tie-break or a label — it is a number that looks
like an allowance and is not one, which is worse than no number.

**Live is the only allowance source.** For **OpenAI** that is the Codex **app-server over
JSON-RPC** (the channel `codex-models.sh` already speaks; no inference cost). Agreed and adopted.

**Two readers stay as open backlog entries, not as written-off rows** (operator):
- **Anthropic** — no usable subscription API today. Keep the entry open.
- **Open Design** — needs reading *and* a web-site login.

Until a reader exists for one of them, its allowance is **unknown**, printed as unknown, and never
rendered as a figure.

### 13.2 Analysis, where it is actually wanted: the SESSION FILE (this steering supersedes §13.1's scope)

Operator: *"if we want some analysis (and we do, e.g. for estimating the optimal compaction point,
so we can dynamically inform on compaction pressure towards self-compaction), we want dynamic
analysis of the session file (currently territory of `nyxloom-harness` but might need new features
for this)."*

This is the real requirement behind "allowance", and it is a **different question** from "how much
has this account used": it is **"how full is THIS session, and when should it compact?"**

Design consequences:
- The input is the **session transcript** (Claude `.jsonl`, pi session, codex rollout), read live
  while the session runs — not a provider API and not a controller run record.
- The output is **compaction pressure**: a signal the controller can act on, so self-compaction
  is *informed* rather than triggered by a fixed line count or a lucky `/compact`.
- Ownership: the analysis is **`nyxloom-harness` territory today** (`nyxloom/tools/jsonl-metrics.py`
  is the existing measured tool, per the user-global CLAUDE.md). If it needs new features, they are
  added **there**, not invented inside `scripts/controller`. The controller consumes a signal; it
  does not grow a second transcript parser.
- This replaces the earlier assumption that `ctx-hooks.py`-style thresholds are the whole story: a
  threshold is a coarse stand-in for a measurement that the session file can actually provide.

### 13.3 So the corrected mental model of "availability"

Two unrelated concerns were being conflated under one word:
1. **Account allowance / entitlement** — "may this account serve a turn now, and on which models?"
   → **live** reads only (OpenAI app-server today; Anthropic and Open Design open entries).
2. **Session pressure** — "how close is this session to needing compaction?"
   → **session-file analysis** in nyxloom-harness.

Neither is a scraped rollout snapshot, and neither is a launch gate. `agctl` presents both as
**information**; the controller decides. Nothing here may block a launch.

## 14. OPERATOR DESIGN GOALS 2026-12-13 (fourth round) — cross-harness communication, panes, tracked monitors

Persist these as design goals. They are goals, not a mandate to build machinery now; §11.1's
"keep it simple, fail loudly" applies.

### 14.1 Cross-harness communication and session steering

Operator: *"we want to allow cross-harness communication, session steering (e.g. from controller to
impl agent), so leveraging the tmux pane we use, e.g. typing and reading might help, our tools
might help with that. self-compaction is a example i think."*

- **Self-compaction is the worked example**: the controller types `/compact <guidance>` into a
  pane, waits for a receipt, then types the resume prompt. That is controller→agent steering over
  tmux, and it already exists (`h-claude-compact.sh`).
- The goal is that the **same channel** carries a steer (a course correction, an answer, a
  interrupt) to an implementer or reviewer regardless of harness.
- Existing partial tools: `pi-ctl-send.sh` (pi), `ctl` `send`, pane reading. What is missing is one
  **harness-neutral** send/read contract.
- **Keep it simple first.** tmux typing and pane reading are the mechanism; do not build a message
  bus. Fail loudly on a missing pane or an unreadable pane; never swallow the failure.

### 14.2 Error discipline (operator, explicit)

*"checks are good, just fail loudly on errors, dont swallow, informative error messages."*

So: a check that cannot establish its fact **fails** with a message naming what it tried and what
it needed. No silent fallback, no `2>/dev/null || true` around a precondition. This is consistent
with §11.1 (trust the agent for policy) and opposed to it only where a *fact* is unverifiable —
and there the answer is a loud failure, not a guess.

### 14.3 Harnesses must survive the controller's pane closing

Operator: *"currently i often cannot close a harness without losing background agents or running
monitors."*

The goal: **an agent and its monitors outlive the controller's pane.**
- Agents are started in **separate tmux panes** — which also makes them directly readable and
  followable by the operator.
- Closing the controller's own harness therefore costs nothing but the controller's session.
This is the concrete reason `h-claude-job`/`h-codex-job` must be launched detached and why the
controller must never own a child whose death kills the work.

### 14.4 Monitors are tracked by agctl, and agents SUBSCRIBE to them

Operator: *"monitors would get tracked by agctl, agent(s) could subscribe to it, e.g. 2 controllers
(or a reviewer) wants to know when a long running VM job finished or produced some trigger output.
agctl could even wait e.g. 2min for events to arrive and notify the agent in a concated prompt on
the results. (saving calls, like tool batching)"*

Design shape:
- A monitor is **registered** with agctl (id, what it watches, the owner, the state) so it survives
  the session that started it and is discoverable by anyone who needs it.
- Many subscribers per monitor: two controllers, or a reviewer, can wait on the same long-running
  VM job.
- **Batching is the point**: `agctl` may block for a bounded window (e.g. 2 min) and then deliver
  all events that arrived as **one concatenated result**, instead of the agent polling once per
  event and spending a call each time.
- This directly serves §13.2's compaction pressure too: a monitor can report "pressure is rising"
  as an event rather than requiring a transcript poll.

**Simplicity constraint:** the first version is a tracked registration + a bounded wait that returns
what arrived. Not an event bus, not a pub/sub broker. A subscriber that misses the window re-reads
state, and a monitor that is gone is a loud error.

## 15. OPERATOR DESIGN GOALS 2026-12-13 (fifth round) — self-restart across accounts, and atomic agent operations

### 15.1 Self-restart onto another account/harness is a first-class goal (and corrects §14.3's claim)

Operator: *"even another thing a level up: self-restart with a different provider/account would be
great. if the session limit of our current account gets near zero, the agent gets informed, can
request/schedule a self-restart in the existing (persistent tmux pane) on a different account
(and/or harness/provider/account/model/effort) — all state and handover prompt is persisted, a fresh
session would be started almost losslessly."*

This is a **capability claim I got wrong** before it: I said a monitor cannot outlive the session.
It can, and the correction is structural:

- The **pane** is persistent and is not owned by the harness. A helper process launched **detached
  from the session** (via agctl) can outlive it, and can type into that pane afterwards — including
  restarting a harness there. So "make it outlive my session" does not need a harness-internal
  monitor; it needs a detached helper plus the pane, both of which we already have.
- The agent is **informed** when its account's session limit approaches exhaustion (live read,
  §12.2), then **requests or schedules a self-restart** onto a different
  harness/provider/account/model/effort.
- Losslessness comes from what is already persisted: STATE, HANDOFF, the guidance and resume
  prompts. A fresh session in the same pane resumes from those. This is the same path as
  self-compaction (§14.1), one level up: instead of compacting in place, start fresh elsewhere.

Priority: **higher than monitors** (operator: "monitors are medium prio"). It is the answer to both
"my account is nearly out" and "I need to keep working".

### 15.2 Atomic agent operations — no hand-rolled multi-file edits, no agent-written mini scripts

Operator: *"make the agents pre self-compaction about atomic - no handrolled edits of 3-5 files in
separate tool calls each: a single tool call instead to write/do everything e.g. via agctl. no
agent-written mini python scripts to edit the files in the right place and verify the contents!
that would our tool should provide robustly."*

The antipattern (self-evidenced in this session and in the paste): an agent writes a heredoc
`python3 - <<'PY'` that splits a state file, archives a slice, rewrites a pointer comment, then
re-reads and re-verifies — several calls, one fragile script, and every failure mode is the
agent's own invention. It happened repeatedly here (STATE.md archiving, and my own
`cat >> file <<'MD'` appends).

Wanted — a **tool-provided atomic verb per real operation**, so the agent asks for an outcome and
gets it, rather than hand-assembling file surgery:
- **state/handover append or rotate** (write the section, archive the overflow, update the pointer,
  verify the total) as ONE call;
- **handover write + guidance + resume prompt** as one call (the three files the compaction path
  needs, which today I write in three separate steps);
- **a tracked-file edit with its own verification** (change, then prove the change is present and
  nothing else moved);
- each verb **fails loudly** and is idempotent-or-refuses, never best-effort (§14.2).

The rule this imposes on us: **if a routine operation needs an agent-written script to be safe, the
tool is missing a verb.** That is a backlog item, not a prompt instruction.

### 15.3 Order of the goals after this round

Self-restart (15.1) sits **above** monitors (15.2's medium priority is AGC-18). The corrected
priority order in Phase A:

1. AGC-10 role contract + shared templates; AGC-17 Claude job/review entry point (both unblock
   "every harness carries every role").
2. **Atomic operations verbs (15.2)** — because every agent, including this one, currently pays the
   antipattern cost on every handover.
3. **Self-restart onto another account (15.1)** — informed by live allowance, executed in the
   persistent pane by a detached helper.
4. AGC-19 send/read, AGC-18 monitors (medium), AGC-16 session pressure.

## 16. OPERATOR STEERING 2026-12-13 (sixth round) — self-compact is ONE call; harness tiers

### 16.1 Self-compaction becomes a single tool operation (§15.2 applied to the worked example)

Operator: *"'tool-provided atomic verb per real operation' — the whole self-compact would become a
single tool call optimally, mechanical checks like consistency are possible via our tool,
requirements can be checked, ... our tool would persist/change all elements then return the call
(even return tmux state if prompt field is clear to edit and afterwards do the `/compact`)."*

So self-compact is not "write three files, then launch a helper". It is **one verb** whose whole
sequence runs inside it:

1. **preflight** — is the pane present, idle, and is the prompt field clear enough to type into?
   A pane that is mid-turn refuses (loudly), rather than typing into a busy editor.
2. **persist every element** — the handover block, the compaction guidance, the resume prompt, and
   any rotation/archival, each placed and verified inside the same operation.
3. **mechanical checks in the tool** — caps, required fields, the archive/pointer totals, that the
   guidance actually names a first action. These are checks the tool can make deterministically,
   which is exactly why the agent should not hand-build them.
4. **do the `/compact`** — type the guidance, wait for the receipt bound to the session id.
5. **return** — and report the outcome including tmux state, so the caller learns in the same call
   whether the prompt field was clear and whether the receipt arrived.

It is **atomic in the sense that matters**: the caller makes ONE call that either completes the
whole path or fails naming the step it could not establish. Not a filesystem transaction — a single
operation with no intermediate state an agent has to hand-verify.

Consequences: the three separate writes I performed today (handover append, guidance, prompt) are
one call; the receipt verification is the tool's job, not the agent's; and AGC-21's rule now has a
concrete first implementation rather than a sketch.

### 16.2 Harness support tiers (operator, binding)

*"we can remove support for opencode for now. first grade support for claude, and pi, second grade
for codex."*

| Tier | Harness | Meaning |
|---|---|---|
| **First grade** | **claude, pi** | full: job, review, role contract, self-compact, restart, steering. Any gap here is a defect. |
| **Second grade** | **codex** | supported and kept working, but not the yardstick; a missing capability is a backlog item, not a blocker. |
| **Removed (for now)** | **opencode** | do not spend effort. `ctl` must be **honest** about the removal — refuse with a message that says opencode support is removed, rather than silently dropping the case or pretending it is unknown. |

This reorders AGC-17's scope: `h-claude-job.sh`/`h-claude-review.sh` come first (first grade),
alongside pi's existing entry points; codex keeps working at its current level; opencode's job arm
is retired with an explicit refusal.
