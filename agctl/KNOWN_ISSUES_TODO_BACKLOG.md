<!-- backlog-format: 1; prefix: AGC- -->

# agctl backlog

Closed items go to `archive/YYYY-QN.md`; format: `docs/BACKLOG-FORMAT.md`.

**Numbering note:** `AGC-15` was never filed (no entry, no reference, in any commit). `AGC-26` spent one round
as a phantom — four HANDOFF blocks and five compaction prompts named it while no file defined it — and is
filed for real (`## AGC-26`). Do not read either gap as a lost item; the numbers are labels, and an entry
exists only when this file has a heading for it.

## AGC-9 — a Codex review launch appends the IMPLEMENTER rule set (measured, fixed only on an unmerged branch)

**State:** CLOSED — `9a4f28e85` is ON `origin/main` (verified 2026-12-14 by ancestry, not by its state line) 
merge product `0d5763a57` lane **PASS** (`rgw-20261213T123008-p2658913-suite-v1001`, bound
`run-gate.commit=0d5763a575fa`, exit 0). Scope caveat: the `suite` lane drives the review wrapper
through its fake-`codex` fixtures, not a live Codex launch — it proves the merge broke nothing,
not that the wrapper selects its role against a real harness. · **Severity:** high · **Owner:** vbpub-agctl · **Links:** scripts/controller/h-codex-review.sh, scripts/controller/h-codex-job.sh:91-94, scripts/controller/.env.controller:195, `.controller-state/agctl/DECISION-route-selection-and-roles-20261213.md` section 3

**Problem.** `h-codex-review.sh` exports route, model, effort and home, then `exec`s
`h-codex-job.sh` — and never sets `CODEX_RUN_MODE`. `h-codex-job.sh` reads it from the committed
default `implementer` (`.env.controller:195`), so a Codex review through the documented review
entry point appends `implementer-prompt-rules.md` **and** the E-021 yield block, and omits
`review-prompt-rules.md`. That is the wrong-toolset failure measured for pi on 2026-12-09
(operator-decisions: a review relaunched through `pi-impl.sh` printed "run mode implementer"),
now reproduced on the Codex path by reading. `test-codex-parity.sh:116` only ever exercises
`CODEX_RUN_MODE=review` passed explicitly, so the suite cannot see it.

**Wanted.** Merge `codex-review-ephemeral-20261212` after its lane; the wrapper sets the mode
itself (a caller's implementer default cannot override a review entry point), and the test drives
the **review wrapper**, not a hand-set environment.

**Fix (merged 2026-12-13).** `h-codex-review.sh` exports `CODEX_RUN_MODE=review` itself;
`lib.sh` precedence rule 3 makes that beat both `.env.controller` and the caller's value.
`test-wrappers.sh` launches the wrapper with `CODEX_RUN_MODE=implementer` in the caller's
environment and asserts the review rules survive and the yield block is absent. The merge
(three conflicts: `h-codex-job.sh`, `tests/mutate-sources.py`, `CHANGES.md`) was resolved by
keeping **both** orthogonal additions — main's `${project_doc_args[@]}` and the branch's
`${codex_exec_flags[@]}` (`--ephemeral`) at all three invocations — never by side-picking.
What the merge does **not** carry: the separate ephemeral-report rewrite that was sitting
uncommitted in that worktree (worktree invariance by hashing HEAD/index/untracked modes/diff,
atomic report publication, NOT-SETTLED handling) was **DELETED unmerged** by operator decision
(2026-12-13): *"too complicated, we need to trust"*. It was the wrong direction — the framework
states the rule and the controller decides where a report goes, rather than proving compliance.
Do not rebuild it.

## AGC-10 — the role is cross-harness, but it is spelled per harness and implemented in three degrees

**State:** MOSTLY FIXED in this milestone (`d2cc28162` P1-P3 + `6795e093a` P4); `ctl` role plumbing and the reviewer preamble remain · **Severity:** high · **Owner:** vbpub-agctl · **Links:** `lib.sh` `agent_role()`, `h-pi-job.sh` / `h-pi-review.sh` (`PI_RUN_MODE` alias), `h-codex-job.sh` (`CODEX_RUN_MODE` alias), `h-claude-job.sh` (`CLAUDE_JOB_ROLE` alias), `implementer-prompt-rules.md`, `review-prompt-rules.md`, `series-review-prompt-rules.md`, `rules.md:91-93`, `BRIEF-TEMPLATE.md` section 9i

**Fixed 2026-12-15.** One `AGENT_ROLE` resolver in `lib.sh` answers for every harness, with the
three old spellings as one-release aliases. The precedence is by ORIGIN, not by name, and the
reason is worth keeping: only a CALLER-versus-CALLER disagreement is a real conflict, because a
host-file value is a DEFAULT for a launch that names none (pi's L8) and a shipped default is the
migration itself. `h-codex-review.sh` takes back a caller's `CODEX_RUN_MODE` by name, since a
review shim IS the review entry point (the AGC-9 fix). The "execute nothing" ban is gone and
`pi-review-argv` no longer narrows pi's tools (operator 2026-13 §11.5/§12.1); the review
wrapper's before/after tree comparison is what replaces the crippled tool set.
`series-review-prompt-rules.md` gives the whole-diff role the paragraph it never had, selected
BY ROLE on all three harnesses and on pi's continuation path. `<run>.role` is recorded so
`series-reviewer` cannot collapse to `reviewer` across a resume.

**Problem.** A role (`implementer | reviewer | series-reviewer | controller`) is harness
independent, but it is two different variables, absent on two harnesses, and the role decides
only one of the three things it must: which rule paragraph is appended. It does not decide the
write capability (pi review has no shell and no writer; codex review has `danger-full-access`)
and it does not decide the verdict class consistently. Separately, the workflow contract the
operator asked for is prose in `rules.md`/`BRIEF-TEMPLATE.md` that an agent may never be given,
and `review-prompt-rules.md` **contradicts** `rules.md:91-93`: it says "execute nothing … there is
nothing to write, install, build, format, clean up or verify", while the rules permit a reviewer
to make easy fixes.

**Wanted.** One `AGENT_ROLE` (`PI_RUN_MODE`/`CODEX_RUN_MODE` as one-release aliases); tracked
**role templates** appended fail-closed, carrying: implementer self-reviews; a separate review
follows a non-trivial package; a separate **series** review when a series completed and a
distinct model exists; the reviewer may always make **easy fixes under its own trailer** and must
report bad choices, code quality, performance/efficiency and non-DRY — not only correctness. A
harness that cannot grant partial write authority says so **to the reviewer** in the template
rather than silently promising it.

**Operator decisions 2026-12-13 (binding; record §11.5):**
- **Accepted.** `AGENT_ROLE` is cross-harness; the role decides the rule paragraph, the write
  capability AND the verdict class, **on all three harnesses** (claude, codex, pi). A package
  that fixes one launcher and leaves the others inconsistent is the defect this seat exists to
  remove (that is how AGC-9 happened).
- **The "execute nothing" ban is REMOVED.** `review-prompt-rules.md`'s *"execute nothing … there is
  nothing to write, install, build, format, clean up or verify"* goes away. Reviewers **may run
  things needed for validation** (tests, builds, probes) and **may make small correctness fixes
  themselves** under their own trailer.
- **A role is a PROMPT, never a sandbox** (operator 2026-12-13, record §12.1). pi review's
  `--tools read,grep,find,ls` is a policy decision wrongly encoded as a capability restriction and
  must be **reversed**. No role is enforced by narrowing a harness's tools. **Every harness must
  carry every role**; the framework may decline a combination as *impossible*, but that is a last
  resort to be named when it occurs — not a design position, and no case is known today.
- **Series review is not "strongest available".** It means **reasonably stronger and
  cost-efficient for the task**. A difficult project/task may warrant different impl and review
  models than the default. Scripts/config propose a default for *current availability*; the
  **controller decides whether to deviate**.
- **A "series" is a review SCOPE, not a role tier** (operator 2026-12-13, record §12.4). It is the
  whole diff of a completed group — e.g. 2 backlog items × 3 packages each, all 6 packages — and it
  is triggered by the upcoming **merge to main** of that group. The **controller declares the
  series**; nothing in the tree can infer that six packages are one series. The `series-reviewer`
  prompt therefore states a **whole-diff scope**, and its model is chosen because the scope is the
  whole change.
- Placement is the **controller's** decision (temporary → controller-owned territory; persisted →
  repo/project), not something a wrapper enforces by measurement (record §11.3).

## AGC-11 — no allowance reader covers a Pi route, and accounts are not one registry

**State:** DONE 2026-12-15 (the registry and both verbs; the Pi allowance reader stays
`unknown` by ruling, see below) · **Severity:** medium · **Owner:** vbpub-agctl ·
**Links:** `scripts/controller/ctl-limits.sh` (four Codex routes), `scripts/controller/opendesign-accounts.py`, `scripts/controller/model-defaults.json`, `scripts/controller/account-home.py`, CTL-42, CTL-120

**What landed (2026-12-15, `58a9eb1df`):** `agctl/src/agctl/accounts.py` +
`accounts.sample.toml` (the ONE registry: nine labels including the missing
`pi:openai-codex-{github2,volker}`), `agctl/src/agctl/limits.py`, and the two verbs
`agctl accounts` / `agctl limits`. Closes the registry half outright and the allowance half
for Codex.

**The finding that changed this item.** The backlog said "the only allowance source" for
OpenAI was the app-server, and that no live reader existed yet. Measured 2026-12-15 on
codex-cli **0.177.4**: `account/rateLimits/read` answers over the app-server with no
inference spent. The method WITHOUT `/read` (`account/rateLimits`) is refused by the
server, so the name is pinned to the one that answered. Live results on this host:
`codex:github2` primary 0 % (300 min) / secondary 72 % (10080 min); `codex:volker`
22 % / 43200 min; the two `pi:openai-codex-*` homes answer 401 because they hold Pi's
auth, not Codex's, and are therefore `unknown` with that reason — never 0 %.

**Why Pi stays `unknown`.** A Pi SUBSCRIPTION route has no non-generating allowance
channel that has been measured; the recorded `rate_limits` snapshot is not one (record
§12.2/§13.1), so Pi is reported `unknown`, labelled, never as a figure. That is the
intended end state for this milestone, not an omission: the item names the registry as
the deliverable and "no live reader yet" as the Pi state.

**What is NOT done:** the Open Design local state is read as a HINT only (its
`blocked_until_epoch`, with staleness), which is what the record asks for; the provider's
402 remains authority. `agctl accounts` reports readiness, and there is deliberately no
generation probe and no launch gate.

**Original problem statement, kept for the record.**



**Problem.** After the 2026-12-10 restore, `ctl-limits.sh` still enumerates exactly `luna`,
`sol`, `deepseek-volker` and `deepseek-github2`; `grep` for `pi`/`openai-codex` finds nothing, so
**no Pi route has an allowance reader**. Account identity is split three ways: the seven
`model-defaults.json` labels (with **no** `pi:openai-codex-*` entry), `account-home.py`'s home
resolution, and the wrappers' own route cases. Open Design's `blocked_until` is still a refusal
(`available_accounts`, `pick_available` raise exit 3) rather than an ordering hint.

**Wanted.** `agctl accounts` (one registry: labels, provider, account, harness, home/auth_home) and
`agctl limits` (read-only, normalized observations with source and observation time) as ports —
including Pi routes and Open Design local state as a **hint**, with the provider's 402 as authority.
No generation probe, no launch gate.

**Binding (record §12.2, superseding §11.7).** A recorded `rate_limits` snapshot is written when
that turn reached the server: it says what the window looked like then, for that account, and it
**cannot attribute consumption** — several controllers on one account drain the window by their
sum, plus any other consumer of the account or key. It is stale by construction, so it is **not an
allowance figure**. The classes are:

- **live** — queried now over the provider's own channel. For **OpenAI** this is the Codex
  **app-server JSON-RPC** that `codex-models.sh` already speaks (`model/list`, `account/read`),
  which costs no inference; a dummy/ephemeral instance is sufficient. **The only allowance
  source.**
- **unknown** — no live reader yet. **May rank, labelled**; never rendered as a figure, never
  first by default.

**The `rate_limits` rollout scraping is REMOVED, not downgraded** (operator 2026-12-13, record
§13.1): *"snapshot-derived 'remaining' is not an allowance figure at all. plain useless to be
removed."* A number that looks like an allowance and is not one is worse than no number. So
`ctl-limits.sh`'s rollout-walk half is not ported into agctl.
- **Anthropic**: no usable subscription API today — **open entry**, allowance unknown.
- **Open Design**: needs reading **and a web-site login** — **open entry**. Its local
  `blocked_until` stays an ordering hint, with the provider's 402 as authority.

**Session pressure is a DIFFERENT question and not this entry** (record §13.2). "How full is this
session / when should it compact?" is answered by **analysing the session transcript live**
(Claude `.jsonl`, pi session, codex rollout) to produce **compaction pressure**, so self-compaction
is informed rather than line-count triggered. That analysis lives in **`nyxloom-harness` territory**
(`nyxloom/tools/jsonl-metrics.py` today) and gains features there if needed — the controller
consumes the signal and must not grow a second transcript parser. Filed separately below.

Pi subscription routes, Claude plans and Open Design must each be investigated through **their own
surfaces** (provider sites / the harness's own API), not written off; `opendesign-accounts.py` is
an existing start. Also add the missing `pi:openai-codex-*` account labels (CTL-120's second gap).

## AGC-16 — compaction pressure from the SESSION FILE (nyxloom-harness territory)

**State:** open · **Severity:** medium · **Owner:** vbpub-nyxloom / vbpub-agctl · **Links:** `nyxloom/tools/jsonl-metrics.py`, `scripts/controller/hooks/ctx-hooks.py`, `scripts/controller/context-policy.json`, `scripts/controller/h-claude-compact.sh`, record §13.2

**Problem.** Compaction is triggered by coarse thresholds in `context-policy.json` (implementer
soft/hard, controller inform/urge/force) applied by `ctx-hooks.py`, and by a line/byte cap on the
handover. None of these measures the session that is actually running. The operator wants
**dynamic analysis of the session file** so the controller can be informed about *optimal
compaction point* and self-compact on evidence instead of a lucky `/compact`.

**Wanted.** Live analysis of a running session's transcript — Claude `.jsonl`, pi session, codex
rollout — producing a **compaction-pressure** signal: how full the window is, how fast it is
filling, and whether the current point is a good compaction point. The controller acts on the
signal; the signal never blocks a turn by itself.

**Where.** This is `nyxloom-harness` territory, not `scripts/controller`: `nyxloom/tools/jsonl-metrics.py`
already measures transcripts and gains the features if they are missing. The controller consumes
an output; it must **not** grow a second transcript parser. `context-policy.json`'s thresholds then
become the coarse fallback for harnesses whose session file cannot be read.

## AGC-17 — Claude has no job or review entry point, so the framework cannot start it

**State:** CLOSED 2026-12-17 by measurement — `ctl -H claude job` and `ctl -H claude review` BOTH
dispatch to the entry points (verified live), and `ctl harness` reports `claude ... job yes review yes`.
The original defect ("both refuse claude by name") is gone. Built in `57d317fce` (entry point) +
`e5318ea29` (role paragraph); `test-claude-job.sh` passes, including the detached-tmux-pane leg.
· **Severity:** high · **Owner:** vbpub-agctl · **Links:** `scripts/controller/ctl` (`job`/`review` harness cases), `h-claude-new.sh`, `h-claude-compact.sh`, record §14.3

**Problem.** Measured 2026-12-13: `ctl job` accepts pi, codex and opencode; `ctl review` accepts pi
and codex; both **refuse claude by name**. Claude — the most-used harness in this estate — is
startable only through the interactive helpers `h-claude-new.sh` / `h-claude-compact.sh`. So
"every harness carries every role" is false on day one, and every Claude worker has been launched
outside the framework.

**Wanted.** `h-claude-job.sh` / `h-claude-review.sh` as non-interactive launches on the same
contract as the other harnesses: target worktree, absolute brief, run name, role; role prompt
appended from the shared template set; run record and marker written like pi/codex. Started in a
**separate tmux pane** and detached, so closing the controller's own pane does not kill it
(record §14.3).

## AGC-18 — monitors are not trackable and agents cannot subscribe to one

**State:** DONE 2026-12-15 in `cb7c758a0`, all four wants · **Severity:** medium · **Owner:** vbpub-agctl · **Links:** `src/agctl/jobs.py`, `src/agctl/jobs_cli.py`, record §14.4

**What landed.** The registry already had the file-shaped half (a record survives
its producer, any session reads the same file); the CONTRACT was missing, which
is why three of the four wants below were unmeetable when measured:

1. **Registered** — the record now carries a required `owner` (refused blank, with
   the reason) and an optional `watches`, so `job list` answers "who started this,
   what is it waiting on" and not merely "a file exists".
2. **Subscribe** — unchanged in mechanism (any session reads the same file), but
   now exercised as a two-subscriber fan-out in `tests/test_jobs.py`.
3. **Batched bounded wait** — every event carries a monotonic `seq` appended under
   the same lock, and `subscribe --follow --after SEQ` returns only what followed.
   The cursor is a `seq` and not a timestamp because the record's clock is
   second-resolution: two events may share a second, so an `at`-keyed cursor would
   either replay one or skip its neighbour. Two subscribers each keep their own
   cursor and each spend ONE call on the window.
4. **Loud on absence** — this was the measured defect and it was a silent
   **exit 0 with no output**: `job subscribe --id typo` (and `--json` with an empty
   events list) reported success for a monitor that did not exist, and
   `read_events` returned `[]`. An empty list is indistinguishable from
   "registered, nothing yet" — precisely the confusion §14.2 forbids. Both now
   refuse with "no registered job" and exit 2.

Verified: 794 passed, **100.00%** line+branch at the package's own floor.

**Not built, deliberately (still true after the DONE — this is the ceiling of
version one):** there is no push, no broker and no producer-side discovery; the
"monitor" is a registered record plus an append-only log, exactly §14.4's
"first version is a tracked registration + a bounded wait that returns what
arrived". A monitor that stops emitting is visible as an un-advanced cursor, not
as an error.

**Problem.** Monitors exist only as a session's own `Monitor`/watcher process. Only
`ctl-keepalive.sh` is shared. A monitor dies with the session that started it, cannot be discovered
by another controller, and cannot be waited on by a second party — so "two controllers want to know
when the same VM job finished" is solved today by two independent pollers paying a call each.

**Wanted (first version, deliberately small).**
1. A monitor is **registered** with agctl: id, what it watches, owner, state, last event.
2. Any agent may **subscribe** to a registered monitor; several may subscribe to the same one.
3. `agctl` may **wait for a bounded window** (e.g. 2 min) and deliver every event that arrived as
   **one concatenated result**, so a subscriber spends one call instead of one per event (the
   operator's tool-batching point).
4. A missed window and an absent monitor are **loud errors** (§14.2); a subscriber re-reads state,
   never a silent empty result.

Not an event bus or a pub/sub broker in this version.

## AGC-19 — cross-harness send/read is pi-only

**State:** CLOSED 2026-12-17 by measurement — **`ctl-pane.sh` IS this contract** and it is tested.
It implements exactly the entry's three wants: `send`/`send-text` paste into a pane, `read` prints
the visible screen verbatim, `wait-idle` and `exists` round it out; the pane is ALWAYS named
explicitly ("never inferred from a cursor position"), a missing/dead pane is a LOUD exit 2, and its
own header states "this is NOT a message bus -- no queue, no retry loop". `ctl pane` dispatches to
it, and `tests/test-ctl-pane.sh` PASSES ("send/read/wait over a named pane, missing and dead panes
refused loudly"). **CORRECTION to my own first close note:** I wrote that `ctl`'s help does not
surface it — measured since, `ctl steer <pane> <file>` EXISTS, dispatches to `ctl-pane.sh`, and its
own help line says "(AGC-19: the mechanism is the pane, not the harness)". So the SEND half is fully
exposed. The one real residue is narrow: `read` is not its own `ctl` verb (a caller uses
`ctl-pane.sh read <pane>` directly). · **Severity:** medium · **Owner:** vbpub-agctl · **Links:** `pi-ctl-send.sh`, `ctl` `send`, record §14.1

**Problem.** Session steering works today only for pi (`pi-ctl-send.sh` writes a peer envelope +
`ctl send`). The worked example the operator cites — self-compaction — is controller→Claude over a
**tmux pane** (`h-claude-compact.sh`), and that is a one-off script rather than a contract. Codex and
Claude cannot be steered by the same mechanism.

**Wanted.** One **harness-neutral** send/read contract over the tmux panes we already use: type a
steer into a pane, read the pane's output, name the pane explicitly. tmux typing and pane reading
are the mechanism; no message bus. A missing pane or unreadable pane **fails loudly**. The
self-compaction path becomes the first consumer rather than a special case.

## AGC-22 — the pane dies with the harness, so a controller cannot be restarted in it

**State:** CLOSED — `0489c376f` is ON `origin/main` (verified 2026-12-14 by ancestry, not by its state line) · **Severity:** high · **Owner:** vbpub-agctl · **Links:** record §14.3, §15.1, `pi-ctl-launch.sh`, `codex-tmux.sh`, `ctl start`, AGC-17, AGC-20

**Operator, 2026-12-13:** *"the operator should be able to start a new controller (or resume one) in
an existing tmux pane, the tmux pane should not close when the harness ends."*

**Problem.** Every pane starter in the kit creates the pane running the harness as its **only**
process, so when the harness exits tmux closes the pane (there was no `remain-on-exit` anywhere in
`scripts/controller/` — measured, `grep -rn remain-on-exit` returned nothing). The consequences are
exactly the ones the operator named earlier: the pane id a controller recorded is gone, so nothing
can be steered or restarted there, and AGC-20's self-restart has no pane to restart into. The pane
is meant to be the PERSISTENT thing and the harness the transient thing; today it is inverted.

**Wanted.** (1) A pane that **survives its harness**: the harness runs as a child of a persistent
shell (or the window is created with `remain-on-exit`), so the pane id stays valid after exit and
`ctl start`/`ctl resume` can **re-use the existing pane** instead of creating a new one. (2) A
starter verb that takes an **existing pane** rather than making one. (3) The panel of last resort:
a pane whose harness died must be readable and restartable, not a corpse whose id resolves to
nothing. This is a precondition for AGC-20, not a refinement of it.

**What landed (2026-12-14, gated).** Both pane starters set `remain-on-exit` on the window they create
(`pi-ctl-launch.sh`, `codex-tmux.sh`), so a dead pane keeps its id and its last output. The
existing-pane starter is `pi-ctl-launch.sh --pane %N`: it respawns an EXPLICIT DEAD pane and refuses
a live one **by name** (a live pane holds someone's process this launcher does not own). Without
`--pane`, the launcher respawns a dead window it already owns for that exact role (`pi-<role>`,
single pane) so corpses do not accumulate, and otherwise adds a new window as before. Readiness now
asks `#{pane_dead}` instead of "does the id answer": with `remain-on-exit` a corpse still resolves,
so the old probe would have called a dead harness a slow start. **Not covered: claude has no pane
starter** (`ctl start -H claude` execs `claude-od` in the caller's shell); AGC-17's starter must do
the same or claude panes keep dying with their harness.

## AGC-23 — one session store per purpose, so the operator cannot find the session to resume

**State:** the READ half is DONE (`22ba0b05b`, `agctl sessions`); the store POLICY half is open · **Severity:** high · **Owner:** vbpub-agctl · **Links:** `h-pi-job.sh:1341`, `pi-ctl-launch.sh`, `src/agctl/sessions.py`, record §14.1, AGC-19

**Read half landed 2026-12-15.** `agctl sessions` (`src/agctl/sessions.py`, 10 witnesses in
`tests/test_sessions.py`) lists BOTH stores and names the resume mechanism each row needs —
`pi /resume` for a project session, `ctl job -H pi … resume <id>` for a flat one, with the flat
label saying in as many words that `/resume` will not list it. It reads only; nothing moved.
Re-measured on the cockpit the same day: **790** flat session files, **26** across **10**
project directories — the premise holds.

**Still open — the POLICY half, and it needs a decision, not a patch:** whether
`h-pi-job.sh:1341` should write where `/resume` looks. That is a one-line default change with a
migration question (790 existing sessions an operator may still want), so it is the next unit
and it starts by asking which of the two the operator wants — a changed default, or the lookup
staying the answer. `agctl sessions` makes either choice measurable; it does not make the choice.

**Also open:** `pi-ctl-launch.sh` writes to its own directory too, so the policy has to name
every writer, not just `h-pi-job.sh`.

**Operator, 2026-12-13:** *"we also need to reconsider why we use a special session directory, i just
couldn't find a session i wanted to continue."*

**Problem.** Measured: `h-pi-job.sh:1301` sets `session_dir=${PI_SESSION_DIR:-"$HOME/.pi/agent/sessions"}`
— the FLAT directory — while pi's own `/resume` scans the per-project directory
(`~/.pi/agent/sessions/--workspaces-vbpub--/`). The cockpit holds **779** flat session files and
**10** project-scoped directories; a role session
(`2026-12-09T20-52-51-818Z_vbpub-assay-...-573920.jsonl`, 5.8 MB) therefore exists, is intact, and is
invisible to the one command an operator would use to continue it. The operator had to reconstruct
its identity by hand from `ps`/file inspection.

**Wanted.** A **stated** store policy rather than an accident: either every controller-written
session lands where the harness's own resume lists it, or the kit provides the lookup that answers
"which sessions exist, under which role, and how do I resume this one". The second is the
harness-neutral read half of AGC-19 and belongs beside `agctl estate`; the first is a one-line
default change with a migration question. Decide once, and make `ctl` able to say it.

## AGC-20 — self-restart onto another account/harness disappears with the session

**State:** PARTLY LANDED — every want has a mechanism (`ee0a43d85` route naming, `ad4699ca4` the orchestration, `3434818d3` the trigger, `ed4a6fde0` the bounded join corrected in `8f48a480c`, and AGC-31's resolver `4e697d4c9` making `--apply` APPLY a key_var route). What remains is ARMING the check (nothing calls the join on a schedule) and AGC-32 (a subscription route has no pane launcher to apply onto), then an end-to-end limit event · **Severity:** high · **Owner:** vbpub-agctl · **Links:** record §15.1, `h-claude-compact.sh`, `pi-compact-resume.sh`, `ctl` (`restart`), AGC-17, AGC-11, AGC-31, AGC-32

**Problem.** When an account's session limit gets near zero, the only remedies today are "wait for
the reset" or "start a different harness by hand". There is no way for an agent to be **informed**
of the approaching limit and to **schedule a restart onto another account, harness, provider,
model or effort** in the pane it already occupies. `ctl restart` exists for pi and claude but is
operator-driven and takes no route.

Also corrects a controller claim: a *harness-internal* monitor dies with the session, but the
**pane is persistent** and a helper launched **detached** outlives the harness and can type into
that pane. So self-restart does not need a harness facility — it needs a detached helper plus the
persistent pane, both of which already exist.

**Wanted.**
1. The agent is **informed** when its account's session limit approaches exhaustion (live read,
   AGC-11 — never a scraped snapshot).
2. The agent can **request or schedule** a self-restart naming the new
   harness/provider/account/model/effort.
3. The restart happens **in the existing persistent tmux pane**, launched by a detached helper that
   survives the dying session.
4. It is **almost lossless**: STATE, HANDOFF, compaction guidance and the resume prompt are already
   persisted, and the fresh session primes from them. This is self-compaction one level up — instead
   of compacting in place, start fresh elsewhere.

**LANDED 2026-15 (`ee0a43d85`) — want 2's mechanism: a launch can name its ROUTE.**
Measured first, and the measurement narrowed the unit a long way: `ctl restart` (`ctl:127-140`)
re-runs the SAME harness and **carries no route**, and `grep route resume-lib.sh
pi-resume-lib.sh` returned **zero hits** — so a restarted session inherited whatever the ambient
environment happened to say, and nothing could move an agent onto another account/model/effort.
But the pieces existed: `pi-ctl-launch.sh` already takes `--pane %N` (AGC-22's half) and resolves
provider/model/thinking from configuration, and `selection.py`/`runmode.py`/`resume.py` supply the
decisions. So this was **not** a second launcher — it was letting a caller NAME that route.
`--provider/--model/--thinking` now do, under the kit's established precedence (a caller's value
beats a configured file value, which is a default and never an override). **Counterfactual: on
HEAD these flags hit `--*) usage; exit 2`** — the self-restart was refused outright. Two choices
made rather than assumed: the route is validated AFTER the override so the values that actually
reach a launch are the ones checked (`thinking` against pi's own set, AGC-6's grammar), and an
overridden configured value is **announced, never silently discarded** — refusing it would break
the precedence rule, hiding it would keep a broken env entry invisible for as long as somebody
names the field. Six witnesses in `test-pi-route-override.sh` (registered in BOTH `run-suite.sh`
lists), driven through `--print-command`, which starts nothing.

**What is NOT done in AGC-20:** want 1 (the agent being *informed* of approaching exhaustion —
AGC-11's live reader exists, nothing wires it to a running session), want 3's *scheduling* half
(the detached helper and persistent pane exist; nothing schedules a restart for a future condition),
and the route-aware `ctl restart` itself (this commits the launcher's capability, and `ctl restart`
still does not pass the flags through). Those are the next slices.

**LANDED 2026-15 (`4e697d4c9`) — `--apply` can APPLY now (AGC-31's resolver).** The join stops
at a decided route id no longer: `route-resolve.sh` translates it to the launcher tuple from the
REGISTRY, the effort is checked for legality with `agctl preflight` before a pane is touched, and
the executor gets `--provider/--model/--thinking` plus the route's own exit verb. Exit 3 = applied.
A route this kit cannot execute (a subscription account — see **AGC-32**) still refuses with 4,
naming both halves, rather than relaunching onto the env default. **WHAT IS STILL MISSING HERE:
nothing CALLS the join.** It remains a one-shot a controller arms, and arming it is this item's
remainder — with the standing warning not to build a naive `while true` poller (`ctl-keepalive.sh`
is already detached and reported by `ctl-doctor`).

**LANDED 2026-15 (`ed4a6fde0`) — the JOIN, bounded and plan-first.** `ctl-restart-check.sh` does
ONE check and exits: it reads the allowance (`agctl limits --json`), asks `agctl restart-due`, and
only on a DUE answer calls `route-relaunch.sh`. **Deliberately NOT a daemon** — `restart.py`
records why a background poller is the shape that costs a working session, so a controller ARMS
this (its /loop, cron, or a detached helper) rather than leaving it running; the same reason
`ctl-keepalive.sh` has `--once`. **Plan by default, write only with `--apply`**: a restart ends a
session that may be mid-turn, and every writing verb in this kit plans first. It **does not
re-decide** (`unknown`/stale never fire because `restart-due` says so; a join that re-decided
would be a second authority that drifts), and it passes the allowance CLASS through rather than
defaulting it. Both joined programs are seams with real defaults, so the join is provable
without agctl, a harness, a pane or a healthy window. Witnesses: not-due and unknown never
reach the executor; `--apply` required to restart; exit 4 passes through; a failed relaunch is
an error; arguments refused before any program runs. **Counterfactual: removing the `--apply`
guard makes it restart immediately (exit 3 where the test wants 1).**

**LANDED 2026-15 (`3434818d3`) — the TRIGGER: when a self-restart is due, and when it must NOT fire.**
`agctl/src/agctl/restart.py` closes want 1's decision half: `agctl limits` reads the live window
and `route-relaunch.sh` performs the restart, and this decides *whether* — `runmode.py`'s shape
again (decide and report, launch nothing). **A decision rather than a watcher, deliberately:** a
background poller that fires a relaunch is the shape that costs a working session, so the trigger
is an explicit judgement with a reason and the CALLER applies it. Two rules carry the safety: an
**`unknown` window NEVER fires** (no measurement is not evidence of exhaustion — the same collapse
`resume.py`/`launch.py` refuse, here it would restart a healthy session) and a **figure older than
the policy bound NEVER fires** (it describes a past window). **Hysteresis is required, not
optional:** `at_or_above` acts and `clear_at_or_below` clears, because without the second number a
restart landing in the same window fires again immediately; the policy REFUSES a clear threshold at
or above the act threshold instead of trusting a caller to notice. **A due restart with no
eligible route REFUSES** (exit 4) and names every candidate and its reason — relaunching onto an
exhausted account spends the operation and the context for nothing. `restart-due` exposes it with
exit codes a detached helper can branch on (0 due / 1 not-yet / 4 refused), and a malformed
`--candidate` is refused by name because `eligible` is the value that FIRES. 14 witnesses; two
counterfactuals discriminate (promoting `unknown` to exhausted fails one, collapsing staleness
fails another). Full suite 868 passed.

**LANDED 2026-15 (`ad4699ca4`) — the orchestration: ASK EXIT → WAIT DEAD → RELAUNCH.**
`scripts/controller/route-relaunch.sh` composes AGC-22's pane reuse with the route naming in
`ee0a43d85`: it types `/quit` at the session's prompt (**a REQUEST, never a signal**), waits for
`pane_dead=1` bounded (a timeout **fails**, exit 3), then relaunches with `--pane %N` and the named
route. **The order is the whole problem and the two failure modes run in OPPOSITE directions:**
skipping the wait races a live pane, which the launcher refuses loudly — fine; the dangerous one is
a helper that **KILLS a working session to make the wait pass**, so there is **no `kill` in any
path**, a session that does not exit is REPORTED and left running. The launcher is a **SEAM**, not
a hard-coded sibling, because a test must stand in for a program this script CALLS — and that was
learned the hard way: my first counterfactual bypassed the seam and "proved" nothing (the reversed
launch never reached the call log); re-run through the seam it catches the reversal (quit=2,
launch=1). **A counterfactual must be measured in the PRODUCTION call contract or it grades a
different program.** Witness `tests/test-route-relaunch.sh` (both `run-suite.sh` lists): order,
never-dying pane, untypeable pane, vanished pane, failed relaunch, and argument validation.

**MEASURED 2026-15 — why the remaining want is NOT flag plumbing, and what it really needs.**
The obvious next step looked like "make `ctl restart` pass `--provider/--model/--thinking` down to
the resume helpers". **That cannot work, and the reason is structural:** `ctl restart` dispatches to
`pi-compact-resume.sh` / `pi-new-resume.sh` / `compact-resume.sh` / `clear-resume.sh`, and each of
those **types a slash-command into an ALREADY-RUNNING harness** (`/compact`, `/new`, `/clear`). A
`/new` starts a fresh session *inside the same pi process*, so the account, model and effort stay
whatever that process was launched with — a slash-command has no way to change them. (Console
parity: Claude Code behaves the same, and `/compact` does not even reload settings —
`settings-read-at-process-start`.)

So a self-restart onto another route needs a **full harness RELAUNCH into the same pane**, which is
`pi-ctl-launch.sh --pane %N` — the capability AGC-22 landed and `ee0a43d85` gave a route. But that
launcher **requires the pane to be DEAD** (`pane_dead=1`, `pi-ctl-launch.sh:328-335`, refusing a live
pane rather than replacing it). During a limit-driven self-restart the harness is by definition
still ALIVE. Therefore the real unit is a THREE-STEP ORCHESTRATION that does not exist yet:
ask the running session to exit → wait for the pane to go dead (bounded, with a timeout that FAILS
rather than relaunching over a live process) → relaunch with `--pane %N` and the new route. Ordering
matters: reversing steps 2 and 3 is the defect of killing a working session or of racing the new
launch into a pane that is still occupied. **This is why the commit above is "want 2's mechanism"
and not "want 2 done".**

**Priority:** above monitors (operator: monitors are medium priority).

## AGC-21 — routine operations need agent-written mini scripts; the tool is missing verbs

**State:** PARTIAL — measured 2026-12-17: **THREE of the four listed wants are BUILT** and the
binding §16.1 "whole self-compact is ONE call" is on the tree (`ctl compact`: pane preflight, all
elements persisted with in-tool cap checks, one JSON receipt — and it REFUSES loudly, as this
session's own two rejections proved). `ctl state prune` covers append+rotate with plan-bound
`--apply`; `ctl decisions archive` covers archive-and-point. **NOT built: "tracked-file edit with
its own verification"** (apply, prove it landed, prove nothing else moved) — that is the residue.
A5 FIXED 2026-12-14 (`2c60d1171`, plan-then-apply); **A6 CLOSED 2026-12-15**, in
TWO parts: the CLAUDE half in `a05ed786d` (the `tmux()` wrapper) and the PI half in `2f5f9e3ae`
(the proof), judged by `rgw-20261215T033730-p3973595-suite-v1001`:
**`SUMMARY: PASS checks=651 reported=651 killed=651`**, zero survivors, `binding = verified`. ·
**Severity:** high · **Owner:** vbpub-agctl · **Links:** record §15.2, `.controller-state` archiving convention, `resume-read.sh`, compaction guidance/prompt files

**A5 FIXED (`2c60d1171`).** `ctl compact` used to persist the HANDOVER block and only then run the
STATE append, whose cap and rotation refusals fire AFTER a write — so a refusal left a new block behind
while telling the caller nothing happened, and the retry failed on the block number the failed run had
written. Every element now plans (`write=False`) then applies; the post-write cap check is gone because
the plan decides it. Witnessed: a STATE refusal leaves HANDOFF byte-identical.

**A6 FIXED 2026-12-15 — the entry said "diagnosed, not fixed"; the CLAUDE half had already landed
and the PI half was unproven.** `a05ed786d` added a `tmux()` wrapper in `resume-lib.sh` that
prepends `-S "$CONTROLLER_TMUX_SOCKET"` when the seam is set, so every call in that library and
its callers resolves on the server `ctl-compact.py` preflighted. That closed the Claude path,
and `tests/test-compact-resume.sh` pins both directions (set → `-S` reaches tmux; unset → nothing
extra, because an empty `-S ''` would refuse every call).

`2f5f9e3ae` closes the PI path. `pi-resume-lib.sh`'s `pi_capture` calls a bare `tmux` and reached
the wrapper only by sourcing `resume-lib.sh` first — correct by accident, and NOTHING asserted
it: `tests/test-pi-resume-helpers.sh` had no socket case, so an edit that reordered the source
or bypassed the wrapper would send keystrokes to a different server while the suite stayed
green. The fix names the dependency in the code and adds the same two-direction cases to the pi
suite, counterfactually checked (dropping the wrapper's socket makes the new case fail with
"did not pass -S through to tmux"; restoring it passes).

**A6 as originally diagnosed (kept for the reasoning, now fixed):** `ctl-compact.py` preflights the pane
through `tmux_socket_argv()` (an explicit `-S <socket>`, because `TMUX_TMPDIR` does not isolate a
client — see that function's docstring) and then launches `h-claude-compact.sh`, which sources
`resume-lib.sh`. **Every tmux call in that library is bare** — `check_pane` (`has-session`),
`resolve_pane` (`display -p`), `foot`/`read` `capture-pane`, `send_chunk`/`press_enter` (`send-keys`)
— so once `CONTROLLER_TMUX_SOCKET` is set the helper resolves the target on a DIFFERENT server from
the one the preflight validated. The preflight's guarantee does not reach the keystrokes. Six helpers
source that library (`h-claude-compact.sh`, `h-claude-new.sh`, `compact-resume.sh`,
`clear-resume.sh`, `pi-compact-resume.sh`, `ctl-keepalive.sh`), so the fix is to carry the socket in
`resume-lib.sh` next to `pane` and cover the callers — that is why it needs its own lane rather than
riding the current one. **All six currently pass only because `CONTROLLER_TMUX_SOCKET` is unset in
every real path**, which is exactly the configuration a test cannot exercise.

**Problem.** The antipattern, stated by the operator: *"no handrolled edits of 3-5 files in
separate tool calls each … no agent-written mini python scripts to edit the files in the right
place and verify the contents!"* Measured examples from this seat: archiving a `STATE.md` slice by
heredoc `python3` that splits, writes, patches a pointer comment, then re-reads and re-verifies
(the operator's own paste); and writing compaction guidance, resume prompt and handover as three
separate append calls. Every one of these is several calls, one fragile hand-built script, and each
failure mode is the agent's own invention.

**The rule this establishes:** *if a routine operation needs an agent-written script to be safe,
the tool is missing a verb.* That is a backlog item, not a prompt instruction.

**Wanted — atomic verbs, one call each, fail loudly, idempotent-or-refuse (record §14.2):**
- **state/handover append + rotate**: write the section, archive the overflow, update the pointer,
  verify totals — one call.
- **compaction bundle**: handover block + guidance + resume prompt in one call (the three files the
  self-compaction path needs).
- **tracked-file edit with its own verification**: apply the change, prove it landed, prove nothing
  else moved.
- **archive-and-point**: move a file or slice to the archive and record where it went.

**First implementation (binding, record §16.1): the whole self-compact is ONE call.** Not three
file writes plus a helper launch. The verb runs: pane preflight (present, idle, prompt field clear),
persist every element (handover, guidance, resume prompt, rotation/archival) with in-tool
verification of caps and totals, mechanical checks (required fields, a named first action), then
types `/compact` and waits for the receipt bound to the session id, and returns the outcome
including tmux state. Atomic in the sense that matters: one call completes the path or fails naming
the step it could not establish. `TMUX_PANE` and `CLAUDE_CODE_SESSION_ID` must be checked inside
the verb, not by the caller.

None may be best-effort. A verb that cannot establish its fact fails, naming what it tried and what
it needed.

**Harness tiers (operator, record §16.2):** first grade **claude + pi** (a gap there is a defect),
second grade **codex**, **opencode support REMOVED for now** — `ctl` must refuse it with a message
saying so, not drop it silently.

## AGC-12 — the deterministic selector: policy in, explanation out

**State:** CLOSED 2026-12-15 — `0d29dd5a4` (`selection.py` + `agctl select` + `[[selection]]`
policy), judged PASS by `rgw-20261215T024829-p3830671-assay-v1001`: R0/R1/R3 all PASS,
2929/2929 statements and 1062/1062 branches, canary `control_outcome: PASS`,
`binding = verified`. · **Severity:** medium · **Owner:** vbpub-agctl · **Links:** `.controller-state/agctl/DECISION-route-selection-and-roles-20261213.md` sections 5-7, `scripts/controller/docs/ROUTE-SELECTION-FINDINGS-AND-PLAN-2026-12-13.md`

**Problem.** There is no machine suitability model and no explained selection. The controller
chooses a route name by hand; availability, reset order and task class live in prose, in
`model-defaults.json` and in three launcher `case` arms. "Resets first" is ambiguous between
"nearest future reset" (which can select a currently blocked account) and "usable allowance that
expires soonest".

**Wanted.** Eligibility (implemented pair, legal effort, credentials not missing, launch mode
available, account not authoritatively unavailable), a controller-owned role/task policy read
from `agctl.toml`, deterministic rank inside an accepted suitability class (earliest usable
reset, then readiness, then fairness), and a JSON/text **explanation** naming exclusions, evidence
ages and revisions. Explicit route pins stay (they are audit identities and resume keys). Unknown
allowance stays eligible but labelled; the selector never spends a probe.

**Landed (2026-12-15).** `src/agctl/selection.py` is the deterministic selector and
`agctl select --role <role>` its verb, both READ-ONLY and PROBE-FREE (the allowance classes
come from a caller-supplied `--limits-json` document, or are `unknown`; the verb never starts
a process). `[[selection]]` tables in `agctl.toml` carry the controller policy (`role`,
`routes`, `min_effort`, `hint`), validated at load so a malformed floor refuses every verb
that reads the file, and a duplicate role is refused because `select()` would otherwise have
to guess. Eligibility is the four facts `Wanted` names — enabled `(harness, dialect)` pair,
effort at or above the policy floor, a credential the SAME resolver `agctl providers` prints
reports `ready`, and no measured account whose every window is exhausted. The credential
check was moved to `accounts.credential_state` so `providers` and `select` cannot disagree
about the same account. `capability.effort_rank` owns the seven-value order, so no second
copy of the vocabulary exists. Ranking is `(soonest usable reset, readiness, route id)`;
`hint`/`--hint` are honoured as given whatever the ranking says, with the exclusions
reported as a warning rather than a substitution. Documented in `docs/CONSUMERS.md` §7a with
a synthetic example at `examples/context/agctl-selection.toml`.

**Operator decision 2026-12-13 — resolution order (binding; cited as §11.6 in the original
filing, but the record has sections §1-§10 only, so the citation is corrected here to §7's
"Open operator decisions" and §5's "selection program").** A controller is
launched with a **hint** (e.g. "use openai github luna for impl") even when the config default
would be something else (e.g. opendesign github2 deepseek-eco). The controller **honours the hint
for its lifetime**. Therefore:

1. explicit controller/operator hint — binding, honoured as given;
2. otherwise controller policy in `agctl.toml`;
3. otherwise the default for current availability.

A suggestion/availability report may state that the hint's route is unavailable or over cost,
but **never overrides the hint**; the controller decides. Allowance must be presented as
**measured / hint / unknown** (§12.2 of the record's binding allowance rule; the original
filing cited §11.7, which does not exist), never as one undifferentiated column. `select`
carries `measured`/`unknown` per candidate today; the `hint` class is a RESERVED label — an
account under a hint is reported as `measured` or `unknown` honestly, and `hint` marks the
SELECTION's source, not a fabricated third allowance class.

## AGC-13 — the agent skills are loose files, and the handover skill misdirects a successor

**State:** CLOSED 2026-12-14 in `1dae61f43` (package data + `skills` verbs) and in the rewrite that followed: the stale claims measured and corrected — `8,000`→ the ENFORCED `RESUME_READ_CAP_BLOCK`; the non-existent 9,000-char hook bound dropped; `DESIGN` sections 4-5→6/6a; the wrong `agctl/docs/design/...` path fixed; the handoff location corrected to the file `resume-read.sh` actually opens · **Severity:** high · **Owner:** vbpub-agctl · **Links:** `.claude/skills/controller-handover/SKILL.md`, `libraries/cli-extended/src/cli_extended/skills.py`, `scripts/controller/hooks/ctx-hooks.py`, `scripts/controller/resume-read.sh`, `scripts/controller/.env.controller:298-307`, DESIGN sections 2 and 3

**Problem.** (a) The skills live and die in `.claude/skills/` (one tracked copy plus ~140 stale
worktree copies) instead of shipping as package data, so a wheel installs code but not the agent
contract that makes the code usable. (b) The `controller-handover` skill is **stale** against the
live code: it says to append to `.controller-state/HANDOFF.md` while the session factory makes
`<session-dir>/HANDOFF.md` authoritative and `resume-read.sh:222` calls the central file frozen
lineage; it instructs `agctl handover archive/header/check/ready`, none of which exist (no handover
module, no registered verb); it caps the block at 8,000 characters where the enforced cap is
`RESUME_READ_CAP_BLOCK=3000` with `RESUME_READ_TOTAL=26500`; and it cites DESIGN sections 4-5 for
handover where they are sections 3, 6 and 6a. `resume-read.sh`'s usage line also omits `agctl`
although the derived fallback serves it.

**Wanted.** `src/agctl/skills/<name>/SKILL.md` as package data, registered via
`cli_extended.register_skills_verbs(registry, package="agctl")`, proven by `agctl skills
install|check|list`; a rewritten `controller-handover` whose first lines survive truncation; a
new `controller-self-compaction` skill (guidance/prompt/launch/verify) replacing prose; retire
the `.claude/skills` copy after the install is proven. The release (DESIGN section 8) is gated on
the wheel installing the skills.

## AGC-14 — series review has no rule paragraph, the E-021 yield block names one harness, and OpenCode and Claude have no contract

**State:** CLOSED-AS-REJECTED 2026-12-15 for gap 3's OpenCode half, by operator instruction:
**OpenCode is not in this harness list at all**, so "give it a role contract" is the wrong shape
of fix — there is nothing to contract with. `agctl/src/agctl/accounts.py:72` declares
`HARNESSES = frozenset({"pi", "claude", "codex"})`, so an `opencode` account is refused at load
as a harness no launcher can select, and AGC-21's binding operator decision (record §16.2) is
that **opencode support is REMOVED for now** and `ctl` must refuse it with a message saying so.
Gaps 1 and 2 are FIXED (`b2e0b3fa7`, `2efaeccf3`). **One discrepancy found while closing this
is filed as its own item, AGC-29 (below in this file): `ctl:105` still DISPATCHES `job -H
opencode` to `opencode-impl.sh`, contradicting that removal decision.** Gap 3's **Claude half is
SHIPPED** (`57d317fce`/`e5318ea29`, see AGC-17), and the stale sentence is corrected below. The `ctl harness` table
defect that correction uncovered is **FIXED** (`717bf8534`) with a witness that derives it from the dispatcher.
· **Severity:** medium · **Owner:** vbpub-agctl · **Links:** `implementer-prompt-rules.md` (no series paragraph),
`implementer-successor-block.md` (names `pi-impl.sh` — NOT the yield block, which is clean; the
claim was mis-attributed here at filing), `h-opencode-job.sh` (no rule file at all),
`h-claude-job.sh`/`h-claude-review.sh`, `ctl:106,113`, `tests/test-ctl.sh`, AGC-10, AGC-17

**Problem.** Three gaps the role work must close, measured by reading:

1. **`implementer-prompt-rules.md` carries no series-review paragraph.** `BRIEF-TEMPLATE.md` §9i
   specifies one, so a launcher rule file and the brief template disagree about what the contract
   is. If the role templates are to own the contract (AGC-10), the series paragraph must move into
   them, not stay in an unwritten brief rule.
2. **The E-021 successor block is harness-specific by text — FIXED 2026-12-15.** The sentence was
   in `implementer-successor-block.md`, NOT `implementer-yield-block.md` (which is clean; the
   filing attributed it to the wrong file and this entry now says so). The successor block told
   a chain's successor "`pi-impl.sh` renders YOUR YIELD block", but `codex-impl.sh` renders it
   too, so a Codex chain's successor was told a falsehood about its own launch. It now says the
   implementer LAUNCHER renders it, names BOTH wrappers, and warns the successor not to assume
   the wrapper its chain did not run. No test pinned the sentence: the block is controller-pasted
   prose (BRIEF-TEMPLATE.md sed-renders it), not launcher output.
3. **OpenCode and Claude have no role contract.** `h-opencode-job.sh` appends no rule paragraph at
   all — an OpenCode implementer gets no self-review step, no trailer instruction and no yield
   block — and `ctl` refuses `review -H opencode`.
   **CORRECTION 2026-12-14 (measured by reading the dispatcher and its own help):** the Claude half of this
   sentence is stale and backwards. `ctl job -H claude` dispatches to `h-claude-job.sh` (`ctl:106`) and
   `ctl review -H claude` to `h-claude-review.sh` (`ctl:113`); neither is refused. What is wrong is the
   reverse: `ctl harness` — the one page an operator reads to learn what is refused — printed
   `claude  …  job -  review -  compact|new`, i.e. an explicit REFUSAL for two verbs that work. The help
   table is the bug, not the dispatcher. **FIXED 2026-12-14 (`717bf8534`):** the row is corrected, `ctl`'s
   usage header now says `start` refuses opencode, and `tests/test-ctl.sh` derives every (verb, harness)
   cell from the dispatcher's `case` arms by reading `ctl` itself, failing BOTH when the table denies a
   dispatch that exists and when it promises one that does not. Mutation-checked in both directions.
   **The remaining work is gap 3's OpenCode half** — `h-opencode-job.sh` still appends no rule paragraph —
   and the role work in AGC-10.

**Wanted.** One role-template set appended by every launcher that starts an agent, with per-harness
notes where a capability differs (write authority, transport, yield support) instead of per-harness
facts baked into shared text; a series paragraph owned by the `series-reviewer` role; an explicit
"unsupported in this harness" refusal rather than a silent absence when a launcher cannot carry a
role's contract.

## AGC-7 — the starter samples are not shipped as package data

**State:** CLOSED 2026-12-14 — the samples are package data (`agctl = ["*.sample.toml"]`) and a test reads them through `importlib.resources`, the path a consumer's locator takes · **Severity:** low · **Owner:** vbpub-agctl · **Links:** agctl/pyproject.toml, agctl/src/agctl/providers.sample.toml, agctl/docs/CONSUMERS.md section 1

**Problem.** `providers.sample.toml` and `routes.sample.toml` live beside the modules in
`src/agctl/` and are used by tests only, which is the intended topology (they are data, never
a default). But `agctl/pyproject.toml` declares no `[tool.setuptools.package-data]`, so a wheel
installs `agctl.providers`/`agctl.routes` without those two files: `CONSUMERS.md`'s
`install -m 0644 agctl/src/agctl/providers.sample.toml ...` step works from a checkout and the
`python3 -c 'import agctl.providers ...'` locator names an installed directory that holds no
sample. Nothing fails loudly — a reader following the guide from an installed wheel gets
`No such file or directory` from `install`, which is at least honest, but the guide cannot be
followed end to end there.

**Wanted.** Either declare the two samples as package data
(`[tool.setuptools.package-data]` `agctl = ["*.sample.toml"]`) and re-copy the guide's step to
read them via `importlib.resources`, or drop the locator sentence and state that adoption starts
from a checkout. Either way `CONSUMERS.md` and the shipped wheel agree. `pyproject.toml` is
outside P01's file list, which is why this is filed rather than fixed here.

## AGC-8 — pi route readiness and run mode are bash flags a caller can get wrong

**State:** CLOSED 2026-12-15 — (a) readiness `a5d502b4f` (lane PASS); (b) run mode
`d987599d2` (lane PASS); (c) `auth reseed` `5ade8b25b` (lane PASS by
`rgw-20261215T022852-p3768676-assay-v1001`: R0/R1/R3 all PASS, 2912/2912 statements and
1056/1056 branches, canary `control_outcome: PASS`, `binding = verified`). All three bullets
of "Wanted" are implemented. · **Severity:** high · **Owner:** vbpub-agctl · **Links:** scripts/controller/README.md "OpenAI subscription routes", scripts/controller/pi-impl.sh (:1360-1376 subscription readiness, :1471 run mode), scripts/controller/pi-review.sh, scripts/controller/pi-auth-reseed.py, CTL-111

**AGC-8(b) CLOSED (`d987599d2`, PASS by `rgw-20261215T021625-p3732209-assay-v1001`:
R0/R1/R3 all PASS, canary detected).** `agctl run` / `agctl review` decide and REPORT the
mode before a launch and WRITE NOTHING — the record stays the launcher's
(`<runs-dir>/<name>.mode`) — so the decision moved to a verb without creating a second
writer of pi-impl.sh's contract. The rules are pi-impl.sh's own recorded contract
(:115-135), restated so a test holds the two to each other: review is sticky per run name
and session, review in ANY source forces review, implementer over a recorded review is
REFUSED rather than downgraded, and `review` cannot select implementer argv. Reading
fails CLOSED to review: the two mistakes are not equally expensive.

**(c) CLOSED (`5ade8b25b`).** The remainder above is now done, and the design decision it
was waiting on is recorded here rather than in a file nobody reads: **a reseed has no
record of its own.** It writes the target's `auth.json` in place, and the file's own
`expires` claim IS the record — a second bookkeeping file would be a copy that can disagree
with the credential it describes, which is the same class of drift AGC-11 removed. The
`Plan` therefore carries presence booleans and both expiries (new from the source token's
`exp`, old from the target file), `--apply` is required to write, and no token value can
reach either report.

`agctl auth reseed` ports `pi-auth-reseed.py` as a module, not a subprocess (AGC-6's split:
agctl decides, the bash kit executes, and that script is still rollback-owned). Both ends
come from the account registry by LABEL, replacing the script's `~/.pi-codex-<account>`
string concatenation. The refusals are the script's, verbatim in meaning: absent source,
`auth_mode != chatgpt` (an API key cannot refresh), missing access/refresh, a token that is
not a JWT or has no `exp`, and a token already expired (the fix is `codex login`). The
write shape is likewise its own — 0700 dir, 0600 file, temp + `os.replace`, other providers
preserved — so a partial write cannot leave a half-written credential.



**AGC-8(a) CLOSED (`a5d502b4f`, judged PASS by `rgw-20261215T020811-p3707956-assay-v1001`:
R0/R1/R3 all PASS, canary detected, `binding = verified`).** `agctl pi check` owns the
readiness decision: the probe passes `PI_CODING_AGENT_DIR` and passes `HOME` through
UNCHANGED (both halves asserted in `tests/test_pi.py`), and the closed vocabulary is
`ready` / `invalid` / `not-configured` / `not-ready-other` / `unreachable` with
`not-configured` and `invalid` deliberately separate. Measured on pi 1.10.0: the JSON is
the authority and the exit code is not (0/1/2 alone cannot tell `invalid` from a crash,
and it discards `authType`/`reason`). Four refusals: a non-pi account named explicitly,
a pi account with no `auth_home`, a missing agent directory (reported without starting
pi), and an unparseable answer (`unreachable`, quoting pi's exit code).



**Problem.** Two decisions that a caller must get exactly right today live in shell arguments and
environment variables, and both were measured wrong on 2026-12-09:

(a) **Route readiness.** pi selects its credential file with `PI_CODING_AGENT_DIR`, not `HOME`. A
readiness probe written as `HOME=~/.pi-codex-github2 pi auth check` answers
`credentials_not_configured` for a healthy account — the same answer a dead route gives — and an
agent concluded "all automated reviewer routes are dead" while github2 was ready/oauth. The
correct probe is `PI_CODING_AGENT_DIR=~/.pi-codex-<account> pi auth check --provider openai-codex`
(volker was `invalid`; a codex `sol` route's 401 `token_expired` says nothing about the pi accounts).

(b) **Run mode.** A review relaunched through `pi-impl.sh` prints `run mode implementer (default)`:
a writable toolset aimed at the very head under review. Review must go through `pi-review.sh`,
which sets review mode and the read-only tool set. Nothing in the invocation makes that choice
visible, so the caller has to remember it.

**Wanted.** One Python entry point (agctl) that owns both choices, with the bash launchers kept as
the execution layer but never as the decision layer:

- `agctl pi check --account <account>` returns a closed status per account — `ready` (with
  `oauth`/`api-key`), `invalid`, `expired`, `not-configured`, `unreachable` — probed with
  `PI_CODING_AGENT_DIR` and never folding "not configured" into "dead". JSON and a human line.
- `agctl run` / `agctl review` select the launcher and mode by verb; `review` cannot select
  implementer argv, and the chosen mode is recorded and reported before the run starts (the
  existing `.mode`/`session-modes` records stay the source of truth).
- `agctl auth reseed --from-codex-home <home> --account <account>` wraps
  `pi-auth-reseed.py` (dry-run first; no token on stdout).

**Acceptance.** Fake agent dirs covering each readiness state (a `HOME`-only probe must be named as
the wrong method, not silently used); a review verb whose argv is asserted read-only in a test; a
reseed that refuses an API-key and an expired source. The point is that an operator cannot pick the
wrong launcher or believe a healthy account is dead.

**MEASURED 2026-12-14 (unit 8 groundwork; nothing implemented):**
- **The half that already exists is the path derivation, not the probe.** `providers.py` already
  resolves each account's `auth_home` from the registry (`:223-240`), and `cli._credential` already
  reports `ready` / `not_ready` with a reason that names the file — but it only checks that
  `auth.json` EXISTS. A dead/expired subscription has a file and reads `ready`, which is precisely
  the "believe a healthy account is dead" failure inverted. Readiness therefore needs a live
  `pi auth check --provider openai-codex` under `PI_CODING_AGENT_DIR=<auth_home>`, and the
  `_credential` docstring's promise ("credential readiness … never availability") is the boundary
  that keeps the static check honest.
- **`agctl pi check` cannot live in `cli.py`.** That module's contract (`cli.py:1-8`) is "Nothing in
  this module opens a source for writing, takes a lock, or reaches a host or the network". A probe
  spawns `pi`. It belongs in its own module with its own fake-agent-dir tests; `cli.py` gets the
  verb registration only.
- **`agctl run` / `agctl review` are a different size of change**: they select a LAUNCHER and a mode
  and must refuse implementer argv from `review`. The `.mode` / `session-modes` records
  (`h-pi-job.sh:374-420`) already hold the truth, so the verb can report from them rather than restate
  them — but selecting a launcher means agctl would start a process, which no verb does today.

## AGC-4 — the machine plan source and a real gate-to-package join

**State:** open · **Severity:** medium · **Owner:** platform · **Links:** reopens AGC-1, docs/design/agctl/DESIGN.md sections 3 and 4a, agctl/src/agctl/runs.py, agctl/src/agctl/sources.py

**Problem.** Two inputs of DESIGN section 4a are still approximated.

(a) **Plan state** comes from `STATE.md` prose (reported `unverified`), not from the machine
source `~/controller-state/<name>/plan.yaml` of section 3. Its map (`planned`→`open`,
`awaiting-review`/`fix-round`/`mergeable`→`running`, `decision`→`blocked`, `merged`/`released`→
`done`) is not implemented, so a row's `plan` cell says `prose` and its `plan_id` cell carries
the designator that `STATE.md` line named. The prose join is on the TOPIC (`plat`, `core`), the
only stage a branch slug (`core-ciu-r2fix`) and a `P-core-08` line share, so the line may
describe a sibling package of the same topic; that is why the cell is `unverified` and why the
designator is reported separately.

(b) **Gate results join on a head, not on a package.** A result now joins a row only when its
commit id is that row's head (exact, or a prefix of at least 7 characters); a project-directory
collision is `unknown` and the colliding result is named in the `detail`. What is still
missing is an authoritative package identity in the gate record: `meta.json` names the project
directory (`cmru`, `agctl`), never the package or the run. DESIGN 4a's own follow-up ("a holder
line ... beside each slot it takes") implies a `remote-gate.sh` change, which the controller
must agree to first.
**CORRECTION 2026-12-14 (measured against the writer, `scripts/netcup/runner/remote-gate.py:1270`).**
The sentence above is **half wrong**: `meta.json` DOES carry the run identity — its keys are
`name` (the gate RUN id, `<repo>-<timestamp>-<pid>-<lane>-<host>`), `host`, `repo`, `run_gate`,
`lane`, `project_dir`, `sha`, `base`. What it genuinely lacks is a **package/plan identity**
(nothing names `P-core-08` or `AGC-4`). So (b)'s join can already go project + LANE + RUN + SHA
without any `remote-gate.sh` change; what still needs the controller's agreement is adding the
PACKAGE, which is a caller-supplied label rather than something the runner could infer.
`agctl/src/agctl/estate.py:16-18` says only "names a project DIRECTORY, not a package" — that
half is accurate and needs no change; the "or the run" wording was in this entry alone.

**Wanted.** (a) read `plan.yaml` with the section 3 schema and map, keeping `unverified` only
for prose; (b) settle the package↔project join once `remote-gate.sh` records the package or the
run name beside the slot, and drop the head heuristic.

**Update 2026-12-14 (unit 3, part b, part one):** the HEAD-only join is now bounded by a
LANE and PROJECT requirement on the controller side. `job-check.sh` takes `--lane <lane>` and
`--project-dir <dir>`: with `--lane` only that lane's own verdict line decides (the
`<lane>.shardKofN` form still belongs to it), and with `--project-dir` a wrapper header naming
a DIFFERENT dir prints `GATE EVIDENCE PROJECT MISMATCH`. Verified in the controller suite both
ways and registered as mutants `job-gate-lane-binding` / `job-gate-project-binding`. What
remains of (b) is the PACKAGE identity in the record (`meta.json` still names the project dir,
never the package or run), which is the `remote-gate.sh` change this entry asks for, and the
flags default OFF so a bare caller keeps the old permissive behaviour — no design decision
has been taken on whether they should be mandatory. (a) is untouched.

## AGC-5 — no R2 mutation lane and no canary lane

**State:** CLOSED 2026-12-15 (R0/R1/R3 lane declared, run, PASSED; R2 remains async by
estate policy, which is what the estate expects) · **Severity:** medium · **Owner:** platform · **Links:** reopens AGC-2, agctl/run-gate.toml

**Evidence, one lane run, one commit:** `rgw-20261215T005600-p3507503-assay-v1001` judged
`25ab1efa3757392a16f1dd07601551ddfd195d48` (`project_dir = agctl`,
`binding = verified`) and returned **verdict PASS, exit_code 0**, with every claim PASS:
R0 (the lane's command), R1 (the 100 % line+branch floor, `pct = 100.0`, 2912 statements /
1056 branches) and **R3 `control_outcome: PASS`** — the canary's injected import-break in
`sources.py` was DETECTED, which is the rejection proof this item asked for.

The first three runs failed and each failure was real, which is why the item is closed on
a PASS rather than on the config edit:
1. `GIT_FAILED` — `topos/tests/fixtures/inspect_files/_danger/passwd_link` targets
   `/etc/passwd`; assay's snapshot is REPOSITORY-wide, so the lane needs
   `repository-minus-unsafe-symlinks` with all three such fixtures declared.
2. R0 FAIL — a TEST defect: `test_limits.py` built its Codex account with
   `auth_home = "~/.codex2"`, which exists on the dev host and not in the gate container,
   where the reader correctly skips a missing home. The tests now create their own home.
3. R1 FAIL at 99.92 % — the transport test replayed a single pre-joined payload, so the
   between-messages `_pause` (which is what makes the app-server answer) was never
   executed in the gate environment.

**R2** is not in this lane and is not owed: the estate runs R2 asynchronously
(`feedback-release-then-async-r2`), and `run-gate.toml` declares the `tests` lane plus
`assay` with R0/R1/R3.

**Original problem statement, kept for the record.** `run-gate.toml` declared only
`tests` (pytest with a 100 % line+branch coverage floor). The estate's release gate
expects R0/R1, R3 (canary rejection) and, asynchronously, R2. Without an `assay.toml`
judge and an R3 canary, a release of this project cannot claim those levels.

**Wanted.** An `assay.toml` judge lane for the readers (the parsers are the mutation-worthy
surface) and a canary lane that proves the gate rejects a seeded defect.

## AGC-6 — provider routes, Pi launch and the remaining controller verbs

**State:** open — Phase 1 is now all but the LAUNCH integration: **the RPC adapter and `status providers` LANDED 2026-12-15 in `161d12f7b`**, and **strict cached-resume with the explicit cold-fallback opt-in LANDED 2026-15 in `1623f5b47`** · **Severity:** low · **Owner:** vbpub-agctl · **Links:** docs/design/agctl/DESIGN.md sections 4-9, `src/agctl/pi_rpc.py`, `src/agctl/status_cli.py`, `src/agctl/resume.py`

**LANDED 2026-12-15 (`161d12f7b`) — the Pi RPC adapter, and the estimate it replaces.** The
blocker recorded below ("`get_available_thinking_levels` has no entry point in this tree") was
**STALE**: the entry point is `pi --mode rpc`, which answers `set_model` and
`get_available_thinking_levels` as id-correlated response records on stdin/stdout. `pi_rpc.py`
is the adapter and `agctl status providers` is the surface. Measured live on pi 1.10.0:
`openai-codex/gpt-6-luna` (agent dir `~/.pi-codex-github2`) reports
`off, minimal, low, medium, high, xhigh, max` — the same set DESIGN §5.4 records from its
2026-12-05 measurement, so the two sources agree.

**The **lesson** the stale premise teaches, recorded because it cost a round:** "there is no entry point" was inferred from `grep`ing *this repository* for the *method name*. The entry point is a CLI MODE of a third-party harness, so the absence of an in-tree caller proved nothing about whether the capability existed. Measure the HARNESS's interface, not the callers we happen to have written.

**LANDED 2026-15 (`1623f5b47`) — strict cached resume as a DECISION, and a cold start that
cannot happen silently.** Measured first, and the measurement is why this is a decision layer
rather than a launch: DESIGN.md lines 36-37 state the whole contract, and `grep` found
`resume_mode`, `resume_source`, `RESUME-UNAVAILABLE` and `cold` **nowhere in the code** — the
policy existed only as prose, and the bash kit has no cold-fallback either. `agctl/src/agctl/
resume.py` is the shape `runmode.py` already established: it DECIDES and REPORTS and launches
nothing; `scripts/controller/**` is deliberately untouched (DESIGN §159 forbids editing it as
part of the agctl implementation). What it refuses, each rule being the harm it prevents: an
answer outside a CLOSED vocabulary is an ERROR (the one answer it must never invent is
"unavailable"); **INDETERMINATE is an ERROR and never a cold start**, since a timeout is not a
cache miss and a cold start there would discard a context that may still exist; UNAVAILABLE
refuses unless `--cold-resume-allowed`, which without `--cold-prompt` also refuses (the original
prompt continues work and reusing it would begin the work over while the record said "resumed");
a cold start retains the source tuple unless a named field is replaced; and a CACHED answer
IGNORES the cold arguments, so a fallback can never fire while the cache was available. `UNASKED`
is a fourth answer beside the vocabulary — same outcome as indeterminate, different FACT, so a
caller who passed nothing is not sent hunting a transport failure. The `resume` verb exposes it
with exit codes a shell caller can act on (0 proceed / 2 refused / 3 error) rather than prose.
19 witnesses including three CLI-level for the exit map; two counterfactuals confirm they
discriminate (collapsing INDETERMINATE into UNAVAILABLE fails one, reusing the cached prompt for
a cold start fails another); full suite 843 passed.

**LANDED 2026-15 (`4757b1514`) — the preflight, with legality and availability kept APART.**
`agctl/src/agctl/launch.py` + the `preflight` verb implement the warning above as behaviour
rather than as a comment, because the failure it prevents is SILENT: a launcher asks pi "is this
model supported at this effort?", gets a yes, reports the run as preflighted, and it dies at the
first token while every record says it was legal. So `legality` (`legal | illegal | undecided`)
is a field the harness IS authoritative about, and `availability` is a SEPARATE field that is
**always `unverified`** — a field rather than an absent fact, so a reader sees it. There is
deliberately **no `verify_availability` helper**: the only way to establish availability is to
generate a token, which is the launch itself. An `unreachable`/`unreadable` probe is `undecided`
with the effort `unknown`, NEVER `illegal` with it `unsupported` — "we could not ask" is not "the
answer was no", the same distinction `resume.py` refuses for a cached session. A `model-refused`
probe is authoritative about the MODEL (so `illegal`) but says nothing about the effort. Exit
codes name the three LEGALITY outcomes only (0 legal / 2 illegal / 1 undecided); there is no code
for availability because it is not an outcome this verb can report. **Measured live against the
github2 agent dir:** `gpt-6-luna` at `high` → legal, with the harness's real set (`off, minimal,
low, medium, high, xhigh, max`), availability still `unverified` — the probe said yes and the
module refuses to call that availability. 11 witnesses; two counterfactuals confirm they
discriminate (promoting legality to `available` fails four, collapsing `undecided` into `illegal`
fails two). Full suite 854 passed.

**Still open in Phase 1.** The Pi harness launch EXECUTION integration — the run registry
writes, stream parsing and event appending that consume `resume.py`'s decision and `launch.py`'s
preflight — and `agctl limits` (blocked on the Phase-1b usage reader).


**Landed (P01 and P02, 2026-12-05).** The Phase-1 configuration half: `agctl/src/agctl/providers.py`,
`routes.py`, `capability.py` and `creds.py` load `$CONTROLLER_HOME/providers.toml` and
`routes.toml` strictly (required per-route `effort`, no `default_effort` inheritance, per-pair
capability refusals, env-first credential resolution with the declared file as a fallback), and
`agctl providers` / `agctl routes` render both registries read-only (`--registry`, `--json`,
`--provider`/`--route`). Committed samples ship beside the modules; a lane test loads every TOML
block and command the consumer guide prints. P02 then converted both registries to `schema_version = 2`
as arrays of tables (merge `5c5a3d203`, gated at `454299171`): no id needs quoting, an account attaches to
the provider declared directly above it, and schema 1 is refused by naming the arrays to write instead of
being translated. Decision record: `.controller-state/agctl/DECISION-rev6-array-of-tables.md`.

**Still open (the rest of Phase 1).** The Pi harness launch/resume with strict cached-resume
semantics and the explicit cold-fallback opt-in; the live read-only provider availability view
(`agctl status providers`, DESIGN §5.3) with per-model effort introspection over the Pi RPC and
credential readiness kept a separate labelled field; and `agctl limits` (blocked on the Phase-1b
usage reader below). Until those land, the registry views say nothing about model availability.

**Problem.** `agctl` currently provides `estate` and the provider/route registries, but not
harness launch/resume or the provider availability view. The existing controller bash kit owns those behaviors and is a shared-main floating directory; it remains rollback-owned until a separate additive cutover is agreed.

**Wanted.** Implement rev 5 in phases: (0) docs-only design gate; (1) Pi provider/route configuration, capability validation, read-only provider/account/model availability, effort introspection and Pi run/resume with strict cached-resume semantics plus an explicit, surfaced cold-fallback opt-in; (1b) one supported provider usage reader (OpenDesign first), which is the only way `agctl limits` replaces `unknown` with a dated figure; (2) Claude Code controller/agent adapters; (3) the Codex adapter only after Claude Code (Codex wrapper parity itself already stands on `main`, CTL-102 `48a33b676`); then an agreed Pi shim cutover and retirement after coverage. Host/fleetd status is deferred. The remaining `plan.yaml`, handover, `check`, `finalize`, `prime`, and `successor` routines retain separate packages/lanes. No Phase-1 code starts until the operator reviews the rev-5 design.

**Contracts fixed by the round-1 design review (2026-12-05).** Every `[route.<id>]` states `effort` explicitly and no launch ever reads a provider default; agent directories are the literal `~/.pi-codex-volker` and `~/.pi-codex-github2`; the supported-effort set comes from the harness's own introspection (`get_available_thinking_levels` over pi's RPC), which wins over a `thinkingLevelMap` in configuration. A Phase-1 review that lets a route omit `effort`, or reads effort legality out of config, is a defect against DESIGN §5.1/§5.4.

**Measured 2026-12-15 — what `status providers` can and cannot deliver today.** The design gate
is satisfied (DESIGN.md:3 records the operator's approval of rev 5 at `689e043d6`, 2026-12-05),
so Phase-1 implementation is unblocked. The remaining surface splits cleanly and must NOT be
built as one piece:

- **Deliverable now, with no new adapter:** the *configured* view — each route's model and stated
  effort, each account's readiness (already `credential: ready|not_ready` in `providers_payload`),
  and model availability reported as **`unknown` with its reason**, because no source has
  answered. DESIGN §5.3 is explicit that this is the honest milestone-1 answer, not a shortfall.
- **NOT deliverable yet:** `get_available_thinking_levels` has **no entry point in this tree**
  (`grep` finds it only in DESIGN.md and this backlog). Per-model effort support therefore
  cannot be reported as anything but `unknown` until a Pi RPC adapter exists — and §5.3's
  contract forbids reading it out of a `thinkingLevelMap`, so there is no shortcut that would be
  honest.
- **Also still open:** the Pi harness launch/resume with strict cached-resume semantics and the
  explicit cold-fallback opt-in (a separate, larger unit).

A `status` verb registered with only an `unknown`-for-effort subcommand would be a surface that
promises more than it can answer, so it waits for the RPC adapter rather than shipping a
furniture verb. The configured view is already reachable through `providers`/`routes`/`select`.

## AGC-24 — claude-od shows an Anthropic alias name in `/model` and the footer, so the real model is invisible

**State:** CLOSED 2026-12-14 — implemented as CTL-122 / DEC-002 in `4657ee26f`: the three aliases are deleted and `ANTHROPIC_MODEL` is pinned to the real id, so `--model sonnet` is REFUSED by name · **Severity:** medium · **Owner:** vbpub-agctl (with mdt-cockpit for the shipped settings copy) ·
**Links:** `mdt-cockpit/customization/claude-od.d/settings.json`, `~/.config/claude-od/settings.json`, `mdt-cockpit/customization/claude-od`

**Problem (measured 2026-12-14).** A claude-od session reports its model as `sonnet[1m]`: the launcher's settings file maps
`ANTHROPIC_DEFAULT_SONNET_MODEL=deepseek-v4.1-flash-eco` (plus opus→`deepseek-v4-pro`, haiku→`deepseek-v4-flash`), so
Claude Code displays the TIER ALIAS it was handed, not the model it is actually routed to. The `[1m]` suffix is the CLI
guessing a 1-million window for a model id it does not know. Consequence: two denominators in one footer — the operator saw
`1% until auto-compact` at ctx 263k because 263k was measured against a 1M guess while the real `autoCompactWindow` override
is 300000 — and no session can state which model it is on.

**Wanted.** Retire the three aliases rather than trust them, and keep the real model visible.
1. The CLI (2.1.346, confirmed in the binary) honours `ANTHROPIC_DEFAULT_<TIER>_MODEL_NAME` / `_DESCRIPTION` and
   `ANTHROPIC_CUSTOM_MODEL_OPTION` + `_NAME` / `_DESCRIPTION`. Use them so `/model` and the footer name
   `deepseek-v4-pro` / `-eco` / `-flash` instead of `opus` / `sonnet` / `haiku`.
2. Verify in `lab.sh` whether the companions change the **footer** line, not just the picker (the CLI's own description text
   talks about picker rows only). Do not ship the labels on the assumption they reach the footer.
3. If a companion turns out not to exist for the footer, the honest fallback is to *name the route in the launch* (environment
   the session can print), never to restore an alias.
4. Delete the aliases so a `--model sonnet` cannot silently request a literal Anthropic id from the Open Design gateway:
   the launcher must refuse an unknown tier name by name, the way it already refuses a `/v1` base.

**Second defect in the same file (drift, not choice).** The tracked copy
`mdt-cockpit/customization/claude-od.d/settings.json` carries `autoCompactWindow = 200000` with the comment "the route's
budget is 328000", while the live `~/.config/claude-od/settings.json` carries **300000**. One of them is wrong; a shipped
default that disagrees with the operand in force is worse than no default. Fix them to one number — the route's budget
(`328000`), not Claude's 1M assumption — and make the shipped copy the operand so the drift cannot recur silently.

**Why medium, not low.** This is not cosmetic: the footer's model name and its percentage both mis-state the session's
identity and budget, and every catalogue, status readout and compaction decision that reads them inherits the error.

## AGC-25 — sessions have no state vocabulary, so a mechanical analyser cannot say where one is

**State:** the VOCABULARY IS CLOSED and its CONSOLE surface now exists — `agctl state emit|show|list`
(DEC-007, DEC-008). `list` is the primitive both named consumers were blocked on: until it landed
nothing could enumerate claims, so a reader had to be told every session id in advance. `ctlstat`'s
Progress column and NL-97's compaction-point reader consume it when they are built; both are other
projects' units, and this item no longer holds them. **Not yet lane-verified** (the agctl `tests` lane
is green locally at 885/100 % but has not been run at this commit). ·
**Severity:** high · **Owner:** vbpub-agctl (vocabulary) + vbpub-nyxloom (the consumer) ·
**Implemented:** `agctl/src/agctl/state.py` (closed set + two reader questions) and
`agctl/src/agctl/state_cli.py` (the writer AND the enumerator); the skill half moved to
`agctl/src/agctl/skills/controller-handover/SKILL.md` (`1dae61f43`). **Verified 2026-12-14 by reading
`cli.py:395-402`:** `emit`/`show` are registered as real verbs, not a documented intent. ·
**Links:** `scripts/controller/implementer-successor-block.md` (`READY run=…`), `scripts/controller/implementer-yield-block.md`
(`YIELD run=…`), `docs/design/agctl/DESIGN.md` §7 (`DONE|PARTIAL|BLOCKED`), `.claude/skills/controller-handover`, AGC-16, AGC-17

**Problem.** Three tag vocabularies already exist and are machine-parsed — the implementer successor block's
`READY run=… mark=… felt="…" readback=OK|MISMATCH`, the yield block's
`YIELD run=… gauge=… boundary="…" brief=… next="…"`, and the agctl return contract `DONE|PARTIAL|BLOCKED`.
What does **not** exist is a **session-level** state tag: a controller (or any interactive session) has no short, greppable
line that says where it is. The operator's memory of "ready to implement, and several more" is real (E-018's recon-agent
protocol and the successor block both use that phrase), but the set was never written down as a vocabulary.

Two consumers are blocked on it today:
- **ctlstat** derives its `Progress` column from files and git, never from the session, so it cannot distinguish "working
  quietly" from "waiting for a human" (REQUIREMENTS §15.1).
- **AGC-16's live session analysis** cannot identify "a good compaction point" without a session saying it is at one;
  `YIELD`'s `boundary=` is a per-run free-text, not a state class.

**Wanted — one closed vocabulary, emitted as the LAST line, greppable, no dialogue:**
```
STATE session=<id or name> at=<UTC> phase=<CONVERGING|READY-TO-IMPLEMENT|IMPLEMENTING|AT-BOUNDARY|
      READY-FOR-COMPACT|AWAITING-DECISION|BLOCKED> next="<120 chars, no quotes>"
```
- `phase` is a CLOSED set; an analyser never has to interpret prose, and a new phase needs a docs change.
- Who emits it: agent wrappers already do (`YIELD`/`READY`); interactive sessions emit it on request (a hook, a
  `ctl state` verb, or the session-end `Stop` hook writing the last known phase). A controller emitting it on every turn
  is the goal; one per turn-end is enough for a mechanical reader.
- The reader must be able to answer, for any live session, the two questions the operator actually asks: *is this session
  at a point where compaction is cheap?* and *is it waiting on a human?* — from the transcript plus the tag, never from
  self-report alone (a "STATE" line is a claim; ctlstat's rule is to score effects, so the tag CORROBORATES, never replaces,
  file/git evidence).

**Wanted (same item, small):** the controller-handover skill's §3a still documents the four-argument
`compact-resume.sh <pane> <guidance> <prompt> <log>` by hand, while **`ctl compact` is the atomic one-call verb** (§16.1,
merged). Rewrite §3a to name `ctl compact` first and the helper as its implementation; a skill that teaches the
hand-assembled path is how the atomic verb stays unused. Prove with `agctl skills install|check|list` once the package
half of AGC-23's skill item lands.

## AGC-26 — a session cannot relaunch itself onto newly installed infra

**State:** LANDED in `7f87f6ce0` (wants 1, 2 and 3's consumer all in; NOT yet lane-verified) · **Severity:** medium · **Owner:** vbpub-agctl · **Links:** `scripts/controller/claude-window.sh`,
`ctl` (`start -H claude`, `relaunch`, `relaunch-run`), AGC-17, AGC-20, AGC-22, AGC-14

**Provenance (read this before acting).** This number existed for a round as a *phantom*: four HANDOFF blocks
and five compaction prompts listed "AGC-26" as an open unit while NO backlog entry defined it. It was first
named as a **candidate** inside a STATE section ("Reload-after-infra-change … Candidate AGC-26"), and the phrase
survived rotation into every later prompt. Filed here 2026-12-14 with the text that section actually carried —
the number is now a real entry, not an assumption.

**Problem.** A session cannot relaunch itself onto newly installed infra. When the rollout changes what a
harness would load — a skill installed by `agctl skills install` (AGC-13/AGC-23), a wrapper's config block
(AGC-14), a `.env.controller` value — the RUNNING process never sees it: **Claude Code reads its settings at
process start and `/compact` does not reload them** (measured, `settings-read-at-process-start.md`). So the
session's own skill text, model pin and hook set keep whatever they had at launch, and the only remedies are
"finish this session and relaunch by hand" or "start a new window".

`claude-window.sh` cannot supply the remedy by itself: it always does `tmux new-window` (`:136`), so it has no
path to **replace the session's own pane**, and the agent has no way to ask for that replacement.

**Wanted — a verb, not a hook or a side effect.**
1. `ctl relaunch -H <harness> [--resume <session-id>]` writes a **request marker** naming the route it wants
   (harness/provider/account/model/effort, the AGC-20 dimensions) into the controller state directory.
2. A **detached helper** waits for the named pane to reach an IDLE boundary, exits the harness (`/exit`, the
   documented way — never a signal to a PID that may be someone else's), and **respawns in the same pane**
   with `--resume <session-id>`. `remain-on-exit` is already on (AGC-22), so the pane survives the exit and
   there is something to respawn into.
3. The marker is the receipt: `ctl relaunch --status` reports `pending|taken|refused` from the FILE, never
   from a process name or a `.ok` marker.

**Why this is gated and why it is medium, not high.** A **wrong idle read kills a mid-work session** — that
is a data-loss class defect, so the helper must take the same preflight `ctl compact` takes: refuse unless the
pane is at a boundary, and treat "could not read the pane" as REFUSED rather than idle. It is the same
mechanism as self-compaction one notch up (AGC-20: persist STATE/HANDOFF/guidance/prompt, then start fresh
elsewhere), and it is only worth building once the compaction path is trustworthy — which is why it waits
behind the review's BLOCKING set.

**Not this item.** A hook cannot do it (a `Stop` hook fires every turn and cannot tell an idle boundary from a
waited-on human — the DEC-007 reasoning); a signal to the harness PID is refused (the devcontainer's PID-1
lesson); and "just tell the operator to restart" is the status quo this item exists to remove.

**LANDED 2026-15 (`20a5a2d32`) — WANT 1, the request and its receipt.** `ctl relaunch --session S --pane %N
[--provider/--model/--thinking] [--resume-session-id ID]` writes ONE marker under
`$CONTROLLER_HOME/relaunch/<session>.request` and exits; `--status` reads it back as
`none|pending|taken|orphaned|refused` — **from the FILE, never a process name**. Two decisions worth
keeping: the WRITE path records **no owner** (the verb is a one-shot CLI that exits immediately, so
an owner there would read `orphaned` seconds later — ownership belongs to whoever TAKES the marker,
which is what `TAKEN` is for), and **any** existing marker needs `--force` (a taken one names a
helper holding the request, a pending one is work not yet done, a refused one is a decision a human
must read first). The bar is **stricter than `ctl compact`'s on purpose**: `ctl compact` accepts an
`own_turn` pane because a session compacting ITSELF is that state, but a relaunch EXITS the session,
so an own turn is ending work mid-flight and a draft is someone typing — both are exit 3, nothing
written.

**TWO PRE-EXISTING DEFECTS in `ctl-compact.py`, found because this verb reuses its classifier rather
than keeping a second opinion about "idle":** `DRAFT_RE`'s class was `[│>]`, omitting `❯` (U+276F),
the LIVE prompt marker measured on 2.1.346 — a draft at a real prompt read as an EMPTY input line;
and `ready` never consulted `draft`/`dialog`, so even with the marker corrected a draft read
`ready=True` and `preflight` would have let the compaction helper **type over a half-written
message**. Both fixed with the reasoning at the site and a witness that uses the LIVE marker; the
36 compact tests pass and the `ready` mutation restores the old verdict.

**LANDED 2026-15 (`25d61c926`) — WANT 2, the detached helper.** `ctl relaunch-run <marker>` waits
for the pane to reach an idle boundary, types **the harness's OWN exit verb** (`/exit` claude,
`/quit` pi), waits for `pane_dead`, and respawns the pane with the marker's route. The respawn is
DELEGATED to `route-relaunch.sh` rather than reimplemented — a second "ask, wait, relaunch" would
be a second place for the order to be wrong. It is launched `setsid nohup`, never from the session
it is about (that session is the one that exits), and it never sends a signal.

**THE DEFECT ITS OWN TEST CAUGHT, recorded because it would be re-made otherwise.** The helper
first reused `ctl-compact.py`'s `ready`, which ACCEPTS `own_turn` (harness generating, empty
prompt) because a session compacting ITSELF is exactly that state. Measured 2026-12-15: a pane
showing `esc to interrupt` above an empty prompt read `ready=True`, so the helper would have typed
`/exit` **into a running turn**. The relaunch bar is the one `ctl-relaunch.py` already states —
**idle AND not draft AND not dialog** — and the general rule is that a reused predicate carries
the CALLER it was designed for.

**TWO VOCABULARY CORRECTIONS the test forced** (both in `ctl-relaunch.py`):
* `--harness` is REQUIRED to write a request and is RECORDED: the exit verb and the launcher both
  come from it, so a marker without one makes the helper guess which program it is about to end;
* **`DONE` is a terminal state.** Before it a SUCCESSFUL relaunch left a marker reading `orphaned`
  the moment its helper exited — the same word a CRASHED helper leaves, so "it worked" and "it
  died" were indistinguishable from the file. `REFUSED` now covers every refusal after the read,
  with its reason as a field.

**LANDED 2026-15 (`808efeec1`) — THE LANE CAUGHT WHAT THE TESTS COULD NOT, twice over.**

The lane on `25d61c926` failed exit 1 with **one** finding and **every other step passing**: the
helper carried four INLINE timing defaults (`CTL_RELAUNCH_RUN_IDLE_TRIES=600`, `_POLL=2`,
`_DEAD_TRIES=120`, `_EXIT_TRIES=30`). That is the config-centralization rule, and the estate had
already paid for it once — `ctl-pane.sh` shipped its two cadences inline and the same suite step
caught it (AGC-19). The waits are estate policy ("how long before concluding a pane will never
settle"), not properties of the file, so they now live in `.env.controller` as
`CTL_RELAUNCH_{IDLE_TRIES,POLL_SECONDS,DEAD_TRIES,EXIT_TRIES}` and are read through
ctl-compact.py's `read_caps`, which REFUSES a missing key rather than guessing. The helper gained
`--defaults` so a test can supply its own four numbers: without that seam the helper's own test
**hung for twenty minutes** in its "never idle" scenario, which is how the change announced itself.

**`--harness pi` COULD NEVER BE WRITTEN, and no test noticed.** `ctl-relaunch.py` judged the pane
with ctl-compact.py's `preflight`, and that function refuses any pane that is not a Claude Code
session — correctly, because every one of ITS callers types `/compact`. Measured 2026-12-15 with a
fake tmux: **every** pi request died on "not a Claude Code session" before the harness was even
consulted, so the verb existed for a pi relaunch it could not record. A pi pane has no `❯` (that
is Claude's marker), so only pi-resume-lib.sh's rule/editor rule can read it. The Claude branch
keeps the full preflight; the pi branch runs pi-resume-lib.sh's `pane_state` and holds the SAME
three-term bar (idle AND not draft AND not dialog). **This is the "a reused predicate carries its
CALLER" lesson a tenth time, in a new shape: the predicate was right, the caller was wrong.**

**A THIRD DEFECT, found while fixing the second.** The helper's own pane check accepted
`claude`/`node`/`pi` INDISCRIMINATELY, so a pi marker found in a claude pane passed — and the
helper would have typed pi's `/quit` **into a running Claude session**, the exact mistake
`route-relaunch.sh --quit` exists to prevent. It now requires the pane to run the harness the
MARKER names (`claude` accepts `node`, because Claude Code runs under node; `pi` accepts `pi`) and
refuses in both directions with nothing typed.

Witnesses added: the pi READY path is proven against pi's **real measured layout** (two U+2500
rules with the editor between them and the `NN.N%/NNNk (auto)` footer, no `❯`); a busy status on
the top rule and a half-typed editor are both refusals; a defaults file missing a cadence refuses
rather than inventing a wait; each harness/pane mismatch refuses. Two mutants registered and both
KILLED on their named property (`ctl-relaunch-run-any-harness-in-any-pane`,
`ctl-relaunch-claude-preflight-for-pi`).

**LANDED 2026-15 (`7f87f6ce0`) — WANT 3's CONSUMER, and it is a LAUNCH, not a poll.**

`ctl relaunch --arm` starts `ctl relaunch-run` (which does the waiting itself) and gets out of the
way. The launch is DETACHED (`Popen(start_new_session=True)`, the portable spelling of `setsid`),
and that is not decoration: the session the marker is about is usually the session CALLING the
verb, so a child helper would be killed by the very `/exit` it carries out.

**Why this is the consumer the item demanded and not the one it refused.** AGC-26 rejected a
naive `while true` poller for the same reason it rejected a `Stop` hook (DEC-007): a poller
consumes a marker the instant a turn ENDS, which is indistinguishable from the instant one
STARTED. `--arm` polls nothing — the helper's own wait for the boundary is the only wait, and it
already exists.

**Without `--arm` NOTHING is launched**, and the reply says so in words ("the request is written
and NOT armed"): a marker alone is exactly the gap this closed. An armed helper that cannot start
reports `armed: false` with the reason rather than claiming success, and writes its log beside
the marker.

**ALSO REMOVED: a stale duplicate of the `--harness` unit in `test-ctl-relaunch.sh`** — two PASS
lines and unit 7 twice, created by an earlier Edit whose `old_string` was a prefix of the new
one. This session has now hit that shape twice; anchor an Edit on a WHOLE unit, never a prefix.

**Mutant staging, the lesson again:** `pi_pane_facts` shells out to `pi-resume-lib.sh` BY PATH,
so `mutate-sources.py` now stages `pi-resume-lib.sh`, `resume-lib.sh` and `lib.sh` beside the
mutants. Without them the pi mutant died at a MISSING SIBLING — its kill would have proved
nothing about the property it was registered for.

## AGC-27 — agctl's declared gate is RED at origin/main: 33 lines of jobs.py/jobs_cli.py have no witness

**State:** CLOSED 2026-12-14 in `407d148de` · **Severity:** high · **Owner:** vbpub-agctl · **Links:**
`agctl/run-gate.toml` (lane `tests`, `--cov-fail-under=100`), `src/agctl/jobs.py`, `src/agctl/jobs_cli.py`

**Measured 2026-12-14 at pristine `origin/main`** (clean worktree, the lane's own argv):
`pytest tests --cov=agctl --cov-branch --cov-fail-under=100` → **537 passed but "FAIL Required test coverage of 100 %
not reached. Total coverage: 98.89 %."** The missing lines were all in the `agctl job` package
(`jobs.py` 25 lines: 59-60, 73-78, 153, 187, 195, 200-203, 221, 224-228, 259-260, 270, 273-275, `279->267`;
`jobs_cli.py` 6 lines: 65-68, 91-92, 94), plus two single lines in `config.py:264` and `context/verbs.py:245`.

**Why it mattered:** the package's own manifest says the floor is "a regression guard from the first commit, not an
aspiration, because every line of this package is a decision about what an unknown estate may print." That guard was
failing, which meant **every agctl gate run was red for a reason unrelated to the change being gated** — the exact
condition under which a real regression gets waved through as "the known red one".

**Closed:** 17 witnesses added in tests only, no product line changed — the registry's refusal and recovery paths
(empty list, corrupt record reported `unreadable` while hiding no other job, `cannot read` on a state change, note
carried to first event, note on emit, failed atomic write removing its temp and tolerating one already removed,
blank/malformed lines skipped on replay and on follow, absent log, a terminal event flagged while later lines still
returned), the subscribe `--json`/`--follow` payload and the human list, `compact_hint_percent > 100` (a percentage
error, distinct from the "above the usable window" neighbour), and the human `context hint` output that a caller
piping `--json`/`--env` never reaches. Verified: 572 passed (was 555), **100.00 % locally**, and the lane at
`run-gate.commit=407d148deb30` reported **PASS, Total coverage 100.00 %**. Three mutation checks (terminal flag, note
on record, corrupt-record refusal) each killed exactly the witness that names them. **The floor is a guard again.**

**EMITTER (2026-12-14, DEC-007): `agctl state emit` / `state show`.** The vocabulary now has a
writer. A session supplies its own phase; the verb validates (closed set, `next` ≤ 120 with no
quote and no newline, a UTC `--at` shape) BEFORE writing, appends to
`$CONTROLLER_HOME/state/<session>.state`, and `show` returns the last COMPLETE claim plus
`compacts_cheaply`/`awaits_human`. A hook was REJECTED as the writer: a `Stop` hook knows only
that a turn ended and cannot tell a boundary from a waited-on human, so it would manufacture
the claim the vocabulary exists to prevent. The implementation found and fixed two real defects
in `state.py`: `read_transcript` parsed a truncated final line instead of skipping it (a reader
arriving mid-append crashed), and `next` could carry a newline and split the one-line claim.
Decision doc: `docs/design/agctl/DECISION-state-emitter-20261214.md`.

**THE CONSOLE HALF — the primitive landed 2026-12-15: `agctl state list`.** Both named consumers
were blocked on the SAME missing thing, and it was not a console: `emit` writes one file per session
and `show` reads exactly the ONE session a caller names, so **nothing could enumerate claims**. A
reader that must already know every session id cannot discover one it was never told about — the
identical "the session existed and was invisible" failure AGC-23 measured in the pi stores. `state
list` prints every session's LAST claim, newest first, with `compacts_cheaply`/`awaits_human` per
session, and the two absences kept apart: an **absent** state directory is `no session has claimed a
state`, while a **present but unreadable** one is `UNKNOWN cannot read <dir>: <reason>`.

**Why the verb lives in agctl and not in `ctl-status.sh` (measured 2026-12-15):** `ctl-status.sh` is
the read-only controller snapshot, and **`agctl` is not installed in the cockpit** (`command -v agctl`
exits 1; absent from `/opt/mdt/venv/bin`). Making the console depend on an uninstalled binary would
break the surface it was meant to improve — the trap `route-resolve.sh` avoids with its `AGCTL` seam.
And the item's two named consumers cannot host it today: `ctlstat`'s Progress column is a
REQUIREMENTS document with no executable (`docs/design/ctlstat/REQUIREMENTS.md` §15.1, and the foldin
review's AGC-25 line says so), while NL-97 is nyxloom's transcript verb. So `ctlstat` and NL-97
become CONSUMERS of `state list`/`state show --json` when either is built; the vocabulary's console
surface exists now.

**TWO REAL DEFECTS the new witnesses caught, both absence-for-emptiness in a new place:**
`Path.glob` **SWALLOWS `OSError` and yields nothing** (measured: a `chmod 000` directory and a
plain file both return `[]` without raising), so the first draft rendered an unreadable directory as
"no session has spoken"; and `iterdir` alone cannot tell an **absent** directory (a real `none`) from
a **present-and-unreadable** one (an `unknown`), so the existence check is its own branch. Every
`state.py`/`state_cli.py` line is at the gate's 100 % floor.

**AGCTL'S GATE WAS RED BEFORE THIS UNIT, and the same run found it.** `scripts/controller`'s suite
lane was green while `agctl`'s own lane (`remote-gate.sh v1001 agctl tests`) failed on
`cli.py:435-478, 492-519, 523-528` at **89 %** against the declared 100 % floor: `restart-due`
(AGC-20) and `preflight` (AGC-6) were added as CLI verbs, but only their MODULES had tests, so no
test ran the view bodies and a caller following the documented examples would have been the first
to execute them. `tests/test_cli_restart_preflight.py` now exercises both at the CLI boundary —
including that a malformed `--candidate` REFUSES (2) rather than defaulting to eligible (the value
that fires a restart), and that an unreachable probe is `undecided` (1), never `illegal` (2). The
agctl gate is **885 passed at 100 % line+branch** locally.

**Remaining for this item:** nothing in the vocabulary. `ctlstat`'s Progress column and NL-97's
compaction-point reader consume `state list` when they are built; both are other projects' units.

**Design notes worth keeping:** `READY-FOR-COMPACT` is distinct from `AT-BOUNDARY` (the latter
asserts a clean tree only; compacting on it would compact with no handover), and `parse` returns
`None` for "never said" rather than defaulting to `CONVERGING`, which would claim work is happening.

**Implemented:** `h-claude-job.sh` + `h-claude-review.sh`, wired into `ctl job -H claude` and
`ctl review -H claude`; `tests/test-claude-job.sh` covers the six contract paths against a fake
launcher (no model, no network, no token). **Limits carried deliberately, not defects:** the
`.last.txt` parser reads stream-json assistant events only (a refused or empty stream yields an
empty file, never an invented message); there is no USAGE-LIMIT class because claude's stream does
not distinguish a provider 402 from any other failure, so an unexplained nonzero exit stays ERROR
rather than claiming a class the stream does not prove.

**Role PROMPT (AGC-17's remainder, closed by `e5318ea29`):** the job validates
`CLAUDE_JOB_ROLE` (`implementer`|`review`) and the mode's rule file BEFORE claiming the name or starting
a pane, then appends `implementer-prompt-rules.md` / `review-prompt-rules.md`. One line of that shared
file is written FOR the Codex routes (the provenance trailer example), so the wrapper renders it to the
trailer a Claude run carries (`Co-Authored-By: Claude Code <noreply@anthropic.com>`) and REFUSES if that
example is gone rather than appending a falsehood; `job-check.sh` gained the matching `claude` route and
the test asserts the rendered trailer is the one the checker accepts (measured: a mismatch would make
every Claude run's provenance read NO/WRONG TRAILER). The E-021 yield block stays unappended on purpose —
it is rendered for the pi/codex context extensions and a Claude job has no equivalent enforcement
(AGC-14 item 5).

## AGC-28 — BRIEF-TEMPLATE §9i still orders a Sonnet reviewer, which the template itself and the routing doctrine contradict

**State:** **FIXED `5b4ff4ffa`, and its lane is OWED AND ALREADY COVERED — measured, not assumed.**
The fix touched THREE sites, not the one this ticket named: `BRIEF-TEMPLATE.md:459` (the block every
review brief is copied FROM), `rules.md:150` and `README.md:389` all still ordered *"a FRESH Sonnet
agent"*, contradicting `CLAUDE.md` (fresh sessions, **never** `subagent_type: "fork"`, strongest
available). **A partially-fixed doctrine is how this recurs**, so the class was fixed rather than the
line. `CHANGES.md:584` was left ALONE deliberately — a release note records what shipped, and
rewriting it would make the changelog lie.
**Lane status: these files are DEPLOYED and `test-build-deploy-tree.sh` checks their CONTENT, so a
docs commit to them needs a suite lane. MEASURED 2026-12-18: `git merge-base --is-ancestor 5b4ff4ffa
04d1c0d1c` = YES and `git diff --stat 5b4ff4ffa 04d1c0d1c -- <the three files>` prints NOTHING —
byte-identical.** The `suite` lane on `04d1c0d1c` therefore grades exactly this content, and it is the
lane in flight. **No separate lane is owed; that lane's verdict closes AGC-28.**
· **Severity:** low · **Owner:** vbpub-agctl · **Links:** `scripts/controller/BRIEF-TEMPLATE.md:376-390`
(§9i), the same file `:398-403`, `CLAUDE.md` "Model selection", REVIEW-2026-12-14-foldin.md (the "Instructions and
recovery" IMPORTANT item), AGC-14

**Filed 2026-12-14 from the fold-in review's stale-instruction item, narrowed to what is measurable.** §9i says:

> - a FRESH Sonnet agent (Claude Agent tool, model `sonnet`): the FIRST launch is a fresh agent, never a fork …

Three things in that line are stale, and the first two are contradicted elsewhere in the SAME FILE:

1. **"Sonnet agent" as the reviewer.** `CLAUDE.md` (this repo's own policy) says reviewers are "fresh sessions,
   NEVER `subagent_type: \"fork\"`" and gives no model; the routing memories make review model and route
   CONFIGURABLE per case (`feedback-review-routing-configurable-2026-11-24`, superseded by the 2026-12-05 line
   that routes reviews to pi volker at series end). Nothing in force binds a review to `sonnet`.
2. **"the Claude Agent tool"** as the launch mechanism. The template's own `:398-403` says the review WRAPPER is
   the order path and that `pi-review.sh` "stays available for a pi review that the main or the topic controller
   orders" — i.e. the agent-tool launch is one of three (`pi-review.sh`, `codex-review.sh`,
   `h-claude-review.sh`, all three reachable through `ctl review -H …`). A brief writer reading §9i alone would
   order the one launch that is not the default.
3. **"model `sonnet`"** is a TIER ALIAS. AGC-24/CTL-122/DEC-002 deleted the aliases and pinned `ANTHROPIC_MODEL`
   to a real id because "`sonnet`" no longer names a model that resolves. A brief that still says
   `model sonnet` orders a launch the launcher now REFUSES.

**Why this is a filing and not an edit:** which reviewer a series gets is ROUTING POLICY, which the operator sets
per programme and changed twice in December. Correcting the sentence to a different model would substitute my
judgement for the operator's. What is not policy is the contradiction: §9i must not cite a deleted alias, and it
must not name one launch path while the same file says the wrapper is the order path. **Wanted:** §9i's bullet
should name the LAUNCH VERBS (`ctl review -H pi|codex|claude`) and leave model/account to the brief, or say
explicitly that `h-claude-review.sh` with a pinned id is the Claude path. Close when §9i, `:398-403` and
`CLAUDE.md` name the same launch surface and no section cites a deleted alias (`grep -n 'model .sonnet'` returns
nothing).


## AGC-29 — `ctl job -H opencode` still dispatches, but the operator REMOVED opencode support

**State:** CLOSED 2026-12-15 — `ee8c29933`, judged by
`rgw-20261215T065939-p313440-suite-v1001`: **`SUMMARY: PASS checks=651 reported=651 killed=651
elapsed_seconds=2199`**, zero survivors, `binding = verified`. · **Severity:** medium ·
**Owner:** vbpub-agctl · **Links:** `scripts/controller/ctl:105,160`, `scripts/controller/opencode-impl.sh` → `h-opencode-job.sh`, `scripts/controller/tests/test-ctl.sh`, AGC-21 record §16.2, AGC-14 (closed-as-rejected)

**Fixed 2026-12-15 (`ee8c29933`).** Three changes, each useless without the others: the `job` arm
now `refuse`s naming `pi|codex|claude`, the `harness` row reads `opencode  no  -  -  -  -`, and
**the derivation in `tests/test-ctl.sh` counts only a `run` arm as a dispatch** — a `refuse` arm
is the opposite of one. That third change is the important one: without it the first two would
still agree with each other while contradicting the decision, which is precisely how this
survived. Pinned at both levels (exit 2, the word REMOVED, and an alternative named, so an
unrelated refusal cannot pass on the exit code alone) and counterfactually checked: restoring
`run opencode-impl.sh` with the new row produces
`CAUGHT: opencode job table=- dispatched=yes`. The launcher files stay on disk — the removal is
dated and reversible, and deleting them would erase the record of the decision.

**Problem.** AGC-21 records a binding operator decision: harness tiers are **claude + pi** first
grade, **codex** second grade, and **"opencode support REMOVED for now — `ctl` must refuse it with
a message saying so, not drop it silently"**. Two places still contradict that:

1. **`ctl:105` dispatches it.** `job)` `case $harness in opencode) run opencode-impl.sh "$@"`.
   The symlink `opencode-impl.sh -> h-opencode-job.sh` exists, so the command runs.
2. **`ctl:160` advertises it.** The `harness` table prints
   `opencode  no  -  yes  -  -` — i.e. "job works". Since that table is derived from the
   dispatcher arms by `tests/test-ctl.sh`, **the test passes because the dispatcher is wrong in
   the same direction**: table and code agree, and both disagree with the decision.

Found while closing AGC-14 gap 3 as rejected on the operator's instruction that opencode is not
in our harness list. The `agctl` half is already correct and needs nothing:
`accounts.py:72` declares `HARNESSES = frozenset({"pi", "claude", "codex"})`, so an `opencode`
account is refused at load.

**Wanted.** Make `ctl` refuse `job -H opencode` with a message saying the harness is REMOVED IN
THIS MILESTONE (naming pi/codex/claude as what works), in the same `refuse … 'use: …'` shape the
other arms use, so a caller is told what to do instead of only "no". Remove or keep the
`opencode-impl.sh` symlink deliberately, and say which in the message's own comment. `ctl harness`
then prints the truth for that row, and `tests/test-ctl.sh`'s derivation must be extended so it
pins the REFUSAL — otherwise the next reader "fixes" the table back toward the dispatcher.

**Why not simply delete the launcher:** AGC-21's `ctl:106` `start` arm already refuses opencode
("there is no pane starter for opencode"), so the tool's TWO surfaces disagree about the same
harness today. The fix must make them agree on REMOVED, and the removal decision is the
operator's and dated — deleting files would erase the record of it.

**Close when:** `ctl job -H opencode` exits 2 with a "removed" message, `ctl harness` shows it as
refused for `job`, `tests/test-ctl.sh` fails if either reverts, and no path reaches
`opencode-impl.sh` from `ctl`.

## AGC-30 — the 2026-12-14 holistic review's BLOCKING set: what is fixed, what is not

**State:** CLOSED 2026-15 — all ten BLOCKING findings fixed, each with its measurement **EXCEPT
finding #10's LOCK-SCOPE clause, which this entry OVERCLAIMED as fixed and is still OPEN** (see the
correction immediately below) · **Severity:** high (was: a read-only path that executes shell, two
directory boundaries that do not bind, and a review that reads green before it is adjudicated) ·
**Owner:** vbpub-agctl · **Links:** `agctl/docs/reviews/REVIEW-2026-12-14-holistic.md` (the report),
AGC-4, AGC-21, AGC-23, AGC-55 (the admission finding this overclaim hid)

> **CORRECTION 2026-12-16T11:25Z — "all ten fixed" is FALSE; #10 is fixed in PART.** The closure
> recorded below cites `a507c661c` (OOM attribution) and `2ca453882` (the dead budget guard). Both
> are real, and together they close the review's **OOM-attribution clause**. They do **NOT** close
> the review's other two #10 clauses, and the entry's blanket "all ten … fixed" hid that:
>
> - **The admission lock is still per-HOME, not per-HOST.** The review's words: *"locks under the
>   local `$CONTROLLER_HOME` at line 214. Controllers with different homes do not share that
>   admission lock."* Verified today at `scripts/controller/remote-gate.sh:224` —
>   `lockdir=$CONTROLLER_HOME/remote-gate-locks`, unchanged. Two controllers with different homes
>   still over-admit the same host.
> - **Capacity is still taken from caller-controlled values.** Same file, `:178-182`:
>   `CONTROLLER_REMOTE_SLOTS` and `CONTROLLER_REMOTE_BUDGET_MB` come from the caller's
>   `.env.controller`, with the comment itself admitting they are "the HOST's numbers". A caller can
>   therefore declare a bigger host than exists.
>
> Both are carried forward by **AGC-55** (which also sharpens what the CPU fix must measure). This
> correction exists because a blanket CLOSED is how a live finding stops being worked: I re-derived
> "all ten fixed" from the commit tags rather than from the review's own clause list, and the
> reduction from three clauses to one happened in the prose, not in the code.

**Why this entry exists.** The operator's standing goal is to "act based on" that review, and the
report itself records no tracking: **no file in the tree referenced it**, and the ten BLOCKING
findings were carried only by the A1…A10 tags on commits. Tags are ambiguous estate-wide (the
ASSay and nyxloom trees use the same numbers for different work), so the state of each finding
was not answerable by reading anything. Verified finding by finding on 2026-12-15:

**FIXED, with the commit that fixed it:**
1. `job-check` certifying the wrong lane/project — `a347c4a71` + mutants `9ac70d90f`; the flags
   now bind lane and project dir, and the `<lane>.shardKofN` form belongs to its lane.
2. The estate view resurrecting a PASS the runner refused — `e5ef4b7c2` (A2/CTL-118),
   `0cb7fd6bd` (collect checked the sha binding then wrote a record without it).
3. OpenCode mixing/overwriting run evidence — `1228c48a8` (A3/CTL-37) claims the run name
   before writing its records.
5. `ctl compact` persisting a rejected handover — `2c60d1171` (A5): every element plans before
   it applies, so a STATE refusal leaves HANDOFF byte-identical.
6. The compaction helper reaching a different tmux server — `a05ed786d` (A6, claude half) and
   `2f5f9e3ae` (A6, pi half), each pinned in both directions.
7. Receipts that proved only a launch — `9fc0103b8` (A7, A8): launch, restart and prompt are
   reported as separate receipts.
10. Remote-gate admission / OOM scope — `a507c661c` (A10/CTL-62) attributes OOM to the lane's
   own cgroup; `2ca453882` re-witnesses the anchor rule after dropping a dead guard.

**RESOLVED 2026-15, with the measurement that closed each one (was: NOT FIXED):**
- **#8, directory containment — FIXED BOTH HALVES 2026-15.** `ctl-session-dir.sh`
  (`d98eb513a`) measures containment on the RESOLVED path (`realpath -e`, refusing when it cannot
  resolve), and prints/creates the resolved path; three shapes witnessed — a `..` parent, a symlink
  to an existing outside directory, and a DANGLING symlink, which changed the design because
  `realpath -e` fails on it. `ctl-compact.py` (`43b686ab6`) resolves all six caller-named write
  targets, requires each under the state dir, and refuses two names that resolve to ONE file.
  Measured on the pre-fix tree, `--guidance ../x.txt` wrote 13 bytes OUTSIDE the state dir, and
  `--guidance HANDOFF.md` REPLACED the handover while the run reported the handover's earlier
  write as landed. Resolution is non-strict deliberately (every target may not exist yet, and
  non-strict still follows a dangling symlink). 13 witnesses, one per target.
- **#9, the `eval` on a read-only path — FIXED 2026-15 (`acef1ab51`).** Measured before the fix:
  `A='lit-$HOME'` expanded (quotes re-decided by `eval`); `A=$(echo x; exit 7)` set A=x and
  returned 0; `A=$(echo LEAK >&2; false)` returned 0 and assigned EMPTY (the review said the text
  was echoed twice — it was SWALLOWED instead, which is worse). The loader now: evals ONCE in a
  SUBSHELL with the substitution's status carried by `&&` (a subshell because `${VAR:?}` EXITS
  rather than returning non-zero — the main-shell form killed the loader outright, caught by
  test 5h); keeps a single-quoted value LITERAL; DEFINES the grammar (parameter references and
  `$(...)`/backticks only, everything else refused by name); and reports failures by FILE, LINE
  and KEY only, never repeating the captured diagnostic (it may BE the value). Measured on both
  real host files: 12 parameter references, 0 substitutions, 0 single-quoted values — the
  narrowing costs nothing. 5 new witnesses (9a-9e); 4 flip on HEAD, 9e passes on both by design.
- **#4, the child's `.done` precedes adjudication — FIXED 2026-15 (`8c377f201`).** The review
  OWNER now claims `<run>.review` before the launch and clears it on every way out (an EXIT trap,
  not a list of exits: this wrapper has twenty, and one missed exit would leave a name pending
  forever; measured that bash DOES run an EXIT trap on TERM, so a killed wrapper clears its claim
  while a KILL leaves `orphaned`). All four readers consult the receipt BEFORE `.done` — that
  ordering IS the fix, since the child writes `.done` inside exactly the window the receipt
  covers: `job-status` prints `REVIEW-NOT-ADJUDICATED (pending|orphaned|stale)` instead of
  `FINISHED`, `ctl-status` the same word in its row, `runs.py state()` returns `active`, and
  `job-check` calls it **RED**. Liveness is the recorded pid's kernel start ticks, never a bare
  `kill -0`. Counterfactual: on `HEAD`'s `runs.py` the witness reads `ended` where the fix says
  `active`. **The witness also exposed two defects in the TEST harness itself:** a backgrounded
  owner that `fail` did not kill held the caller's pipe open and HUNG the suite (a hang, not a
  failure — a lane would never have returned), now registered in a cleanup hook; and the
  ctl-status assertion looked for a row only printed for a name with a `.jsonl`, which reads
  identically to the bug it was hunting.

**A FOURTH FINDING FROM THE SAME ROUND, worse than the three above.** `tests/test-ctl-pane.sh`,
written for AGC-19 in `96d9cd1e2`, was **never registered in `run-suite.sh`** — it ran in
NO lane, and its only PASS line came from being run by hand. Fixed in `d98eb513a` (both it
and the new `test-ctl-session-dir.sh` are now in the syntax list AND the dispatch list).
**Generalise it:** a test file that exists is not a test that runs; `run-suite.sh` has an
explicit dispatch list, so a new test needs an entry there or the lane's green says nothing
about it. This is exactly how `ctl-pane.sh`'s inline config defaults reached a lane that
failed on them.

**Order, after 2026-15:** **#8, #9 and #4 are all CLOSED, and AGC-30 has no open BLOCKING item.**
The seven in the "FIXED" list above were fixed earlier. **Every one of the ten is now either
fixed with the commit that fixed it or fixed here with its measurement** -- the tracking entry
exists precisely so that question is answerable by reading one file.

**LANE-VERIFIED 2026-15.** Two suite lanes on v1001, both strong form:
`rgw-20261215T095620-…` on `cf913923d` (`PASS checks=651 reported=651 killed=651`, 2165 s)
and **`rgw-20261215T104600-p1702002-suite-v1001` on `8c377f201` (`PASS checks=651
reported=651 killed=651`, 2228 s)**, both collected. `8c377f201` contains #8's `ctl-compact.py`
half (`43b686ab6`), #9 (`acef1ab51`) and #4, so all three are now certified by a lane — the
first lane passed on a head that predated them, which is exactly why the second was run.

## AGC-31 — the restart decision names a REGISTRY route id and the executor takes a LAUNCHER tuple

**State:** FIXED in `4e697d4c9`, and its CODE is on `origin/main` (ancestry-verified 2026-12-18).
**Measured: no lane was ever bound to that sha** (0 `result.json` across the gate store), so the literal
clause "lane-verified" is still unmet — but its witness is a MEMBER of the `scripts/controller` suite:
`tests/test-ctl-restart-check.sh` is registered in `run-suite.sh:74`/`:150` and carries **two named
`AGC-31` arms**. Certification is therefore the suite's, not a per-sha lane; a lane bound to `4e697d4c9`
would be a RE-MEASUREMENT, not new evidence. · **Severity:** medium (the
safe behaviour was already in force: `--apply` failed closed, so nothing was wrongly restarted) ·
**Owner:** vbpub-agctl · **Links:** `scripts/controller/route-resolve.sh`,
`scripts/controller/ctl-restart-check.sh`, `scripts/controller/route-relaunch.sh`,
`agctl/src/agctl/restart.py`, `agctl/src/agctl/routes.py`, `agctl.toml` routes, AGC-20

**Problem, found while surveying AGC-26 and proven against the real programs.** AGC-20's join
(`ed4a6fde0`) asks `agctl restart-due` for a decision and then calls
`route-relaunch.sh <pane> <role>` **with no route argument**, so an APPLIED restart relaunches
onto whatever `.env.controller` names — measured 2026-12-15: a `restart: DUE onto routeB`
decision produced `RELAUNCH %9 vbpub-main`, i.e. onto the configured default. When the decision
fired because the current account is at 95%, that default is exactly the account the restart
exists to leave.

The two halves do not share a route identity, and that is the whole difficulty:

* `restart-due` names a **registry route id** — `routes.toml`'s `[[route]]` `id`, documented by
  `routes.py` as provider + account + model + effort + harnesses;
* `route-relaunch.sh` takes the **launcher tuple** `--provider/--model/--thinking`, validated
  against pi's own provider/model/effort sets inside `pi-ctl-launch.sh`.

**Already fixed (not this item).** `8f48a480c` made the join read the decided route from
`restart-due --json` (never from prose), refuse when the payload names no route, and **fail
closed with exit 4 on `--apply`**. So the defect cannot fire today. That commit also fixed a
second, independent bug: the `tr`/`while read` candidate split dropped the LAST candidate (no
trailing newline), which could silently remove the only eligible route.

**Wanted.** A resolver — one program that turns a decided registry route id into the launcher
tuple, ROUTE — so `ctl-restart-check.sh --apply` can relaunch onto the route the decision
chose. Design constraints, each with a reason already paid for elsewhere in this kit:
1. Read the tuple from the ROUTE REGISTRY (`agctl routes --json`), never from the prose of
   `restart-due`, and never from `.env.controller` (that file is the DEFAULT, and a default
   used as a destination is the defect AGC-31 exists to correct).
2. Resolve by ID through the same loader (`routes.py`), so a typo is the loader's own
   "unknown route" refusal rather than a launch on a half-right tuple.
3. The resolved effort must pass `agctl preflight`'s LEGALITY test for the target harness
   before a pane is touched; an illegal effort is a refusal, not a launch that dies.
4. `route-relaunch.sh` keeps its signature; the resolver is a separate executable the join
   calls, so both halves stay provable alone (the established AGC-20 shape).
5. A registry route naming a harness whose launcher cannot take the tuple is a refusal naming
   both, not a silent fallback to pi.

**Not this item.** Re-deciding the restart (that stays `restart-due`'s authority); arming the
check automatically (AGC-20's own remaining half); and any change to `routes.toml`'s schema.

---

**LANDED 2026-15 (`4e697d4c9`) — the resolver, and the join that now APPLIES.**

`scripts/controller/route-resolve.sh <route-id>` prints ONE JSON tuple
(`route/provider/model/effort/thinking/account/agent_dir/harness/quit_verb`) and exits 0.
`ctl-restart-check.sh --apply` now resolves the decided id, hands the executor that tuple and
the route's own exit verb, and exits 3. Every constraint above is kept, and each was measured:

1. **Registry only.** The tuple comes from `agctl routes --json --route <id>`; the credential
   SOURCE from `agctl providers --json`. `.env.controller` is never read. A test pins that the
   registry was asked for that exact id.
2. **Resolved by id through the loader**, so an undeclared id is `routes.py`'s own exit-2
   refusal naming the declared ids — the resolver passes it through rather than inventing a
   second opinion.
3. **Legality before a pane.** `agctl preflight` is asked about the TRANSLATED tuple; exit 2
   (illegal) → resolver exit 5; exit 1 (undecided/unreachable) → resolver exit 6. They are
   kept apart on purpose: unreachable is not unsupported.
4. **`route-relaunch.sh` unchanged**; the resolver is a separate executable, so both halves
   are provable alone.
5. **A route this kit cannot execute REFUSES (exit 4), naming both halves.** Two such shapes,
   both measured:

**THE TRANSLATION IS A JOIN ON DECLARED FACTS, not a name rewrite, and the live pi is what
says so (measured 2026-12-15).** One service can be several pi providers (`opendesign_volker`
and `opendesign_github2` share a baseUrl and api), and a subscription account is selected by
`PI_CODING_AGENT_DIR` while its provider token stays the api dialect (`openai-codex`). The rule
the resolver implements:

* **`key_var` account** → token = `<provider id>_<last component of key_var, lowercased>`:
  `OPENDESIGN_API_KEY_VOLKER` → `opendesign_volker` (pi's own `models.json` declares that
  provider entry with `apiKey: "$OPENDESIGN_API_KEY_VOLKER"`, so both sides come from the same
  key variable). The pane's existing `~/.env.ai` load supplies the key.
* **`auth_home` account** → NO PANE LAUNCHER IN THIS KIT TAKES AN AGENT DIRECTORY
  (`pi-ctl-launch.sh` accepts only the two opendesign tokens), so this is the exit-4 refusal
  naming the agent directory and the launcher that cannot take it. **This is the one shape a
  subscription restart still needs: a launcher flag (AGC-32 below).**

**TWO MUTANTS, both KILLED on their named property** (measured): `route-resolve-guess-provider`
(prints `provider: "volker"` — a lowercased variable name, a provider pi does not know) and
`ctl-restart-check-drop-resolved-tuple` (the executor gets no `--provider/--model/--thinking`
and relaunches onto the env default — this defect, exactly). Both tests' subjects are seams
(`ROUTE_RESOLVE_SCRIPT`, `CTL_RESTART_CHECK_SCRIPT`). `shellcheck -x` clean at default severity.

**NOT DONE, and it is the next step:** arming the check (AGC-20's own remainder; the join is
still a one-shot a controller must call), and AGC-32 (the pane launcher's agent-dir flag, which
is what would let a subscription route be applied rather than refused).

## AGC-32 — a subscription route cannot be relaunched into a PANE: no launcher takes an agent directory

**State:** FIXED in `f946c6bdd`, on `origin/main` (ancestry-verified 2026-12-18). One lane IS bound to
that sha (`f946c6bdd`: **1 PASS** of 2 results), so the earlier "NOT yet lane-verified" clause was
STALE. Its arms live in `tests/test-ctl-restart-check.sh` (2) and `tests/test-route-relaunch.sh` (1),
both registered in `run-suite.sh`. · **Severity:** medium · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/route-resolve.sh`, `scripts/controller/pi-ctl-launch.sh`,
`scripts/controller/pi-ctl-pane.sh`, AGC-31, AGC-20, AGC-6

**Found by AGC-31's resolver, and it is the only route shape the resolver must refuse.**
`providers.toml`'s subscription accounts are selected by `auth_home` (`~/.pi-codex-github2`),
and `h-pi-job.sh`'s implementer path launches them by setting `PI_CODING_AGENT_DIR` before
`pi auth check`/launch. But the PANE launcher (`pi-ctl-launch.sh` → `pi-ctl-pane.sh`) takes
only `provider model thinking` and validates the provider against `opendesign_volker|
opendesign_github2` (pi-ctl-launch.sh:158). So a registry route on a subscription account can
be decided, resolved, and legality-checked, and still cannot be APPLIED into a pane.

**Wanted.** `pi-ctl-launch.sh --agent-dir <path>` (and `pi-ctl-pane.sh` accepting it), passed
through as `PI_CODING_AGENT_DIR` to the pane's environment exactly as `h-pi-job.sh:1425-1460`
already does, with the provider token being the api dialect (`openai-codex`). Then
`route-resolve.sh`'s `auth_home` branch becomes a translation instead of a refusal.

**Constraints, each already paid for elsewhere:** the pane validates the provider against a
closed list, so the list must either accept the dialect token or the agent-dir path must be a
SEPARATE selection mode that does not silently widen it; `PI_CTL_BIN`/`PI_CTL_SESSION_DIR` stay
the pane's own; and the session id, lock and prime-file rules are unchanged (a route change is
still a relaunch into the same pane, never a new session namespace).

**Not this item.** Any change to `routes.toml`/`providers.toml`, and the agent dir's own
credential seeding (that is AGC-8's `auth reseed`).

**LANDED 2026-15 (`f946c6bdd`) — THE WHOLE JOIN, in the order a relaunch travels.**

1. **The launcher.** `pi-ctl-launch.sh --agent-dir PATH` puts `PI_CODING_AGENT_DIR` in the PANE's
   environment, which is where `pi` reads it (at process start — the same fact `pi-impl.sh:1464`
   already relies on). The path must be ABSOLUTE or `~/`-rooted: a relative one resolves against
   the pane's inherited cwd, which selects a **DIFFERENT ACCOUNT** rather than failing. An empty
   value is refused AT THE FLAG, because `--agent-dir ''` would read as absent and silently launch
   the API-key dialect this route exists to avoid.
2. **The resolver.** `route-resolve.sh`'s `auth_home` branch is now a TRANSLATION, not a refusal:
   the provider token is the account's declared provider id, and the tuple carries the dir. A
   RELATIVE `auth_home` is still refused (exit 4), with the reason stated as what it actually is.
3. **The executor and the join.** `route-relaunch.sh --agent-dir PATH` forwards it, and
   `ctl-restart-check.sh --apply` hands it over **only when one resolved** — an API-key tuple sends
   no flag at all, since a launcher given a selector on a key route refuses the launch.

**THREE HARNESS DEFECTS found while making the mutants mean something**, each a "kill that proves
nothing" from a different direction — and the third was in the MUTANT itself:

* `test-pi-ctl.sh` **hard-coded the launcher**, so a mutant was judged on the REAL file and
  "survived" whatever it did. It is now the `PI_CTL_LAUNCH_SCRIPT` seam.
* `pi-ctl-launch.sh` derived `REPO_ROOT` from its own path with **no seam**, so a STAGED mutant
  died at `git -C … rev-parse` ("not a git repository", rc 128) — before reaching its property.
  `PI_CTL_REPO_ROOT` is that seam (same class as `KEEPALIVE_PROC`: it decides WHERE a program
  looks, never WHAT it launches), and the TEST must also pass it explicitly, because `env -i`
  starts empty and an inherited value never reaches the mutant.
* `route-relaunch-drops-agent-dir` was anchored on the **`--agent-dir=` form and SURVIVED**: every
  caller in this kit sends the SPACE form, so the test passed through an arm that had never been
  mutated. **A mutant must be anchored on the spelling PRODUCTION uses.**

**Witnesses:** the tuple carries the dir and preflight is asked about IT rather than the api-key
default; an API-key route sends no `--agent-dir`; a subscription restart hands the executor
`--provider openai-codex --model gpt-6-luna --thinking xhigh --agent-dir …`; the launcher puts the
selector in the pane env and invents none when it was not given; a relative dir refuses. Four
mutants, each killed on its NAMED property.

**WHAT IS STILL NOT PROVEN:** nothing has LAUNCHED a real subscription pane from a resolved
route — the witnesses are a fake tmux, a fake launcher and a fixture registry. That belongs to the
first live applied restart onto an `auth_home` route.

## AGC-33 — a job's prompt hard-codes ONE trailer, so every run signs itself as DeepSeek whatever route it launched on

**State:** CLOSED 2026-12-17 — `ef33bf0be` is ON `origin/main` (verified by ancestry) and its lane
**PASSED** (`rgw-20261217T202751-p2649841-suite-v1001`, exit 0, `run-gate.commit=ef33bf0be118b`,
binding verified, 21:28:02Z). **Wants 1 and 2 are DONE** (the prose names the route, with the table
and the fail-closed mapping). **Wants 3 and 4 moved to AGC-53** — measured on main: `job-check.sh`
still takes `route` as a REQUIRED positional (`:34`) and its case at `:96-121` has no
`openai-codex-*` arm, so a subscription route still cannot be audited without being told its route
by hand. Originally measured 2026-12-15.
**Severity:** medium · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/implementer-prompt-rules.md:7`, `scripts/controller/h-pi-job.sh:1477`, `lib.sh` `review_trailer` (`:1047`),
`job-check.sh:99-115`, `tests/test-codex-parity.sh:68`

**FIXED 2026-12-17 (`ef33bf0be`) — the INSTRUCTION was the defect, not the mapping.** The prose in
`implementer-prompt-rules.md` handed every agent ONE fenced DeepSeek literal with the other routes
merely parenthetical, so a `openai-codex-github2` run signed three commits as `gpt-6-luna` and
`job-check.sh` scored them `NO/WRONG TRAILER` — while `lib.sh` `review_trailer` had mapped the route
correctly all along. The rule now names **the route THIS run was launched with**, carries a mapping
TABLE (github2/volker→deepseek, `…-luna…`→gpt-6-luna, `…-sol…`→gpt-6-sol, Claude route→Claude Code)
and says "**Do not assume the DeepSeek row.**" Witness in `test-codex-parity.sh` asserts the route is
named, the literal default is forbidden, every `lib.sh` route appears, and the OLD defect is asserted
in its own words; the counterfactual fails on the old text. 89-file shellcheck precheck rc=0.

**Problem (measured, not inferred).** A job launched on **`openai-codex-github2`** (`.route` says so) committed three
times carrying `Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>`, and `job-check.sh` scored them
**`NO/WRONG TRAILER`** against the route actually used. The cause is not the mapping: `review_trailer` in
`lib.sh:1047` and `job-check.sh:99-115` both map `deepseek|…-github2|…` correctly. The cause is that the
prose the agent is TOLD to obey is a **fixed literal**:

```
implementer-prompt-rules.md:7
Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>
```

`h-pi-job.sh:1477` reads that file and appends it **verbatim to every implementer prompt** (`(Codex
gpt-6-luna …)` appears only as an aside on the next line). So the agent follows instructions and signs as
DeepSeek; the wrapper then verifies against a mapping that already knew the right answer. The instruction
and the verification disagree, and the instruction wins because the agent reads it.

**Why `job-check` did not catch it before merge:** it reports against the mode the CALLER passes. A caller
who passes `luna` (the model variable's value) gets `trailers OK`; a caller who passes `deepseek-pi-github2`
(the route) gets three `NO/WRONG TRAILER` lines on the same commits. Measured both ways on the same run
`agc16-pressure-r2-20261215`. So the check is only as honest as the mode argument, and nothing derives that
argument from the route record the wrapper already writes.

**Wanted.**
1. The trailer line in the appended rules must be **rendered for the route**, not fixed. The wrapper already
   resolves the route and already writes `<run>.route`; render `review_trailer "$route_shape"` into the
   paragraph before appending, and refuse the launch if the route has no mapping (fail closed, never a guess).
2. The same for `implementer-yield-block.md` and `review-prompt-rules.md` if they carry a trailer sentence.
3. `job-check.sh` should default its mode to **the run's own `.route`** record rather than requiring the
   caller to supply it, so "correct work, wrong trailer" cannot be reconciled by passing the friendlier
   argument.
4. A witness: launch a job on a NON-default route with a fixture and assert the prompt text carries that
   route's trailer and NOT the DeepSeek one. `test-codex-parity.sh:68` asserts only the first 80 characters
   of the rule file, which is why a wrong line 7 was never exercised.

**Not a defect in any implementer's work:** the three commits' content is correct; only the provenance line
is wrong. Correct the trailers at cherry-pick time until this is fixed.

## AGC-34 — `resume-read.sh` gates project roles on a hard-coded TOPICS list, so a new controller cannot exist until someone edits the script

**State:** **CLOSED — VERIFIED IN THE CODE 2026-12-17, all four wants, not assumed from this heading.
`TOPICS` is GONE (`grep -c TOPICS` on `origin/main:scripts/controller/resume-read.sh` = **0**), it went
with AGC-34/35's `ae53b8398`/`1dbb1a8ad`.** Measured 2026-12-15 (operator-reported) · **Severity:** high ·
**Owner:** vbpub-agctl · **Links:** `scripts/controller/resume-read.sh` (`project_role`,
`role_names`, `usage`), `PI_CTL_NAME` / `CTX_ROLE`, AGENTS.md "product, not a script tree"

**THE FOUR WANTS, each measured on `origin/main` rather than read from the code's shape:**
1. The literal is deleted (count 0, above).
2. `main` is no longer an exclusion from a list, because there IS no list; `read_main` still differs in
   CONTENT, which is what the entry asked for.
3. The usage line DERIVES its roles — `usage()` calls `role_names "$state"`, so `--help` cannot advertise
   a set the program does not enforce.
4. **The positivity the entry said was still missing now PASSES:** on a fixture, a never-before-seen
   `fresh-role` with ONLY a `STATE.md` resolves `rc=0`; deleting that file returns `rc=2`. Both halves
   measured just now, which is the "a new role WORKS with only a STATE.md" case item 4 asked for.
**The lesson this entry is an example of:** its heading said `open` for two days after the code was fixed,
and so did AGC-35's and AGC-38's. **A heading saying `open` is not evidence — measure ancestry, not prose.**

**Operator, 2026-12-15, verbatim:** *"its topic isn't in the hard-coded list (platform core assay hostobs edge
rollback cmru) hard coded list wtf??? we develop a generic solution/product! even having `main` controller is
optional or reframed `main` is just another controller with special role (coordinate, merge, ...) if we chose it
to be there. the user needs to be able to start a new controller like i tried to with `wp-aio` which i *would*
tell in the prompt later what the new project is about and where to create proejct dir and files (indepenedatn
of the state/decision/plan/... keeping what our framework is for)."*

**Problem (measured).** `resume-read.sh` has TWO role-path decisions that disagree with each other:

1. `TOPICS="platform core assay hostobs edge rollback cmru"` (line 60) — a **hard-coded literal list**, used
   ONLY as the gate at line 333 (`for topic in $TOPICS; do if role == topic; read_topic; exit; done`). That path
   exists to print extra registered-topic slices.
2. `project_role()` (line 314) is already GENERIC: it derives the role from `PI_CTL_NAME` (`vbpub-X` -> `X`) or
   from the role being the directory name, and it accepts the role iff `.controller-state/<role>/STATE.md` exists.
   `read_topic` is then called for the derived role at line 337.

So a new controller is NOT actually blocked by `TOPICS`: `project_role` handles `wp-aio` today, as long as
`.controller-state/wp-aio/STATE.md` exists. **The hard-coded list is dead weight that only decides which slice
VARIANT is printed, and its name invites every reader (and this controller, repeatedly) to conclude a new
project needs a list edit.** Measured: with `.controller-state/wp-aio/STATE.md` present, `resume-read.sh wp-aio`
resolves through `project_role`, not through `TOPICS`. The defect is twofold and concrete:

- **Truth defect:** the list's presence says "these are the controllers", which is false: `main` is absent from
  it (correctly, it has its own path), and a new project is absent by design.
- **Maintenance defect:** any consumer that wants the registered list (the compaction prompt, a console verb,
  an operator help page) will reach for `TOPICS` and silently miss a project that exists on disk.

**Wanted (§10 product framing — the list becomes a derivation, never a literal).**
1. Delete `TOPICS` as a literal. Enumerate project roles the same way `project_role()` already decides them:
   a role is registered iff `.controller-state/<role>/STATE.md` exists (plus the session-dir override
   `session_dir()` already honours). The list is then whatever is on disk, and the set of controllers is
   whatever the operator has started — no edit to add one.
2. `main` is reframed as ONE role among the roles with a distinguished FUNCTION (coordinate/merge), not a
   privileged branch. `read_main` stays (its slice content genuinely differs) but its SELECTION must not be
   special-cased as "the only role that isn't in TOPICS": a role with a `PROGRAM-*/PRIME-<role>.md` and a
   HANDOFF block is a coordinator role, derivable like the rest.
3. The usage text (line 104, `usage: ${0##*/} <main|${TOPICS// /|}>`) must DERIVE its role list from disk
   (or from the same predicate) rather than interpolating a literal, so `--help` never advertises a set the
   program does not enforce.
4. A witness: create a fresh `.controller-state/<newrole>/STATE.md` in a fixture, assert `resume-read.sh
   <newrole>` resolves through the DERIVED path and prints its STATE slice; delete it and assert the refusal.
   `test-resume-read.sh` already has the `nostate` case for the refusal half (fixed `68c395a4e`); the half
   still missing is the "a never-before-seen role WORKS with only a STATE.md" positivity.

**Why this is filed rather than fixed here:** it is a product-shape change to the role model, and the operator
directed all such work into a worktree. See AGC-35 (the `controller new` verb that makes starting one a
command, not a recipe) and AGC-36 (`PI_CTL_NAME` and the names the operator asked to reflect on).

## AGC-35 — starting a new controller is a RECIPE with three undocumented prerequisites, not a verb

**State:** **RECOVERED IN CODE — `ctl new` EXISTS and implements items 1-6; VERIFIED 2026-12-17.
The ONE remaining gap is the ACCOUNT GATE, and it is an environment/probe limitation, not a missing
verb.** Measured 2026-12-15 by the operator hitting all three live · **Severity:** high ·
**Owner:** vbpub-agctl · **Links:** `T6` (AGC-21 §14.2), `ctl start -H claude`, `claude-window.sh`,
`resume-read.sh`, `scripts/controller/hooks/ctx-hooks.py`, AGC-22, AGC-34, AGC-59

**THE HEADING SAYS `open` AND THE HEADING IS WRONG (same lesson as AGC-38).** `scripts/controller/ctl
new` implements every numbered item: (1) it refuses a project already on disk; (2) it writes STATE.md
from a PACKAGED template, `agctl/src/agctl/templates/controller-state.md` (verified to exist and to
carry the `{{PROJECT}}` marker the code requires); (3) it says in as many words what PRIME a project
role reads; (4) it resolves accounts fail-closed and NAMES each label's live status; (5) it prints
one copy-pasteable launch line. Arrived via `ae53b8398` (AGC-34/35) and `6f187a4cc` (AGC-59/CTL-127).

**THE COMPLETED LOOP WAS WITNESSED, which is what item 6 actually asks for.** On a fixture tree,
the shipped template rendered and written, `resume-read.sh probe-role` then exits **0** and prints
the skeleton under its own header. That is the loop, not a file write.

**THE ONE REAL GAP: `ctl new` cannot complete in this devcontainer, and the refusal is CORRECT.**
```
ctl new: --account is required; current Claude account status: anthropic:subscription login: unknown;
opendesign:github2 login: unknown; opendesign:volker login: unknown.
Only a label with login: logged in may be launched.
```
and naming a real account does not help:
```
ctl new: account 'opendesign:github2' login: unknown; refusing to launch an account whose live login
is not confirmed (no live identity probe exists for this Open Design gateway account).
```
The code says why itself: **there is no live identity probe for the Open Design gateway accounts**,
so every Claude label is permanently `unknown` and the verb is permanently closed here. **The verb
therefore cannot be exercised end-to-end on this host — but that is the ACCOUNT probe's absence, not
AGC-35's.** Do NOT "fix" this by defaulting to an account: the fail-closed gate is the item 4 fix.
The thing that is missing is a login probe for the `opendesign:` accounts.

**Problem (measured, all three at once).** The operator attempted `role wp-aio` and the published recipe
failed in three independent ways, each discoverable only by failing:

- (a) **`-H` must precede the verb.** `ctl start -H claude --new --name …` forwarded `start` as a *pi* role and
  printed `pi-ctl-launch.sh` usage. Fixed in the wrapper's own usage text since, but the recipe as given did not
  say it.
- (b) **`--account` defaults to `anthropic:subscription`, which has no login here.** The pane launched, read
  `Not logged in · run /login`, and a 30 s readiness timeout hid the cause. `claude-window.sh` now greps for that
  string and names it (fixed `68c395a4e`), but a caller still has to know which account labels ARE logged in.
- (c) **`resume-read.sh <project>` refuses until `.controller-state/<project>/STATE.md` exists** — and nothing
  told the operator that writing that file is the whole prerequisite, or (worse) what a STATE.md skeleton
  should CONTAIN. `usage()` now names the file (fixed `68c395a4e`), but the operator's follow-up is explicit:
  *"your previous instruction said [STATE.md/PRIME.md recipe] but i have no idea what to put in it!"*

**Wanted — one verb, `agctl controller new <project>` (or `ctl new`), that does all of it and prints the launch
line.** It must, in ONE call (the same atomic shape as `ctl compact`, so it cannot half-exist):
1. Refuse a role that already exists on disk, naming the existing STATE.md (no silent overwrite).
2. Write `.controller-state/<project>/STATE.md` from a TEMPLATE the product ships (not prose in a doc): a
   skeleton with the sections a state file is actually read by (`resume-read.sh` caps, block numbering, what
   the controller is FOR, its scope, its first boundary). Prompt the caller for nothing it cannot infer.
3. Write the `PRIME-<role>.md` if the role is a coordinator, or say in as many words that a project role reads
   `<project>/PRIME.md` when present (the existing fallback) and that it can be added later.
4. Dry-run/fail-closed account resolution: name the account labels that are LOGGED IN right now
   (`account-home.py`-backed, which already lists them) rather than shipping a default with no login.
5. Print the EXACT launch line, with `-H` before the verb and a resolved account: one copy-pasteable command,
   never a recipe with placeholders.
6. A witness that runs the verb on a fixture tree and asserts `resume-read.sh <project>` then works — the
   completed loop, not the individual file writes.

**Why it matters beyond convenience:** every operator error in this session was a *missing verb* impersonating
a documentation gap. The estate's own doctrine (AGC-21 §14.2: "atomic verbs, one call each, fail loudly,
idempotent-or-refuse") already specifies this shape; the controller-start path is the one entry point that
never got it.

## AGC-36 — `PI_CTL_NAME` and its family are misnamed for a cross-harness contract, and a Claude pane cannot derive its role at all

**State:** **BOTH READER AND LAUNCHER FIXED 2026-12-17. The reader (`resume-read.sh` honours
`CTX_ROLE`) is `822d7af56` -> `25e8cb370`, GATING; the launcher (`--name vbpub-<role>` carries
the role) is `c07a3359d`, GATING. Item 3's family mapping table is NOTED below. The aliases'
RETIREMENT releases and a codex starter remain open.** Measured 2026-12-15
(operator-reported) · **Severity:** medium · **Owner:** vbpub-agctl · **Links:**
`pi-ctl-pane.sh:48,134`, `h-pi-pane.sh:134`, `claude-window.sh`, `resume-read.sh`,
`ctx-hooks.py` `resolve_plan_role`, `lib.sh` `agent_role`, `CTX_HOOK_ROLE` / `AGENT_ROLE` /
`PI_RUN_MODE`, `PI_SESSION_DIR` / `CTL_SESSION_DIR` / `RESUME_SESSION_DIR`

**WHAT THE MEASUREMENT ACTUALLY SHOWED, and it is narrower than this entry first said.**
`claude-window.sh` DOES carry a cross-harness role — it re-exports `CTX_ROLE` into the pane
at `:141` — but it only does so when the CALLER already has `CTX_ROLE` set, so a controller
launched as `claude-window.sh --name vbpub-wp-aio` still carries nothing. The defect that
made the operator's report true was in the READER: `resume-read.sh` consulted `PI_CTL_NAME`
only. Measured on the carrier alone:

```
CTX_ROLE=vbpub-wp-aio  PI_CTL_NAME unset  ->  rc=2   (refused; told to create a dir that will never exist)
PI_CTL_NAME=vbpub-wp-aio                  ->  rc=0
```

The hook side was ALREADY correct and read `CTX_ROLE` FIRST (`ctx-hooks.py`
`resolve_plan_role`: `for source in ("CTX_ROLE", "PI_CTL_NAME")`). `resume-read.sh` was the
single pi-only reader left, in an estate where a role is cross-harness. **The fix is one
carrier function, `ctl_role_name()`, used by both `project_role` and `role_names`, so the
concept has ONE unprefixed spelling and `PI_CTL_NAME` is read as its documented alias.**

**A latent second defect found beside it:** `role_names()` assigned `name` without declaring
it `local`, so it leaked into every function called afterwards as a global. Declared in the
fix. This is the third bash-scoping bug this controller has hit (see AGC-41's
`local a=$1 b=$2 c=$a/$b`), so it is worth a habit: **declare every function-local first.**

**The family mapping (item 3), as measured — counts are references under `scripts/controller/`:**

| concept | name | aliases / legacy spellings | refs |
|---|---|---|---|
| the role a PANE was launched under | `CTX_ROLE` | `PI_CTL_NAME` (pi-era spelling) | 65 / — |
| the role a HOOK/JOB runs as | `AGENT_ROLE` | `PI_RUN_MODE`, `CODEX_RUN_MODE`, `CLAUDE_JOB_ROLE` | 73 |
| whether the hook may act as a controller | `CTX_HOOK_ROLE` | — | 32 |
| a role's own session directory | `CTL_SESSION_DIR` | `PI_SESSION_DIR`, `RESUME_SESSION_DIR` | 19 / 25 / 2 |

`AGENT_ROLE`'s alias discipline (read the legacy name, and a launcher that finds both and
disagrees REFUSES rather than guessing) is the model; `CTX_ROLE` now follows it.
**Retirement releases are deliberately NOT set here** — naming a release that nothing tracks
is the way an alias becomes permanent, and this entry's own history is a lesson in claiming a
state it had not measured.

**STILL OPEN, and each is a mechanism rather than a rename:**
1. ~~`claude-window.sh --name vbpub-<role>` should SET `CTX_ROLE`~~ — **DONE 2026-12-17
   (`c07a3359d`, branch `agc36-name-role-20261217`, GATING).** `ctl new` pairs `--name
   vbpub-<project>` WITH `CTX_ROLE=<project>`, so its own path always worked; the operator typing
   that name BY HAND got a window title and no role. The launcher now derives the role from that
   ONE documented shape, with three witnesses that keep it narrow: POSITIVE (the name derives),
   NEGATIVE (**a plain window name derives NOTHING**, so no arbitrary name can silently claim to be
   a project controller — the AGC-41 layer-2 misdirection arriving by another door), and
   PRECEDENCE (an explicit `CTX_ROLE` always WINS over the name, so a launcher that already
   decided is never overridden). Counterfactual: with only the launcher reverted the test fails
   printing the old launch command with no `CTX_ROLE` in it at all.
2. A codex pane starter carrying the same contract (none was measured).
3. The aliases' retirement, per the discipline above.
4. The witness item 4 asks for — a claude-window FIXTURE asserting the export — was not
   built: `claude-window.sh` creates a real tmux window and needs a live harness, so the
   carrier contract was witnessed directly instead (positive, alias-negative, and a
   no-STATE.md negative), which is the same contract one layer in from the launcher.

**Operator, 2026-12-15, verbatim:** *"`PI_CTL_NAME consider the name - why is PI in it? reflect on all variable
names!`"* and *"`claude-window.sh` does not export the role into the pane, so a Claude project controller
cannot derive its role."*

**Problem (measured).**
1. **`PI_CTL_NAME` is pi-only in its SPELLING but cross-harness in its CONTRACT.** It is exported by
   `pi-ctl-pane.sh:134` and `h-pi-pane.sh:134`, consumed by `resume-read.sh:316` (`project_role`) to decide
   whether the current pane IS `vbpub-<project>`, and `pi-ctl-pane.sh:48` enforces it as the pane-identity
   check. Nothing about it is pi-specific: it is the PANE's role name, and AGC-10 already established that a
   role is cross-harness (`AGENT_ROLE`). So the "PI" prefix actively misleads — it says "do not look for this
   on claude or codex" while the code depends on it being harness-neutral.
2. **`claude-window.sh` exports NO role at all**, so a Claude project controller launched with
   `--name vbpub-wp-aio` cannot derive its role: `resume-read.sh` finds `PI_CTL_NAME` unset, falls to
   `project_role`'s directory-name branch (which works only if the pane's cwd happens to *be* the state dir
   name), and otherwise refuses. This is the concrete break the operator hit.

**Wanted.**
1. **Rename `PI_CTL_NAME` -> `CTL_ROLE_NAME`** (the harness-neutral concept: the name a pane was launched
   under), with `PI_CTL_NAME` kept as a one-release alias read by `resume-read.sh`/`pi-ctl-pane.sh` — the
   SAME alias discipline `AGENT_ROLE` already uses for `PI_RUN_MODE`/`CODEX_RUN_MODE`/`CLAUDE_JOB_ROLE`
   (a launcher that reads its alias and finds `CTL_ROLE_NAME` disagrees REFUSES rather than guessing).
2. **`claude-window.sh` exports `CTL_ROLE_NAME` into the pane** (alongside whatever it already exports), so a
   Claude controller is derivable exactly as a pi one is. Same for any codex pane starter.
3. **Reflect on the whole family in ONE pass, not a piecemeal rename.** The names to reconcile are, at least:
   `CTL_ROLE_NAME` (new) · `AGENT_ROLE` (already cross-harness — good) · `CTX_HOOK_ROLE` · `PI_RUN_MODE`
   (alias of `AGENT_ROLE`) · `PI_SESSION_DIR` / `CTL_SESSION_DIR` / `RESUME_SESSION_DIR` (three spellings of
   one lookup, `session_dir()`) · `PI_CTL_NAME`. The criterion is ONE concept -> ONE unprefixed name, with a
   prefixed spelling allowed ONLY as a documented legacy alias. Write the mapping down in the decision record
   (one table: concept, name, aliases, retirement release) so the rename is auditable and the aliases are
   actually retired later.
4. A witness: launch a claude-window fixture and assert `CTL_ROLE_NAME` is exported into it and
   `resume-read.sh <project>` resolves from it — the same assertion for the pi path, so both harnesses are
   pinned to one contract.

## AGC-37 — `ctl compact` is atomic INSIDE the tool but its inputs are written by N tool calls, so auto-compaction can fire before the handoff exists

**State:** CLOSED 2026-12-17 — all four parts verified on the tree, by measurement, not from the
heading. Measured 2026-12-15 (operator-reported; this controller's own procedure) ·
**Severity:** high (was) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/ctl-compact.py`
(`--spec`), `agctl/src/agctl/skills/controller-handover/SKILL.md`, `scripts/controller/hooks/ctx-hooks.py`
(`launch_ok`, the pressure note), AGC-21 §16.1, record §16.1

**CLOSED-BY (each measured 2026-12-17 on `origin/main`):** (1) the pressure note NAMES the verb —
`grep -c 'ctl compact --spec' hooks/ctx-hooks.py` = 5, and the note says the separate writes are
the defect AGC-37 closed, with `compact-resume.sh` named only as the FALLBACK; (2) the forced-yield
deny LETS THE VERB THROUGH — `COMPACT_VERB_NAMES = ("ctl", "ctl-compact.py")` (hooks:1389), with the
old `RESUME_SCRIPT_NAMES` left intact because it names the helper; (3) the shipped SKILL teaches
`ctl compact --spec` as the ONLY form (`grep -c` = 2, §3a: "This is the ONLY form to use"); (4) the
four-part fixture asserts the informative/urge/force texts all carry `ctl compact --pane` and
`--spec -` (`test-ctx-hooks.sh:462-475`). The verb itself plans all elements before the first byte
(5 `write=False` sites) and this session's own two compactions used the ONE `--spec` call
(receipt `agctl-compact/1`, rc=0, `block_bytes` 2872 of 3000).

**Operator, 2026-12-15, verbatim:** *"we aimed for atomic compaction, yet i noticed you used several tool calls
to write state, guidance, ... independantly before compaction itself. so this does not work - with tight
context auto-compcation could (and has) hit in between. cant you write update all files needed in a single
call? or rework our `agctl` call to recieve the change/diff so it can do the actual edit in a robust way?"*

**Problem (measured in this session).** §16.1's claim is that self-compaction is ONE operation. The TOOL half
is: `ctl-compact.py` plans every element, decides every refusal before the first byte, then applies with
temp+`os.replace`, then launches the helper. That part is genuinely atomic. The **caller half is not**, and
§16.1 does not own it:

```
1. Write  /tmp/handover-block.md     <- tool call
2. Write  /tmp/guidance.txt          <- tool call
3. Write  /tmp/resume-prompt.txt     <- tool call
4. Write  /tmp/state-section.md      <- tool call
5. Bash   ctl compact --handover-block … --guidance-text … --prompt-text … --state-text …
```

Four of those five calls are the agent AUTHORING text. Auto-compaction can fire between any two of them, and
the outcome it produces is the WORST one: the session is compacted with **no handover block, no guidance and
no resume prompt**, because the payload never reached the tool. Before `ctl compact` existed an agent did the
same thing by hand and at least knew it was unsafe; the atomic verb made it LOOK safe while leaving the
exposure intact. The operator is right that this is the same defect one level up.

**Wanted.**
1. **ONE input, ONE call.** `ctl compact` grows `--spec <path|->` taking a SINGLE payload document that
   carries all four texts plus the pane/state-dir/names, readable from **stdin**. The whole sequence then
   becomes ONE Bash call:
   `ctl compact --spec - <<'SPEC' … SPEC`. That is atomic with respect to auto-compaction, which no
   multi-call sequence can be.
2. **A format an agent can author without escaping bugs.** Prefer a section-delimited text format over JSON
   — four markers (`=== HANDOVER ===` / `=== GUIDANCE ===` / `=== PROMPT ===` / `=== STATE ===`) with the
   remainder verbatim. Multi-line markdown full of quotes and backslashes is exactly what JSON escaping gets
   wrong, and a mis-escaped handover is a corrupted handover. (If JSON is kept, it must be validated as a
   whole BEFORE any write, which the tool already does for its individual texts.)
3. **Fail closed on ambiguity.** A `--spec` mixed with any of the four individual flags is a REFUSAL (exit 2),
   never a merge: two authorities for one element is the CTL-126 duplication hazard.
4. **The refusal vocabulary moves to the spec.** Every content check the tool already runs (empty guidance,
   empty prompt, empty section, block numbering, caps) must run against the spec's sections identically — the
   spec is an input format, not a second implementation.
5. **Fix the DOCUMENTED procedure, not just the tool.** `controller-handover` SKILL.md and the compaction
   guidance must teach the ONE-call form as the ONLY form; the four-file sequence is how the exposure gets
   reintroduced even after the spec exists. This is the same defect shape AGC-25's note already caught for
   §3a ("a skill that teaches the hand-assembled path is how the atomic verb stays unused").
6. A witness: a fixture spec with all four sections drives the full `compact()` path and asserts every element
   landed; and a fixture with a missing section is REFUSED before any file is written (no partial run).

**Considered and NOT recommended:** taking a "diff/append instruction" and having the tool perform the edit
(the operator's second option). It is strictly more machinery for the same guarantee, and it moves AUTHORING
into a program that cannot know the successor's context. The single-payload form gets the same atomicity and
keeps the authoring where the knowledge is. Revisit only if a caller appears that cannot emit one payload.

**Separate, small, and mine:** until this lands, the controller's OWN procedure is four writes then a
compact. It must be treated as unsafe whenever the window is tight. The interim rule is: write the payload in
ONE call by OTHER means (e.g. one Write of a spec file followed immediately by one Bash call) — two calls is
still exposed, so on a tight window, compact EARLY (the tool's whole purpose), never "just after this one write".

## AGC-38 — the pi review RECEIPT path collides with the review MATERIAL directory, so the AGC-30 #4 pending claim never happens

**State:** **ITEMS 1, 2 AND 3 ARE DONE (verified in the code 2026-12-17, not assumed from the
heading); the ONE remaining item is the documented forgery limit its own r3 note names, which needs
a different MECHANISM, not a code fix here.** Measured 2026-12-15 live · **Severity:** high ·
**Owner:** vbpub-agctl · **Links:** `pi-review.sh` (`REVIEW_MATERIAL_DIR`), `h-pi-review.sh` (same),
`lib.sh` (`review_receipt_path`, `review_receipt_pending`, `review_receipt_owned_by_parent`),
AGC-30 #4

**RE-VERIFIED 2026-12-17, because a ticket heading saying `open` is not evidence.** The collision is
GONE: the material directory is `<run>.review-d/` (`pi-review.sh:225` `review_material_path`, and
`:40` says so in prose), so it no longer shares a name with the `<run>.review` receipt FILE — item 1.
The claim is FAIL-CLOSED: `:530` is `if ! review_receipt_pending …; then printf 'cannot claim the
review receipt %s; nothing was launched'; exit 2; fi`, so a wrapper that cannot claim a receipt
REFUSES rather than launching unclaimed — item 2, and the exact defect the entry was filed for.
Item 3's witness exists twice over: `tests/test-pi-review.sh:1230` asserts the two paths COEXIST
(`material=directory receipt=file state=STATE=PENDING`), and `:1236`'s
`check_a_failed_claim_refuses_the_launch` puts a DIRECTORY at the receipt path and asserts exit 2,
the naming message, and that no child run records or material were left behind.
**What is NOT done, and is deliberately not attempted here:** the r3 note's `dirname(BASH_SOURCE[0])`
forgery. It is a real limit, but it is not closable by a stricter check — the forger IS the child's
own parent, so it needs a private non-relocatable assertion (a signed token or an inherited fd).
That is a mechanism change with its own design, not a drive-by in a doc pass.

**2026-12-16 (r3 review, fixes `a42f78ba6`):** two further defects were found and FIXED, and one is
DELIBERATELY LEFT as a documented limit.
- BLOCKING, fixed: `prepare_review_material` wrote THROUGH a child symlink inside an accepted
  `.review-d/`; a planted `commits.txt` link had the render truncate a file outside the runs
  directory. A non-empty pre-existing material directory is now refused.
- PARTIAL, fixed: `job-status.sh`, `ctl-status.sh` and `job-check.sh` classified `.review` alone, so
  a dangling `.review-d` read `FINISHED EXIT=0 OUTCOME=SUCCESS` while agctl read
  `material=anomaly`. All three now classify both spellings.
- **Known limit, not fixed: `review_receipt_owned_by_parent` (below) derives the trusted wrapper
  path from `dirname(BASH_SOURCE[0])`, so a caller who copies `lib.sh` beside a fake
  `h-pi-review.sh` passes it.** This is not closed by a helper: the forger IS the child's own
  parent, so no check running INSIDE the child can distinguish a genuine ancestor from a forged
  one. Closing it needs the launcher to hand the child a private, non-relocatable assertion (a
  signed token or an fd inherited from the launch), which is a different mechanism, not a stricter
  test. Documented here so the next reader does not re-file it as new.

**Problem (measured).** Two different things want the SAME path `$CONTROLLER_RUNS_DIR/<name>.review`:

- `pi-review.sh:226` — `REVIEW_MATERIAL_DIR=$CONTROLLER_RUNS_DIR/$name.review`, which `prepare_review_material`
  creates as a **directory** holding `base.txt prompts diff.txt commits.txt files.txt status.txt`.
- `lib.sh:1466` — `review_receipt_path` returns `$runs_dir/<name>.review`, and `review_receipt_pending`
  writes it as a **file** (`printf 'STATE=PENDING…' > "$path"`).

Measured live on `agc16-series-review-20261215` (this session's own AGC-16 review):

```
/workspaces/vbpub/scripts/controller/lib.sh: line 1484: …/agc16-series-review-20261215.review: Is a directory
```

The write fails, **nothing checks the return code** (`set -uo pipefail`, no `-e`, and line 515 does not test
`$?`), so the wrapper launches the review with **no PENDING receipt on disk**. The consequences are exactly
the window AGC-30 #4 was installed to close: a reader polling while the reviewer runs sees "no receipt" and
cannot tell un-adjudicated from never-started, and the EXIT trap's `review_receipt_clear` (`rm -f` on a
directory) fails the same silent way. **AGC-30 #4 is void for every pi review**, and this is a defect that
makes a safety mechanism report success while doing nothing — the failure class this estate treats as worst.

**Wanted.**
1. **Two distinct paths, and the file's name must not be a suffix the directory already owns.** `runs.py`'s
   scanner keys run names on a set of EXTENSIONS, which is why the receipt is one suffix and not two
   (`lib.sh:1479-1482` says so explicitly) — so the collision cannot be fixed by picking another extension
   blindly. Decide it against the scanner: either move the MATERIAL directory to a name the scanner does not
   claim (e.g. `<name>.review-d/`) and keep `<name>.review` as the file, or move the receipt and teach the
   scanner one more key. Whichever is chosen, `runs.py`'s extension set and both writers move TOGETHER.
2. **`review_receipt_pending` must be fail-closed at its call site.** A wrapper that cannot claim the receipt
   must REFUSE to launch (exit 2 naming the path and the OS error), not launch silently unclaimed. The whole
   point of the receipt is that its ABSENCE is meaningful; a wrapper that proceeds without one corrupts that
   meaning.
3. A witness that would have caught it: create the material directory FIRST, then call
   `review_receipt_pending`, and assert the wrapper refuses (or that the path is distinct and the receipt
   is written). The existing tests never had both artefacts at one run name, which is why "Is a directory"
   was never seen.

## AGC-39 — compaction guidance is a redundant 12 KB typed into the prompt, while the hook and the readback already re-prime the session

**State:** CLOSED 2026-12-17 — all three wants verified on the tree, by measurement. Measured
2026-12-15 (operator-reported) · **Severity:** medium (was) · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/h-claude-compact.sh:83-86`, `scripts/controller/ctl-compact.py` (`--guidance-text` required),
`scripts/controller/hooks/ctx-hooks.py` (`session-start`), `.claude/skills/controller-handover/SKILL.md`, AGC-37, AGC-25's note

**CLOSED-BY (each measured 2026-12-17 on `origin/main`):** (1) `--guidance-text` is OPTIONAL —
`ctl-compact.py:845` says "THREE are required, not four" and a missing or empty GUIDANCE section
is explicitly "the bare `/compact`" (`grep -c 'guidance_mode'` = 5); (2) the RECEIPT records which
form was typed (`guidance_mode = "bare" if not guidance_text.strip() else "typed"` at :877), so a
reader is TOLD rather than left to infer — this session's own #117 receipt reads `"bare"`; (3) the
resume prompt is still REQUIRED, as want 2 demanded (the two are not conflated); (4) the shipped
SKILL states the reason with the entry's own measurement (12,402 B typed against a 119,646 B
readback) and that typed guidance is the exception, not the default. Note the entry's `Links` line
says "`--guidance-text` required" — that link text is STALE; the code is what it is.

**Operator, 2026-12-15, verbatim:** *"claude `vbpub-cmru` has just written lots of KB of compact guidance into
the compact prompt and is now compacting. i think we changed that to just `/compact` and write anything needed
to files? and potentially use `nyxloom-harness extract` to recover some youngest KB of user prose to keep most
recent converation prose lossles. do we have isntructions in scripts/controller updated? inform the claude
session as needed. file backlog for us if needed as well."*

**Problem (measured on the live pane).** Session `1b51f133` (`vbpub-cmru`, pane `%49`) compacted at
**21:11Z**. Its own artifacts:

| file | size | mtime |
|---|---|---|
| `…/compact/guidance.md` | **12,402 B** | 2026-12-15T21:09:09Z (heading still says "written 2026-12-14") |
| `…/compact/prompt.md` | 5,424 B | 2026-12-15T21:08:44Z |
| `readback-1b51f133-…-21.md` (SessionStart hook) | **119,646 B** | 2026-12-15T21:10Z |

`h-claude-compact.sh:83-86` types `/compact ` and then **the whole guidance file as literal chunks**; the resume
prompt is sent only AFTER the compact settles. So 12 KB of prose was spent from the context the compaction
exists to relieve, at the worst possible moment, on a file being **re-used** rather than regenerated.

**Why it is redundant, in the code's own terms.** The `SessionStart(compact)` hook (`ctx-hooks.py`
`session-start`) already prints: the role rule, the ONE first command (`scripts/controller/resume-read.sh
<role>`), the main controller's handover list taken from the newest `RESUME HERE` block, and THIS session's
readback path, size and marker. Everything durable is already in STATE.md / HANDOFF.md / DECISIONS on disk and
is read by `resume-read.sh`. A guidance file is a hand-typed copy of facts the hook delivers mechanically — and
it was being typed from a file whose own scope text the operator cannot keep current (the 2026-12-14 heading).

**The mechanism already supports the fix; the PROCEDURE does not.** `h-claude-compact.sh:84` is
`[[ -z $guidance ]] || send_chunks "$guidance"` — bare `/compact` is an established, supported path. What
keeps the 12 KB alive is that `ctl-compact.py` makes `--guidance-text` **required** and the handover skill
teaches writing one. The tool enforces the habit the operator is asking to end.

**Wanted.**
1. **`/compact` with NOTHING after it is the DEFAULT** in `ctl compact` and in the handover skill. Guidance
   becomes an explicit opt-in (`--guidance-text` optional; absent or empty means bare `/compact`), and the
   tool must say in its result which of the two it typed, so a reader can tell.
2. **The resume prompt STAYS required.** It is a different mechanism: it is sent after the compact settles and
   it is what makes a session continue instead of idling at an empty prompt. Do not conflate the two; a change
   that drops the resume prompt is a regression, not a cleanup.
3. **Prose that exists ONLY in the pre-compaction conversation is recovered by measurement, not by retyping.**
   `nyxloom-harness extract` against the session's own transcript produces the readback the hook already
   builds (measured: 119,646 B, marker `88d6badb` at 21:10Z). "The youngest KB of user prose" should be a
   readback PRESET concern (a prose budget in `extract`, already filed via NL-97/NL-71 territory), never
   something a controller pastes into the prompt field.
4. **Fix the DOCUMENTED default in the same change** (the same rule as AGC-25's §3a note and AGC-37's
   point 5): `controller-handover` SKILL.md and the compaction guidance must teach bare `/compact` as the
   normal path, guidance as the exception with a stated reason.
5. A witness: `ctl compact` with no guidance text launches and types a bare `/compact`, asserted through the
   fake-tmux seam `test-ctl-compact.py` already uses; and one with guidance still types it, so the opt-in is
   proven to work in BOTH directions.

**Interim instruction given live:** the cmru session was steered a peer note (2026-12-15T21:17Z) with the
measurement and the next-compaction rule; no reply was requested, because its current work is unrelated.

**CORRECTION AND ADDITION, 2026-12-15T21:2xZ (measured on the same run):** the paragraph above
"`Why job-check did not catch it`" is INCOMPLETE in a way that reached the wrong conclusion, and
the earlier remediation ("correct the trailers to DeepSeek") was backwards. What was actually
measured on `agc16-pressure-r2-20261215`:

- `<run>.route` records **`openai-codex-github2`**. `job-check.sh` with that exact spelling
  **REFUSES the invocation**: `unknown route: openai-codex-github2` (exit **2**). The pi
  subscription spelling is not in `job-check`'s `case` at all — so the check cannot be run on the
  route the wrapper actually wrote.
- `job-check.sh … luna` reports `trailers OK`; `job-check.sh … deepseek-pi-github2` reports
  `NO/WRONG TRAILER` on the same commits.
- The commits carry `Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>`, and that is **CORRECT**
  for this route: `~/.pi-codex-github2/settings.json` sets `defaultModel = gpt-6-luna`, so the
  agent obeyed the right mapping (or the aside on `implementer-prompt-rules.md:10`), not line 7.

So there are **two** vocabularies for one route and no join between them, which is stronger than
the "fixed literal" claim above:

1. **ROUTE ids are launcher-shaped** (`openai-codex-github2`, `deepseek-pi-volker`) and are what
   `<run>.route` holds and what `ctl job`/`pi-review.sh` parse (`pi-review.sh:264-271` maps
   `deepseek-pi-*` to an Open Design account and has NO arm for `openai-codex-*`).
2. **TRAILER modes are model-shaped** (`luna`, `sol`, `deepseek…`) and are what `job-check.sh`
   and `review_trailer` (`lib.sh:1047`) accept. `review_trailer openai-codex-github2` returns
   **no mapping** (rc=1), so a review or job on that route has no trailer the estate can verify by
   route name.

**Their join is a DECLARED FACT, not a substring** (`~/.pi-codex-<account>/settings.json`
`defaultModel`), which is exactly the shape `scripts/controller/route-resolve.sh` was built for
(AGC-31: "a substring is a guess while a parsed field is a fact"). **The fix belongs there:** one
resolver maps a launcher route id -> (model, trailer mode), and `job-check.sh` defaults its mode
FROM `<run>.route` through it (want 3 above), refusing only when the resolver itself cannot decide.
A witness launches on `openai-codex-github2` and asserts the prompt carries that route's trailer
AND that `job-check` accepts the recorded spelling. `implementer-prompt-rules.md:7` stays a
rendered value (want 1) rather than a literal — but the ROUTE->MODE join is the larger half, and
it is what the `luna`/`deepseek-pi-github2` asymmetry above actually proves.

## AGC-40 — `remote-gate.sh` exits 0 when run-gate REFUSED the lane outright, so a nonexistent lane reads as a passing gate

**State: MERGED** `4f5cdeff4` → merge `e9e2cb136`, gate `rgw-20261216T030310-p1892074-assay-v1001`
PASS (four review rounds). The classifier now refuses every created non-PASS record; the exit map
states its three exceptions before the blanket rule; the guard reads the map's OWN order and
scans BOTH the header and the README. Measured 2026-12-15 live · **Severity:** high · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/remote-gate.sh:427-441` (the exit chain), `:347-357` (`rg_verdict` derivation),
`:412` (the verdict echo), AGC-38 (the same failure class)

**Problem (measured).** At 21:31Z this session launched a post-merge gate as
`remote-gate.sh v1001 nyxloom suite a01b88bc1`. Its background task recorded **`exited with code
0`**, and its own captured output said:

```
verdict:  run-gate: lane 'suite' verdict ERROR; reason unknown lane 'suite' — known lanes: session-extract, tester-unified
```

Both are true. `result.json` in the run dir reads
`{"lane": "suite", "verdict": "ERROR", "exit_code": 2, "sha": "a01b88bc1…"}` — run-gate refused
the lane before it ran anything — and the wrapper returned success to its caller.

The exit chain at `remote-gate.sh:441` is `exit "$rc"`, and every guard above it is narrow:

- `lane_oom` → `exit 76`, but only when the verdict is `ERROR` AND the reason matches
  `cgroup resource event` (`:427-431`);
- `pass_unbound` → `exit 3`, but only for a **PASS** whose log does not bind the commit (`:355`);
- `rc == 0 && !run_created` → `exit 3`.

**A run record that WAS created, carrying a non-empty run-gate verdict that is not `PASS`, is
never classified.** Whatever `rc` the lane's own command happened to produce wins, and in this
case the refusal happened before the lane command, so `rc=0`.

This is the same failure class as AGC-38: **a safety mechanism that reports success while doing
nothing.** A controller (this one) read `exited with code 0` and was one step from treating an
ungated head as gated. The reason it was caught is that the verdict line was ALSO captured —
not because anything failed loudly.

**Wanted.**
1. **A created run record with a run-gate verdict that is neither `PASS` nor a shard `PASS` must
   never exit 0.** The existing classes keep their codes (`INCONCLUSIVE-OOM` 76, `pass_unbound` 3,
   `BUDGET_EXCEEDED` keeps the lane's code per the `:420-426` comment); everything else — `ERROR`,
   `FAIL`, `INCONCLUSIVE`, absent — exits non-zero, naming the verdict and the run record. Exit 2
   (usage/refusal) is the natural class for a verdict run-gate REFUSED before the lane ran, and 1
   for a real lane FAIL, but the decision must be made against the whole existing exit-code
   vocabulary in the header comment (`:21-29`) rather than invented here.
2. **Name the lane set when the reason is `unknown lane`.** run-gate already prints the known lanes
   in its reason string; the wrapper's echo passes it through (`:412`), so this half may need
   nothing — verify before adding anything. What DOES need adding is that the caller's tooling
   (`job-check`/`ctl`) surfaces it, which is AGC-33's route vocabulary problem in another form.
3. **A witness**, and it is cheap: run the wrapper against a project dir whose `run-gate.toml`
   does not declare the requested lane, and assert the wrapper exits non-zero. Then run it against
   a declared lane and a seeded failing test, and assert it still exits with the lane's code and
   is distinguishable from the refusal. Both are local-shape gates; the refusal half needs no
   host.
4. **AUDIT THE CALLERS for this window while fixing it.** Any place that reads a gate's exit
   status as the verdict — this session's own habit of `exited with code 0` being one — is
   downstream of this. `resume-read.sh`, `ctl-status.sh` and the gate watchers are the places to
   look. Do not fix them speculatively; list them with what each would now see.

**Not in scope:** any change to how run-gate judges. The defect is entirely the wrapper's
classification of a verdict it already has in hand.

## AGC-41 — a session that has a role, a state dir and NO handover is told to run the MAIN controller's first action

**State:** **LAYER 2 MERGED `580b916d9`; LAYER 1 MERGED `378250e1e` (gated `2cbc9a2db`, PASS,
`binding=verified`); ITEM 2 (the prime path) GATING as `b367eeb77`.** See the two sections below
for the measurements and the limits. Measured 2026-12-16 by a fresh Claude session started as
controller of a new project (`wp-aio`), and independently confirmed here · **Severity:** high ·
**Owner:** vbpub-agctl ·
**Links:** `scripts/controller/hooks/ctx-hooks.py` `ROLE_RULE` and `resolve_handoff()`,
`resume-read.sh`, AGC-35, AGC-34, AGC-36, worktree `agc3435-roles-20261216` (`1dbb1a8ad`)

**LAYER 1 MERGED (`378250e1e`; commit `4b61853ae`, gate `2cbc9a2db` PASS `binding=verified`).**
The rule NAMED six roles
(`platform, core, assay, hostobs, edge, rollback`) while disk DERIVED eleven, and the five it
omitted were `agctl` (this controller's own role), `ciu`, `cmru`, `truenas` and `wp-aio` — the last
being the very project whose fresh controller was misdirected. **A rule that reads authoritative
while naming a third of the truth is worse than one that names nothing, because a reader trusts
it.** The rule now names no project role at all; the DERIVED line, measured off disk each run, is
the only authoritative list. The same sentence also carried a `for platform and assay also
<state>/<topic>/HANDOFF.md` carve-out that `resume-read.sh:286` contradicts in its own words —
"The file decides; there is no list of which topics have a handoff" — so it was replaced by that
rule, not deleted. `resume-read.sh:125` already stated the principle the rule broke: "A new
controller needs no repo edit and no list entry."
**The witness has BOTH halves, and it needed them:** a NEGATIVE (the stale list and the carve-out
are absent) plus a POSITIVE (the same fixture still carries the derived line and its fresh role,
so emptying `ROLE_RULE` wholesale does not pass) plus `the file decides` still present, so the
negative cannot be satisfied by REMOVING the handover sentence instead of correcting it.
**Counterfactual:** with only the hook reverted the test fails with
`FAIL: the static role rule names no project roles (unexpected: platform, core, assay, ...)`.

**ITEM 2 (the prime path) CLOSED IN CODE (`44280c01d`).** `resume-read.sh --prime <role>` emits the
MISSING/PRESENT list per file, the state-directory contract, doctrine POINTERS and the workflow
loop, and refuses `main` and traversal-shaped names. **Pointers, not content, and measured:**
doctrine `.md` per subtree runs into the HUNDREDS (assay 447, nyxloom 436, ciu 188), which is
exactly the redundant guidance AGC-39 already measured as its own defect. **A real bug in its own
first version, found by running it:** `local state=$1 role=$2 base=$state/$role` on ONE line
produced `<state>/--prime/PROMPT.md`, because bash expands EVERY word of a declaration before
assigning ANY of them, so `$base` read the OUTER `role` — still the literal `--prime`. Split into
three statements, reason recorded at the site. **Third bash-scoping bug this controller has hit
(see AGC-36's `role_names`): declare every function-local first.**
The two packages both edit `resume-read.sh`, and a test-merge proved they COMBINE: the merged file
runs `test-resume-read.sh` to PASS with the `--prime` case included in its PASS line, so "merge
cleanly" is not being mistaken for "work together".

**Layer 2 CLOSED — the misdirection is gone.** `resolve_handoff()` returned `<state>/HANDOFF.md`,
MAIN's, for EVERY session. It now derives the path from the ROLE by the rule `plan_path` ALREADY
used for the plan (a project role reads `<state>/<role>/HANDOFF.md`, main reads
`<state>/HANDOFF.md`), and `read_order()` reports an absent project handover as
`NO HANDOVER YET for <role>`, naming the path, instead of substituting another project's material.
**The asymmetry WAS the bug:** in one function `plan_path` derived the role and `resolve_handoff`
ignored it. **Counterfactual:** against the original hook the new witness fails with `unexpected:
HOSTILE-MAIN-FIRST-ACTION`. A **positive control** (a main session on the same fixture) caught the
first fixture putting main's marker in a file nothing reads — three green negatives were worth
nothing until that positive existed. Gated `40ed0190b`, PASS 665/665, 2543 s.
**Layer 1 and item 2 are BUILT and gating** — `ROLE_RULE`'s literal role list and the
`resume-read.sh --prime` verb; see the two sections above for the measurements and the limits.

**Problem (measured, two layers, neither covered by AGC-35).** AGC-35 asks for the `new` VERB. That verb
creates the state dir; it does not address what a session READS once it exists.

1. **The SessionStart hook's role rule is a literal list** — `ROLE_RULE` (:307) enumerates
   `(platform, core, assay, hostobs, edge, rollback)` and nothing else. A new project controller
   compacts, the hook prints the rule, and its role is not in it.
2. **`resolve_handoff()` (:458) defaults to `<state>/HANDOFF.md` — the MAIN controller's** — for
   EVERY session, because the hook runs once for the whole checkout and `CTX_HANDOFF_FILE` is the
   only override. So `read_order()` prints the FIRST ACTION / READ FIRST taken from MAIN's handover
   and hands it to the new controller. Measured today: the main handover's first action was
   "isolate the AGC-33 gate failure; merge nothing" — a fresh `wp-aio` controller was told to do
   another project's gate work. **That is active misdirection, not a documentation gap**, and it is
   the strongest reason this entry exists separately from AGC-35.
   The branch `agc3435-roles-20261216` fixes HALF: it adds `derived_project_roles()` (:1115) and appends
   a "DERIVED PROJECT CONTROLLER roles (from on-disk state)" line to the rule. It does NOT touch
   `resolve_handoff`, so layer 2 survives that branch.

**Also missing (the "prime" half):** nothing supplies the DOCTRINE SET — the authoritative prompt
files, the compaction/handover protocol, the workflow loop, the directory contract — as one call.
`controller-handover` is the WRITE side (it produces a handover); a session that never had one has
nothing to read and no documented way to get the doctrine. **Distinct from DESIGN §7's `agctl prime
<id>`**, which primes a RUN from a finisher's finalization brief — a different verb for a different
input; do not conflate them when reading this entry.

**Wanted.**
1. **Derive the role list AND the handover path from the session's own role.** When a session is
   `vbpub-<project>` (or any name that resolves to `.controller-state/<role>/STATE.md`), the hook
   must resolve `<state>/<role>/HANDOFF.md` and report its absence as "no handover yet — this
   session has never been handed over", never fall back to main's. The main fallback must be
   reachable only when the role IS main (or is unresolvable, and then it must SAY it is guessing).
2. **A first-time prime path**, `agctl controller prime <project>` (or `resume-read.sh --prime`):
   emits exactly the slices a NEW controller needs (the role's STATE skeleton, the doctrine
   pointers, the workflow loop, the directory contract) and names what is still MISSING rather
   than substituting another project's material.
3. **A witness in the shape of the failure**: a fixture `.controller-state/<newrole>/STATE.md` and
   NO handover, with a MAIN `.controller-state/main/HANDOFF.md` carrying a hostile FIRST ACTION;
   assert the hook's output for the new role does NOT contain main's first action, and does say
   there is no handover yet. Second witness: the same fixture WITH that role's own HANDOFF.md, and
   assert its first action IS the one printed. The AGC-34/35 suites do not cover the hook's
   handover resolution at all.

**Why filed rather than fixed here:** `scripts/controller/**` is the shared checkout's single-writer
area and AGC-34/35 is mid-fix on exactly this file; and the fix is a product decision (what a
never-handed-over session is primed with) rather than a repair.

## AGC-42 — the doctrine set has no manifest, so "which prompt file is authoritative" is answered by prose

**State:** **ITEMS 1 AND 2 MERGED 2026-12-17 as `ac347630e` (gate `rgw-20261217T111112-p2261799`
PASS 665/665 on `20fa908c3`, `binding=verified`); ITEM 3 (the skills-install gap) still undecided.**
**The verdict TRANSFERRED, and that was MEASURED twice, not assumed:** the branch merged current
`origin/main` before the gate finished, so the PRE-merge check
`git diff --stat 20fa908c3 04241591e -- scripts/controller` was EMPTY (the merge-in touched only
`agctl/` and `ciu/`), and the POST-merge check `git diff --stat 04241591e ac347630e --
scripts/controller` was EMPTY as well — the gated bytes and the merged bytes are the same tree.
Measured 2026-12-16 (a fresh controller asked which of `BRIEF-TEMPLATE.md`,

**WHAT LANDED.** `scripts/controller/doctrine-manifest.yaml` records, per artifact: role(s), the
workflow step, and `delivery: appended-by-wrapper | written-by-controller` — the distinction that
decides whether a rule is sent TWICE. Every path was MEASURED from a `SCRIPT_DIR/<name>.md` a wrapper
really resolves, not copied from prose. `tests/test-doctrine-manifest.py` refuses drift in BOTH
directions (a wrapper-resolved `.md` missing from the manifest, and a manifest entry claiming to be
appended that no wrapper appends), and pins the `(mode, role)` selection ORDER — implementer, then
review, then series-reviewer LAST, because last-matching wins.
**My own first entry was WRONG and the test caught it:** `review-prompt-rules.md` was listed as
appended by `h-claude-review.sh`/`codex-review.sh`. Those are ADJUDICATORS that delegate the job to
`h-claude-job.sh`/`h-codex-job.sh`, and the JOB wrapper selects the rule file. **Counterfactual both
ways:** renaming a manifest entry fails 4 tests; making a wrapper stop resolving a file fails 2.
Registered in `run-suite.sh`, which enumerates pytest files EXPLICITLY — an unregistered test file
there is silently skipped, which would have made the manifest's "it is checked" claim false.
`impl-run-and-selfcheck-block.md` and `finisher-generic.md` is current) · **Severity:** medium · **Owner:** vbpub-agctl · **Links:** `scripts/controller/README.md` (:150, stale `TOPICS` prose — fixed on `agc3435-roles-20261216`), `scripts/controller/*.md`, `h-pi-job.sh` (which files the wrapper APPENDS), `agctl/src/agctl/skills/controller-handover/SKILL.md`, AGC-41

**Problem (measured).** The prompt instruction files are real and current, but the only index is
`scripts/controller/README.md`, which (a) is prose a session must read in full to find the list,
(b) says nothing about which files the WRAPPER appends and which the CONTROLLER pastes — the
distinction that decides whether a rule is given twice, and (c) until `fb9a34be6` still cited the
retired `TOPICS` contract. `BRIEF-TEMPLATE.md`, `implementer-run-and-selfcheck-block.md`,
`implementer-yield-block.md`, `finisher-generic.md`, `review-prompt-rules.md`,
`series-review-prompt-rules.md`, `rules.md`, `backlog-burn-generic.md` and `finisher-audit.md`
have no machine-readable relation to the role/workflow that selects them.

**Wanted.**
1. **A manifest beside the files** — the list of doctrine artifacts with, per entry: role(s), the
   workflow step that uses it, and **`appended-by: wrapper` vs `written-by: controller`**. Machine-
   readable (the same file the wrapper and AGC-41's prime verb both read), so the answer to
   "which is authoritative" is a lookup, not a reading.
2. **One test** asserting every `*.md` in `scripts/controller/` that a wrapper names appears in the
   manifest, and every manifest entry exists — the same "two spellings cannot drift" discipline
   `review_trailer` uses.
3. **The skill-install gap — DECIDED 2026-12-17: it BELONGS HERE, and BOTH its premises were
   MEASURED FALSE.** (a) "`agctl skills install` cannot run in this devcontainer because
   `cli_extended` is not installed" — it runs: `agctl skills install --dry-run` completes normally
   and needs no `cli_extended`. (b) "the installed copy IS currently in sync with the tracked
   source" — it is NOT. Measured by `diff` against `agctl/src/agctl/skills/controller-handover/`:

   | copy | bytes | `ctl compact --spec` | `Append to` |
   |---|---|---|---|
   | tracked source | 14162 | 2 | 0 |
   | `~/.agents/skills/…` | 11913 | **0** | **1** |
   | `~/.claude/skills/…` | 8864 | **0** | **1** |

   **This is the AGC-37 defect still installed.** Both live copies instruct the reader to
   "Append to the HANDOFF.md the reader will actually open" and never mention `ctl compact --spec`
   — i.e. they teach the multi-call path whose failure mode is a session that compacts with no
   handover at all. A skill that is 2.2 kB behind and says the OPPOSITE of the current rule is
   worse than a missing one: the session trusts it.
   The DRY RUN is what surfaced it: `[ERROR] controller-handover -> /home/vscode/.agents/skills:
   locally modified; refusing to overwrite`, `rerun with --overwrite-modified to replace it`.
   **So the gap is not "install cannot run"; it is "install cannot DISTINGUISH a hand-edit from a
   stale install, so the only recovery is a blunt `--overwrite-modified` that would also discard a
   genuine local edit."** Whether the right answer is a recorded install digest (so staleness is
   distinguishable from modification) or accepting the blunt override as the documented operator
   action is NOT decided here — it is a design question for AGC-42's own remaining scope, and
   inventing an answer would be the prose-deciding-a-mechanism error this entry exists to fix.
   **What a successor should NOT do:** refresh the copies by hand with a file write. That fixes
   this host and leaves the next one stale again — the whole point is that the INSTALL is the
   mechanism.

## AGC-43 — `plan.yaml` is WRITE-ONLY on the resume path, and the one path the hook permits is MAIN's

**State:** **CLOSED — MERGED `876c02e62`.** Verified on current main: `grep -c 'PLAN (the plan this role owns)'
scripts/controller/resume-read.sh` = 1, so every role's `resume-read.sh` prints its OWN plan file at the one path
the hook's `plan-path` derivation returns; the same run is what a successor sees, so the write-only defect is
gone in the read direction too. Reported by the operator 2026-12-16 (*"if you work as controller and should be
long-running with efficient self-compaction you need to persist a plan.yml! what is the logic not
having a persisted plan? sounds like a design bug, report it."*), measurements by a peer controller
(`wp-aio`) and each one re-checked here · **Severity:** high · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/resume-read.sh`, `scripts/controller/hooks/ctx-hooks.py:1352-1362,1552`,
`agctl/src/agctl/skills/controller-handover/SKILL.md:53`, `docs/design/agctl/DESIGN.md:56`,
`AGENTS.md` ("a controller's anchor is its plan file"), `agctl/src/agctl/estate.py:433`, AGC-41, AGC-42

**Problem (the COMPOSITE is the defect; each fact alone looks harmless).** A long-running controller
is *told* to maintain `plan.yaml`, is *permitted* to write exactly one `plan.yaml` — the main
controller's — and is *never given it back* on resume:

1. **`resume-read.sh` contains ZERO occurrences of `plan.yaml`** (measured: `grep -c` = 0). The one
   command the SessionStart hook names as a controller's first action never prints a plan, for ANY
   role, `main` included. So after every compaction the plan exists on disk and is not read.
2. **`controller-handover/SKILL.md:53` step 3** orders *"Update `plan.yaml` item statuses (items,
   not stories)"* — a write the reader never reads.
3. **`ctx-hooks.py:1355-1359`** permits Write/Edit at `repo / "plan.yaml"`, and `repo` is
   `resolve_repo_root()` = `state.parent`, i.e. **the MAIN checkout's `plan.yaml` for every role** —
   the shared-checkout single-writer area. A project controller that follows the skill writes into
   another controller's plan.
4. **`docs/design/agctl/DESIGN.md:56`** states the intended per-controller location:
   `~/controller-state/<name>/plan.yaml`, "the machine source". The hook contradicts the design.
5. **No machine reader exists at all:** `agctl/src/agctl/estate.py:433` still emits
   *"no machine plan state yet (DESIGN 4a: STATE.md until plan.yaml lands)"*. So nothing reads
   plan.yaml AS DATA anywhere.

**Wanted (minimum).**
1. **One derived plan location per role:** `<state-root>/<role>/plan.yaml` (project roles) and
   `<state-root>/plan.yaml` (main), from ONE function that `resume-read.sh`, the hook and the skill
   all consult — the single-writer fix and the read fix are the same change.
2. **`resume-read.sh` prints the plan on the resume path**, under its own cap (a fourth slice beside
   STATE / DECISIONS / HANDOFF), for `main` AND derived project roles.
3. **The hook's forced-yield roots come from that function**, so a project role may write ONLY its
   own plan and the WARNING/hard-stop names the file it refused.
4. **The skill's step 3 names the derived path**, not a relative `plan.yaml`.
5. **A witness** in the shape of the failure: a fixture with `.controller-state/<role>/plan.yaml`
   and a MAIN `plan.yaml` holding a hostile item; assert `resume-read.sh <role>` prints the ROLE's
   plan (not main's), and that the hook's permitted roots exclude main's for that role.

**Recorded as the interim truth, so a successor does not re-derive it:** until (1)-(2) land,
**`plan.yaml` is prose-in-a-file and `STATE.md` is the controller's anchor.** The controller
guidance that says "a single-thread project needs only STATE.md" is therefore a STOPGAP under that
condition, NOT the design — the design is a persisted, per-role, machine-read plan, and the operator
has now stated that plainly. `main`'s existing `plan.yaml` remains the only real one and is read by
nothing on the resume path either.

**Also folded in from the peer (AGC-41's scope):** the first-day directory contract — which of
`plan.yaml` / `HANDOFF.md` / `DECISIONS.md` / `PRIME.md` is REQUIRED at creation and which accretes
— is answered today only by reverse-engineering `resume-read.sh`'s slice list. A priming verb must
STATE it. AGC-41 (4) is the place.

## AGC-44 — context telemetry has NO Claude adapter: `advise` reads Pi only, and the controller's own session is the biggest sample we have

**State:** DONE — wants 1-6 are all landed, and the residue is MERGED `98917633f` (branch
`agc44-residue-20261217`, commits `4361eb54f` feat + `ff4addd8f` report). **Merged with an
explicit invariant, because that branch was based on `d3a9a0135` and so predated three
`scripts/controller` fixes made the same night:** `git diff --stat <merge> <main-pre-merge>
 -- scripts/controller` is EMPTY, so the controller work is byte-identical and only `agctl/**`
came from the branch. Verified after the merge: 1014 tests passed (the branch's 1013 plus the
merged-in controller tests), 100% line+branch re-run by its own `run-gate tests` lane. The adapter landed in `489272aa3` (merged 2026-12-16)
with wants 2, 3, 5 and 6; **the AGC-44 residue of 2026-12-17 landed wants 1 (`is_sidechain`) and 4
(`context lifetime`)** (see `CHANGES.md` [Unreleased]). Measured before that residue, kept as the
record of what was true then: `src/agctl/context/claude_session.py` existed (390-line file,
`read_claude_session_events` and `read_claude_compactions`) and was WIRED at `verbs.py:162`
(`--claude-session`); `test_claude_session.py` carried **43** `def test_` entries; `is_sidechain`
appeared NOWHERE — not in `claude_session.py`, not in `pi_session.py`, not in the tests — so want
1's "on every event so a lifetime can be scoped" was unmet (and the Pi adapter lacked it too, so
the parity claim was half-made); want 4's `lifetime` verb was absent (`grep -rn lifetime
agctl/src/agctl/context/` found only `role_profiles`). **Measured 2026-12-17 after the residue**
(`run-gate tests`, tester-unified, `PYTHONPATH=src`: **1013 passed, 1 warning, 20 subtests**, 100%
line+branch): every event from BOTH readers now carries `is_sidechain` and every request carries
`tool_calls`; `src/agctl/context/lifetime.py` (252 lines) plus `verbs.py:239` `lifetime_view` give
`agctl context lifetime` emitting `context-lifetime/1`; `test_claude_session.py` carries 48
`def test_` entries and the new `test_lifetime.py` 13. **Remainder, recorded not closed:** the
lifetime grouping key's `effort`, `blocks` and `task class` components are the literal `unknown`,
because no canonical event carries them — Claude does record `effort`/`perTurnEffort` on an
assistant response (38,038 of 38,051 measured entries) and Pi records `message.thinkingLevel`, but
neither adapter emits it, and neither harness records the instruction block or task class. Emitting
`effort` (in both adapters, by one named rule) is what would make that key comparable; until then
`lifetime` groups by role and model only and says so in its `derivation`. Also noted while
measuring: `context/transcript.py`'s `AGCTL_STATE` marker patterns have no `session_end` line, so
neither transcript adapter can emit that ender (only a hand-authored event file can), even though
`live.MARKERS` and `examples/context/events.jsonl` carry it. Originally operator-directed 2026-12-16
(*"we need parity for claude as well!"*) · **Severity:** high · **Owner:** vbpub-agctl · **Links:** `src/agctl/context/pi_session.py` (`read_pi_session_events`, Pi v3 only), `src/agctl/context/verbs.py:148-160` (`--pi-session`), `docs/CONTEXT-ECONOMICS.md`, `scripts/controller/hooks/ctx-hooks.py` (the controller's own `[context]` notes)

**Problem.** `agctl context advise` accepts normalized events OR a real Pi transcript, and nothing
else. Every CONTROLLER session — the longest-lived, highest-context, most valuable thing to
measure — is a Claude Code session, so the advisor cannot see the estate's largest context
consumer at all. Parity means a Claude adapter beside `pi_session.py` with the same canonical
event output, so `advise`/`lifetime` analysis works on both.

**MEASURED SCHEMA (2026-12-16, keys/shapes only from this controller's own transcript, no content
carried out):** `~/.claude/projects/<project>/<sessionId>.jsonl`, one JSON object per line:
- entry `type` ∈ {`user`, `assistant`, `system`, `attachment`, `api-request`, `api-request-shape`,
  `mode`, `permission-mode`, `file-history-snapshot`, `queue-operation`, `custom-title`,
  `agent-name`, …}; messages carry `message.role`.
- `message.usage` (assistant): `input_tokens`, `cache_creation_input_tokens`,
  `cache_read_input_tokens`, `output_tokens`, plus `cache_creation.{ephemeral_1h_input_tokens,
  ephemeral_5m_input_tokens}` — i.e. **the same four priced classes `Pricing` already models, and
  the 5m/1h split is available**, which the Pi path does not give.
- `message.content` is a string OR blocks of `type` ∈ {`text`, `thinking`, `tool_use`,
  `tool_result`}; `message.model` names the model; `requestedModel`/`effort`/`perTurnEffort`
  sit beside it.
- `isSidechain` marks SUBAGENT traffic and `parentUuid`/`uuid` the tree — so a Claude adapter can
  separate a subagent's lifetime from its parent's, which the Pi adapter cannot.
- **COMPACTION IS RECORDED, with numbers:** `system` entries carrying `compactMetadata` =
  `{trigger: manual|auto, preTokens, postTokens, durationMs, cumulativeDroppedTokens,
  preservedMessages}`.
- **MEASURED AUTO-COMPACTION THRESHOLD (9 `auto` events in this session): 266,691–267,656 tokens**
  (a ~1k spread), post-compaction **9,543–15,414**, duration **55–130 s**. Manual ones land anywhere
  from 151k to 260k. **This is the Claude adapter's `ceiling.harness-auto` number the decision doc
  §4d requires, measured rather than assumed** — and it is the fact that makes "choose 2.8x the
  optimum, then self-compact before auto fires" safe: the auto trigger is 267k, not 95%.

**Wanted.**
1. **DONE 2026-12-17.** `src/agctl/context/claude_session.py` emits the SAME canonical event
   dicts as `pi_session.py` (session_start, request with the four token classes, marker,
   compaction), with `is_sidechain` on every event so a lifetime can be scoped: Claude's own
   entry flag (absent = main chain, non-boolean refused with its line, a response may not mix
   chains), and `false` on every Pi event because Pi records no such field (measured over 12 real
   v3 sessions, 3,433 records). Every request also carries `tool_calls`.
2. Markers: keep the "user-role text only" rule — it is what both harnesses can carry — and refuse
   a marker found in `thinking`, `tool_result` or a quoted file (the REVIEW.md phase-contract
   section, now at `docs/reviews/REVIEW-2026-12-06-compaction-simulator-v2.md`, is the spec).
3. Emit a `compaction` canonical event from `compactMetadata`, so the economics can price a REAL
   reset (preTokens/postTokens/durationMs) instead of estimating one.
4. **DONE 2026-12-17** as `agctl context lifetime` (in the existing `context` surface, the
   smaller change: it takes the same `--events`/`--pi-session`/`--claude-session` inputs as
   `advise` and needs no config). It groups events into resume→yield intervals per decision §4g —
   a lifetime ends at `handoff_complete`, `in_place_compaction` or `session_end`, and
   `preparing_handoff` stays inside it — and reports per interval the four token classes, the
   tool-call count, `closed`/`closed_by` and the key `(role, model, effort, blocks, task class)`.
   Chains are keyed by `(session_id, is_sidechain)`, so a subagent's interval is never pooled with
   its parent's. `role`/`model` come from that chain's own `session_start`; the other three are
   the literal `unknown` (see the Remainder in State) rather than a substituted guess.
5. Fixtures from THIS session's shape, with the content stripped: a small .jsonl with usage,
   two markers, one `compactMetadata`. Never commit a real transcript.
6. Tests on the registered agctl lane; the reader must refuse an unknown entry shape by
   file:line, as the Pi reader does.

## AGC-45 — `*.sample.toml` is the wrong NAME for shipped product defaults, and `~/.config/agctl/` is read by nothing

**State:** FIXED 2026-12-16 (rename + one resolver; witnesses in `tests/test_cli_and_config.py`, `tests/test_provider_route_cli.py`, `tests/test_status_providers.py`, `tests/test_cli_entry.py`). Sub-item 3 (`models.defaults.toml`) is NOT shipped by that change: `[[model_price]]` is not yet a shape in the tree (config.py carries prices inline on `[[role_profile]]`), so shipping that file would invent a shape; it lands with the §4b code change. Originally operator-directed 2026-12-16 (*"currently we use all `.sample` in `agctl/src/agctl` but `.defaults` seems more fitting. the user overrides as desired in its `~/.config/agctl/`"*) · **Severity:** medium (naming + a migration, but the migration is a correctness gap) · **Owner:** vbpub-agctl · **Links:** `src/agctl/{providers,routes,accounts}.sample.toml`, `src/agctl/cli.py:275,363,735,752` (`_named_registry` defaults to `resolved.home`), `src/agctl/config.py:382`, `pyproject.toml` package-data, `docs/design/agctl/DECISION-2026-12-PRODUCT-SHAPE.md` §4b, AGC-44

**Problem (two facts, measured).**
1. **The names say "example" for files that are product DEFAULTS.** `providers.sample.toml`,
   `routes.sample.toml`, `accounts.sample.toml` are committed so an adopter has a working
   starting point, but "sample" reads as "copy this", while the loader deliberately REFUSES to
   fall back to them (`providers.py:36`, `accounts.py:40` say so in their own docstrings).
   `.defaults.toml` states the real contract: shipped defaults, replaced per release, overridden
   per file in `~/.config/agctl/`.
2. **`~/.config/agctl/` is read by NOTHING.** Measured: `grep -rn XDG_CONFIG_HOME src/agctl/`
   finds no reference; `cli.py`'s `_named_registry` defaults to `resolved.home`
   (`$CONTROLLER_HOME`, i.e. `~/controller`), and `config.py:382` does the same for `agctl.toml`.
   The operator's agreed live-config home is therefore ignored, and a value placed there does
   nothing — silently.

**Wanted.**
1. **Rename the three files to `*.defaults.toml`** and update all references — `pyproject.toml`
   package-data, `README.md:163`, `CHANGES.md:201,246`, `docs/CONSUMERS.md:12-18`,
   `docs/DESIGN-GUIDE.md:143`, `docs/design/agctl/DESIGN.md:26,75,155`,
   `docs/design/agctl/PLAN-2026-12-13-controller-seat.md:93`, and the five test files
   (`test_accounts`, `test_providers`, `test_routes`, `test_status_providers`,
   `test_cli_entry:181-199`, `test_provider_route_cli:701`). **One change, not a half-rename** —
   `test_cli_entry:181` already proves a wheel missing the files fails CONSUMERS.md, so a partial
   rename is detectable but only if the test set is updated atomically.
2. **Gain the `~/.config/agctl/` layer in ONE resolver used by every reader**, precedence:
   `~/.config/agctl/<name>` → `$CONTROLLER_HOME/<name>` (WARN: legacy path, names the file) →
   shipped `<name>.defaults.toml` (WARN: using a shipped default, names it). `--registry`/`AGCTL_TOML`
   keep overriding everything. A value in `~/.config/agctl/` must never be silently ignored again.
3. **A shipped per-model price default** (`models.defaults.toml`) matching the new
   `[[model_price]]` shape (decision §4b), so a fresh install can price the listed models with no
   operator action, and an override in `~/.config/agctl/agctl.toml` wins.
4. **Witnesses**: a fixture HOME with `~/.config/agctl/` and a legacy file that DISAGREE, asserting
   the config one wins and the legacy hit WARNS; and the same with only a shipped default,
   asserting the default loads and warns. Plus a rename test: every documented path in
   CONSUMERS.md exists in the built wheel.

**Not in scope:** moving the legacy files. The migration reads legacy second; a host moves its
own files when it is ready.

## AGC-46 — the atomic self-compaction verb EXISTS and nothing uses it: the pressure hook still names the old helper, the skill still teaches the four-file ritual, and the forced-yield grace EATS the verb

**State:** **CLOSED — VERIFIED IN THE CODE 2026-12-17, all four parts and the correction, by MEASUREMENT
not by this heading. `a971afa94` is on `origin/main` and carries them.** The four wanted parts: (1) the
pressure note names the ONE-call `ctl compact --spec -` form and keeps the helper only as the FALLBACK
(`grep -c 'ctl compact --pane'` = 2, both in the INFORM/URGE notes); (2) `launch_ok` accepts the verb
through `COMPACT_VERB_NAMES = ("ctl", "ctl-compact.py")` (2 occurrences), with the heredoc body treated
as DATA via `command_before_heredoc_body`; (3) the SKILL teaches the ONE-call form (`grep -c
'ctl compact --spec'` = 2, and it says the four-file form exists for a caller that cannot pipe); (4) the
deny text carries the same one-call template. **The CORRECTION at the end of this entry is closed too,
and it is the half that was only prose before:** the note's printed FALLBACK and the gate now AGREE.
Measured directly by calling `launch_ok` — `… compact-resume.sh %63 g p log >log 2>&1 &` is **False**
(the old relative log path, the very defect), the same command with the log INSIDE the state dir is
**True**, `ctl compact … --spec - < spec.md` is **True**, and `… --spec - ; rm -rf x` is **False**.
`test-ctx-hooks.sh` PASSes. **The lesson this ticket leaves behind is the one it was filed for:** the
atomic verb existed and every path the agent was actually instructed to take bypassed it, so a fixed
tool is not a fixed workflow until the TEXT the agent reads names it.
· **Severity:** high (the atomicity the programme paid for is bypassed by the path the agent is actually told to take) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/ctl-compact.py` (`--spec`, landed `8cdd9af1b`), `scripts/controller/hooks/ctx-hooks.py:670-690` (the pressure note's `launch` text), `ctx-hooks.py:1241,1269-1328,1471-1505` (`launch_ok`, `force_decision`), `agctl/src/agctl/skills/controller-handover/SKILL.md:59`, AGC-37, AGC-39, AGC-21 §16.1

**Operator, 2026-12-16, verbatim:** *"i see you updated at least in 3 tool calls HANDOFF.md, STATE.md,
resume-prompt-… separately, so self-compaction is not yet atomic as intended. check. could a single call to
agctl provide updating all files as needed atomically (incl additional mechanical support from agctl) and
performing the self-compaction `/compact` directly afterwards?"*

**The answer is: the single call EXISTS and is not wired up.** Measured, four separate facts:

1. **`ctl compact --spec PATH|-` is on `origin/main`** (`8cdd9af1b`, verified by
   `git merge-base --is-ancestor`). ONE section-delimited payload
   (`=== HANDOVER ===` / `=== GUIDANCE ===` / `=== PROMPT ===` / `=== STATE ===`, `-` reads STDIN)
   drives preflight → plan → apply → check → launch. AGC-37 is therefore CLOSED as a TOOL defect.
2. **The pressure note still tells the agent to launch the OLD helper.** `ctx-hooks.py:674-675` builds
   `launch = "launch scripts/controller/compact-resume.sh DETACHED on your own pane … with a guidance
   file and a resume prompt, then end the turn"`. It does not mention `ctl compact` at all, so the
   instruction the agent reads at 200k+ points it away from the atomic verb. **MEASURED today: this
   session followed exactly that text — three separate writes plus a fourth — which is the operator's
   observation.**
3. **The forced-yield deny EATS the verb.** `is_handover_call` → `launch_ok` accepts only commands
   whose executable word resolves to one of `RESUME_SCRIPT_NAMES` = `compact-resume.sh`,
   `clear-resume.sh`, `h-claude-compact.sh`, `h-claude-new.sh`. Measured fixture
   (`force_decision(..., fill=320000, limits=(200000,250000,300000,5))`): call 6 — the FIRST
   `ctl compact` — is **DENIED**, and so is every call after it. So at the exact band the verb exists
   for, the atomic path is refused and the FIVE-CALL path (five Writes + one old-helper launch, all
   on the allow-list) is permitted. That is a strict inversion of intent.
4. **The skill does not teach it either.** `SKILL.md:59` writes `scripts/controller/ctl compact --pane`
   as a verb name without `--spec`, while the one-call form is what AGC-37's point 5 demanded. The
   installed copy under `~/.agents/skills/` is a separate, older text (AGC-42).

**Wanted — ONE change, four parts (they are one defect: "the atomic path is unreachable").**

1. **The pressure note names the verb.** Replace the `launch` sentence with the ONE-call form
   (`scripts/controller/ctl compact --pane %N --state-dir DIR --spec - < document`) and say plainly
   that the four separate writes are the DEFECT AGC-37 closed. Keep the old helper named as the
   IMPLEMENTATION the verb launches, not as the instruction.
2. **The forced-yield deny lets the verb through.** Add `ctl` / `ctl-compact.py` to the accepted
   executable set in `launch_ok`, with the same strict shape it already enforces: no chain, no
   `;`/`&&`/pipe/backtick, one trailing `&` at most, redirects only under the state dir. A heredoc is
   NOT a chain, so `ctl compact --pane %N --state-dir D --spec - < file` must pass; `--spec - <<'SPEC'`
   must pass too (verify how `CHAIN_RE` treats `<<` — measured today it has no `<<` arm, so it passes
   TODAY by accident of the allow-list, not by a decision).
3. **The skill teaches the ONE-call form** and says the four-file form exists only for a caller that
   cannot pipe.
4. **The deny text is fixed in the same change** (`ctx-hooks.py:1494-1505`): it currently instructs
   exactly the sequence the verb replaces (two Writes then a bare-helper launch). A deny message that
   teaches the superseded procedure re-creates the defect one level up, which is AGC-37's point 5 in
   its purest form.

**Witnesses** (each must FAIL if reverted):
- `force_decision` at `fill = force` passes a `ctl compact --spec - < file` command on call 6+ (today
  it denies it), and still DENIES a chained `ctl compact … ; rm -rf x`.
- A `--spec` payload with a heredoc-shaped body drives the full `compact()` path in the existing
  `test-ctl-compact.py` fixture (that test exists; the deny-side witness is what is missing).
- A string assertion that the pressure note's text contains `ctl compact` and does NOT contain
  `launch scripts/controller/compact-resume.sh` as the instruction.

**Not in scope:** re-implementing the payload format (it exists and is reviewed), and the auto-
compaction ceiling work (AGC-44). **Related, separately measured the same day:** after this session's
own auto-compaction at 267,506 preTokens (the 10th auto event, post 12,698, 69 s) the handover I had
written by hand did NOT need to be re-authored — which is the argument FOR the verb, not against it.

**CORRECTION, measured 2026-12-16T08:20Z with a fixture — the "grace eats the verb" story above was
WRONG in two ways, and fact 2 was wrong in one. The fixture is
`force_decision(hook, state, repo, session, who, fill=320000, limits=(200000,250000,300000,5))`
driven directly, with `base` set to the REPO ROOT (an earlier run of this fixture used `/tmp` as
`base`, which makes every `scripts/controller/...` word fail the identity check and reports false
denials — that mistake is worth recording because it nearly produced a wrong entry):**

1. **Grace is NOT exhausted by the ritual.** Ordinary calls pass and count; the ritual's Writes and
   the helper launch pass and are NOT counted ("These pass and are NOT counted" is true, measured).
   So the correct reproduction exhausts the 5 grace calls FIRST with ordinary calls, then asks. Do
   not describe the deny as "call 6 denies the verb" without first burning the grace — my own first
   run did exactly that and got an all-PASS result that looked like a refutation.
2. **`ctl compact` IS denied, in BOTH spellings** (`--spec -` and `--spec <file>`), once the grace is
   exhausted. That part of the entry stands and is now measured correctly.
3. **NEW FACT, and a separate defect: THE PRESSURE NOTE TEACHES A COMMAND `launch_ok` REFUSES.** The
   note's recipe is ``setsid nohup ... >log 2>&1 &`` (`ctx-hooks.py:674`). With `>log` RELATIVE, the
   target resolves to `<repo>/log`, which is neither `SAFE_REDIRECT_TARGETS` nor under the state dir,
   so `launch_ok` returns **False** — the very instruction printed at 200k+ is the very call the
   forced-yield deny then refuses. The SAME command with the log inside the state dir
   (`>$STATE/compact-launch.log 2>&1 &`) returns **True**. `2>&1` itself is handled correctly
   (`FD_DUP_ANY_RE` strips it before the `&` check and `FD_DUP_RE` skips it as a token); the refusal
   is the relative log path, nothing else. Measured four-way:

   | form | `launch_ok` |
   |---|---|
   | `setsid nohup scripts/controller/compact-resume.sh x y z >log 2>&1 &` (the note, verbatim) | **False** |
   | `… >/tmp/l 2>&1 &` | False |
   | `… >$STATE/compact-launch.log 2>&1 &` | **True** |
   | `$ABS/scripts/controller/compact-resume.sh x y z` (bare, no redirect) | True |

   **Wanted for (3):** either the note's recipe writes its log under the STATE dir (which is where
   this controller's real launches already log), or `launch_ok` accepts a log path resolved against
   the hook's scratchpad/cwd as a documented exception. The note and the gate must agree; today they
   disagree, and the disagreement is silent.


## AGC-47 — `pi-review --implementer-run` cannot resolve the account of a CODEX-SUBSCRIPTION implementer, and a dead subscription route reads as "not ready" only at launch time

**State:** FIXED 2026-12-17 (`b8f042bc1` + witnesses `955cdadee`), gating — originally measured
2026-12-16 here. **Both defects fixed:** the resolver mirrors `h-pi-job.sh`'s `${route#openai-codex-}`
derivation BEFORE the thread fallback and reviews on the OTHER subscription, and the refusal now
distinguishes "this route names neither an Open Design account nor a ChatGPT subscription" from "the
thread carries no account". `pi-review.sh` is a SYMLINK to `h-pi-review.sh`, so the entry's "same block,
duplicated" was stale — one file, not two. **Severity:** medium (a review refused to start; the workaround is a pin the caller must know) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/pi-review.sh:283-337` (the `--implementer-run` account resolution), `h-pi-review.sh:300-337` (same block, duplicated), `pi-impl.sh:1325-1335` (`openai-codex-volker|openai-codex-github2` route → `pi_subscription_subaccount`), `pi-auth-reseed.py`, AGC-33

**Problem (measured).** `pi-review.sh <wt> <brief> <run> --implementer-run <impl-run>` resolves the
implementer's Open Design account by a `case` over the implementer's `.route`, whose arms are ONLY
`deepseek-pi-volker|deepseek-volker` and `deepseek-pi-github2|deepseek-github2`. Every other route
falls to `*)`, which then reads the implementer's `.thread` and asks
`opendesign-accounts.py find-thread-account` for its account. For a **codex subscription**
implementer (`PI_ROUTE=openai-codex-github2`) that lookup answers exit 1:

```
no Open Design account is recorded for implementer thread 01a27daf-6455-71a8-9107-56c8f03d7696
```

and then `exit 2`. Two distinct defects behind one message:

1. **The route's own record already names the account.** `pi-impl.sh:1325-1335` sets
   `od_account=${route#openai-codex-}` for `openai-codex-volker|openai-codex-github2`, and
   `pi-subscription_subaccount` is recorded. The reviewer's resolver does not mirror that mapping,
   although the subscription convention is identical (`<route> -> <subscription>`), so it falls
   through to a lookup that CANNOT succeed for such a run.
2. **The refusal message is misleading**: it says no account "is recorded", when the truth is "this
   route's account is not in the map this lookup consults". A caller reads it as a missing record.

**Wanted.** The resolver names the subscription routes (`openai-codex-volker` → volker,
`openai-codex-github2` → github2) BEFORE the thread fallback, and the fallback's message distinguishes
"the thread carries no account" from "this route is not a subscription/OD route at all". One witness
per arm: `--implementer-run` on an `openai-codex-github2` run must resolve to volker's subscription
**and start**; the same for the reverse. Today the second one starts and the first refuses.

**Blocked-on-operator, recorded here so it is not re-diagnosed:** the opposite-subscription pin
(`--account openai-volker`) then failed too, with
`openai-codex is not ready` — the volker pi agent dir's `auth.json` had expired **2026-12-06**, ten
days earlier, while `~/.codex/auth.json` (the codex CLI's own copy) was logged in and fresh. A codex
login refreshes only the codex copy; the pi copy needs
`pi-auth-reseed.py --from-codex-home ~/.codex --pi-account volker`. After the reseed
(`expires 2026-12-21T18:10:33Z`) `pi auth check --provider openai-codex` answered `ready` and the
review started. **This is the second measured instance of the class already in memory as
"reviewer routes all expired": a route reading `invalid` is repaired by a RESEED, not by a re-login,
when the codex copy is still valid.**


**ADDENDUM, measured 2026-12-16T07:56Z — `--spec -` CRASHES AFTER WRITING, before launching.** The
verb above was exercised exactly as this entry recommends and it hit an unhandled exception:

```
File "scripts/controller/ctl-compact.py", line 777, in compact
    checks = file_report(reported, prompt_path)
FileNotFoundError: [Errno 2] No such file or directory: '<stdin>'
```

**All four elements landed correctly** (HANDOFF gained block #84, STATE gained its section, the
prompt was written), and then step 3's `file_report` tried to READ `handover_block`, which
`parse_spec` had set to the PLACEHOLDER `Path("<stdin>")` (`:700`). So the one call that the whole
entry is about **cannot complete in its documented stdin form** — it exits 1 with a traceback and
never launches the helper. The caller is left in the recovery case the tool's own docstring describes
(files written, nothing launched), which means the atomic path requires a FOURTH manual step and a
second call — the exact exposure AGC-37 exists to remove.

**Why the existing tests missed it:** the witnesses at `test-ctl-compact.py:688,732` pass `--spec
<file>`, never `-`. The `-` arm is the one every agent will use, and it is the only arm with a
placeholder path.

**Wanted (fold into AGC-46, do not file separately):** for `--spec -`, `file_report` must either skip
the spec-sourced element (its content was already validated in step 1b/2 from memory) or report it
under a name that is not a filesystem path; and a witness must run the full `compact()` path with
`--spec -` on STDIN and assert the helper launch is reached. A traceback is not a refusal: every other
failure in this tool is a named exit-2/3/4 refusal, and this one is neither.


## AGC-48 — `controller_init` CREATES a runs directory nothing writes, so a watcher armed on the obvious path watches three-day-old files

**State:** FIXED 2026-12-17 (`99e20f9aa`), gating. Expected this item to FAILURE, not merely be
created — see the second defect below. Originally MEASURED 2026-12-16 (reported by the `wp-aio`
project controller, reproduced and CORRECTED here) · **Severity:** high (silent; a monitor armed on
the wrong directory looks armed — and `ctl-status.sh` READ that wrong directory, so the stale
answer was already shipping) · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/lib.sh:508,513`, `ctl-status.sh:94-98`, `ctl-doctor.sh:449-455`,
`agctl/README.md:207`, AGC-43 (same class: a derived path with no single source)

**FIXED 2026-12-17, and the item was WORSE than filed: the decoy was being READ.** Two defects, one
root cause (a derived path with no single source):
1. `controller_init` created `$CONTROLLER_HOME/runs` unconditionally beside the resolved
   `CONTROLLER_RUNS_DIR`. Measured in THIS home: the configured dir holds **1,972** current runs, the
   decoy holds **189** files whose newest is `2026-12-13 13:03`. Now only the LOGS dir and the
   resolved runs dir are created.
2. **`ctl-status.sh` read `$CONTROLLER_HOME/runs`** while launches write to `CONTROLLER_RUNS_DIR`, so
   its "controller runs" section printed **108-hour-old** rows and never a current one. All six
   readers now pass through ONE `runs_dir=${CONTROLLER_RUNS_DIR:-$CONTROLLER_HOME/runs}`. Verified
   after the fix on this home: it lists `pkg6-successor` RUNNING 21m ago with its real route and
   `pkg6-s16`/`ciu253`/`wpa-*` with settled outcomes.
**Witnesses assert the DIRECTION both ways, so the old behaviour cannot pass:** `test-hardening-tools.sh`
requires the configured dir to exist AND `$CONTROLLER_HOME/runs` to be absent; `test-ctl-status.sh`
puts ONE distinct run in each directory so the listing proves WHICH was read (configured present,
decoy absent). Counterfactuals on the old `lib.sh` and old `ctl-status.sh` each FAIL by name.
The decoy directory itself is NOT deleted here — existing data is the operator's.

**Problem (reproduced).** `controller_init` resolves `CONTROLLER_RUNS_DIR` and then creates BOTH that
path and `$CONTROLLER_HOME/runs`, unconditionally — `lib.sh:513`:

```bash
[[ -n ${CONTROLLER_INIT_READONLY:-} ]] || mkdir -p -- "$CONTROLLER_LOGS_DIR" "$CONTROLLER_HOME/runs" "$CONTROLLER_RUNS_DIR"
```

Reproduced in a throwaway home, no repo state touched:

```
$ CONTROLLER_HOME=/tmp/x CONTROLLER_RUNS_DIR=/tmp/x/elsewhere/runs bash -c '... controller_init ...'
RUNS=/tmp/x/elsewhere/runs
$ ls /tmp/x          →  elsewhere  logs  runs        # `runs` is written by NOTHING
```

**Measured consequence in this estate.** `.env.controller.local:8` sets
`CONTROLLER_RUNS_DIR=$CONTROLLER_PROGRAM_DIR/codex/runs` → `artifacts/release-program-20261027/codex/runs/`
(15,210 files). The decoy `/home/vscode/controller/runs/` holds **189 files whose newest is
`2026-12-13 13:03`** — three days stale, and it CONTAINS `.done` markers, so a watcher armed there
either never fires or fires on another run's marker. A peer controller armed exactly that and carried
the wrong path into its handover.

**Two claims in the peer report that do NOT survive verification** (recorded so the next reader does
not re-derive them):
1. *"nothing prints the resolved value"* — **false.** `ctl-doctor.sh` prints it whenever the runs dir
   is outside the home, which is this estate's case:
   `WARN residency:runs: real location /workspaces/vbpub/artifacts/release-program-20261027/codex/runs
   (configured as /home/vscode/vbpub-release-program-20261027/codex/runs, a symlink) ...`
   It prints as a git-work-tree warning, not as "this is the directory to watch" — so the *need* for a
   path verb stands, the *premise* does not.
2. *"`_CONFIGURED` vars are used by nothing"* — **false.** `ctl-doctor.sh:449,452` read
   `CONTROLLER_HOME_CONFIGURED` / `CONTROLLER_RUNS_DIR_CONFIGURED`, and `CONFIGURATION.md:179`
   documents them. (The peer's cited line numbers are also off: the default is `:508`, not `:510`; the
   `mkdir` at `:513` is exact; the env file is `~/controller/.env.controller.local`, not
   `~/.controller/...`.)

**Wanted (minimum).**
1. **Do not create the decoy.** `:513` creates only the RESOLVED `$CONTROLLER_RUNS_DIR`, plus
   `$CONTROLLER_HOME/runs` only when it IS the resolved value. Creating a directory that is never
   written is how a wrong guess gets confirmed.
2. **One place to read it.** A controller-facing verb (`ctl paths`, or extend `job-check`) printing the
   resolved `CONTROLLER_HOME`, `RUNS_DIR`, `LOGS_DIR`, `REPO`, each flagged `configured` vs `default`.
   Distinct from the existing WARN, whose trigger is a git-residency hazard and says nothing about
   where a `.done` will land.
3. **The handover skill states the path, not the pattern**: the successor needs the ABSOLUTE resolved
   directory in the block, so a restart cannot inherit a guess.
4. **Witnesses** (each must fail if its fix is reverted): init with `CONTROLLER_RUNS_DIR` overridden to
   a temp dir and assert `$CONTROLLER_HOME/runs` is NOT created; and the new verb's output asserted
   against a temp home for both the configured and the default case.

## AGC-49 — `remote-gate.sh` tells the caller to "fetch it first" for a ref that is already visible, and cannot resolve a WORKTREE head by branch

**State:** FIXED 2026-12-17 (`0b64a36da`), gating — originally MEASURED 2026-12-16 by a pi
implementer during its own self-check (run `wpa1-scaffold-20261216T074713`, project `wp-aio`).
**Severity:** medium (was; a false diagnosis the implementer spent turns on — the gate itself was
correct) · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/remote-gate.sh:136-138`, `scripts/controller/job-check.sh` usage, `AGENTS.md`
(worktree protocol)

**Problem (measured).** Two separate halves, both hit in one self-check:

1. **The advice is wrong.** `remote-gate.sh:137-138`:
   `sha=$(git -C "$repo" rev-parse --verify --quiet "$ref^{commit}" || ... "origin/$ref^{commit}") || die
   "cannot resolve '$ref' to a commit in $repo (fetch it first)"`. When the object DOES exist in the
   repository and the caller simply passed a fat-fingered or abbreviated id, the message tells them
   to `fetch`. Measured: `git -C /workspaces/vbpub cat-file -e
   e3ba072b232f17697f3ddd09cba4f4d7ad76775c^{commit}` **succeeds** from the main checkout (objects
   are shared with worktrees), so `fetch` would have been a no-op and the implementer went on a
   wrong diagnostic detour before finding that the real fault was its own sha typo. `fetch it first`
   should be reserved for the case where the ref genuinely exists in neither the local repo nor
   `origin`.

2. **A worktree head is not resolvable by the word a controller naturally has.** `repo` here is
   `CONTROLLER_REPO` = the MAIN checkout (`/workspaces/vbpub`). The ref it resolves must be a
   branch name visible there. A run's branch name ("footprint `/workspaces/vbpub/.worktrees/...`,
   branch `wp-aio-scaffold-20261216`") is what a controller holds, but the call form the whole
   estate uses is `<run> <lane> <sha>` — a SHA. So a controller who has only the branch name has to
   `git -C <worktree> rev-parse HEAD` first, which is exactly the shared-`.git/config` area the
   worktree rules forbid agents from poking at. Passing the sha always works and is what the tool
   demands; the tool's usage line does not say "sha or a ref the MAIN checkout can resolve".

**FIXED 2026-12-17 — and the fix MEASURED against the premise rather than implementing it as written.**
The die now separates three arms by **what the string is**, never by a network probe (a refusal path
must not contact a remote to word itself):
1. **all-hex with a prefix present but NOT A COMMIT** — names the object and its TYPE
   (`it is a tree, not a commit`) and says fetching cannot change it. **This is the real "exists here
   but will not resolve" case:** measured, `git rev-parse` resolves a UNIQUE COMMIT prefix on its own,
   so a truncated commit sha never reaches this path — a non-commit object does.
2. **all-hex with no such prefix** — "no object in <repo> carries that prefix", not a fetch.
3. **a genuine NAME absent locally and on `origin`** — fetch is the remedy, and only here.

**THE ENTRY'S WANT 2/3 PREMISE IS OVERSTATED, measured:** a worktree's branch DOES resolve from the
MAIN checkout (refs are shared — `git -C .worktrees/<x> symbolic-ref --short HEAD` then
`git rev-parse --verify <branch>^{commit}` from main succeeds), and a detached head's OBJECT is
shared too, so the "cannot resolve a worktree head" and "forces `git -C <worktree> rev-parse`"
claims do not reproduce. `--worktree <path>` is therefore NOT added: it would solve a problem the
repository does not have. Want 1 — the wrong diagnosis — was the whole defect.
Witness: `test-remote-gate.sh` drives all three arms, each asserted by its own words with the no-op
advice asserted ABSENT; counterfactual on the OLD text FAILS by name; 89-file shellcheck rc=0.

**Wanted (minimum, as originally filed — keep for the record).**
1. Split the die message: **"resolves to no such object"** (typo / truncation — say so, and suggest
   `git -C <worktree> rev-parse HEAD`) vs **"not in the main checkout and not on origin"** (then,
   and only then, `fetch`).
2. State the contract in the usage line: the third positional is a **sha or a ref the MAIN checkout
   resolves**; a worktree's branch name is NOT resolvable there unless it is checked out or the
   tool resolves `--worktree <path>` itself.
3. Better: accept `--worktree <path>` and resolve `HEAD` there, since every controller dispatch
   already has the path and the branch, and this removes the reason an agent would run
   `git -C <worktree> rev-parse` in the first place (a shared-`.git/config` write hazard).

## AGC-50 — `PI_TRANSPORT=print` is the estate default, so NO run is steerable, the receipt does not record the transport, and the refusal misdiagnoses a healthy run as broken

**State:** FIXED 2026-12-17 (`9fa85b011`), gating. Part 1 was already fixed earlier (the shipped
default is `PI_TRANSPORT=rpc`); parts 2 and 3 were still live and are fixed in that commit. Originally
MEASURED 2026-12-16 by the `wp-aio` project controller on a live run and re-verified here ·
**Severity:** high · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/.env.controller:88` (`PI_TRANSPORT=print`), `pi-impl.sh:1067-1080` (the
transport contract), `pi-impl.sh:1586-1600` (the receipt writes), `pi-rpc-driver.py:1110-1145` (the
four refusal states), `pi-run-ctl.sh`, AGC-47

**Problem (all four claims verified here, not taken on trust).**

1. **The default makes steering unreachable for the whole estate.** `.env.controller:88` sets
   `PI_TRANSPORT=print`; `pi-impl.sh:1067-1069` maps unset/empty AND `print` to the print transport,
   and only `rpc` (`.1078-1080`) requires and starts `pi-rpc-driver.py`, which owns
   `<runs-dir>/<run>.ctl/`. So under the shipped default **no run is steerable** — steer, abort and
   compact are all unavailable — and `pi-impl.sh` prints the `pi-run-ctl.sh` hint only in the rpc arm.
2. **The receipt does not record the transport.** The launch writes `.wt`, `.route`, `.mode`, `.role`,
   plus `.err/.events/.jsonl/.live/.lock`; there is **no `.transport`**, so steerability is a fact of
   the LAUNCH that no reader can recover from the run. A controller can only infer it from global
   config — wrong for any run another controller launched under a different env.
3. **The refusal collapses three distinct states into one message.** `pi-rpc-driver.py` already
   distinguishes finished (`.done`, :1115), a symlinked control path (:1117), a missing control
   directory (:1122), a missing lock (:1126) and a lock nobody holds (:1141) — but a **print-transport
   run** lands on the missing-control-directory arm, whose text is
   `run X has no live control directory (…); nothing was queued`.
4. **That text blames the run.** It reads as "this run is dead or broken". The measured run was alive
   throughout (86 assistant turns, 221k tokens, 7 commits, and it later finished with a gate PASS).
   A controller who believed the message would have concluded the run had died — which is the same
   class as AGC-47's "a missing record" message for an unmapped route.

**Wanted.**

1. **Record the transport in the receipt**: `printf '%s\n' "$pi_transport" > "$out/$name.transport"`
   beside `.route`/`.mode`/`.role`. Steerability then belongs to the run, readable by any controller,
   successor or console, with no dependence on the reader's own env.
2. **Three messages, not one.** `pi-run-ctl.sh` (or the driver before it reaches the dir check) must
   read the `.transport` record and answer:
   - `print` run → **"this run was launched with PI_TRANSPORT=print and is not steerable BY DESIGN;
     relaunch the work with PI_TRANSPORT=rpc to steer it"** (exit 2, a different sentence);
   - `rpc` run with no live control dir/lock → the genuine broken case, and say the driver is gone;
   - finished/unknown name → the existing `.done`/unknown-name arms, unchanged.
   An ABSENT `.transport` (older run) must say it could not be determined, never guess.
3. **Witnesses:** (a) a launch writes `.transport` with the value it actually ran; (b) a
   print run's `state` refusal contains `not steerable by design` and NOT `no live control directory`;
   (c) an rpc run with its driver removed still says the driver is gone; (d) a run with no
   `.transport` says it is unknown.

**The operator's alternative — steer interactively in a tmux pane — is NOT a substitute, and must
not be implied by the refusal text.** Measured here:
- `pi-ctl-launch.sh` (what `ctl start -H pi` runs) starts a pi controller in a pane and keeps a
  ROLE lock/session (`pi-ctl-launch.sh:236,323,358`); it writes **no run records at all**
  (`grep -c '\.done\|\.jsonl\|\.live'` = **0**). A run's `.done`/`.lock`/`.live`/`.jsonl` identity
  simply does not exist for a pane session.
- A **resume** reuses the run's identity but is still non-interactive: `pi-impl.sh <wt> <prompt> <name>
  resume <session-id>` writes the same `.jsonl`/`.done`/`.mode` records, and it honours
  `PI_TRANSPORT=rpc` on the resume path (`pi-impl.sh:1627-1641`, both `first_run` arms).

So the supported answers are exactly two: **relaunch (or resume) the run with `PI_TRANSPORT=rpc`**,
or accept that a print run cannot be steered. "Stop it and steer it in a pane" loses the run
identity; it is an OPERATOR escape hatch at best, never the documented remedy for a controller.

**Also wanted (cheap, and it is the actual ergonomics fix):** the transport hint currently appears
only in the rpc arm. Print a ONE-LINE note at launch in the print arm — `this run is NOT steerable
(PI_TRANSPORT=print); use PI_TRANSPORT=rpc to steer` — so the limitation is learned at launch, not
three gate rounds later.

**ADDENDUM, measured 2026-12-16T08:50Z — IS THERE A COST TO `rpc` THAT JUSTIFIES THE `print` DEFAULT?**

The `wp-aio` controller asked whether the print default is justified or accidental, offering to flip
it. Checked rather than guessed, and **the answer is: no cost is visible, so the default is a
conservative-rollout residue rather than a trade.**

- `pi-impl.sh:104-120` states the argv contract: rpc runs
  `python3 -I pi-rpc-driver.py run … -- pi --mode rpc …` and "**only the start of the argv changes;
  the model, thinking, session dir, the extensions, the review argv, PI_EXTRA_ARGS and the `--session`
  resume suffix are the same in both**".
- **The rpc path is NOT untested**: `scripts/controller/tests/test-pi-rpc.sh` is **1,457 lines** with
  a fake-driver harness covering steer, compact-hold, `steer-then-abort`, clear_queue and the
  delivery scenarios, and it is in the registered `suite` roster (2 refs in `run-suite.sh`). So the
  usual argument against flipping a default — "the non-default path is the unexercised one" — does
  not hold here.
- **Steering itself is documented as the intended capability**, not a fringe mode:
  `docs/AGENT-INFRA-FACTS.md:172-179` says plainly "if a run may need a mid-flight correction, launch
  it with `PI_TRANSPORT=rpc`", with the print fallback ("write the brief so it does not need
  steering … prime a successor"). The knowledge was present; the DEFAULT contradicted it.
- The only structural cost is one extra process (the driver owns the pi child instead of the wrapper
  exec'ing pi), and the driver is a local file checked at launch (`pi-impl.sh:1076`).

**Recommendation (NOT applied here — it is a product default, and the operator owns defaults):**
flip `.env.controller` to `PI_TRANSPORT=rpc` and make `print` the explicit opt-out, landing it
TOGETHER with the `.transport` record and the two-arm launch note in this entry. A flip without
those two is a silent default change; with them it is self-describing at launch and auditable
afterwards. **Do not flip it alone.**

**Why that is a recommendation and not a change:** AGC-45 records the operator's standing decision
that product defaults ship in the wheel and live overrides live in `~/.config/agctl/`; a default
that decides whether every dispatch in the estate is steerable is exactly that class of file. The
peer cannot authorise it, and a controller flipping it unilaterally would make every other
controller's runs depend on a decision none of them was told about.

## AGC-51 — the registered `suite` lane's 90m budget is now too small for a branch that ADDS tests, and the verdict "BUDGET_EXCEEDED" hides a healthy lane

> **CORRECTION 2026-12-16T11:15Z — the diagnosis below is FALSIFIED. The roster did not grow; the
> lane was CO-ADMITTED with another suite lane.** Read this block first; the original text is kept
> only because (2) and (3) of "Wanted" survive it intact.
>
> **The claim "the suite got more expensive because the branch adds tests" is wrong.** Every run
> registered the SAME roster: `registered=665` in `rgw-…061644` (PASS), `rgw-…072917` (BUDGET_
> EXCEEDED) and `rgw-…080754` (BUDGET_EXCEEDED). AGC-39's 135 added test lines did not enlarge the
> mutant roster at all; the two runs that ran out of budget were killing the identical 665.
>
> **What actually differed is WALL TIME, and it is contention, not cost.** Splitting each lane at
> the moment mutation registration starts:
>
> | run | baseline phase | mutation phase | total | verdict |
> |---|---|---|---|---|
> | `rgw-…061644` | 21m24s | 60m30s | 81m54s | PASS |
> | `rgw-…072917` | 22m48s | 67m18s | **90m03s** | BUDGET_EXCEEDED |
> | `rgw-…080754` | **48m30s** | 41m30s | **90m01s** | BUDGET_EXCEEDED |
>
> `…080754` spent MORE THAN TWICE the baseline time of the other two on the same 665-mutant roster,
> and was then killed in the mutation phase with only 490 of 665 killed. The overlap geometry is
> exact: `rgw-…072917` ran 07:29:49→08:59:52, `rgw-…080754` 08:08:25→09:38:26, `rgw-…080849`
> 08:09:20→08:47:22 — **072917×080754 overlapped 51 min, and both over-budget runs overlapped
> `…080849` for 38 min each**. A gate that runs alone is not the same gate.
>
> **Measured, not inferred, on the same tests.** 63 TAP subtests are shared between `…061644` (near-
> solo baseline) and `…080754` (overlapped baseline). Under overlap the IDENTICAL subtest ran a
> **median 1.79× slower** (worst cases 3.9-5.7× on the short ones). The suite is not slower; the
> host was busier.
>
> **But the mechanism is OVER-SUBSCRIPTION of a shared CPU allowance, not general host load** (added
> after a peer session asked the right question and I measured it). All `tester-unified` lanes inherit
> `cpus = "3"` from `[environments.tester-unified.resources]` (`run-gate.root.toml:39`). So the two
> co-admitted suite lanes were not two containers each taking 3 vCPUs — they were **two containers
> sharing ONE 3-vCPU allowance**. 1.79× is therefore a per-container CPU-collapse factor specific to
> lanes that inherit the SAME environment cap. It must NOT be ported to a shape where each container
> carries its own `--cpus` cap (e.g. three `--cpus 3` r2 shards on an 8-core host): that is a
> cap-sum-over-physical-cores problem, a different regime with a different factor.
>
> **The structural cause both shapes share: admission is MEMORY-ONLY.** `remote-gate.sh:177-186`
> weighs a lane purely by MiB — there is no CPU term in the weight computation at all (zero grep hits
> for cpu in that block) — and `scripts/netcup/runner/remote-gate.py` has no CPU admission either
> (zero hits). The slot model therefore cannot see CPU over-subscription in ANY shape; it never was a
> brake on it. PSI is the only real brake, exactly as the operator's 2026-11-24 override comment says.
> This is why the suite's one-slot weight is the wrong lens: the suite does not contend for RAM
> first, it contends for CPU.
>
> **Why admission let two 665-mutant suites run at once.** The live override
> `/home/vscode/controller/.env.controller.local:28-29` sets `CONTROLLER_REMOTE_SLOTS=8` over
> `CONTROLLER_REMOTE_BUDGET_MB=32768` (the operator's 2026-11-24 decision, comment at `:25-27`:
> *"8 slots over 32 GiB keeps the weight ordering but lets lanes run side by side; remote-gate.py's
> --wait-psi stays the brake"*), so one slot is 32768/8 = **4096 MiB**. The suite declares
> `resources.memory = "4g"` (`scripts/controller/run-gate.toml:26`) = **exactly 1 slot**. Two suite
> gates therefore fit side by side by the admission model's own arithmetic.
>
> **And the suite IS R2-class work wearing an ordinary name.** `tests/run-suite.sh` runs
> `mutation-runner.sh` and `test-mutations.sh` (`:59, :85, :182, :185`) — a 665-mutant campaign. The
> R2 weight class is chosen by LANE NAME (`remote-gate.sh:215`,
> `r2|mutation|self-qualification|campaign`), and the name here is `suite`, so it never matches and
> takes the unknown-ordinary-lane weight of one slot. `remote-gate-weights.tsv.example` states the
> rule the other way round: *"R2-class lanes … are deliberately NOT listed: their weight is the
> declared cap (workers grow over a long run)"* — the suite is an R2-class lane whose declared cap is
> an ordinary lane's number.
>
> **No measured peak exists to fix it with.** `run-gate footprint suite` reads
> `scripts/controller/.run-gate/history.json` and reports *"(no lane has a completed, profiled run in
> its history yet)"*; `lanes: {}`. There is no committed `run-gate.footprint.json`, and the live
> weights table (`$CONTROLLER_PROGRAM_DIR/codex/remote-gate-weights.tsv`) has no
> `scripts/controller:suite` row. So the correct weight for this lane is currently **unknown**, not
> "small" — and the fix is to measure it (`run-gate footprint suite --write`) rather than to guess a
> bigger `memory =` in the toml.
>
> **OPERATOR DECISION 2026-12-16, superseding "Wanted" (1):** R2-class runs are **deferred for
> now** — run them sparingly, only on worthy release candidates; focus on development. Do **not**
> raise the 90m budget and do **not** widen admission as the fix. The relevant rule while developing
> is therefore: a `suite` lane is R2-class, it is expensive, and at most ONE may be in flight.
>
> **What survives from the original entry:** (2) `result.json` should carry the mutation progress so
> `BUDGET_EXCEEDED` cannot be read as a verdict on the code, and (3) a resumable re-run should reuse
> the assay state. Both stand, and (3) is now MORE important, not less: the deferral above means the
> cheap development gates are the normal path, so a suite lane that restarts from zero on its rare
> releases pays the whole cost twice.
>
> **The "Interim rule" at the end of this entry also survives unchanged** (BUDGET_EXCEEDED with 0
> SURVIVED / 0 FAIL = UNPROVEN, not failed), and `rgw-…080754` on `4d684f3f4` was confirmed
> UNPROVEN by this measurement: 490 KILLED, **0 SURVIVED, 0 FAIL**.

**State:** open, MEASURED 2026-12-16 on two live gates · **Severity:** medium (a green lane is
reported as a failure, which either blocks a good branch or trains controllers to re-run until it
squeaks under the cap) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/run-gate.toml:5-20`
(the budget and its rationale), `scripts/controller/tests/mutate-sources.py`,
`scripts/controller/tests/run-suite.sh`

**Problem (measured).** Two `suite` gates ran on 2026-12-16, both on `scripts/controller`:

| run | sha | wall | verdict |
|---|---|---|---|
| `rgw-20261216T061644` | `8c70223cd` (AGC-33) | 06:17:10 → 07:39:09 = **81m59s** | **PASS** |
| `rgw-20261216T072917` | `65a75c463` (AGC-39) | 07:29:41 → 08:59:52 = **90m11s** | **BUDGET_EXCEEDED** |

The AGC-39 lane was **still killing mutants when SIGKILL arrived**: `lane.log` ends with an unbroken
run of `KILLED:` lines (577 KILLED, **0 SURVIVED, 0 FAIL**), and the run-gate message itself says
`lane budget exceeded; assay state is resumable`. So nothing was wrong with the branch;
**the budget ran out while the work was progressing**.

**Why it is not flakiness, and not "load":** the 81m59s PASS was ALREADY 91% of the 90m budget, so
there was under 8 minutes of headroom before this run. AGC-39's branch adds **135 lines across 4 test
files** (`test-ctl-compact.py` +104, `mutate-sources.py` ±56, `test-compact-resume.sh` ±16,
`test-pi-review.sh` +2) — i.e. it adds mutants to a mutation stage that was already near the cap. The
budget comment at `run-gate.toml:5-20` states the rule is "slowest measured time x 1.6"; that
measurement predates this suite's growth, and the SAME comment says "a run that needs more than this
would be a real regression in the suite's cost and should be investigated, not absorbed here" —
which is exactly what this is: the suite got more expensive, so the OLD number no longer fits.

**Wanted.**
1. **Re-measure and re-derive the budget** from the current suite: record the wall time of a PASSing
   run on current main (`8c70223cd` at 81m59s is the newest PASS — use it as the floor) and set the
   budget by the SAME x1.6 rule applied to a branch that adds tests, i.e. ~130-140m, with the
   derivation written into the comment as the existing one is. **Do not silently absorb it** — either
   the budget moves with its reason, or the suite's cost is cut.
2. **`BUDGET_EXCEEDED` must not read as a verdict about the CODE.** It already carries
   `lane budget exceeded; assay state is resumable`; `result.json` should say so too, for example
   `verdict: BUDGET_EXCEEDED, progress: {killed: 577, survived: 0, failed: 0}` — a controller reading
   `result.json` alone (the documented way, AGC-40) currently cannot tell a hung lane from a
   healthy-but-slow one.
3. **A resumable re-run must reuse the assay state** rather than restart from zero. The runner says
   "assay state is resumable"; if the gate wrapper does not exploit that, every over-budget branch
   pays the whole cost twice, which is how a 90m cap becomes a 3h turn.

**Not in scope:** shrinking the suite by deleting mutants (a mutation that survives is evidence),
and AGC-39's own code (its lane had 0 SURVIVED when killed).

**Interim rule for this controller, until (1)-(3) land:** a `BUDGET_EXCEEDED` with 0 SURVIVED and 0
FAIL in the tail is treated as **UNPROVEN, not failed** — it is neither a PASS (no complete lane ran)
nor a rejection of the branch. Say so in the handover; do not merge on it and do not re-dispatch a
fix for it.

## AGC-52 — the estate header is BUILT and INJECTABLE and nothing injects it; monitors live only in prose

**State:** implemented 2026-12-17 (steps 1-5 of the decision doc §6) on branch
`agc52-monitor-20261216`; gate: agctl `tests` PASS @`d9e2af2d0`
(`rgw-20261217T044951-p3970609-tests-v1001`), `scripts/controller` `suite` PASS @`449685835`
(`rgw-20261217T071148-p288790-suite-v1001`). Awaiting the series review; not merged, not released.
**Residual (named, not fixed here):** (1) the pi harness's deny path is the `tmux-guard` CLI, not a
PreToolUse event, so it records no `blocked-call` line yet (the decision names the PreToolUse hook);
(2) `<state>/hooks/estate-<session>-<who>.json` is not pruned by `prune()` (one small file per
session/agent, and pruning it would silently re-baseline the digest). · **SUPERSEDES the 2026-12-17
refinement** (which measured `--digest`, the `watch` record and the hook join as MISSING: all three
are now built, so that reading is historical). · **Originally open**,
operator-directed 2026-12-16 (*"session should always be started steerable ... `agctl`
would notice via its event / monitor system inform you as controller at some time ... injects/supplies
them batched to the agent for more efficiency"*) · **Severity:** high (a controller must poll for what
the estate already computes, and its watches die with its context window) · **Owner:** vbpub-agctl ·
**Links:** `agctl/src/agctl/estate.py::render_header` (:673, built to `DESIGN.md` §8 1d), `DESIGN.md:170`
(the spec: "the same hook appends it to `additionalContext` on change only, digest in its state dir,
cap 4 KB"), `DESIGN.md:24` ("monitors are not readable by agctl, so the header prints `monitors: see
prose`"), `scripts/controller/hooks/ctx-hooks.py` (the delivery path, **zero** references to the header),
`agctl/src/agctl/jobs.py` (`job register`/`subscribe --follow --wait`, the persistent registry), the
decision doc `docs/design/agctl/DECISION-2026-12-16-monitor-subscriptions.md`, AGC-50, AGC-51, AGC-43

**Problem.** THREE pieces exist and are unused together:
1. **`render_header` is implemented and explicitly designed for this** — deterministic, bucketed, 4 KB
   cap, "an unchanged estate prints byte-identical text, which is what lets the hook emit it only when
   the digest changes".
2. **The hook is a PROVEN delivery path** — context-pressure notes already reach the model through it
   with no polling.
3. **`agctl job register`/`subscribe` is a persistent monitored registry** that "survives the session"
   (`jobs.py:126`).
The join is missing: `ctx-hooks.py` never calls the header, and a controller's monitors are prose, so
they do not survive a compaction and no successor can read them (`DESIGN.md:24`).

**Wanted** — the five steps and their witnesses are in the decision doc §6. In one sentence: a session
SUBSCRIBES (registry), agctl COLLECTS (one derivation, cached), the hook DELIVERS a time-batched bounded
digest on change only, covering four triggers: a gate verdict that is not PASS (including
`BUDGET_EXCEEDED` marked UNPROVEN when 0 SURVIVED/0 FAIL, AGC-51), a run that ended and nobody acted on
(SUCCESS/UNCOMMITTED/YIELD/NO-REPORT/BLOCKED), a run stalled or a tool hung, and a launch that is
unsteerable (`.transport`, AGC-50) or a tool call blocked by a permission/safety check.

**HARD CONSTRAINTS (binding, in the decision doc §5).**
- **Silence must be EARNED**: an unchanged estate emits nothing, so a COLLECTOR FAILURE must emit a
  FAILED line — otherwise "nothing changed" and "the watcher is dead" are the same message.
- **The hook runs on EVERY tool call.** Its per-call cost is MEASURED before shipping, never asserted;
  the digest path uses a cached collector result with a time-sliced refresh.
- **Never an interrupt and never an auto-accept.** The digest accumulates and is reported at a batch
  boundary (`CTX_ESTATE_BATCH_SECONDS`, configurable, "start bucket time from first event, wait x
  minutes, then report all"). A blocked tool call is RECORDED (content-free) and reported; nothing may
  auto-approve it.
- **This REPLACES the harness's per-event monitor chatter for this class** rather than adding a second
  one — one gate finished, a branch merged and a lease freed in the same minute are ONE digest.

**Sequencing:** after AGC-43 (a readable plan gives the collector its plan source; same "one derivation,
many readers" shape). Steps 1-5 each carry their own witness in the decision doc.

**Observed cost of NOT having it (this session, 2026-12-16):** a gate that hit `BUDGET_EXCEEDED` while
healthy, a run that ended UNCOMMITTED with 13 staged files, and a healthy-but-slow gate misread as
flaky — each was discovered by polling, and the last two would have been noticed by a digest before a
successor started over.

## AGC-53 — `job-check.sh` cannot audit the trailer of an `openai-codex-*` run, so the trailer audited is the one the BRIEF asserted

**State:** FIXED 2026-12-17 (`c4e40c877`), gating — originally MEASURED 2026-12-16 by the `wp-aio`
controller on its own runs and verified here. **All four wants are built**: (1) the route→trailer
`case` is no longer the authority — a recorded model is, and `openai-codex-*` is a NAMED refusal
rather than `unknown route`; (2) BRIEF-TEMPLATE §6 is keyed on the route and states the subscription
rule; (3) `<run>.model` is recorded at launch (`h-pi-job.sh`) so RECORDED MODEL is compared with the
COMMIT TRAILER, and `unknown` REFUSES; (4) witnesses assert both directions plus the two refusals,
and both counterfactuals fail on the old code. **The `.model` record is the durable join this entry
predicted;** the agent-dir `settings.json` remains the source the launcher reads it from. ·
**Severity:** high (the trailer is the commit's provenance marker, and the audit checks a value the
brief chose rather than the model that actually ran) · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/job-check.sh:95-121` (the route→trailer `case`), `lib.sh:1065` (the `luna`
trailer), `scripts/controller/tests/test-job-check.sh`, BRIEF-TEMPLATE §6 (the trailer table),
AGC-33 (the same two-vocabulary defect one level UP), AGC-47

**Problem (peer evidence, re-checked against the route table).** Route, model and trailer are three
vocabularies with no join, and the audit uses the wrong one:

- `job-check.sh:95-121`'s `case` arms are `luna|sol|deepseek|deepseek-volker|deepseek-github2|
  deepseek-pi|deepseek-pi-volker|deepseek-pi-github2|opencode|claude|any|none`. There is **no
  `openai-codex-*` arm**, so `job-check.sh <run> <wt> openai-codex-github2` exits 2 `unknown route`.
- The measured runs' own streams carry model **`gpt-6-luna` only** on routes
  `openai-codex-github2` and `openai-codex-volker`.
- Their briefs instructed `Co-Authored-By: Codex deepseek-v4.1-flash`, and all 7 commits carry it.
  The peer had to pass `deepseek-pi-github2` — the trailer the BRIEF asserted — to get
  `trailers OK`. So the audit CONFIRMED a false statement.
- `lib.sh:1065` already resolves a `luna` trailer, so the model→trailer half EXISTS; the missing
  half is exactly the route→model join.

**Wanted.**
1. `job-check.sh` gains `openai-codex-github2 | openai-codex-volker` arms resolving to the
   gpt-6-luna trailer (`lib.sh`'s existing one — do not add a second `luna` spelling).
2. **BRIEF-TEMPLATE §6's trailer table becomes keyed on the ROUTE the launcher accepts**, and states
   that a subscription route runs `gpt-6-luna` regardless of the `openai-codex-*` name, so a brief
   cannot instruct a trailer the model cannot justify.
3. **The durable join is the run, not the route:** AGC-50's `.transport` record establishes the
   pattern; a `.model` record written at launch (the model the argv actually selected) would let
   `job-check` compare RECORDED MODEL vs COMMIT TRAILER, which is the audit that should exist. If a
   model is unknown at launch, say `unknown` and REFUSE the trailer audit rather than guessing.
4. **Witnesses:** a synthetic run on `openai-codex-github2` passes the trailer audit when its commits
   carry the `luna` trailer, and FAILS when they carry the deepseek one (today's behaviour inverted).
   Plus an `unknown` model must be a named refusal, never a silent pass.

**Do NOT rewrite the 7 existing commits.** The trailer is a provenance marker; a wrong one is
corrected by recording the mismatch in the run's report and fixing the NEXT dispatch. History
rewriting would replace evidence with a claim.

**Related, same day:** AGC-47 is the SAME class in the review path — a codex-subscription
implementer cannot be resolved by `--implementer-run` because the resolver's arms are deepseek-only.
Both want one route→(model, trailer, subscription) join, so fix them together if the join lands once.

**ADDENDUM, measured 2026-12-16T09:25Z by the `wp-aio` controller — THE JOIN IS THE ENV DIR, and both subscription routes run the SAME model.**

The reader needed to resolve a route to its model is the route's own suffix → `$HOME/.pi-codex-<account>/settings.json`, because `pi-impl.sh:125` derives `PI_CODING_AGENT_DIR` from that suffix. Measured:

| path | size | `defaultModel` |
|---|---|---|
| `~/.pi-codex-github2/auth.json` | 2038 B (live) | `gpt-6-luna`, `defaultThinkingLevel: xhigh` |
| `~/.pi-codex-volker/auth.json` | 2037 B (live) | `gpt-6-luna`, `defaultThinkingLevel: xhigh` |
| `~/.codex-opendesign-*` homes | auth.json **2 bytes** (logged out) | — not the join |

So (a) the model is READ from the pi agent dir's `settings.json`, not hard-coded per route, and (b)
**both subscription routes currently resolve to `gpt-6-luna`**, so a `luna` trailer arm for both is
correct TODAY but must not be hard-coded as a fact about the route -- it is a fact about the account's
settings, and a later model change in that file would silently invalidate a hard-coded trailer.

**Revised wanted (supersedes item 1's hard-coded pair):** `job-check.sh` resolves the route suffix →
`~/.pi-codex-<account>/settings.json` → `defaultModel`, then maps that model to `lib.sh`'s trailer
(`luna` already exists). Two arms as a literal pair still ships a false fact; reading the settings is
the join. The peer also confirmed `job-check <run> <wt> luna` already works, so only the ROUTE arm and
this resolver are missing.

**The trap to write down (it cost the peer several probes):** the `~/.codex-opendesign-*` homes are
LOGGED OUT (2-byte auth.json) and are NOT this join; the live ones are `~/.pi-codex-<account>`. And
the falsity was in the BRIEF the controller wrote, not in the agent -- the agent signed exactly what it
was told, so the failure is a controller-side contract defect, not an implementer error.

## AGC-54 — `remote-gate.sh`'s documented `[-- extra run-gate args...]` cannot deliver a LANE-level flag; the second `--` it needs is undocumented

**State:** FIXED 2026-12-16 (worktree `.worktrees/agc54-dashdash`, agent run `agc54-dashdash-20261216`), MEASURED
2026-12-16 by the `vbpub-54` peer session on a real six-shard launch, mechanism re-verified HERE against the source
before the fix · **Severity:** medium (every caller that needs a lane-level flag —
`--shard K/N` above all — loses a whole multi-shard gate to a 2-second ERROR and cannot tell why from
the usage line) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/remote-gate.sh:98-110` (the
`extra` strip loop), `:315` (the single `--` insertion), `:310-314` (`run_args`),
`scripts/netcup/runner/remote-gate.py:683` (`EXTRA=(@@EXTRA@@)`), `:903`
(`args+=("${EXTRA[@]}")`), `:1567` (`r.add_argument("extra", nargs="*")`), AGC-49 (same file, same
"the wrapper's argv contract is not what it looks like" family)

**Fix (wanted 1 + 3, 2026-12-16).** The rendered job now inserts run-gate's end-of-options marker itself —
`if (( ${#EXTRA[@]} )); then args+=(-- "${EXTRA[@]}"); fi` in `JOB_TEMPLATE`, so `--shard` lands in run-gate's
`lane_args` (run-gate splits its argv at the FIRST `--`) and never in its option parser. BOTH layers strip a
caller-supplied leading `--` (`remote-gate.sh`, after its arg loop; `lane_extra()` in the runner, also applied in
`cmd_run` so `meta.json` records the normalised array), so the ONE-marker form and the old two-marker workaround
produce the same `EXTRA` and the same argv — a caller who typed the workaround does NOT get a doubled separator.
Both layers are needed because `remote-gate.sh` is read from its checkout while the runner is snapshotted from
`CONTROLLER_REMOTE_GATE_PY_REF` (`origin/main`). The usage line now reads `[-- extra lane args]` -- exactly what the
argv does, every word after `--` being a LANE word -- and the two-marker spelling is documented only as an
equivalent, not as a requirement.
`CONTROLLER_REMOTE_DRYRUN=1` prints `remote-gate.sh: EXTRA [<word>]...` and `remote-gate.sh: run-gate argv:
<lane> [<--base> <sha>] [<--> <extra...>]`, so a wrong pass-through shows before anything is sent. Tests:
`scripts/controller/tests/test-remote-gate.sh` (both spellings through the wrapper + the three dry-run shapes),
`scripts/netcup/tests/test_remote_gate_repos.py::test_one_marker_pass_through_delivers_a_lane_flag` (the argv the
rendered job really passes; its one-marker assertion is false on the pre-fix template). The mutation target of
`remote-gate-base-after-pass-through.py` was re-spelled to the new template lines (same single property: base placed
before the pass-through), so the mutant count is unchanged.

**Problem (measured).** The documented pass-through form is

```text
remote-gate.sh <host> <pdir> <lane> <sha> [-- extra run-gate args...]
```

and it works for flags run-gate itself understands. It FAILS for a flag the LANE must receive. The peer's
case is the cmru `r2` shard launch:

```text
remote-gate.sh r1002 cmru r2 <sha> --base X --collect-store cmru/.assay -- --shard 2/8
```

All six shards returned `verdict=ERROR exit_code=2`, reason
`"--shard, --merge-shards, … are assay-only; lane 'r2' has kind 'command'"`.

**Mechanism, re-verified here.** `remote-gate.sh:315` renders
`${extra[@]+-- "${extra[@]}"}` — that inserts the `--` separator exactly ONCE, and it separates
remote-gate.py's own arguments. The caller's `--` is *already consumed* by the arg loop, so the python
side records `EXTRA=['--shard','2/8']`; then `remote-gate.py:903` does `args+=("${EXTRA[@]}")`, putting
`--shard` immediately after the LANE word in run-gate's argv, which is exactly run-gate's own option
position. run-gate therefore rejects it.

The form that works needs a SECOND marker from the caller:

```text
remote-gate.sh r1002 cmru r2 <sha> --collect-store cmru/.assay -- --base X -- --shard 2/8
```

The second `--` survives the strip loop (`remote-gate.sh:98-110` keeps unrecognised elements in `kept`
verbatim), so EXTRA becomes `['--','--shard','2/8']` and run-gate sees its end-of-options marker before
the lane flag. The peer confirmed it by reading `extra` in each run's own `meta.json`: working run
`['--','--shard','2/8']`, failing run `['--shard','2/8']`.

**Second defect — the dry run cannot catch this.** `CONTROLLER_REMOTE_DRYRUN=1` printed
`slots [1] of 8 … dry run, nothing sent` for the BAD argv and the real launch then failed seconds later.
Dry-run validates slots and the commit; it does not echo the resolved EXTRA array, so the one thing a
dry run is most needed for — "what argv will actually reach the lane" — is the one thing it does not
show.

**Wanted.**
1. Make the ONE-marker form work by construction: insert the separator before EXTRA in the rendered job
   (`remote-gate.py:903` → `args+=(-- "${EXTRA[@]}")`, or strip a caller-supplied leading `--` so both
   spellings converge on the same argv). Callers should not have to know a second `--` exists.
2. Failing (1), the usage line must state the two-marker form explicitly, with the cmru `r2 --shard`
   example, and the reason (the first `--` belongs to remote-gate.py).
3. `CONTROLLER_REMOTE_DRYRUN` should print the resolved `EXTRA` array (and the rendered run-gate argv)
   so a wrong pass-through is caught in 2 seconds instead of after six shards fail.

**Not in scope:** the cmru `r2` lane declaration (the peer worked around it and recorded it in its own
state), and `--collect-store` / `--store-max-mib`, which are validated by the wrapper itself
(`remote-gate.sh:64-72`) and behaved correctly.

## AGC-55 — gate admission is MEMORY-ONLY, and the in-flight key silently ADOPTS a running lane instead of refusing a second one

**State:** **CLOSED 2026-12-17 by MEASUREMENT — all three wants are on `origin/main`, and the one residue
is NOT a controller fix.** (1) duplicate refusal: `remote-gate.sh:2d` keys a CLAIM per run (name, host,
project_dir, lane, commit, owner pid **and that process's START time**), a claim is LIVE while unfinished, a
**reused pid reads DEAD** because the start time is the identity, and `--adopt` is the explicit opt-in. (2) the
CPU term: `CONTROLLER_REMOTE_CPUS` → `unit_cpu`, weighed by **MEASURED** demand from `run-gate.footprint.json`
and **explicitly NOT by declared `resources.cpus`**, citing the peer's 0.3-0.9 vCPU samples and the ~3x cap-sum
overstatement this entry's own sharpening demanded avoid; a lane with no measurement adds no CPU weight and the
admission line says so. (3) liveness: `remote-gate-liveness` + `remote-gate-claims`. **AGC-30's surviving #10
clauses close with this:** the lock is still per-HOME (`$CONTROLLER_HOME/remote-gate-locks`), but a foreign
home's run is now VISIBLE via the claim and a duplicate is REFUSED, which is what the review's clause was about.
**RESIDUE (want 3's artefact), and it is run-gate/netcup infrastructure, not `scripts/controller`:**
`cd scripts/controller && run-gate footprint suite` answers *"no lane has a completed, profiled run in its
history yet"*, so `lanes: {}` can never fill. Cause measured twice: the `suite` lane declares **no
`resource_observer`**, and the plugin that writes a profile needs `RUN_GATE_PROFILE_DIR` **and** a mounted
cgprofile observer socket (`ASSAY_RESOURCE_OBSERVER_SOCKET`) — `grep resource_observer|OBSERVER_SOCKET|PROFILE_DIR
scripts/netcup/runner/remote-gate.py` returns NOTHING and the wrapper plumbs nothing; remote-gate also runs each
lane in a THROWAWAY checkout that is deleted, so no profile could reach this store even if measured.
**Do not "fix" this by inventing a `cpu_cores` value — that is the made-up default the kit refuses.**
Originally MEASURED 2026-12-16 (two independent workers, same day) · **Severity:** high (was) · **Owner:** vbpub-agctl +
run-gate · **Links:** `scripts/controller/remote-gate.sh:177-186` (the memory-only weight),
`scripts/netcup/runner/remote-gate.py` (no CPU admission), `run-gate.root.toml:39` (`cpus = "3"`
environment cap), `run-gate`'s in-flight record key (`(project_dir, lane)`), AGC-51 (the measurement
that exposed the first half), AGC-54 (the argv trap, same family: the wrapper's contract is not what
it looks like), KI-247 (the shared `.assay` collision the peer hit alongside it)

**Two defects, one root cause: the gate model accounts for the wrong resource and cannot see a
duplicate.**

**1. CPU is not in the admission model at all.** `remote-gate.sh:177-186` computes a lane's weight
purely in MiB against `CONTROLLER_REMOTE_BUDGET_MB`; there is no CPU term in the weight computation
(zero grep hits in that block) and `remote-gate.py` has no CPU admission (zero hits). Meanwhile every
`tester-unified` lane inherits `cpus = "3"` (`run-gate.root.toml:39`), so all such lanes SHARE one
3-vCPU allowance. Consequence, measured: two co-admitted suite lanes ran the identical TAP subtest a
median **1.79× slower** (worst 3.9-5.7×) while admitting perfectly happily, because neither the
slot count nor the MiB weight saw a problem. PSI is the only brake, and PSI is memory pressure, so it

> **SHARPENED AFTER A PEER MEASUREMENT 2026-12-16T11:20Z — declared caps OVERSTATE real demand by
> ~3x, so the scheduling unit must be MEASURED demand, not the cap sum.** The `vbpub-54` peer sampled
> its own `--cpus 3` r2 lanes with `docker stats` (three samples each) and got 26/34/67% and
> 63/72/89% **of ONE core** — about 0.3-0.9 vCPU each against a 3-vCPU cap. Mutation is serial (one
> candidate, one pytest), so a lane cannot exceed ~1 core while busy. Two such lanes are ~1-1.5 vCPU
> of 8. Its remote workers at 3 lanes each therefore likely peak near 3 cores on 4, not the 9-on-4 the
> cap sum predicts. **Consequence for this entry:** the defect below is real (admission sees no CPU at
> all), but the FIX must not simply weigh lanes by `resources.cpus` — that would reproduce the cap
> sum's 3x overstatement and over-serialize a campaign. The fix is to record and weigh MEASURED
> demand, which is exactly what `run-gate footprint` exists to produce and which currently reports
> `lanes: {}` for `scripts/controller`.
>
> The peer also withdrew its competing explanation for its own attempt-4 tail on the strength of this
> entry, which was the opposite of intended: **the 1.79× here is an over-subscription factor for
> containers sharing ONE environment cap, and it is NOT evidence about a shape where each container
> carries its own cap.** Stated so a later reader does not port it twice: I already made that
> mistake once by calling it plain "contention".
does not fire for CPU collapse.

**2. A second lane with the same `(project_dir, lane)` is ADOPTED, not refused.** Reported by the
`vbpub-54` peer and reproduced in its campaign: run-gate keys its in-flight record by
(project_dir, lane), so a second launch in the SAME worktree prints
`following … no new container was started` and attaches to the existing container. Both runs then
show a live log, so **the failure looks exactly like success**. Two shards of one campaign cannot
exist in one worktree without either a distinct worktree per shard or a distinct lane name; the peer
used distinct worktrees, which also incidentally avoided the shared-`.assay` collision (KI-247).

**Why this matters beyond the two incidents: `fleetd` cannot schedule on this model.** THREE
preconditions, and all three are currently missing: (i) a scheduler needs a truthful occupancy
signal, and a memory-only weight is not one; (ii) it needs a duplicate launch REFUSED, not silently
collapsed into the existing run; and (iii) **it needs liveness during a run, which `remote-gate`
does not give the caller at all** (reported by the `vbpub-54` peer, which tried and failed to obtain
proof of life out of band). Until return, a run directory holds only `job.sh` and `meta.json`, and
the client log stops after printing the lane argv — so a caller cannot distinguish "working" from
"wedged" without out-of-band access, which is exactly the distinction a scheduler must make.

> **LIVENESS IS THE OBSERVABILITY PRECONDITION, not a third peer item** (the `vbpub-54` peer's
> argument, which is the sharper form and I take it). The other two defects are currently
> UNDETECTABLE FROM THE CALLER'S SIDE precisely because there is no per-run progress channel: a
> controller cannot see that it over-admitted, because it has nothing to compare its own declaration
> against, and a wedged run and a working run present identically. So fix (iii) first and (i)/(ii)
> become measurable in the field; fix (i)/(ii) without (iii) and they will keep being discovered by
> accident, as these two were. This also explains the peer's own reading, which is worth recording as
> the confirmation that the lock scope is not academic: when it launched six remote shards it read
> `admitted, PSI ok (waited 0s)` as proof the host was safe to take them, and it was not that — it had
> serialized against its OWN home's locks and its OWN declared budget. Two controllers with different
> homes would each have been told they were fine. Its campaign survived only because PSI stayed 0.1-3.3
> throughout, i.e. by luck of the real load, not by any guarantee the admission gave it.

**Wanted.**
1. The in-flight record must REFUSE a second same-key launch by default (exit non-zero, naming the
   existing run), and offer adoption only behind an explicit opt-in flag. Silent adoption is the
   dangerous default; a caller that wanted a second run must not have to discover a container someone
   else's launch is already holding.
2. Admission must gain a CPU term: either weigh lanes by declared `cpus` against the host's core
   count (so N lanes in one environment inherit the SHARED cap rather than each assuming it), or
   record a per-environment CPU budget the way the MiB budget exists now.
3. Whatever is chosen, record the measured peak per lane (`run-gate footprint <lane> --write`,
   currently reporting `lanes: {}` for this project) so the weights are measurements, not guesses.

**Not in scope:** the peer's campaign shape, which is a deliberate window trade and not this entry's
business; and AGC-51's suite budget, which the operator has deferred.

## AGC-56 — the only way to read admission occupancy is an mtime, and it LIES in both directions

**State:** DONE 2026-12-16 in `d72ca0dbf` (verb + holder record + the trap in the header, witnessed by
`tests/test-gate-occupancy.sh`); the per-HOME reconciliation stays open as AGC-30 · MEASURED 2026-12-16 by
two sessions independently, twice-wrong before it was right ·
**Severity:** high (it is the same observability hole as AGC-55's third precondition, and it produced
two contradictory reports of the SAME host within one hour) · **Owner:** vbpub-agctl ·
**Links:** `scripts/controller/remote-gate.sh:224-247` (the lock files and `close_slots`),
`:315-316` (`PIPESTATUS` wait), AGC-55 (the memory-only/liveness family), AGC-54

**Problem.** Admission state exists only as `flock`s on
`$CONTROLLER_HOME/remote-gate-locks/<host>.{admit,slotN}`, and there is no verb to read it. Every
attempt to answer "who holds this host" therefore falls back to **file mtimes**, which measure when
a lock file was last OPENED, not whether it is HELD. Both directions are wrong:

- **False "held".** After a run finishes, the slot file keeps the mtime of its last open, so a
  reviewer reading `ls -la --time-style` sees an old mtime and concludes a lane is still holding it.
  The `vbpub-54` peer reported *"slot5-7 untouched since 08:08"* — they were not held by its lanes at
  all; its own launch lines said `slots [1]`, `[2]`, `[3]`.
- **False "free".** Mtimes cannot show a *currently held* lock either: the same files were then
  reported as *"all eight v1001 slots read FREE while my clients are alive"*, which was also wrong.

**The measurement that settles it (neither mtime nor `/proc/locks`).** `flock` on a file is released
when its last fd closes; `/proc/locks` lists inode locks but not in a form this grep reaches
(`grep -c <inode> /proc/locks` returned 0 for inodes that were provably held). The reliable read is
the holding PROCESS's open file descriptor: count `/proc/<pid>/fd/*` links whose target is the slot
path. Measured on v1001 at 12:25Z — `slot1 open_fds=1`, `slot2 open_fds=1`, `slot3 open_fds=1`,
`slot4 open_fds=0`, `slot5 open_fds=0`, i.e. exactly three held, matching the peer's three live
shards. The same method is what disproved the release-at-launch theory below.

**A wrong mechanism that was believed for an hour, and why it matters.** The peer proposed that
`remote-gate.sh` RELEASES slots at launch because `:315` runs `close_slots` inside BOTH halves of a
pipeline `( … ) | ( … )`, making `:247`'s explicit "children must not inherit" guard moot. It is
tempting and it is **FALSE**: closing fds in a SUBSHELL does not release the PARENT's lock (the parent
still holds its descriptor, so the kernel lock persists), and `:316` `rc=${PIPESTATUS[0]}` WAITS for
the runner, so the wrapper is alive for the run's duration and holds its slots throughout. Verified
by the `open_fds` counts above, which show slots still held mid-run. **Recording the wrong
explanation because it is the one a careful reader will independently re-derive from `:315`+`:247`.**

**Wanted.**
1. A read-only verb (`ctl gate-slots` / `remote-gate.sh status --occupancy`) that answers per host:
   which slot indexes are held, by which PID/run name, since when, and what weight each declared. It
   must read `open_fds`-style truth (or the holder's own record), never an mtime.
2. `remote-gate.sh` should write the holder's identity (`pid`, `run name`, `weight`, `started_utc`)
   beside the slot file when it acquires it, and remove it on release — so occupancy is a RECORD,
   not an inference from filesystem metadata.
3. The trap must be stated where a caller will meet it: **`ls -la` on a slot file answers a different
   question than "is it held"**, and `grep` on `/proc/locks` will tell you it is free when it is not.

**A CHEAP, SOUND METHOD EXISTS AND WAS OVERLOOKED (peer, verified against my own counts).**
`flock -n "$slotfile" true` answers occupancy directly and is the cheap read — it AGREED EXACTLY
with the expensive `/proc/<pid>/fd` count (slots 1-3 HELD, 4-8 FREE) on both hosts at 11:32, 11:39
and 11:42. So a new verb is a convenience, not a necessity. What was actually missing was **trusting a
method only after a second independent method agreed with it**, and this entry's real defect is
therefore narrower than first written: mtime and `/proc/locks` are unusable, `flock -n` and open-fd
counting are usable, and nobody had checked two of them against each other.

**The peer's own numbers show how bad mtime is**: `v1001.slot5` carries mtime `08:08:48` and is FREE,
while `slot1..4` all carry `11:17:31` and slots 1-3 are HELD, 4 FREE. **The same mtime value covers a
held and a free slot.** It is not merely uninformative, it is actively wrong.

**THE SHARPEST LESSON, and the one to pin:** the peer produced TWO CONTRADICTORY readings of the same
command 25 minutes apart ("slots 1-3 held by someone else's work", then "all eight FREE") and did not
notice they disagreed — which is precisely what let the release-at-launch theory survive as long as it
did. *A reader who is told occupancy is unknowable stops checking it, and then contradicts himself
without noticing.* That is the hazard this entry should prevent, more than the missing verb.

**Correction to this entry's framing, accepted from the peer:** the co-residency itself was NOT a
broken guarantee. Its three shards legitimately took slots 1-3 and the `wp-aio` suites were admitted
to genuinely FREE slots 4-8. That is admission WORKING, and it matches the operator's stated
overcommit-by-design rule with PSI as the only stop signal. The defects above stand; "admission let
things run together" was never one of them.

**Implemented 2026-12-16 (`d72ca0dbf`, `scripts/controller`).** `remote-gate.sh status --occupancy [host]`
(`ctl gate-slots` forwards it unchanged) answers want 1: per slot `HELD` with the holder's `pid`, `run`,
`weight`, `started_utc` and `controller_home`, or `FREE`; `STALE-RECORD` when a holder record survives a
FREE flock; `UNREADABLE` (never `HELD`) for a slot file it cannot open. The read takes each slot's flock
with `-n` and drops it at once, so a monitoring command can never hold a slot. Want 2: the acquisition
loop writes `<host>.slot<N>.holder` beside each slot it takes and `close_slots --release` removes it on
release, only in the process that owns the slots. Want 3: the header (`--help`), README, CONSUMERS and
DESIGN-GUIDE state that `ls -la` answers a different question and that `/proc/locks` reports held inodes
as free. The record carries `controller_home` so AGC-30's two-home reconciliation can attribute it later;
that reconciliation is NOT done here. `tests/test-gate-occupancy.sh` (registered in `tests/run-suite.sh`,
distinct from the local-slot `test-gate-slots.sh`) holds a slot through a REAL dry-run acquisition
synchronised on FIFOs — no clock — and asserts HELD with the holder's pid, FREE after release, the record's
removal, STALE-RECORD with a live and a reaped pid, UNREADABLE, the allow-list read and the `ctl` pass-through.

**Not in scope:** the peer's campaign (unaffected in correctness — capped lanes, low PSI stayed ~2),
and AGC-55's fix list, which this entry supplies the measurement tooling for.

## AGC-57 — the AGC-50 transport flip broke `test-pi-rpc`, and the failure was hiding because I never ran the suite

**State:** **CLOSED — FIXED AND MERGED as `9fc468477` ("the fixture owns the transport, so a shipped
default cannot break the suite"); VERIFIED IN THE CODE 2026-12-17, all three wants.** Measured
2026-16 12:45Z by the first suite gate on main after the flip · **Severity:** high (main went RED and
I told the operator it was green-until-ungated, which understated it) · **Owner:** vbpub-agctl ·
**Links:** `scripts/controller/tests/test-pi-rpc.sh`, `scripts/controller/tests/test-controller-config.sh`,
`scripts/controller/.env.controller:94` (the flip), `lib.sh` (L8's rule), AGC-50 (the flip), AGC-51

**VERIFIED, each want measured on `origin/main` rather than read from the fix's description:**
1. **The fixture owns the transport.** `test-pi-rpc.sh:92` now runs
   `sed -i '/^PI_TRANSPORT=/d' "$TEST_CONTROLLER/.env.controller"` and `:93-94` FAILS if a
   `PI_TRANSPORT` line survives, so a shipped default cannot decide a transport case again.
2. **The second occurrence is gone too.** `test-controller-config.sh` no longer hard-codes
   `TRANSPORT=print`; its expectation now reads `TRANSPORT=default`, and the file carries the
   AGC-57 note at `:44` and `:74-78` explaining why comparing the committed value proves nothing.
3. **L8 is still asserted directly**, which is the half the entry said must be KEPT:
   `test-controller-config.sh:185` "An explicitly EMPTY caller value must NOT beat the host file (L8)".
**The transferable part, unchanged:** a shipped default is a FIXTURE PREMISE, so changing one needs
the suite, not a probe. `bash -n`, a manual resolution probe and a grep are all things that do not
run 89 test files. **Fourth stale `open` heading found this way (AGC-34, AGC-35, AGC-38, AGC-57).**

**What happened.** `76bc39d9e` (AGC-50) set `PI_TRANSPORT=rpc` in `.env.controller`. It was NEVER
gated on any lane. The first suite lane run afterwards — on `f68eb8659`, which contains it — **FAILED
in 3 minutes**:

```text
FAIL: transport: the print transport lost -p (argv: --mode rpc --model
opendesign_volker/deepseek-v4.1-flash-eco --thinking high ...)
```

**The chain, verified.** `test-pi-rpc.sh:1197` launches with an explicitly EMPTY
`PI_TRANSPORT=` and asserts the PRINT argv (`-p`, `--mode json`, the `--` prompt separator). The
fixture at `:62` COPIES the repo's `.env.controller` into the test controller root, so the shipped
value is live in the fixture. `lib.sh:113,299` says an explicitly EMPTY caller value does NOT win —
it must still take the file's value, because otherwise a caller could not clear-and-fall-back (L8).
So with the file saying `rpc`, an empty caller correctly yields **rpc**, and the test's print
assertion fails.

**The test is RIGHT and my change was the wrong place to make the fix.** L8's whole invariant is
"an empty caller must NOT turn rpc into print"; the test encodes it. Flipping the SHIPPED default
changed the fixture's premise out from under it. Any test that copies `.env.controller` and then
asserts a transport is now coupled to product config.

**Why it hid, which is the transferable part.** I verified the flip with `bash -n`, a manual probe
that `PI_TRANSPORT=rpc` resolved, and a grep that `print` was deprecated — **none of which runs the
suite**. The gate was launched only later, for a different reason (the merge head), and it caught the
regression incidentally. **A default is a fixture premise; a change to a shipped default needs the
suite, not a probe.** This is the same shape as AGC-55's "filter narrower than the condition": I
checked that the code did what I intended and never checked what else depended on it.

**Wanted.**
1. The fixture must not inherit an ARBITRARY shipped transport. Either `test-pi-rpc.sh` writes its
   own `PI_TRANSPORT` into the copied `.env.controller` (the value the case under test needs), or it
   neutralises the copied file's transport line before the transport cases run. The test should
   assert the MECHANISM (precedence, L8, argv per transport) and not the current product default.
2. Audit the other test files that copy `.env.controller` (17 of them) for the same coupling: which
   assert a value that the shipped default supplies? `test-controller-config.sh` is the obvious
   second candidate and it already names `PI_TRANSPORT`.
3. Whatever is chosen, a case must ALSO assert L8 directly with BOTH file values — the existing
   `precedence-empty-rpc` case does this correctly, so the fix should keep it.

**Not in scope:** reverting the flip. `rpc` as the estate default is the operator's decision
(AGC-50); the defect is the test's coupling to it, not the default itself.

**SECOND OCCURRENCE, found by reading rather than by the suite (which stops at the first failure).**
`tests/test-controller-config.sh:52` hard-codes `RESULT_LINE='… TRANSPORT=print …'` and asserts it
against `controller_load_config`'s output in case 1 ("the committed default set alone decides every
unset key"). The shipped default is now `rpc`, so **this case fails too** — it is simply queued behind
`test-pi-rpc` in the suite's order. So the tally is TWO test files broken by one default change, and
only one was visible. **`test-controller-config.sh:153-167` is the GOOD half and must be kept:** it
asserts L8 directly (host file gives `rpc`, caller exports `PI_TRANSPORT=` empty, and `rpc` wins),
which is exactly the invariant a fixture should own.

## AGC-58 — the Claude adapter's PROSE names the shapes the corpus does not have, and three report claims are unverifiable

**State:** CLOSED 2026-12-17 — items 1, 2, 3 and 8 FIXED in code/docs with a witness each;
items 4-7 are REPORT/LIMITATION facts recorded below, not product defects. Found by the round-3
independent review of the AGC-44 fix (`6e971b1db`) on 2026-12-16, each item RE-MEASURED against
all 65 real transcripts in `~/.claude/projects/-workspaces-vbpub` (the entry said 64; the corpus
has 65). · **Severity:** low (NO shipped behaviour was wrong on any real shape; every item was
prose, a test fixture's shape, or an unverifiable report sentence) · **CLOSED-BY:**
`src/agctl/context/{claude_session,verbs}.py`, `README.md`, `docs/{DESIGN-GUIDE,CONTEXT-ECONOMICS}.md`,
`tests/context/test_verbs.py` (agctl suite 976 passed on the tree this was measured).

**What was measured on 2026-12-17, and it CONFIRMED the directions while changing the counts:**
- **item 1:** the ZERO-FIRST shape is real — **14,256** of **88,091** multi-member groups have
  first-zero/later-nonzero, and **0** carry the documented N→Z. Fixed in all three prose sites plus
  the `_group_usage` docstring; the RULE ("first member with non-zero `input_tokens`") was
  already right and is unchanged.
- **item 2:** unflagged `<synthetic>` rows are **17 of 98 = 17.3%**, not "about half" (the entry
  measured 16 of 65 by a different denominator — both agree the old 50% was wrong). 25 files hold
  a placeholder; 12 of those hold an UNFLAGGED one; 6 of 65 files begin with one. Fixed at
  `claude_session.py:33` and `DESIGN-GUIDE.md`.
- **item 3 — the entry's own premise was wrong, and the shipped condition is narrower:** the
  cold-successor invariant is `not s.rows and r['cache_read']` (`live.py:125`), i.e. a nonzero
  **cache_read** on the first request, NOT all-zero usage. Measured: **29 of 65 begin warm (refused
  whole), 22 begin cold (read whole)**. Verified end-to-end: `3d7d6deb` exits **0** with no start
  point; `0c1522f8` (input 0, cache_read 0) is **refused** with the cold-successor message —
  so input_tokens==0 is NOT the predictor. README and the module docstring now state the
  cache_read condition and both counts.
- **item 8 FIXED (the only code defect):** `_start_point` used `str.isdigit()`, which is True for
  characters `int()` rejects, so `--start-point '²'` reached a bare
  `invalid literal for int() with base 10` instead of the option's own message. Now
  `isdecimal`; witness in `test_verbs.py` asserts the adapter's sentence and that the `int()`
  message is ABSENT. Counterfactual on the old file FAILS by name; new PASSES. **A second trap
  found while writing it: the venv's editable `agctl` .pth points at
  `.worktrees/agc44-fix/agctl/src`, so a bare `pytest` grades ANOTHER tree — the lane passes
  `PYTHONPATH=src`, which must be used for any local run.**

**Recorded, NOT fixed (each is a report or limitation fact):** item 4 (`0b7364ec` / `adef3ef1` still
refuse whole-file at their model switch — do not treat them as passing whole reads); item 5
(`f3ed7304` marker-superset refusal at line 63568 is LIVE, a KNOWN LIMITATION with its file+line); item
6 (all-zero non-placeholder groups dropped, ~9% undercount, "did no work" NOT established —
needs the provider's request log; DO NOT guess); item 7 (a start point on a group's zero member
silently yields no row).
· **Owner:** vbpub-agctl · **Links:** `src/agctl/context/claude_session.py:34,110-111`,
`docs/DESIGN-GUIDE.md:209-210`, `docs/CONTEXT-ECONOMICS.md:201-202`,
`tests/context/test_claude_session.py` (`test_later_zero_usage_block_lines…`),
`agctl/docs/CONSUMERS.md`, `runs/agc44-fix-20261216-report.md`

**Why this is filed rather than fixed in the review.** The reviewer changed NOTHING on purpose:
any commit moves the head past `6e971b1db`, and the gate binds to that sha. Finding 1 is also a
wording decision across three documents plus a test comment, which is past the "small unambiguous
correction" line — so the controller words it, in the next change that touches these files.

**(1) FIXED 2026-12-17 — THE DIRECTIONS WERE DOCUMENTED BACKWARDS.** `claude_session.py:110-111`, `DESIGN-GUIDE.md:209-210`,
`CONTEXT-ECONOMICS.md:201-202` and the comment on the deepseek-shaped test all say "the first
line carries the counts and later lines are zero" (N→Z). **Measured across all 64 files: 16,475
groups are FIRST-ZERO / LATER-NONZERO and 0 are the documented pattern** (thinking block first,
`tool_use` last carries the usage — which is the same shape the report attributes to the
deepseek route). The RULE is right: "the first member with non-zero input tokens" handles both,
and `test_the_group_request_row_sits_at_the_groups_first_line` happens to encode the real Z→N
direction (which is why mutant M4 dies). **The prose and the deepseek test's fixture are what are
wrong, not the code.**

**(2) FIXED 2026-12-17 — "about half are not flagged `isApiErrorMessage`" was wrong; it is 17%, not 50%.** Measured
**16 of 65** unflagged, **49** flagged. The skip-both behaviour is right; the number is not.
(`claude_session.py:34`, DESIGN-GUIDE.)

**(3) FIXED 2026-12-17 — "a whole transcript is refused" was OVER-GENERAL (and the predictor is `cache_read`, not input).** Of 64 files, **10** have a cold first-request row and therefore read end-to-end with NO
start point; two were run through the CLI and returned **exit 0** (`5d827dcc`, `3d7d6deb`).
The correct claim is "a **warm** transcript is refused; a cold-first transcript reads whole."
README/CONSUMERS/DESIGN-GUIDE should say that.

**(4) Two report sentences are NOT REPRODUCIBLE.** The report says `0b7364ec` "now reads" — whole
file it still refuses at **line 11877** (a genuine opus→sonnet switch) and reads only with a start
point after it. `adef3ef1` likewise refuses at 18682. The refusal is the documented one-model
restriction, so this is a REPORT defect, not a code one — but a successor must not treat
`0b7364ec` as a passing whole-file read.

**(5) The marker-superset refusal is LIVE on a real file, so "measured 0 in the sample files" is
false.** `f3ed7304` (this controller's own session) is refused at **line 63568** — an `attachment`
whose `attachment.prompt` and `rendered[0].content` render the marker vocabulary
(`malformed AGCTL_STATE marker line 'AGCTL_STATE orientation_read'`). Separately **6**
AGCTL_STATE lines sit inside real `tool_result` blocks (same file, line 63854). Pre-existing, and
a caller can start after it — but record it as a KNOWN LIMITATION with the measured file and line
rather than a hypothetical.

**(6) UNKNOWN — all-zero non-placeholder groups are dropped, and "did no work" is NOT established.**
On `bd4e7b45` there are **885** all-zero groups (696 on `f3ed7304`), each with a unique
`requestRef` and timestamp, **885 with non-empty content**, most followed by a `tool_result` —
dropping them undercounts real responses by ~9% (8,860 rows vs 9,745 ids). Dropping them is
exactly what round 2 asked for (no prompt-0 rows) and is the only way past `prompt must be
positive`; what is NOT established is whether they are genuine responses or a logging artifact.
**Settled by:** whether a distinct `requestRef` ever accompanies a nonzero sibling (measured: 0
refs span zero and nonzero here) **plus** the provider's request log. Do not guess it.

**(7) EDGE — a start point on a group's zero-usage member silently yields NO row** for the real
Z→N pattern: the group becomes single-zero and is dropped. Callers normally name a `user`/uuid
boundary, but this is the one way the start point can lose a response without saying so.

**(8) FIXED 2026-12-17 — `_start_point` (`verbs.py`) used `str.isdigit()` then `int()`.** Input `'²'`
passed `isdigit` and `int()` raised a bare `ValueError`, surfaced as
`[ERROR] invalid literal for int() with base 10: '²'` (exit 2) instead of the option's own
message. Now `isdecimal` (exactly "int() will accept it"), with a witness asserting the
adapter's own sentence and the ABSENCE of the constructor message.

**(9) NOT A FINDING, confirmed fixed — do not re-litigate.** `--start-point LINE|UUID` is correctly
**1-based**; a uuid resolves to an ENTRY not a group; a warm segment is still refused unwrapped;
`--start-point` without `--claude-session` refuses and names the option; no input names all three.
The three-way required message, the corrected `--role` message, the two streaming passes
(**880 MiB → 16-30 MiB measured**, the report's "42 MiB" is the same claim in a subprocess) and
`context/transcript.py` with no cross-module private imports are all verified in the tree.

## AGC-59 — `ctl new` refuses EVERY project: its account parser rejects the registry's own legitimate rows

**State:** FIXED 2026-12-16 in `6f187a4cc` (all three wants; the workaround below is no longer needed) · found 2026-12-16T15:04Z while creating the `ciu` controller on operator request ·
**Severity:** high (the documented way to create a controller role does not work at all) ·
**Owner:** vbpub-agctl · **Links:** `scripts/controller/ctl-new.py:54-71` (`account_labels`),
`scripts/controller/account-home.py --list`, `scripts/controller/model-defaults.json`,
AGC-41 (the priming/`ctl new` gap), AGC-43, CTL-127

**The defect, measured.** `ctl new ciu --account opendesign:github2` exits 2 with:

    ctl new: /workspaces/vbpub/scripts/controller/account-home.py --list returned an invalid row at line 1

`account_labels` (`ctl-new.py:66-69`) requires every `--list` row to split into exactly three
tab-separated fields with **all three non-empty**:

```python
fields = line.split("\t")
if len(fields) != 3 or any(not field for field in fields):
    raise Refusal(f"{script} --list returned an invalid row at line {number}")
```

But `account-home.py --list` legitimately emits empty fields, and for the two accounts this estate
actually launches with:

```
anthropic:subscription		<EMPTY home>          <- plain `claude` needs no account home
opendesign:github2	opendesign_github2	<EMPTY home>  <- claude-od uses a gateway key
```

So **line 1** is `anthropic:subscription`, whose provider and home are both empty, and the parser
refuses before it ever reaches the account the caller asked for. **Every project name is refused,
for every `--account` value** — this is not specific to `ciu` or to `opendesign:github2`.

**Why the `any(not field ...)` clause is wrong, not merely over-strict.** The row is a
`label <TAB> provider <TAB> home` triple; "no provider" and "no home" are MEANINGFUL states for a
Claude subscription and for a gateway-route account, not corrupt data. A reader that cannot express
an absent value has to treat "absent" and "malformed" as the same thing, which is exactly the filter
narrower than its condition this backlog keeps recording.

**Wanted.**
1. Accept a row with an EMPTY provider and/or home; refuse only a row whose FIRST field is empty
   (a row with no label is not an account) or whose field COUNT is not 3.
2. A witness in the shape of the failure: a fixture `--list` containing
   `anthropic:subscription\t\t`, `opendesign:github2\topendesign_github2\t`, and one row that IS
   malformed (label empty, or two fields), asserting the two legitimate rows are accepted and the
   malformed one is still refused by name and line.
3. Do not "fix" it by making `account-home.py` print a placeholder such as `none`: a sentinel that
   reads as a real provider/home is the class of bug this estate rejects. Absent must stay absent.

**What landed (2026-12-16, `6f187a4cc`).** `account_labels` accepts an empty provider and/or home and
refuses only (a) an empty label or (b) a field count other than 3, with TWO distinct messages that name
the line and the rule that broke — one message for two faults cannot tell a reader which one it hit.
Absence is preserved as absence; `account-home.py --list` still prints `label<TAB>provider<TAB>home`.
`tests/test-ctl-new.sh` carries a fixture `--list` in the real shape (first row
`anthropic:subscription<TAB><TAB>`, plus an empty-provider row, an empty-home row, an empty-label row,
and a two-field row) plus the end-to-end `ctl new` launch on the both-empty row; against `d45cd9490`'s
source it fails with the field's own message, `... --list returned an invalid row at line 1`.

**Workaround used in the field (not a fix).** The `ciu` role state was created directly from the
packaged template `agctl/src/agctl/templates/controller-state.md` and `resume-read.sh ciu` reads it
correctly, so the role exists — but that bypasses `ctl new`, which also prints the launch line and
performs the live Claude login check. A successor creating a role must use this workaround until
this entry is fixed.

## AGC-60 — controller persistence has ONE mechanical cap and no lifecycle: no disposition, no decay rate, and an archive nothing reads

**State:** CLOSED 2026-12-17 — the verb is BUILT and verified live; the heading was STALE (the sixth
such heading this session). Operator-directed 2026-12-16 · **Severity:** high · **Owner:** vbpub-agctl
· **Links:** `scripts/controller/ctl-decisions.py`, `ctl` (`decisions`), `ctl-state-prune.py` ·
`scripts/controller/resume-read.sh:322` (`whole_file` on a role's DECISIONS), `:238` + `:278`

**CLOSED-BY (measured 2026-12-17, live against THIS state dir — not read off the heading):** the
lifecycle verb EXISTS and works. `ctl decisions --state-dir .controller-state/agctl show` prints the
disposition report — `bytes: 5876, cap: 4000`, `counts: {keep: 7, fold-candidate: 1, retire: 0}` —
i.e. exactly the three dispositions this entry asked for, and exactly what I had checked by hand
before finding it. `ctl decisions archive <ID>` rotates ONE named retire-class entry whole and
losslessly into `DECISIONS-archive.md`. **The bounds hold as demanded:** the cap is ADVISORY
("a SYMPTOM, not a trigger"), nothing rotates on a byte count, and there is no bulk form — the verb
does not pick victims, the controller does. The missing PRIMITIVE is therefore supplied for
DECISIONS, and `ctl-state-prune.py` supplies the same multipart atomic rotation for STATE (AGC-61).
**The gap this entry described was real when filed; it closed with these two verbs.**
(`last_sections`/`tail`, main's operator-decisions only), `scripts/controller/.env.controller:402`
(`RESUME_READ_CAP_DECISION_FILE=4000`), `scripts/controller/ctl-hygiene.sh` D1 (`:232-240`),
`docs/design/agctl/CONTEXT-ECONOMY.md:322`, `docs/design/agctl/DECISION-decisions-vs-state-20261214.md` §3.4, §4, §5

**Operator, verbatim (relayed by `vbpub-ciu` 2026-12-16; durable copy
`.controller-state/ciu/FOR-agctl-persistence-lifecycle-20261216.md`):**

> "controller persistence files need to be archived or pruned, but in smart way through the controller
> itself, i don't think mechanically this cannot work. deciding on its content needs to be done by
> controller: e.g for state things probably get stale/superseded/irelevant, decisions may seldomly get
> stale/superseded/irelevant, but some things might need to be folded in to product docs. let agctl make
> suggestions and review the process instructions and the corresponding mechanical support."

**Problem.** Today there is exactly one mechanism, and it is a byte number. A role that runs out of
read budget is told "move entries with implemented-in/revoked to `DECISIONS-archive.md`" — and **nothing
in the tree reads `DECISIONS-archive.md`.** Measured: the string appears exactly twice in the whole
checkout, both inside `ctl-hygiene.sh`, both as the D1 message text. So the only offered remedy converts
"not yet triaged" into "invisible", which is strictly worse than the nag it replaces.

**The measured damage (not hypothetical — it happened the day this was filed).** A role's DECISIONS
is printed by `whole_file` → `emit` in **head** mode (resume-read.sh:322). Since the file convention is
append-newest-first, a head cut drops the **oldest** entry's tail. Verified on
`.controller-state/ciu/DECISIONS.md` at 6,073 B against a 3,500 B role cap: DEC-003 and DEC-002
printed complete and DEC-001 was cut to its first 129 B of 2,664. The controller's answer was to
compress prose and relocate verbatim quotes to `DECISIONS-verbatim.md`, cited from each entry — the
shape DEC-001 §4 itself prescribes.

**Three corrections this entry makes to the relayed analysis (each verified, because the relay had
two mechanism errors that would have become doctrine):**
1. **The slice is head-mode, NOT `tail`.** The `tail` at resume-read.sh:238 belongs to
   `last_sections`, whose only caller is `operator-decisions.md` at :278 — **main only**. So a role
   never loses its NEWEST decisions; it loses the OLDEST first. Anyone designing a fix against
   "roles lose the newest" would build the wrong remedy.
2. **D1 already measures against the READ cap, not 9,000.** `ctl-hygiene.sh:32` reads
   `RESUME_READ_CAP_DECISION_FILE` from `.env.controller` (4,000); `9,000` is a *fallback literal* used
   only when that read fails. Live output confirms `threshold 4000 B`. So "fine cannot mean already
   truncated" is **already true in the code** — the defect is that
   `docs/design/agctl/CONTEXT-ECONOMY.md:322` still DOCUMENTS 9,000 and still calls D1 "NOT a read cap".
   The doc contradicts the code, in the direction that teaches the wrong instinct. Fix = the doc.
3. **ciu is not inside this change.** `.controller-state/` is git-ignored (`.gitignore:390`), so the
   operator's fourth disposition cannot be verified by a tracked or git-visible artefact without
   breaking that trust boundary. The fold-in witness must read the *content* (the pointer line naming
   a tracked path that exists), and must refuse to claim a fold happened merely because a mention
   exists.

**Wanted — the three dispositions, each owned by the controller, each with a mechanical trigger only:**
- **KEEP** — still binding/live. Nothing moves.
- **CLOSE/ARCHIVE** — the entry retires itself by `implemented-in:`/`revoked:`/`superseded-by:`. Note
  the *class* is already right: DECISIONS decays slowly (age is never a reason), STATE decays fast.
  **That asymmetry already exists in the design and was never turned into different mechanics** —
  STATE rotations are whole-section and lossless (`ctl compact`), DECISIONS has no rotation at all.
- **FOLD-INTO-PRODUCT-DOC** — durable knowledge in the wrong place. The live entry shrinks to the rule
  plus a POINTER at a tracked path; the justification lives in a product/design doc. This is the
  operator's own "some things might need to be folded in to product docs", and it needs no new file.

**And the missing PRIMITIVE, which is the actual gap.** The other deep memory files already have
lossless whole-record rotation — `ctl compact` rotates STATE by whole sections into
`STATE-archive.md`. DECISIONS has **no equivalent**: `ctl compact` refuses to rotate a section that
declares a decision (`ctl-compact.py:523`) and directs it to the decision file, and then nothing
bounds or rotates *that* file. So the one file the tool deliberately makes non-rotatable is the one
file with no lifecycle. The fix is the same shape already proved for STATE: rotate by WHOLE ENTRY
(never mid-entry), append with a pointer line, and make the rotation trigger name the disposition
it is asking for. `ctl-hygiene` D1-D3 is the report half and must stay report-only (§4: "it never
edits, never moves, never creates").

**AMENDMENT 2026-12-16T17:47Z — the operator supplied the missing dimension: WHEN, not just WHAT.**
Verbatim, the operator's own message this stretch:

> "... and the right time to do controller-based archiving/pruning/moving things from persistence
> files is pre-compaction, the most information is present to decide how to treat/handle what is in
> the files. limits are advisory of course, a controller might really need to keep more. only
> mechanical smart support, e.g. via linting, maybe agctl would provide verbs/options to modify the
> files on behalf of the agent."

Three things this settles, and one of them overturns the natural first design:

1. **The DECISION POINT is the pre-compaction boundary, not a byte threshold or a schedule.** That is
   where the information actually is: the session knows what it just finished, what went obsolete
   today, and what a successor will need. A cap fires at an arbitrary moment long after that memory
   has decayed, which is why a cap alone produces the "invent a shorter wording to fit" behaviour
   §3.4 exists to forbid. **So do NOT build a size-triggered pruner.** `ctl compact` already fires
   exactly at this boundary, so it is the natural host: the verb that rotates STATE should, in the
   same pass, SURFACE the decision-file entries needing a disposition and offer the edit.
2. **Limits are ADVISORY, by explicit operator instruction** ("a controller might really need to
   keep more"). This RATIFIES D1/D2 as report-only and forbids any auto-drop on a threshold. The
   caps in `.env.controller` are advisory, not enforcement.
3. **The mechanical half is LINTING plus a VERB THAT EDITS ON THE AGENT'S BEHALF** — sharper than
   "mechanical support". agctl should be able to PERFORM the disposition (rotate this entry, archive
   that one, fold this into a cited doc) rather than only nag. The controller still DECIDES; the verb
   EXECUTES a decision it did not make. That is the same split DEC-007 already uses for the state
   word (a verb the session calls, never a hook that guesses), and it should be reused verbatim here.

**Questions agctl must answer (as the operator asked it to "make suggestions"):**
1. **Does the resume path need to READ an archive at all?** Position taken: **no** — for FOLD-INTO-DOC
   the live entry keeps the rule and a pointer (cheap; readers follow it). An archive reader is the
   wrong default because it makes every successor pay for closed decisions forever. If an archive IS
   read, it must print an INDEX, never the text.
2. **D1's message must name the disposition, not just the file.** Today it says "move to
   DECISIONS-archive.md" regardless of why the entry is over. It should distinguish an entry that has
   `implemented-in:` (archive it) from one that is merely old (age is never a reason — it may
   need folding, or nothing).
3. **Process instructions to restate** (the operator's "review the process instructions"): any doctrine
   that teaches "keep <file> under N B" should say "decay rate + disposition", with the cap as the
   SYMPTOM rather than the rule. `CONTEXT-ECONOMY.md:322` is the first instance and is factually
   wrong today.

**Not to be done:** do not add a reader for an archive that only restates live content; do not make
`ctl-hygiene` edit anything; do not trim a still-binding decision to fit a byte count (DEC-001).

---

## AGC-61 — the product's verb must do MULTIPART EDITS of the persistence files, atomically, with feedback the agent can act on

**State:** CLOSED 2026-12-17 — the verb is BUILT and verified; the heading was STALE. Operator-directed
2026-12-17 · **Severity:** medium · **Owner:** vbpub-agctl · **Links:** `scripts/controller/ctl-state-prune.py`,
`ctl` (`state prune`), `scripts/controller/tests/test-ctl-compact.py` (15 `test_prune_*`),
AGC-60 (the same subsystem, a narrower ask), `ctl-hygiene.sh` D1

**CLOSED-BY (measured 2026-12-17 on the tree, not read off the heading):** `ctl state prune` exists
(`ctl:189` → `ctl-state-prune.py`, 16,818 B) and implements ALL FOUR wants:
(1) **multipart in ONE atomic write** — any selector matching zero/many sections refuses the WHOLE
edit before the first byte (`selectors: list[str]`; the `--plan` receipt is computed first);
(2) **correctness is the verb's** — refuses to drop the newest section, the rotation pointer line, or
the only unrecorded binding decision without an explicit `--replace-pointer`;
(3) **before/after feedback** — I ran it on my OWN STATE.md and got
`before: 12502 B (cap 15000 B), 7 sections, oldest 2026-12-17T20:30Z` →
`after: 9942 B, 6 sections, oldest …20:33Z`, `removed: … 2560 B`, `over: 0 B`;
(4) **plan-bound apply** — `--plan` prints a `sha256:` id and `--apply PLAN_ID` refuses a non-matching
one (`test_prune_preview_requires_a_matching_plan_id_and_apply_calls_write_atomic_once` asserts
`write_atomic` is called exactly once). Exit 2 on an unmatched or partly-unmatched selector set.
Witness: **15 `test_prune_*` behavioural tests pass** (`pytest -k prune`, 15/15) covering zero-match,
nonregular path, ambiguous marker, newest-section, pointer-line, binding-decision and the atomic
single-write. The BOUNDS hold: the cap stays ADVISORY (no "prune to fit"; every removal is a caller
selector), and DECISIONS.md is never edited — `ctl decisions` keeps its one-id-per-call rule.

**Operator, verbatim (2026-12-17), after hand-rolling it in a live session:**

> "i have one more antipattern example for hand-rolled state handling by `vbpub-wp-aio`: … 'STATE is
> 1772 over. Trimming superseded blocks now, then one-call compaction.' … `python3 - <<'PY'` …
> `s.index(...)` / `s.index(...)` …
>
> our tool should support this, ideally atomic multipart editing, guaranteeing correctness in the
> file and feedback as needed, e.g. before after size, count of states, oldest, …"

**Problem.** When a STATE file is over its cap, a controller does not have one thing to remove — it
has *several*: three superseded blocks, a stale run record, an entry whose conclusion moved into a
doc. So the agent hand-writes a `python3` heredoc that does string-index surgery on the file. That
path has no guarantees at all, and every guarantee is one the tool already knows how to keep:

* **`s.index(a)` then `s.index(b)` is not an edit, it is a bet.** If `a` is absent, `index` raises and
  nothing happens — fine. If `a` appears twice (and superseded markers are copied into successor
  sections routinely), the wrong copy is replaced, silently. If `b` occurs *before* `a`, the slice is
  empty and the "delete" is a no-op that reports success. Neither failure is loud.
* **No atomicity across the parts.** Three separate heredoc edits means three windows in which the
  file is half-pruned, and a later `ctl compact` reading it sees a file that was never a valid state.
* **No before/after feedback**, so the controller cannot tell a 400 B win from a 4 kB loss without
  re-listing the file — and the numbers that matter for this decision (live bytes, cap, section
  count, oldest section, what is still unpromoted) are exactly the ones the tool computes anyway.

**What the verb must be (revised from AGC-60, not replacing it).** AGC-60 fixes the *decision*: the
trigger is pre-compaction, limits are advisory, the controller decides and the verb executes. AGC-61
is the *mechanical* half that ask implies — the verb must accept a **list of parts to remove**, not
one:

1. **MULTIPART, in ONE atomic write.** `ctl state prune --state-dir <dir> <selector>...` (name
   indicative), where each selector identifies a part the way a controller can actually think about
   it: by section heading timestamp, by "superseded by", by marker prefix, or by an exact block the
   caller quotes. All parts are located, ALL are validated, then ONE `write_atomic`. Any selector that
   does not match exactly once refuses the whole edit **before** the first byte moves — a partial
   apply is never reachable.
2. **CORRECTNESS IS THE VERB'S JOB, not the caller's.** Every removal must be provably lossless-or-explicit:
   a removal that would drop the newest section, the pointer line, or the only copy of a still-binding
   decision REFUSES unless the caller says which pointer replaces it. The caller names what leaves; the
   verb proves what remains.
3. **FEEDBACK, before and after, in the receipt.** Print `before: N B (cap C), S sections, oldest <ts>`
   then `after: N' B, S' sections, oldest <ts>`, the parts removed with their byte sizes, and whatever
   is still over. That is the report the controller needs to decide whether a second pass is worth it —
   and it converts the 1,772-over judgement into data instead of prose.
4. **DRY RUN BY DEFAULT, or at least unavoidable.** `--plan` prints exactly the same receipt with
   nothing written, so the destructive form is a re-run of something already seen.

**Bounds (binding, from AGC-60 and DEC-001):** the cap stays ADVISORY and the verb never chooses a
victim — every removal is a selector the controller supplied, and "you are over by N bytes, so I
removed the oldest" must remain impossible. A "prune to fit" form is not wanted even as a convenience.
No archive reader appears on the resume path. Nothing here may delete a still-binding decision; the
DECISIONS.md case keeps `ctl decisions` (AGC-60) and its one-id-per-call rule.

**Evidence it is worth building, from the operator's own transcript:** the controller's judgement was
correct ("trimming superseded blocks") and its mechanism was a guess about a file it had just read —
which is precisely the split DEC-007 names: the session knows WHAT should go, the verb should know
HOW to make that happen safely. Today the HOW is a heredoc.
## AGC-62 — re-running `ctl compact` with an already-applied payload is refused by a guard that cannot distinguish "already applied" from "mis-numbered", and opens a retry loop

**State:** **CLOSED — MERGED `ba8b31a14` 2026-12-17 (lane `rgw-20261217T171251-p1092144` PASS `binding=verified` on
`1bb1837df`; four-step transfer test passed and the post-merge subtree was byte-identical).** Both halves built:
(a) an already-applied payload refuses as ALREADY APPLIED (a block whose number is present AND whose body is
byte-identical), naming the file's mtime/size as evidence and saying the number must NOT be changed, while a
DIFFERENT body at a taken number keeps the old mis-numbering refusal so the new branch hides nothing; (b)
`helper.is_file()` is now a PRE-WRITE precondition with **exit 2**, since exit 4 is documented as "every file WAS
written" and a pre-write refusal would make that false. `compaction_helper()` (seam, `COMPACT_HELPER_PATH`) was
added because the first counterfactual monkeypatched `SCRIPT_DIR` and failed for an unrelated reason.
**The finding the fix recorded:** the helper-missing witness first fired on the exit code, so the write assertion
was moved ahead of it -- the primary claim must be able to fail first. · **Severity:** high
(it destroys context) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/ctl-compact.py:382-384`
(the numbering refusal), `:758` (the planning call), `:771` (the apply), `:893-920` (the launch)

**Reported by the wp-aio controller, measured on pane `%53`.** `.controller-state/wp-aio/compact-launch.log`
records TWO full runs on the same session `9bc98e6b-…`: run 1 at 04:54:39Z with `ctx 257k` → `ctx 42k`
afterwards (legitimate), and run 2 at 07:40:40Z with **`ctx 41k`** — it compacted 41k that run 1 had
just freed. The operator spotted it.

**WHAT IS PROVEN, and it is NOT quite the reported mechanism.** The reporter attributed the damage to
"a guard that fires AFTER the write". I checked that specific claim and it is **wrong**: `compact()` calls
`prepend_handover_block(..., write=False)` at `:758` (step 2), and its `write_atomic` is at `:771` (step
2b). Measured directly: a duplicate `#7` block against a HANDOFF already holding `#7` raises the refusal
and leaves the file byte-identical. **So the numbering guard is correctly on the BEFORE side.** Do not
"fix" the ordering on the strength of this ticket; it is already right.

**WHAT IS REAL, and worse than a bad message: an already-applied payload cannot be told apart from a
mis-numbered one, AND the launch is not gated on that answer.** Two separately-measured halves:

(a) **THE MESSAGE INVITES THE WRONG ACTION.** The refusal reads "the block is numbered #7 but … already
holds up to #7; the next block must be #8". After a successful apply those are indistinguishable, so the
caller reads it as a retryable input error and "fixes" the number — which is exactly what the reporter
did, producing run 2. A re-run of the same payload is NOT a retry, and the refusal must say so and name
WHICH call applied it (the handoff's mtime/utc is the evidence). The absorbing state is knowable from
content alone: a block whose number is already present AND whose body is byte-identical to the block at
that number has already been applied.

(b) **A REFUSAL AFTER A WRITE DOES NOT UNDO THE WRITE, AND THE LAUNCH IS NOT LAST.** Measured in the
code, and it is WORSE than "guard after the launch": `write_atomic` for the guidance and the resume
prompt sits at `:777-778`, then `raise Refusal("the compaction helper is missing")` at **`:803`** is
still reachable, and only then does `Popen` run at `:812`. So a run can **write the prompt, refuse
because the helper is missing, and return non-zero** while the caller was told nothing landed — and the
reporter's "both the refusal and the launch happened" is consistent with any refusal raised between the
launch and the return. **The helper launch must be the LAST action of `compact()`, after every write and
every decidable check**, so "a guard that fires after the write cannot protect the write" is true
structurally rather than per-guard. Note the ordering bug is INDEPENDENT of the launch: fixing only the
launch order still leaves a refusal that fired after `:777-778`.

**Consequence for the operator, worth stating plainly:** the classifier "which failures cost the most
context" is knife-edge — a re-run against a just-compacted pane destroys the work the previous run did.

**Fix sketch (purely mechanical, no new policy):** decide the already-applied case in step 1b/2 from
CONTENT (same number AND identical body) and refuse it as `already applied at <utc>`, distinctly from
mis-numbering; move `Popen` to the single last action of the function. Add a witness that a re-run of an
applied payload writes NOTHING and launches NOTHING (the second half is the one no existing test asserts).

### 2026-12-17T08:22Z — REFINEMENT measured before an implementer is spent: move the **CHECK**, not the launch

Reading the sequence again for (b), the sketch above under-states the fix and would leave half of it in
place. As written, "move `Popen` to the last action" is **necessary but not sufficient**: `Popen` is
ALREADY the last write-adjacent action (it is at `:812`), so nothing moves. The problem is a **decidable
precondition sitting after the write**: `if not helper.is_file(): raise Refusal(...)` at `:803`.

**The two post-write refusals are not the same fault, and only one is already handled honestly:**
- `:820` — `except OSError` around `Popen` — **SAYS WHAT IS TRUE**: *"cannot launch …; the files are
  written and are the recovery"* (`exit_code=4`). The write happened, the caller is told, and the
  written files ARE the recovery. This one is CORRECT as it stands and must not be "fixed".
- `:803` — `if not helper.is_file(): raise Refusal("the compaction helper is missing")` — **SAYS
  NOTHING ABOUT THE WRITES THAT ALREADY HAPPENED** at `:777-778`. Same class, inconsistent handling.

**So the correct fix is: `helper.is_file()` becomes a STEP-1 precondition, evaluated beside the other
caller/environment checks BEFORE the first write, and the post-write `Refusal` is removed rather than
merely moved.** A missing helper is decidable without touching the state dir — it is exactly the kind of
check the code's own comment at `:780-784` says must be decided before a byte changes. Keeping the
`except OSError` where it is preserves the honest message for the one case that genuinely cannot be
pre-decided.
**The general rule this instance teaches:** "the launch is last" is the WEAK form; the invariant is
**every DECIDABLE check precedes the first write, and only a NON-DECIDABLE failure may follow it** —
and when one does, it must say the writes landed, as `:820` already does.

## AGC-63 — a caller-relative `--prompt` is silently RE-ROOTED under `--state-dir`, and the verb then CREATES the doubled directory

**State:** **CLOSED — MERGED `ebca321ed` 2026-12-17 (re-gated on the COMBINATION `97208dd5d`, lane
`rgw-20261217T191422-p2071714` PASS `binding=verified`).** Option (A) implemented: any separator in a RELATIVE
target name is a named refusal that states the given path, the doubled landing place it would have had, the bare
name that works, and that nothing was written. **Two facts a successor needs:** (1) the recorded decision was
INTERNALLY INCONSISTENT -- it chose "bare filename only" while requiring
`test_a_nested_target_inside_the_state_dir_is_allowed` (`sub/helper.log`) to keep passing, and those cannot both
hold; (A) is the decision, so that test moved with it and its docstring records the reversal. (2) ORDER IS
LOAD-BEARING: the escape tests run FIRST, so absolute/`..`/symlink keep their pinned messages and only a name that
does NOT escape reaches the separator refusal. An earlier lane of this branch PASSED on a tree that contained no
AGC-62 at all and the four-step transfer test REFUSED that merge (`git reset --hard ba8b31a14`). · **Severity:** medium
(a silent path reinterpretation plus an untracked directory inside a tracked tree) · **Owner:**
vbpub-agctl · **Links:** `scripts/controller/ctl-compact.py:634` (`state_dir / name`), `:635` (the
containment test), `:341-357` (`write_atomic`'s `mkdir(parents=True)`), `:610-628` (the docstring that
says these "are file names within the state dir, not paths")

**Measured, twice over.** The reporter passed `--prompt .controller-state/wp-aio/compact-prompt.txt` from
the repo cwd. The helper received
`/workspaces/vbpub/.controller-state/wp-aio/.controller-state/wp-aio/compact-prompt.txt` — the state dir
joined onto a caller-relative path. **Reproduced here arithmetically:** `Path(state_dir) / name` nests
that path INSIDE the root, so the containment test at `:635` **passes** (it only rejects escapes), and
`write_atomic`'s `mkdir(parents=True)` then creates the doubled directory. `ctl` also SILENTLY copied the
prompt there.
**So this is a re-rooting defect, not a traversal defect** — the existing guard is doing its job on the
case it was built for and does not see this one at all.

**Why it matters beyond tidiness:** (a) a caller-supplied path is reinterpreted instead of used verbatim
or refused, and the user cannot tell from the error or the receipt; (b) a compaction verb writes and
CREATES a directory inside a tracked state tree as a side effect — the reporter had to remove it by hand
to get a clean tree. The docstring at `:610-628` already asserts the intended contract ("these names are
file names within the state dir, not paths"), so the implementation contradicts its own promise.

**Decision needed (this is the part the reporter explicitly asked the controller to settle rather than
guess):** the contract for these six `*_text`/target names should be ONE of —
 (A) **bare filename only**: reject any name containing a separator, with the message naming the state
     dir; simplest, matches the docstring, and no silent reinterpretation is possible; or
 (B) **file name OR absolute path inside the state dir**: use an absolute path verbatim (still
     containment-checked), and treat a name containing a separator as a caller error that says which
     form to pass.
(A) is the smaller change and removes the whole class; (B) is friendlier for the `--prompt` caller above.
**Either way the verb must not create directories it was not asked to own**, and a refusal path must
leave the tree byte-identical.

**Not to be done:** do not widen the containment test to accept escapes; do not silently accept both
forms "for convenience" (that is how the doubling happened).

### 2026-12-17T08:19Z — DECIDED: **(A) bare filename only**, and option (B) is DROPPED because its stated premise was MEASURED false

**The deciding measurement, taken with `pathlib` on 3.14, not read from the ticket:**
`Path('/state') / '/abs/p.txt'` is **`/abs/p.txt`** — an absolute name already wins the join, so it
already arrives at the containment test as an escape and is **already refused today**. Option (B)'s
whole selling point ("use an absolute path verbatim") therefore describes the CURRENT behaviour, not a
new one. What (B) would actually add is acceptance of `state_dir-relative/with/a/separator`, which is
precisely the form that produced the doubling — and the ticket's own "not to be done" line forbids
accepting it for convenience. **So (B) is not a friendlier variant of (A); it is (A) plus the defect.**

**A second fact that makes (A) bigger than it looks, found after the ticket was written:** the suite
already has `test_a_nested_target_inside_the_state_dir_is_allowed`
(`scripts/controller/tests/test-ctl-compact.py:593`), which deliberately permits a nested target and
its comment says refusing it "would be a new limit the finding never asked for". (A) does not contradict
that test — `sub/helper.log` is still *relative* and the doubling needs a caller-relative path that
usually contains the state dir's own name — but it means the refusal must be **"a name containing a
separator is refused"**, not "a nested target is refused", and `:593` should keep passing unchanged.

**Consequence for the reporter's actual case:** `--prompt .controller-state/wp-aio/prompt.txt` becomes
a NAMED refusal (exit 2) telling them to pass a bare name. That is a better outcome than either silently
doubling the directory or quietly reinterpreting their path.

**Still open, and NOT decided here:** whether `write_atomic` should keep `mkdir(parents=True)`. Under
(A) no caller-named target can contain a separator, so that `mkdir` can only ever create the state dir
itself — but it is the mechanism that turned a misinterpretation into a TRACKED-TREE SIDE EFFECT, and
a verb that never legitimately creates a directory should not be able to. Leaving it is defensible;
removing it is a separate, small, independently-testable change. Do not bundle it into (A) without
stating which behaviour each test pins.

## AGC-64 — `pi-impl.sh --report <path>` is CHECKED but never COMMUNICATED: a run that writes a perfect report to the wrong path is stamped `NO-REPORT`

**State:** **BOTH HALVES FIXED** — HALF 1 merged (`28435bf55`, `git merge-base --is-ancestor`
verified); **HALF 2 fixed in `7a99c3340`, on `origin/main` (ancestry-verified)**. **Severity:**
medium (the label is what a controller reads first).
Half 1 (tell the agent the path) is `28435bf55`, ON `origin/main`
(`git merge-base --is-ancestor` verified), with its witness `0bc408aa8`: the launch now appends
"Your report MUST be written to exactly this path, creating its directory if needed: $report_path"
to BOTH `prompt_text` and `continue_prompt` (`pi-impl.sh:1492-1494`), and `test-pi-impl.sh` asserts
the launched prompt names the exact `--report` path.
**Half 2 is DONE in `7a99c3340`.** `NO-REPORT` stays in the closed vocabulary (lib.sh's
`read_run_outcome`, job-status, ctl-status and h-pi-review all parse it), and the `.done`
record gains an ADDITIVE `REPORT-ELSEWHERE=<paths or none>` line naming what else LOOKS
like a report — a path, never a verdict. Two defects were found while building it: a
DELETED entry (` D docs/reports/old.md`) was reported as a candidate (the opposite of
"exists elsewhere"), and **the first version was eaten by a SUBSHELL** — assigning the
value inside `classify_run` cannot work, because every caller runs it as
`$(classify_run "$rc")`; an instrumented run printed the correct path on stderr while the
record still said `none`. Witnesses: `check_outcome_no_report` asserts line 1 EXACTLY
plus `REPORT-ELSEWHERE=none`, and `check_outcome_no_report_names_a_committed_one` commits
a report elsewhere and asserts it is NAMED. `test-pi-impl.sh` PASS locally.
The historical statement of the defect follows. The label was still a
bare `echo NO-REPORT` (`:1824`, formerly `:1810`) with no "a report exists elsewhere" discriminator,
so the two-opposite-states-one-label defect stands. · **Severity:** medium
(it mislabels a SUCCESSFUL run as a missing report, and the label is what a controller reads first) ·
**Owner:** vbpub-agctl · **Links:** `scripts/controller/pi-impl.sh:350-352` (accepts and validates the
path), `:1824` (the existence check that produces the label), `:34` (the `NO-REPORT` definition),
`:1492-1494` (the HALF-1 fix),
`scripts/controller/pi-impl.sh` (usage text, line 5 and the `--report` paragraph at ~line 42)

**The defect.** `--report` takes an ABSOLUTE path, refuses a relative one (`:351`), and at the end
stamps `NO-REPORT` when that file is absent (`:1824`). **~~Nothing ever puts the path into the agent's
prompt.~~ SUPERSEDED 2026-12-18 — half 1 landed at `:1492-1494`; read the State line first.** The
measurement below is the ORIGINAL 2026-12-17 observation and is kept because it is what the fix
answers. Measured then: `grep -n report_path` returned 7 hits and not one of them emitted the value
into any prompt or text file — the only non-mutating use was the absolutism check. So the agent learns the
expected path ONLY from the brief a controller wrote by hand, and if that brief names it RELATIVELY
(as mine did: `` `reports/PKG-8-report.md` ``, a path relative to an unspecified root) the agent
chooses its own location — a sane choice inside its worktree — writes a complete, high-quality
report, and the wrapper reports `NO-REPORT` because the file is not where it alone knew to look.

**Measured on two consecutive runs on 2026-12-17:** `pkg8-mode-lifecycle-20261217` and
`pkg8-successor-b-20261217` both ended `EXIT=0 OUTCOME=NO-REPORT`. Both had, in fact, written their
report — committed to `ciu/reports/PKG-8-report.md` INSIDE the worktree. The second one's report is
27,160 B, `OUTCOME=SUCCESS`, and corrects five measured facts in its own brief. **The work was
done; the label was wrong.** A controller who trusted `NO-REPORT` would have re-dispatched a
finished package.

**Why this is worse than a typo.** `NO-REPORT` is the SAME token the estate uses for a genuine
E-021 voluntary yield (where a `<run>.prime.md` handover replaces the report). So one label now
covers two opposite states — "yielded with a handover" and "finished, report filed elsewhere" — and
neither the label nor the `.done` file distinguishes them. The correct discriminator is already on
disk and simply is not consulted: the run's own commit log and the worktree.

**The fix belongs in the tool, not in a brief convention.** At minimum the prompt/priming text must
carry the absolute expected report path VERBATIM, so an agent cannot choose a location by default;
and when the check at `:1810` fails it should say whether a report-looking file exists elsewhere
(any `*/reports/*.md` newer than the run start, or the run's own `git log` since its base) so
`NO-REPORT` can never again be read as "no report exists". A brief-side convention ("always give an
absolute path") is a workaround a successor controller will eventually forget; the guard is the
durable fix.

**Interim rule until this lands (BINDING for vbpub-ciu, and recommended estate-wide):** a
`NO-REPORT` outcome is NOT evidence that no report exists. Before concluding anything, check (1)
`<run>.prime.md`, and (2) the worktree's own recent commits for a committed report. Treat
`NO-REPORT` as "the wrapper could not find the file", never as "the run produced no report".

## AGC-65 — the cache TTL a keepalive counts against was not a persisted, per-provider/per-model fact: one hard-coded 110/3300 pair, and no call-timestamp baseline — **FIXED, MERGED `9e702a967`**

**State:** FIXED and **MERGED** (`9e702a967`, two parents `a29db5335` + `9c08f410c`). The merge commit
is the graded sha: lane `rgw-20261218T152305-p2060297-suite-v1001` PASS, `exit_code` 0, `binding:
verified`, 665 checks / 665 reported / 665 killed, 2670 s of the 90 m budget, **sole v1001 holder
throughout** — so nothing was measured under a co-tenant. The earlier `3f57cdd47` PASS
(`rgw-20261218T104306-p3575414`) graded the CODE half; the docs head `371ec74ea` is included in
`9c08f410c`, which is the sha the suite actually read.
**Why the second lane was necessary and not ceremony:** a lane binds ONE sha. The FIRST attempt at
laning this branch (`f7613a921`) ended `exit_code` 1 at **reads=3** on `tests/test-pi-impl.sh` — a file
the branch never touches. It was MY shellcheck defect on main (`fb0711889`). **A lane judging a branch
can fail on the BASE.** Merging main into the branch first is what makes the graded tree the landed
tree.
· **Severity:** medium
(a keepalive that pings at the wrong age either pays a cold re-read or pays a ping for a cache already
gone, and every role that forgets to arm its wakeup silently loses the warmth) · **Owner:** vbpub-agctl ·
**Links:** `scripts/controller/ctl-keepalive.sh:26-27` (`DEEPSEEK_OPENDESIGN_CACHE_TTL_MIN=110` and
`DEEPSEEK_OPENDESIGN_KEEPALIVE_AT_MIN=100`, kept as PROVENANCE the suite asserts the policy against),
`:63` (`KEEPALIVE_CTX_MAX` derived from `context-policy.json` — the pattern the TTL now follows),
`:80` (`analyze`: the selected assistant record supplies `requestedModel`/`promptCacheRequested`),
`:198` (`handle`: the armable gate), `scripts/controller/lib.sh:512`
(`controller_policy_keepalive_window`), `scripts/controller/context-policy.json:27-29`
(`controller.keepalive.observed[provider][model]`), `scripts/controller/tests/test-ctl-keepalive.sh:101`
(`a_rec`: the production record shape),
`agctl/src/agctl/providers.py:62-65` (`PROVIDER_KEYS`/`ACCOUNT_KEYS`),
`agctl/src/agctl/config.py:126-145` (`RoleProfile`, the only per-model record that exists and

**IN FLIGHT 2026-12-18 — AND ITS FIRST FIX IS A PRODUCTION DISABLER. Read this before merging anything.**
The branch `agc65-cache-ttl-20261218` (run `agc65-cache-ttl`, worktree `.worktrees/agc65-cache-ttl`) has
`fce0789d7` "use per-route observed keepalive ages": all three oracle arms PASS, shellcheck is clean, the
drift guard is proven to bite — and **the watcher it arms never fires on a real session.** Measured on
the real transcripts (field names and counts only): 65 files, 24,117 assistant records —
`requestedModel` on 24,081, `promptCacheRequested` on 24,073, and **`provider` on ZERO.** The shipped
`analyze()` run in its real call contract gave `provider=unknown` on all six transcripts I sampled, and
the `handle` guard skips on `$provider == unknown`, so **no route ever arms.** Pre-fix, Claude pinged at
3300-3540 s (correct) and DeepSeek at the same window (the defect); the fix does not narrow DeepSeek —
it removes every ping. `api-request-route` is NOT a rescue: 17,336 records in 19 of 65 files, but its
`provider` values are `customEndpoint`/`unrecorded`/`anthropic` (transport labels, not policy provider
ids), it carries no `requestId` to join on, and **zero of the 31 claude-model sessions have one at all.**
**The suite is green because `tests/test-ctl-keepalive.sh:97` `a_rec()` FABRICATES `"provider":"anthropic"`
— a field no real record carries.** The required repair: join on `requestedModel`; resolve
`observed[provider][model]` when a provider is genuinely known; accept a model-only match only when
exactly one provider claims that model (measured: all four real models are claimed by exactly one —
deepseek -> opendesign, the three claude ids -> anthropic); refuse ambiguity as `unknown`; drop
`provider` from the armable gate while keeping `requestedModel`/`promptCacheRequested` in it; and **fix
`a_rec` to emit NO provider so the unknown path is the suite's DEFAULT**, with one explicit-provider arm
and one two-providers-same-model arm asserting `unknown`. A lane PASS obtained before this repair
certifies nothing.
**THE REQUIRED REPAIR HAS NOW LANDED ON THE BRANCH — re-measured 2026-12-18 at `371ec74ea` by reading
the tree, not the heading.** Each of the five required clauses, verified at `371ec74ea`:
1. `a_rec()` **no longer fabricates a provider** — `local provider=` empty, emitting `,"provider":"…"`
   only when an arm passes `$5` explicitly, with a header recording WHY (65 transcripts / 24,117
   records / provider on none).
2. The armable gate is now `[[ $requested == unknown || $model == unknown ]]` in
   `ctl-keepalive.sh:214` — **`provider` is DROPPED from it**, exactly as required, and `$provider`
   is passed only to `controller_policy_keepalive_window`.
3. Model-only resolution with an ambiguity refusal lives in `lib.sh` (`controller_policy_keepalive_window`).
4. An `analyze-fields` arm pins the **7-field** contract (`anchor n ctx after requested model
   provider`), so a dropped field can no longer shift every later positional read.
5. An **`ambiguous-model`** arm exists asserting two providers claiming one model resolve `unknown`
   **and send nothing** — the activity the whole entry exists to prevent, not just the label.
**So the two previous `BUDGET_EXCEEDED` lanes did not lose a fix: the fix is on
`agc65-cache-ttl-20261218` at `371ec74ea`, pushed to origin. What is still MISSING is a PASS bound to
that sha** — the docs lane died at its 90m deadline inside the mutation sweep with `FAIL:` count 0.
**Do NOT merge on the ancestry argument** (`28a436d22` PASSED @58m is NOT on main either, and
`371ec74ea` is not docs-only — a test file is code).
it carries PRICING, not lifetime)

**FIXED 2026-12-18 — what landed, and where the danger actually was.** `3f57cdd47` (branch
`agc65-cache-ttl-20261218`, worktree `.worktrees/agc65-cache-ttl`), lane
`rgw-20261218T104306-p3575414-suite-v1001` PASS on that exact sha. The fix: `analyze` still reads the selected
assistant record's `promptCacheRequested` as the caller's LOWER BOUND; `controller_policy_keepalive_window`
resolves the exact `observed[provider][model]` when the record names a provider, and otherwise by
`requestedModel` ALONE only when exactly one provider claims that model — zero claimants and multiple
claimants are both `unknown`, so ambiguity is refused rather than guessed, and a named provider is never
widened to a model-only guess; `handle` drops `provider` from the armable gate while keeping
`requestedModel`/`promptCacheRequested`, whose absence IS a real gap; the policy stays structurally keyed by
provider and model; the operator's 110/100-minute values stay in the script as provenance.

**Where that danger was, stated exactly (earlier text in this entry implied it was live on `main`).**
`origin/main` is UNIFORMLY WRONG the other way, and that is the ORIGINAL defect: its `analyze()` returns FOUR
fields (`anchor n ctx after`), it has no `controller_policy_keepalive_window` and no
`observed_safe_ping_age`, and its `handle()` arms on elapsed time between `KEEPALIVE_IDLE_MIN` and
`KEEPALIVE_IDLE_MAX` — one Claude-scale window for EVERY route, DeepSeek included. The estate-wide DEAD
watcher existed ONLY on this branch, at `fce0789d7`, the first version of the fix: `provider` sits on ZERO of
24,117 real assistant records, so that version's `$provider == unknown` gate armed nothing at all. It did not
narrow DeepSeek; it removed every ping, which is worse than the defect it replaced.

**Why the suite was still green on the dead version.** `tests/test-ctl-keepalive.sh` `a_rec` FABRICATED
`"provider":"anthropic"` — a field no real record carries — so the fixture judged the fixture, not the
subject; all three oracle arms and all three mutants were measured against a shard production cannot reach.
`a_rec` now emits the production shape and the whole suite exercises the providerless path by default, plus an
explicit-provider arm, a known-provider-exact-miss arm and an ambiguity arm built from a copied policy in which
two providers claim one model.

**Measurements the fix rests on** (controller-run; field names and counts only): 65 transcripts, 24,117
assistant records — `requestedModel` on 24,081, `promptCacheRequested` on 24,073, `provider` on NONE; all four
real models claimed by exactly one provider (`deepseek-v4.1-flash-eco` -> opendesign; `claude-sonnet-5-5`,
`claude-opus-5-5`, `claude-haiku-5-5` -> anthropic). `api-request-route` REJECTED as a join source: 17,336
records in 19 of 65 files, its `provider` values are transport labels (`customEndpoint`/`unrecorded`/
`anthropic`) rather than policy ids, it carries no `requestId` to join on, and zero of the 31 claude-model
sessions has one.

**R2 mutation accounting on the repaired head (each a lane bound to that mutant's own sha; ALL THREE KILLED).**
- `a332918f4` — `analyze` drops the requested-TTL field. FAIL, first failing line
  `AGC65_ANALYZE_CONTRACT: field 5 must be the requested cache TTL from promptCacheRequested`, and NO
  `happy path call sequence` line: the contract arm now runs FIRST and stops the file itself
  (`rgw-20261218T102856-p3458314-suite-v1001`).
- `135a2b926` — the resolved window is discarded for the old 3300-3540 pair. FAIL
  `AGC65_KNOWN_MODEL_WINDOW` (`rgw-20261218T114944-p4167385-suite-v1001`).
- `a320532b0` — an unknown route falls back to 3300-3540. FAIL `AGC65_UNKNOWN_ROUTE`, plus
  `AGC65_PROVIDER_EXACT_MISS` and `AGC65_AMBIGUOUS_MODEL` (`rgw-20261218T122314-p330192-suite-v1001`).
The mutation commits live only on the throwaway branch `agc65-mut-20261218` and are never merged.

**The requirement (operator, verbatim intent).** "we need to persist the cache TTL — probably per
provider and model, counting from the *call* timestamp, not the response. this is relevant to when a
session does keepalives. agctl [mechanical] support when possible, agents forget to do this right!
sometimes they dont schedule the wakeup. e.g. opendesign deepseek seems to be still cached (experience
from last days checking provider logs) after even 3h, a safe cache read would probably be 1h55min. for
openai i do not know, currently cannot test, empty/unknown values must also be ok."

**Why this is a real defect and not a tidy-up.** Three separate facts, each measured in the tree:
1. The only TTL numbers we have are TWO literals in `ctl-keepalive.sh`: a Claude family pair assigned
   to `KEEPALIVE_IDLE_MIN/MAX` (3300/3540 s) and a DeepSeek pair that is *documented but DEAD* —
   the header says so (`:19-22`). A keepalive therefore counts every session against the Claude 1 h
   TTL, so a DeepSeek session (cache alive at 3 h per the operator's provider-log observation) is
   declared dead at 59 min and its keepalive STOPS exactly when it was still worth pinging.
2. There is no per-provider/per-model storage at all. `providers.toml` refuses any key outside
   `PROVIDER_KEYS` (`providers.py:62`), so a `cache_ttl_min` cannot even be written today; `RoleProfile`
   is the nearest per-model record and it is a PRICING profile.
3. The anchor is measured from the JSONL, so it is a *response* time (or a file mtime), not the CALL
   time the operator named. A call that took minutes makes the cache older than the anchor says.
The operator's framing is right: the mechanical support is missing, and "an agent forgot to schedule the
wakeup" is exactly what a mechanical owner fixes. This is the same class as the pressure ladder owning
its thresholds in `context-policy.json` so two readers cannot disagree.

**What a fix looks like (boundaries, not a workaround).**
- ONE owner for the numbers, in the registry the estate already has: a `cache_ttl_min` on the model/
  route record (provider-level default, per-model override), with **absent = unknown = legal** — an
  unknown TTL must not refuse a document and must not silently become 60 min. Unknown must be
  DISTINGUISHABLE from "short": a consumer says "TTL unknown; keepalive not armed for this route" rather
  than guessing a number.
- The keepalive reads THAT, keyed by the session's own route (`model=` + provider), instead of its
  current literal pair. `KEEPALIVE_CTX_MAX` already derives from a policy file; the TTL pair should
  follow that same shape, not a second hard-coded constant.
- The baseline is the last REQUEST timestamp of the session, and the safety margin is explicit and
  bounded (the operator's own figure: a 3 h observed TTL -> ping at ~1 h55 m, not at 3 h). Ping age,
  not TTL, is what the loop compares against now.
- A session with NO armed wakeup is the second half of the same finding: whether `ctl-keepalive` can
  OWN the arming (a planned wakeup/event it schedules itself) or whether a role must be reminded is a
  design decision for the fix, but today this script is a WAR TOWER: it pings an idle pane and writes
  nothing that would make a session schedule its own next wakeup.


**MEASUREMENT 2026-12-18 (this changes the shape of the fix — read before implementing).** The
TTL is ALREADY RECORDED, per record, inside the transcript, and it is already per-model. Scanning
130 Claude session files under `~/.claude/projects/*/*.jsonl` and counting every assistant record
carrying the field — **170,325 records** — the distribution is:

```text
('5m', 'deepseek-v4.1-flash-eco')   79,658      ('1h', 'claude-sonnet-5-5')  68,938
('5m', 'deepseek-v4-pro')                4      ('1h', 'claude-opus-5-5')    21,272
('5m', 'deepseek-v4-flash')              2      ('1h', 'claude-fable-5-2')      403
                                                ('1h', 'claude-opus-4-5')        44
                                                ('1h', 'claude-haiku-5-5')        4
```

The field names, on a real record (`type: "assistant"`), are **`promptCacheRequested`** (`"5m"` /
`"1h"`) and **`requestedModel`**, beside `requestRef`, `madeBy`, `effort`, `perTurnEffort`,
`promptCacheRequested` and `timestamp`. So:

1. **A per-record TTL is a MEASUREMENT, not a guess.** `ctl-keepalive.sh` does not need a new
   config table to learn a session's TTL — the session's own trace says it. What it needs is to
   READ the field it already reads past.
2. **The current global pair is wrong for exactly the class the operator named.** DeepSeek
   sessions request `5m`; every Claude model requests `1h`. `KEEPALIVE_IDLE_MIN/MAX`
   (3300/3540) is the `1h` family and is applied to BOTH, so the DeepSeek half is judged against
   a window it never asked for.
3. **`promptCacheRequested` is what the caller ASKED FOR, and is a LOWER BOUND — not the lifetime.**
   The operator's provider-log observation is that opendesign DeepSeek is still cached after ~3 h
   despite requesting `5m`, and their safe ping age is ~1 h55 m. A fix that pings at
   `5m` minus epsilon would ping far too often and pay for warmth that was never at risk. So the
   persisted value must separate two facts that are NOT the same number: `billed/requested` (from
   the trace) and `observed safe ping age` (empirical, per provider). Neither may be derived from
   the other, and an absent one is UNKNOWN and legal.
4. **The anchor is still wrong independently of the TTL.** `analyze` (`ctl-keepalive.sh:77-115`)
   takes the anchor from `type == "assistant"` — the RESPONSE record, so its timestamp is when the
   response ARRIVED, not when the request was SENT. The record carrying `promptCacheRequested` is
   the same record, so on this harness the call time is **not available in the trace**; the honest
   fix is to say so and use the response time with an explicit, bounded margin, rather than to
   claim a call timestamp that no field provides. (Verified: `grep -c` for `promptCacheTtl`,
   `lastMainThreadRequestAt`, `lastMainThreadCacheTtlMs` and `prompt_cache_ttl_reason` across this
   session's own transcript all return **0** — the harness's process-local TTL bookkeeping is
   never persisted, so it cannot be read by a helper either.)

**Reviewer note for whoever implements:** dropping `DEEPSEEK_OPENDESIGN_CACHE_TTL_MIN=110` as
"dead code" would delete the one number the operator gave us. It is dead as a CONSTANT because no
control path reads it; it is live as a REQUIREMENT. The fix should turn it into configuration
keyed by provider/model (or by the observed-lifetime it stands for), never just remove it.

**Not to be done here:** a TTL value for openai-codex must NOT be invented. The operator said it cannot
be tested now; the correct behaviour is unknown-and-legal until a measurement exists, and the record
should say which providers are MEASURED and which are unknown.

**Interim rule that this fix supersedes:** before it landed, a keepalive's 3300/3540 s window was a
CLAUDE-CLASS assumption, so on an OpenDesign/DeepSeek controller it under-kept the cache. A route with no
observation is now refused and logged (`ttl unknown; keepalive not armed for this route`) instead of being
guessed into that window; "the keepalive did not ping" must still be read as "this route has no measured
policy or the pane was busy", never as "the cache is cold".

## AGC-66 — agctl's code supports `pi` ONLY while the operator declared Claude the first-grade harness: no `claude` adapter row exists — FIXED, MERGED `a94deabc7`

**State:** FIXED and MERGED to origin/main as `a94deabc7` (merge commit, TWO parents `eec12246a`+`5b45cce2e` verified) ·
  `a5814dc3a` is certified PASS/verified (`rgw-20261218T063133-p1261199-tests-v1001`) and the
  restore head `fb6baedf5` also PASS/verified; ALL THREE called-for mutants came back FAIL
  (`70173e682` claude row removed, `740877e44` stale `DIALECTS` literal, `db2df43ab` `check()`
  accepting everything), so every new guard is proven to bite; and `git diff a5814dc3a HEAD --
  agctl/src/` is EMPTY. FIXED (filed 2026-12-18 by the
  operator's ruling, measured against the shipped code) ·
**Severity:** high (it is the difference between "documented supported" and "actually supported",
and every consumer that reads the capability table treats Claude as unsupported) · **Owner:**
vbpub-agctl · **Links:** `agctl/src/agctl/capability.py:36-38` (`HARNESS_DIALECTS` has ONE entry,
`"pi"`, and its own comment says "the ONE enabled pair set of the Pi-only milestone … Claude Code
and Codex are added only with their own adapters"), `capability.py:47-56` (`_enabled_pairs` /
the refusal message), `routes.defaults.toml` (all THREE shipped routes declare
`harnesses = ["pi"]`), `agctl/docs/HARNESSES.md` §0 (the same fact, stated for consumers)

**The operator's ruling (2026-12-18, verbatim):** "we defined claude as first grade harness to be
supported — our docs should list canonical feature comparison per harness. gets this synced and
checked what we miss."

**Measured gap.** `grep` for harness names across `agctl/src` finds `"pi"` twice and `"claude"`
**zero** times. So:
- a route declaring `harnesses = ["claude"]` is REFUSED as an unknown harness name, and — worse —
  a `claude`-shaped route cannot be written at all, so agctl can CONFIGURE only pi launches;
- `agctl routes` prints a picture in which Claude does not exist, while every controller session
  in this estate RUNS Claude;
- `scripts/controller/**` already has both halves (`h-claude-*.sh`, 4 files; `h-pi-*.sh`, 9), so
  the kit drives both and only the productised half is single-harness. That asymmetry is exactly
  the "move towards making controller scripts and agctl a single product" work, and this is one of
  its blocking cells.

**What the fix needs, and what it must NOT become.** A `claude` adapter row is a real
capability claim per `(harness, api_dialect)` pair, so it needs Claude's own dialect(s) and its
OWN effort vocabulary (Claude accepts `low|medium|high|xhigh`, not pi's seven including
`max` — `HARNESSES.md` §2 is the comparison). It must NOT reuse pi's row, and the
"refuse an unenabled pair, naming the pairs that would be accepted" behaviour
(`capability.py:47-56`) must keep working for whatever pairs stay unsupported. Witness: a route
with `harnesses = ["claude"]` LOADS and a launch resolves it; and an unenabled pair still refuses
BY NAME with the accepted list.

**Two corrections the implementation established, kept from the branch's own report** (the branch
could not edit THIS entry: AGC-66/65/67/68 are all commits newer than its base `64dca4d45`, so it
was told to skip the backlog step and the controller folds the text in on main):

1. **Claude did not first appear in `agctl/src` with this fix.** The original entry's grep claim
   implied it had. `accounts.py:28,69,74` already named `claude` in the credential-file map, the
   closed harness set and the validation path. The defect was that the capability PAIR table lagged
   vocabulary the module already had — not that the source tree had never heard of Claude.
2. **The shipped `providers.defaults.toml` still contains only its existing providers and LOADS.**
   This work adds no default Anthropic provider record. What remains unresolved and needs an
   OPERATOR decision: `accounts.defaults.toml:91-96` declares `anthropic:subscription` with
   `harness = "claude"`, and now that `anthropic` is a legal dialect, NO provider declares
   `api_dialect = "anthropic"` — whether to add that record is a product decision, not a fix.

**Not to be done here:** do not flip `routes.defaults.toml`'s three routes to Claude until the
adapter exists and a launch actually resolves — a default route that cannot load is worse than a
pi-only default. And do not weaken the capability check to make a route pass.

**Interim rule until this lands:** Claude remains the harness for CONTROLLER sessions (that is
where `ctl compact`, the handover and the forced-yield ladder live), and PI remains the harness
for IMPLEMENTERS — because pi's self-compaction is wired (`pi-ctl/core.mjs:2044`) while Claude's
compaction is a habit plus a forced-yield deny, and it is `agctl/docs/HARNESSES.md` §6 that says
so. Nothing in agctl may be read as "Claude is unsupported" — it is unsupported *in the route
registry*, and that is the defect.

## AGC-67 — a verb to ENUMERATE and REAP orphaned children of dead runs, instead of an agent leaving a spin loop behind

**State:** OPEN (filed 2026-12-18 from a live leak observed by `vbpub-ciu`, operator-endorsed) ·
**Severity:** medium (a leaked child burns CPU and wall clock permanently for the container's life,
and NOTHING in the estate can see it) · **Owner:** vbpub-agctl · **Links:**
`docs/design/agctl/DECISION-2026-12-16-monitor-subscriptions.md` (the batched monitor/event design,
still decision-only — the verb belongs here, not in a second design),
`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` CTL-129 and CTL-131 (the same defect class),
`nyxloom/docs/design-context-lifecycle-experiments.md` (E-015/E-020, the transcript-persistence
facts that make "is my parent alive" answerable)

**The observation (measured by the peer, not inferred).** PID 423979/423980: a `bash` tight loop
`while [[ ! -e $1 ]]; do sleep 0.01; done` polling a sentinel at
`/tmp/pytest-of-vscode/pytest-16137/…/child-go` whose DIRECTORY HAD BEEN DELETED, so the file can
never appear and the loop can never exit. Started 2026-12-17 07:48; at observation **20.8 h old,
31.5 min CPU at a continuous 2.5%**. It came from some suite's
`test_an_interrupted_lane_wait` — not ciu's — and it will persist for the container's life.

**The operator's framing (verbatim):** *"might be another use case for future agctl monitor/event
support to offer this in a correct way via its verbs instead of an agent cause this."*

**Why this is agctl's and not a test-hygiene note.** CTL-129 and CTL-131 already say a test must
not leak a holder. This entry is the other half: even with every test fixed, an agent, a helper or
a killed wrapper can leave a child behind, and the estate today has NO verb that can answer three
questions a human then has to answer by hand:
1. **which live processes belong to runs that are no longer alive?** (the parent is gone or
   reparented; the child is not);
2. **which of those are provably unable to make progress?** (polling a sentinel whose path was
   deleted is decidable; a wedged socket is not);
3. **which may I reap?** (the pid-signal rule: only a pid this controller started, never a
   pattern, never another session's lane).
A verb answers all three with evidence and prints what it would reap before reaping.

**What the verb must be, and must not be.**
- A **`agctl monitor`/`agctl reap` verb** (naming to be decided with the monitor-subscription
  design, not invented here) that owns the WHOLE lifetime: it starts the poll, supervises it, and
  is responsible for it ending when its parent dies — the "supervised-poll form" the operator
  asked for. The defect the leak shows is a poll with no owner.
- It may NEVER kill by pattern. `pgrep`-then-kill is exactly the rule this estate forbids; the
  verb must compare recorded pid + kernel start ticks (the idiom `ctl-compact.py`'s claim already
  uses) so a recycled pid cannot be mistaken for the one that leaked.
- Reaping another session's lane stays forbidden. A verb that cannot tell "mine" from "theirs"
  must report, never reap — and `controller_home` in the holder records is how it can tell.
- The undecidable cases must be REPORTED as undecidable, not guessed: "polling a deleted path" is
  provable, "wedged on a live socket" is not.

**Witness:** a fixture that leaks exactly the observed loop (a sentinel path deleted under a
sleeping poll), a verb run that LISTS it with the evidence that makes it decidable, a reap that
removes it, and a second fixture proving the verb REFUSES to reap a live lane's child and a
pid it did not start.

**Interim rule:** the observed loop is still running and is NOT ours to kill by pattern. Any
future report of it should name the pid and its recorded start ticks, and the operator decides.

## AGC-68 — seven help examples named a subcommand their verb does not have, or omitted a REQUIRED flag, so all seven exited 2 — FIXED, MERGED `51ac46244`

**State:** FIXED, MERGED `51ac46244` — `agctl/src/agctl/cli.py` carries the corrected examples and
`agctl/tests/test_help_examples_parse.py` is the witness that keeps them runnable. Merge-head lane
`rgw-20261218T074522-p1961106-tests-v1001` PASS, `binding: verified`, 1027 passed, coverage 100.00%.
Six mutant lanes each FAILED on their own sha, proving every guard bites. **Severity:** low
(nothing was broken, but the only examples a caller is given did not run, and a controller probing
account readiness follows them because help is the authority it has) · **Owner:** vbpub-agctl ·
**Links:** `agctl/src/agctl/cli.py` (the `examples=` tuples on the `pi`, `auth` and `resume`
VerbSpecs), `agctl/tests/test_help_examples_parse.py` (the registry-wide witness), and the shared
help renderer, which prints examples verbatim, so an example is never executed to check it

**Measured.** First measurement, 2026-12-18 while probing a route: all three
printed `pi` examples fail

```text
"agctl pi check"
"agctl pi check --json"
"agctl pi check --account pi:openai-codex-github2"
```

**Measured WIDER: SEVEN, not three (2026-12-18).** This heading's "three" was a CLAIM. The
registry-wide parse test below superseded it: the same walk found FOUR more broken examples on TWO
other verbs — `auth`'s two named `reseed`, which is not a subcommand (`unrecognized arguments:
reseed`), and `resume`'s two omitted the REQUIRED `--resume REF` (`the following arguments are
required: --resume`). Population measured on the base `702318f5d`: 65 examples, 38 at the top level
and 27 behind the five delegated verbs (`context` 10, `job` 8, `status` 3, `state` 6, `skills` 0);
the SEVEN were the only ones that did not parse, and every delegate example already did.

**For `pi`, specifically.** `agctl pi` takes NO positional subcommand. The working invocation is
the bare verb — `agctl pi --registry <path> --json` — which returns `{"schema":
"agctl-pi-check/1", "accounts": […6 accounts…]}` and is what resolved the route for this
session's dispatch (`pi:openai-codex-github2` → `status: ready, auth_type: oauth`).

**Why this is residue of AGC-8 and not a new feature.** AGC-8 (CLOSED 2026-12-15) built `pi`
readiness and its entry's own prose cites `agctl pi check --account <account>` as the shape — the
examples were written when the verb was planned as a `pi check` SUBCOMMAND and the implemented
verb is a bare `pi`. So the examples are stale text that the close of AGC-8 did not re-measure.

**Why it costs a caller more than a typo.** The cost is asymmetric: a controller about to dispatch
probes readiness FIRST, and the help it is handed fails with `unrecognized arguments` — which
reads exactly like "this verb does not support that" rather than "these examples are wrong". I
spent three calls on it, including one misread that looked like a probe returning help.

**What this entry advised at filing (superseded by what landed, below).** Correct the three
examples to the bare verb and assert that EVERY example in the verb registry RUNS — a test that
parses `examples` out of each `VerbSpec` and executes each against `--help`-neutral arguments. The
defect class — "an example was never executed" — was right; EXECUTION was the part the landed test
rejects, because `auth … --apply` writes and an example must never be handed to a handler.

**The fix that landed (2026-12-18).** The seven examples were corrected to what the verbs actually
accept — the bare `agctl pi` plus its flags, `agctl auth --from-account … --to-account … [--apply]`,
and `agctl resume --resume impl-1 --prompt …` — and the durable half is
`agctl/tests/test_help_examples_parse.py`: it walks EVERY `VerbSpec.examples` in the built registry
and asserts each one PARSES (`app.parse_args`, which dispatches nothing, so `auth … --apply` can
never write), with two floors (65 total, 27 reached through delegates) and an equality between what
the walk collected and what the registry declares. That equality is what keeps the walk from
quietly dropping the delegated half while every count floor still passes.

**Not to be done here (unchanged):** this is NOT a reason to ADD a `check`, `reseed` or `resume
<ref>` subcommand — the bare and flag forms work, and adding a subcommand to make stale text true is
backwards. **Residue, deliberately left:** three module docstrings still describe the forms that do
not exist — `agctl/src/agctl/cli.py:366` ("`agctl auth reseed`"), `agctl/src/agctl/pi.py:213`
("`agctl pi check`") and `agctl/src/agctl/reseed.py:3` ("`agctl auth reseed --from-account …`") —
because this unit's source scope was the seven example strings; correcting prose that no test reads
is a separate, reviewable edit.

## AGC-69 — a controller role whose governed project lives in ANOTHER repository has no first-class project root: `ctl new` cannot name it and no verb consumes it

**State:** OPEN, MEASURED 2026-12-18 while bootstrapping the `rustdesk` controller role on operator request ·
**Severity:** medium (the role can be created by writing STATE.md by hand, but nothing records or consumes the governed
tree, so every reader — `resume-read.sh`, a successor, an implementer's brief — must carry it in prose) ·
**Owner:** vbpub-agctl · **Links:** `ctl-new.py:26-36` (`repo_root()` requires `scripts/controller/ctl` AND
`account-home.py` in the directory it names), `ctl-new.py:39-45` (`state_root()`, `--state-dir` verbatim),
`resume-read.sh:146-148` (`state_dir()`; `RESUME_READ_STATE` wins), `resume-read.sh:59` (`REPO`,
`RESUME_READ_REPO`), CTL-136 (the gate half), AGC-70 (the account refusal met on the same bootstrap)

**Measured.** The operator asked for a role governing `/workspaces/vbpro/rustdesk-downloader`, an EXTERNAL checkout
(`volkb79-2/vbpro`), with the controller session rooted in `/workspaces/vbpub` because that is where the kit, the
harness launchers and the account registry live. Findings:
- The **STATE root is already decoupled**: `--state-dir` takes any path, and `resume-read.sh` honours
  `RESUME_READ_STATE`. Verified by the peer (vbpub-agctl) and by reading `state_dir()`.
- The **governed tree is NOT modelled at all**. `ctl new --repo-root` does not mean the project: `repo_root()` requires
  the kit's own markers in that directory and refuses any other checkout (`account-home.py is missing from this
  checkout`). There is no `project_root` key any verb consumes; both backlogs and both `CHANGES.md` were searched and
  nothing was filed in this space before this entry.
- Consequence: the role was created by writing STATE.md directly (`resume-read.sh:118-127` makes the file authoritative
  — it prints `'rustdesk' is not a readable role. To START one, write .controller-state/<role>/STATE.md first`), and
  the governed root is carried as a `**Governed root:** <abs>` line that nothing reads.

**Wanted.**
1. A **first-class project-root field** written by `ctl new` (or a documented convention the verb prints), machine-read
   rather than prose, so a successor and the gate (CTL-136) read the same fact.
2. A **verb that CONSUMES it** — at minimum a readback (`ctl new`/`ctl status`/`resume-read.sh` printing the governed
   root with its repository and default branch), so the field is not a decorative line. File the consumer in the same
   change: a field no code reads is the "config a reader cannot act on" class this backlog keeps recording.
3. **`ctl new --repo-root` help must stop implying it names the project.** Either rename it to `--kit-root` or say
   plainly that it is the KIT checkout used for the launch line and refuses any tree without `account-home.py`.
4. Do NOT "fix" this by copying the kit into the external repo: that creates two drifting kits and defeats the single
   `scripts/controller/` writer rule.

**Witness:** a fixture external checkout with no kit files; `ctl new <role> --state-dir <tmp> --account <label>`
records the governed root from an explicit `--project-root` argument; `resume-read.sh <role>` prints the recorded root;
a second run with a DIFFERENT root for the same role name is refused (one role, one governed tree).

**Interim used in the field (not a fix):** role state written directly into vbpub's `.controller-state/rustdesk/`
with a `**Governed root:**` fact line; `resume-read.sh rustdesk` reads it correctly from the vbpub checkout.

## AGC-70 — `ctl new --account` cannot launch ANY Open Design label: the login probe returns `unknown` and the launcher treats "cannot be probed" as "not logged in"

**State:** OPEN, MEASURED 2026-12-18 (`ctl new rustdesk --account opendesign:volker` exits 2 on this host) ·
**Severity:** high (the estate's own first-grade decision is to run Open Design account sessions as Claude; the one verb
that creates a role refuses every such account) ·
**Owner:** vbpub-agctl · **Links:** `ctl-new.py:93-99` (`claude_login_state()` returns `"unknown"` for any label whose
prefix is not `anthropic`), `ctl-new.py:~283` (the refusal `login: unknown; refusing to launch an account whose live login
is not confirmed`), `account-home.py --list` (`opendesign:volker` has provider `opendesign_volker` and an EMPTY home), AGC-59

**Measured.**
```
$ ctl new rustdesk --account opendesign:volker
ctl new: account 'opendesign:volker' login: unknown; refusing to launch an account whose live login is not confirmed
(no live identity probe exists for this Open Design gateway account). Current Claude status:
anthropic:subscription login: unknown; opendesign:github2 login: unknown; opendesign:volker login: unknown.
```
`claude_login_state` has exactly two outcomes for a non-`anthropic` label: `unknown`, and the caller refuses anything not
`logged in`. The operator launches this session with `CLAUDE_OD_ACCOUNT=volker claude-od`, i.e. a real, working Open
Design gateway account, and the registry prints its legitimate label. So the verb refuses the account the operator is
actually using, and the only label it would accept by name (`anthropic:subscription`) is not the account in use.

**Why the conflation is the defect, not a missing probe.** "No local reader can prove the gateway accepts this key right
now" and "this account is not logged in" are DIFFERENT facts, and a tool that cannot express the first renders it as
the second — the same filter-narrower-than-its-condition class AGC-59 records. A refusal whose message claims
"not logged in" for an account that is demonstrably working sends the caller looking for a login problem that does not
exist.

**Wanted.**
1. A distinct **`unprobed`** state for gateway accounts, **launchable** when the caller acknowledges it explicitly
   (a flag such as `--allow-unprobed`, or accept `--account` with a printed warning), while `not logged in` (a probed
   negative) still refuses.
2. **Never fabricate `logged in`** for an unprobeable route, and do not weaken the `anthropic` probe to achieve the
   restructure.
3. The printed launch line records the label (`opendesign:volker`) and the later `ctl`/`resume` paths do not re-probe,
   so a stale probe cannot lock the session out afterwards (verified: the label is recorded, not re-probed).
4. **Witness:** a fixture registry with an `opendesign:*` row; assert (a) `ctl new` without the acknowledgement refuses
   naming `unprobed` (not "not logged in"), (b) with the acknowledgement it creates the role and prints the exact label,
   (c) an `anthropic:*` row whose probe says `loggedIn: false` still refuses.

## AGC-71 — a capped resume-read slice announces the CUT but not the LOSS: sections past the cap are invisible at the point of use, and nothing above the cut says they exist

**State:** FIXED, MERGED `8a1a7f65e`. Lane `rgw-20261218T134904-p1097687-suite-v1001` PASS, `binding: verified`. ·
**What landed (branch `agc71-read-geometry-20261218`, 4 commits, `c4d43f67e`..`c2bdf1d82`, 12 files all
under `scripts/controller/**`, 1747 insertions):**
1. **ONE cap authority.** `ctl-compact.py`'s `fit_caps`/`effective_caps` is the single implementation of
   `resume-read.sh`'s arithmetic, and `ctl-hygiene.sh` CALLS it rather than re-deriving it. The
   pre-fix defects were measured, not guessed: `read_geometry_config`'s regex `^([A-Z_]+)=(\d+)$` has
   no DIGITS, so `RESUME_READ_CAP_SECTION8=2500` could never match, section8 read as `missing`, `None`
   poisoned `fit_caps`, and EVERY effective cap came back `None`; and `effective_caps` used a literal
   `0` where the reader uses `$CAP_DECISION_FILE`, so the sum landed on exactly 28,000, `scale=0`,
   nothing scaled, and the tool certified a 15,000 B cap for a reader that applies 13,125.
2. **The MOVE verb** the operator's ruling asked for — `ctl persistence --move plan:<KEY> --move
   'state:<HEADING TEXT>'`: MOVE a controller-named block WHOLE, planned and applied in ONE call, with
   the cap ADVISORY so nothing refuses a write on a byte count, and no size heuristic or bulk form.
   This is "MOVE content out with a verb, never shave bytes by hand" as a tool, not a convention.
3. **The reader's own notice.** `resume-read.sh`'s head-mode slice now prints what is BELOW the cut
   (`omitted_names`: the headings and top-level keys the reader does NOT get), because "46 B omitted"
   tells a reader nothing about whether the missing part matters — which is AGC-71's headline defect.
4. **`ctl persistence`** reports the read geometry of every persistence file a successor's read slices:
   bytes, DECLARED and EFFECTIVE cap, share served and bytes omitted.

**Severity:** medium (the marker is honest, so no silent data loss — but a reader who skims the top of a slice sees a
complete-looking document whose prohibitions or units are entirely below the fold) ·
**Owner:** vbpub-agctl · **Links:** `resume-read.sh:159-174` (`emit()`, the head-mode branch), `:167` (the TAIL-mode
top notice that head mode lacks), `.env.controller:391` (`RESUME_READ_TOTAL=28000`), `:397`
(`RESUME_READ_CAP_PLAN=1500`), AGC-43 (the plan is READ — this is about WHAT of it is read)

**FOLDED 2026-12-18 into a larger unit.** This entry is the READ-path half. The same measurement found the two
root causes that let a controller believe its persistence is fine: `ctl compact` certifies against the cap it READ rather
than the cap a successor's reader USES (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` **CTL-137**), and the notifier
aimed at persistence mentions `plan.yaml` zero times and resolves a role's STATE to a different file than the reader
(**CTL-138**). The operator's direction is that the whole thing is ONE unit: the cap is ADVISORY, and prune/archive/move
happens MECHANICALLY before compaction. Brief: `.controller-state/agctl/briefs/BRIEF-AGC71-read-geometry.md`.

**Caps quoted in this entry are the UNSCALED ones.** The fixture uses a minimal state root with one plan slice, where
`fit_caps` does not engage and the slice prints `cap 1500 B` (the configured `RESUME_READ_CAP_PLAN`). A REAL topic role
prints its plan under a scaled cap — measured 2026-12-18 at `cap 1312 B` for both `rustdesk` and `agctl`, because the
role's total slice caps exceed `RESUME_READ_TOTAL` and every cap is reduced proportionally. Both numbers are correct for
their own configuration; do not read the fixture's 1500 as stale against your role's 1312.

**Measured (fixture, reproducible).** A role state with a 1573 B `plan.yaml` whose `forbidden:` block begins at byte
1500. `RESUME_READ_STATE=<fixture> resume-read.sh fixture` prints the narrative, cuts at 1500 B sharing the word
`something`, and then appends
`[... TRUNCATED: 73 B omitted after the first 1500 B (cap); read the file for the rest ...]`.
The `forbidden` lines are **never printed**, and there is **no notice above the cut** — the slice's first line is the
`== … (1573 B, cap 1500 B) ==` header, then complete-looking prose. A second fixture with 619 B omitted behaved
identically.

**Why the marker is not enough.** It answers "was this cut?" only for a reader who reaches the end of the slice. The
consequential fact a plan carries — what is FORBIDDEN, which unit comes next — is exactly what tends to sort last,
and is invisible to anyone who uses the top of the slice as their briefing. The tool is a filter narrower than its
condition: it reports the SIZE it lost, never the CONTENT that is below.

**Wanted — pick one, and (b) is strictly better.**
- (a) Print a truncation notice at the TOP of the slice as well as the bottom, so a skimmer cannot miss that the
  document continues. This is the symmetry `emit()` already has in TAIL mode (`:167` puts the notice first).
- (b) Make the head-mode notice NAME the headings it had to cut — the omitted bytes are in hand, so the `##`/top-level
  keys in them can be listed (`omitted below: "## FORBIDDEN", "## NEXT UNIT"`). This tells the reader what EXISTS
  below rather than merely that something does.

**Do NOT "fix" it by raising `RESUME_READ_CAP_PLAN`.** `RESUME_READ_TOTAL=28000` is the Bash tool's inlining budget
and every cap is scaled down to fit it (`fit_caps`). Raising one cap steals bytes from another slice, which is the
failure the scaling exists to prevent. A larger plan is not the remedy; a plan that says what is below is.

**Doc gap to close with the same change (authoring convention, grepped and documented NOWHERE — not `README.md`, not
`docs/DESIGN-GUIDE.md`, not the `controller-handover` SKILL.md):** a capped slice keeps its START, so a plan's
`forbidden` list and its unit boundaries belong at the TOP of the file. Every plan author currently rediscovers this
by losing a section; the `rustdesk` plan lost U1 and every `forbidden` line in its first draft and was compressed
1229→fits only because its author noticed the cut.

**Witness:** the fixture above as a test — a plan with a `forbidden` block past `RESUME_READ_CAP_PLAN`; assert the
slice carries a notice ABOVE the cut (or a list of the omitted headings) and that the `forbidden` content is
reachable from that notice alone.

## AGC-72 — AGC-68's defect class in the PROSE its witness cannot see: three live sites named a subcommand their verb does not have

**State:** FIXED, gating on a lane PASS (witness `agctl/tests/test_prose_names_no_missing_subcommand.py`
added and mutation-tested; mutant KILLED) · **Severity:** low (nothing was broken, but a controller
probing account readiness follows the docstring it is READING, not a `--help` page, and every one of
these exits 2 on a verb that exists) · **Owner:** vbpub-agctl ·
**Links:** `agctl/src/agctl/reseed.py` (module docstring), `agctl/src/agctl/cli.py`
(`auth_reseed_view` docstring), `agctl/src/agctl/pi.py` (`all_accounts` docstring),
`scripts/controller/ctl-restart-check.sh` (header comment),
`agctl/tests/test_help_examples_parse.py` (the witness that CANNOT see this), and the new
`agctl/tests/test_prose_names_no_missing_subcommand.py`

**WHY THIS IS AGC-68's OWN DEFECT AND NOT A NEW ONE.** AGC-68 fixed seven `VerbSpec.examples`
strings that named subcommands their verbs lacked, and closed with a registry-wide witness that
every example PARSES. That witness walks `verb.examples` only. **A backticked command inside a
docstring or a comment is read just as literally** and was left completely unwitnessed — so the
class survived its own fix, in the one text the fix's witness structurally cannot reach.

**MEASURED on `origin/main` `d311bd827` — three live sites, each a command a reader would copy:**
| site | text | why it cannot run |
|---|---|---|
| `reseed.py` docstring | `agctl auth reseed --from-account <codex> --to-account <pi>` | `auth` IS a real verb; `reseed` is NOT a subcommand — `--from-account`/`--to-account` are its OPTIONS |
| `cli.py` `auth_reseed_view` | `` `agctl auth reseed`: plan first …`` | same |
| `pi.py` `all_accounts` | `pi auth check` and `agctl pi check` | `pi` is a TOP-LEVEL verb with **NO** subcommands |
| `ctl-restart-check.sh:16` | `agctl auth reseed` (a shell comment) | same as the first |

Verified against the REAL registry, not by reading the source: `build_cli()` →
`'auth' in verbs: True`, `'reseed' in verbs: False`, `auth` has no `delegate`. So the claim
"auth has no subcommands" is measured; a reader who typed either form got exit 2.

**THE WITNESS — deliberately NARROW, because a broad scan manufactures findings.** It matches only
a backticked `` `agctl <verb> <word>` `` where `<word>` is not an option (`-…`), not a placeholder
(`<…>`), not an elision, and **not an ALTERNATION containing `|`**. That last exemption is load-bearing
and was measured: without it the scan reported `agctl skills install|check|list|uninstall`, which is
CORRECT as written (all four are real subcommands). **My first draft of the scan produced that false
positive** — the "a probe's own grid manufactures false negatives" trap in its positive form, recorded
here so the next reader keeps the exemption. With it, the scan reports **0** on the shipped tree.

**THE WITNESS IS MUTATION-TESTED, and it caught my own bad case.** Reintroducing the original
`agctl pi check` line makes it FAIL with `src/agctl/pi.py:213: agctl pi check — 'pi' has no
subcommand 'check' (real: NONE)`; restoring makes it pass. It also caught a defect in my own test
data first: I had asserted `` `agctl auth reseed …` `` was CLEAN, and it is not — an elision after a
missing subcommand is still the missing subcommand. The assertion was wrong, not the code, so the
assertion changed to `` `agctl auth …` ``. A second test feeds the scanner the shapes it exists to
catch, because **a regex that matches nothing reports every tree clean** — the vacuous-green trap.

**A CORRECTION NOTE MUST NOT SPELL A RUNNABLE WRONG COMMAND.** My first fixes wrote the broken form
back into the prose while explaining it ("the docstring said `agctl auth reseed`"), which re-created
the defect the note was fixing — the scan flagged my own notes. Each site now says "appended a
`reseed` subcommand" instead of reproducing it. That is a rule for future correction notes, not just
this ticket.

**Related:** AGC-68 (the same class, in `examples` — closed and merged `51ac46244`). Not a
duplicate: this is the surface AGC-68's witness cannot walk, and its fix is the walk.

## AGC-73 — Bash and Python resolve the SAME configuration to DIFFERENT directories, so one launch can be visible to `agctl` and invisible to the controller (REVIEW-2026-12-14 IMPORTANT #1)

**State:** OPEN, MEASURED 2026-12-18 against the tree at `5b4ff4ffa` (not read from the review) ·
**Severity:** high (two readers disagree about WHERE THE STATE IS: a working launch can disappear from
one view and appear beside another estate's history in the other, and neither errors) · **Owner:**
vbpub-agctl · **Links:** `agctl/src/agctl/config.py:556-566` (`expand(config, base)` with
`base = Path.cwd()`), `:52` (`RUNS_VAR`), `scripts/controller/lib.sh:531-533` (resolves against
`CONTROLLER_HOME`), `ctl-status.sh:98` (**already fixed** by AGC-48 — it honours the override),
`docs/reviews/REVIEW-2026-12-14-holistic.md` IMPORTANT "Configuration and evidence readers" #1, AGC-45

**This is the one IMPORTANT-tier finding I measured as still live.** The review's own text and its
disposition were never tracked as a ticket, so AGC-30's "all ten BLOCKING fixed" said nothing about
this tier and nothing noticed it standing.

**MEASURED AT `5b4ff4ffa` — three clauses, each independently checked:**
| clause | state |
|---|---|
| `config.py` loads `.env.controller.local` | **NO** — `grep` for the name in `config.py` returns nothing |
| relative `CONTROLLER_RUNS_DIR`: Python vs Bash | **DIVERGE** — `config.py:565` `expand(configured, base)` where `base = Path.cwd()`; `lib.sh:533` `$CONTROLLER_HOME/$CONTROLLER_RUNS_DIR` |
| `ctl-status.sh` honours the override | **FIXED** — `:98` `runs_dir=${CONTROLLER_RUNS_DIR:-$CONTROLLER_HOME/runs}` (AGC-48) |

So the review is TWO-THIRDS accurate as written and its headline clause is still true exactly as
stated. That matters because the sub-clause was repaired and the entry could easily be read as closed.

**Why it is not a style issue.** `Path.cwd()` is the PROCESS's directory, so `agctl runs` and
`ctl-status.sh` opened from different directories, with a byte-identical `.env.controller.local`,
resolve `CONTROLLER_RUNS_DIR=runs-new` to two different absolute paths — and **nothing reports the
disagreement**. The estate view then shows an empty history with no error, which is
indistinguishable from "no runs yet".

**Wanted (from the review, verbatim):** *"Resolve the paths once and make every consumer use the
returned paths."* Concretely: one resolver owns the base rule, `config.py` reads the same local
override file the shell does (`--defaults`/layer discovery already exists at `:325-345`), and both
readers are witnessed against a relative value.

**Witness:** a fixture that sets a RELATIVE `CONTROLLER_RUNS_DIR` plus a `.env.controller.local`
carrying an override, then asserts both readers name the SAME absolute directory — and that a
non-default value is reported, not guessed.

## AGC-74 — `CLAUDE_JOB_EFFORT`/`CLAUDE_REVIEW_EFFORT` are configured, required with `:?`, and reach NO launch: the only effect is a word written into the `.route` record (REVIEW-2026-12-14 IMPORTANT #2)

**State:** OPEN, MEASURED 2026-12-18 at `21444fff6` · **Severity:** medium (two operator-facing config
keys are DEAD, and worse, they are *required* — an unset one aborts the launch — so the operator
believes they steer reasoning effort while they only label the record; the record then certifies an
effort the run never used) · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/h-claude-job.sh:196` (the ONLY occurrence: a `printf` into `$out/$name.route`),
`h-claude-review.sh:45` (`export CLAUDE_JOB_EFFORT=${CLAUDE_REVIEW_EFFORT:?...}` — aliases one dead
key to the other), `.env.controller:247-248` (`=default`), `docs/reviews/REVIEW-2026-12-14-holistic.md`
IMPORTANT "Configuration and evidence readers" #2, AGC-45, AGC-73 (same review, same tier)

**Measured, not read from the report.** Across `scripts/controller/`, `effort` occurs in
`h-claude-job.sh` **exactly once** — at `:196`, inside

```
printf 'harness=claude route=%s account=%s model=%s effort=%s role=%s\n' ... "${CLAUDE_JOB_EFFORT:?...}" ... > "$out/$name.route"
```

**Nothing exports it, nothing passes it to the harness, and `--effort` is not among the launch argv.**
The same holds in `h-pi-job.sh` (no `effort` passthrough either). So the value's single observable
effect is a field in a record file that a reader will reasonably read as evidence of how the run was
launched.

**Why this is a defect and not a documentation gap.** A config key guarded by `:?` is a *contract*: it
says "this must be set, or the launch is wrong". Here the guard is satisfied by a value the launch
then ignores. A reader auditing `.route` sees `effort=xhigh` and concludes the run used xhigh
reasoning; the harness used its own default. **The record and the behaviour disagree, and the record
is the thing we kept.**

**Wanted.** Either (a) pass the effort through to the launcher (and witness that argv carries it), or
(b) remove the key and the record field, so nothing claims an effort that was never applied. A third
option — keep the field, rename it to say it is recorded-but-not-applied — is worse than either: it
keeps a config knob that does nothing and a false field in a record.

**Witness (either branch):** with `CLAUDE_JOB_EFFORT=xhigh`, assert the launched argv/env CONTAINS
xhigh (option a); or assert `.env.controller` no longer declares it and `.route` no longer carries it
(option b). A witness that asserts only the `.route` TEXT passes on today's defect and is therefore
the wrong witness.

## AGC-75 — three ambient settings make a value's PRESENCE mean the opposite of what its spelling says, and each is silent (REVIEW-2026-12-14 IMPORTANT #3)

**State:** OPEN, MEASURED 2026-12-18 at `d3de53ad1` · **Severity:** high (`CONTROLLER_REMOTE_DRYRUN=0`
is the operator writing "do not dry-run" and getting "dry-run, nothing sent, exit 0" — a gate that
reports success having sent nothing; the other two disable a guard and a live sidecar without a word)
· **Owner:** vbpub-agctl · **Links:** `scripts/controller/remote-gate.sh:846` (`[[ -n
${CONTROLLER_REMOTE_DRYRUN:-} ]]`), `:880` (`CONTROLLER_REMOTE_GATE_PY`), `h-pi-job.sh:1896`
(`[[ ${PI_LIVE:?...} == 1 ]]`), `docs/reviews/REVIEW-2026-12-14-holistic.md` IMPORTANT #3, AGC-74

**MEASURED — all three stand at `d3de53ad1`, each read at its own site:**

| setting | site | how it decides | what `0`/a typo does |
|---|---|---|---|
| `CONTROLLER_REMOTE_DRYRUN` | `remote-gate.sh:846` | `[[ -n ${VAR:-} ]]` — **NONEMPTY** | `=0` reads as "yes, dry run"; it prints the argv, **sends nothing, `exit 0`** |
| `CONTROLLER_REMOTE_GATE_PY` | `remote-gate.sh:880` | assigned, then used in place of the runner **snapshot** | the configured runner is bypassed with no notice |
| `PI_LIVE` | `h-pi-job.sh:1896` | `[[ ${PI_LIVE:?…} == 1 ]]` — **exact string `1`** | `true`/`yes`/`01`/typo all silently DISABLE the sidecar |

**The unifying defect, and why one ticket covers three sites.** In each case the *spelling* of the
variable suggests a boolean or a path, and the *implementation* uses a different test — nonempty, or
exact equality with one literal. The operator cannot predict which, nothing warns, and the observable
result is either a silent no-op or a false success. Fixing one site leaves the class alive, which is
exactly how AGC-28 recurred in three files.

**The specific hazard worth naming.** `CONTROLLER_REMOTE_DRYRUN=0` returning **exit 0 after sending
nothing** is the AGC-40 shape in a different place: a caller reads success for work that never
happened. A dry run is legitimate; a *silently inverted* one is not.

**Wanted.** One decision per variable, written where it is read: either a strict boolean parser that
REFUSES anything not in `{0,1,true,false,""}` (and says which value it refused), or a presence-only
flag RENAMED to say so (`_ENABLE`/`_PRESENT`). `PI_LIVE` should accept the strict boolean set or refuse;
`CONTROLLER_REMOTE_GATE_PY` should ANNOUNCE that it bypasses the snapshot, since a bypass that is not
reported is indistinguishable from a snapshot that was used.

**Witness:** for each variable, a fixture that sets the misleading value (`DRYRUN=0`, `PI_LIVE=true`)
and asserts the tool REFUSES it (exit 2 with the refused value named) rather than proceeding. On today's
code all three proceed, so any witness that merely asserts "the feature is off" passes vacuously.


## AGC-76 — two witnesses exist in the tree and neither can fail: one ends `|| true`, the other runs in NO lane (REVIEW-2026-12-14 IMPORTANT, "the suite can pass without running them")

**State:** OPEN, MEASURED 2026-12-18 against `dd51d96a1` (each clause read from the file, not from
the review — and the review's OWN example was already half-stale) · **Severity:** high (the suite's
green is the only evidence a fix landed; a witness that cannot fail does not strengthen it, it
LAUNDERS it) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/tests/test-claude-job.sh:103`,
`scripts/controller/tests/test-codex-steer.sh`, `scripts/controller/tests/run-suite.sh:60-106`,
`scripts/controller/tests/run-suite.sh:194-197`, `docs/reviews/REVIEW-2026-12-14-holistic.md` IMPORTANT
"the suite can pass without running the witnesses for two public pane operations"

**Clause 1 — `test-claude-job.sh:103` asserts nothing. MEASURED, LIVE.**
```bash
# The child argv must ask for the machine stream, NOT a human one.
grep -q -- '--output-format stream-json' "$ROOT/runs/ok.jsonl" 2>/dev/null || true
```
The comment claims the child argv "must" ask for the machine stream, and the command cannot fail:
`|| true` makes the exit status unconditionally 0, and `2>/dev/null` hides a missing file. Two
suppressions on a five-word assertion. **A future edit that drops `--output-format stream-json`
from the launcher leaves this suite GREEN.**
Witness: the same `grep -q` **without** `|| true` and **without** `2>/dev/null`, against the fake
launcher's captured argv (the file already does this correctly for the prompt text at `:135-140`
via `CJ_ASSERT_PRINT` — the pattern to copy is IN this file).

**Clause 2 — `test-codex-steer.sh` runs in NO lane. MEASURED, LIVE.**
`grep -n 'test-codex-steer'` over `tests/run-suite.sh` and `run-gate.toml` returns **nothing**; the
file is on disk (4,702 B, 2026-12-14) and prints its own PASS line at `:124`. **It has never been
wired into any lane**, so "PASS codex-steer" is a line nobody runs.
**The review's own sibling claim is STALE and is the reason this needed re-measurement:**
`test-claude-window.sh` **WAS** added, at `run-suite.sh:197`, with a comment at `:194` recording
that it "ran in NO lane until 2026-12-16". So the review named two witnesses and the tree has fixed
one. **A ticket that lists two and fixes neither would have looked complete.**

Witness: the suite's own argument-list assertion — `test-entrypoints.sh` or a `run-suite.sh`
self-check that every `tests/test-*.sh` on disk appears in the suite OR is registered in a
documented exclusion list with a reason. Today the file set and the invocation list are two
independent literals and nothing compares them. **Cover the SET, not this one file**, or the next
added witness repeats the class.

---

## AGC-77 — the prompt states a boundary the shipped default DISABLES, and three documents describe defaults the estate does not ship

**State:** OPEN, MEASURED 2026-12-18 against `dd51d96a1` · **Severity:** high (an agent reasons about
its own blast radius from a false premise: it believes it cannot signal the host, while the switch
that would make that true ships OFF) · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/implementer-prompt-rules.md:1`, `scripts/controller/README.md:208`,
`scripts/controller/.env.controller:70`, `:83`, `scripts/controller/h-pi-job.sh:280`,
`scripts/controller/h-pi-pane.sh:153`, `AGENTS.md:1174`, `scripts/controller/docs/CONFIGURATION.md:251`,
`docs/reviews/REVIEW-2026-12-14-holistic.md` IMPORTANT #6 and #8

**Clause 1 — the PID-namespace sentence is UNCONDITIONAL. MEASURED, LIVE.** This is IMPORTANT #6's
second half and it is stated in the FIRST LINE of the file every implementer prompt appends:
```
Pi implementer bash and user `!`/`!!` commands run in a fresh user namespace and private
PID namespace while the tracked guard files are unchanged.
```
`grep -c 'PI_CTL_PIDNS' implementer-prompt-rules.md` = **0**. No conditional, no "when enabled".
Meanwhile `.env.controller:83` ships **`PI_CTL_PIDNS=off`** and every launcher validates it:
`h-pi-job.sh:280` `${PI_CTL_PIDNS:?...}`, `:283` `*) ERROR … use on or off`, and
`h-pi-pane.sh:153-154` prints on the OFF arm **`pi-ctl-pane: PI_CTL_PIDNS=off, model bash runs
WITHOUT the bwrap namespace`** — **the launcher knows and says so; the RULE FILE, which is what
reaches the agent, says the opposite.** The launcher's warning goes to stderr of the controller;
the rule file goes into the prompt. **The agent is told the boundary exists precisely where the
estate disables it.**
Correction direction: render the effective value INTO the appended rules at launch (the launcher
already computes `pidns_mode` at `:280` and could compose the sentence), or state the sentence
conditionally and require the caller to include the switch's value. **Do not fix by flipping the
default** — that is an operator decision (CTL-65 is the record that isolation is not
tamper-resistant either way).

**Clause 2 — `AGENTS.md` says a pi controller's thinking defaults to `max`; `.env.controller` ships
`high`. MEASURED, LIVE.** `AGENTS.md:1174`: *"The defaults are provider `opendesign_volker` …,
thinking `max` …"*. `.env.controller:69-70`: *"`high` is the estate default: `max` costs more per
turn with no recorded reason to prefer it for a controller."* `PI_CTL_THINKING=high`.
**The doc and the shipped value both changed, in opposite directions, and the comment explaining
WHY `high` wins lives only in the file the operator reads.** Same class as AGC-74: the estate
carries a decision in a comment and the doctrine says the old thing.

**Clause 3 — `CONFIGURATION.md:251` still prints `hard_tokens` = `250000`; the policy ships
`252000`.** MEASURED: `jq -r .hard_tokens context-policy.json` = `252000`; the table row says
`250000 here`. The adjacent row (`:250`, `soft_tokens`) is **correct** at `220000`, and
`CONFIGURATION.md:231-233` records the `120000/250000` → `220000/252000` correction — so the file
explains the drift in prose and still carries the stale literal in its table. **This is the review's
IMPORTANT #6 evaluated honestly: its headline, "AGENTS.md:918 soft 120000 hard 250000", is STALE —
`AGENTS.md:937-938` now states 220000/252000 and disclaims itself. The live residue is the
CONFIGURATION.md table, 2,000 tokens off.**

Witness: a check that `CONFIGURATION.md`'s `soft_tokens`/`hard_tokens` rows equal
`context-policy.json` (the file that owns them). It would have caught clause 3 today and would have
caught the 120000/250000 residue before it was hand-fixed.

---

## AGC-78 — run-name equality is treated as run IDENTITY: an ACTIVE run is reported ENDED because a same-named legacy `.done` is read first

**State:** OPEN, MEASURED 2026-12-18 against `dd51d96a1` · **Severity:** high (the estate view
reports a LIVE run as finished, so a controller believes a lane is gone and may re-dispatch the same
name or merge on the strength of an earlier run's outcome) · **Owner:** vbpub-agctl · **Links:**
`agctl/src/agctl/estate.py:235-250` (`:246` the ended-first return), `agctl/src/agctl/runs.py:104`,
`:416`, `docs/reviews/REVIEW-2026-12-14-holistic.md` IMPORTANT "Run-name equality is treated as run
identity"

**Clause 1 — `_run_status` returns `ENDED` BEFORE it looks at the live lock. MEASURED verbatim at
`estate.py:246`:**
```python
if record.state() == ag_runs.ENDED:
    return ag_runs.ENDED
lock = record.path("lock")
```
`record` is the MERGED record, and `runs.py:104` states the resolution rule plainly: *"Each
extension resolves on its own: the first configured directory that holds a file of …"* — so the
`done` that satisfies `state()` and the `lock` two lines later **need not come from the same
directory, nor from the same launch.** A run whose configured-dir `.lock` says a wrapper is alive
and whose legacy-dir `.done` says an earlier launch of the SAME NAME ended is reported **ENDED**.
**The lock is not stale; it is never read.** This is not a guess about ordering — the early return
is the first statement in the function.
Correction: decide liveness **once**, from the lock, and label an ended-while-locked record as the
contradiction it is rather than picking the first field that answers.

**Clause 2 — the merge is per-extension and there is no invocation identity to key on. MEASURED:
`runs.py:19` itself says "when a registry record and a legacy flat file exist for one name, the
registry's values win: a run cannot have two routes", while `:104` and `:416` resolve each
extension independently.** A per-extension rule is correct only if every extension carries the same
launch id, and a legacy flat file has none. `RunRecord` identity is the NAME. **The estate has an
invocation id for the lock (`pid=` / `started_epoch=` / kernel start ticks — AGC-*'s lock identity
work) and the merge does not compare it.**
Witness: a fixture that writes `<name>.done` in the legacy directory and a LIVE `<name>.lock` in
the configured directory, then asserts the status is **not** `ENDED`. On today's code it is `ENDED`,
so a fixture asserting only "the configured dir is read" passes vacuously.

---

## AGC-79 — the job registry writes the SNAPSHOT before the registration EVENT, and an unknown id is success-with-nothing in one mode and a refusal in the other

**State:** OPEN, MEASURED 2026-12-18 against `dd51d96a1` · **Severity:** medium (the two artefacts
can disagree after an interruption, and a subscriber can be told a job completed while `job list`
still says started) · **Owner:** vbpub-agctl · **Links:** `agctl/src/agctl/jobs.py:181`
(`_write_record` then `_append_event`, same function `_register_locked`), `agctl/src/agctl/jobs_cli.py:89`,
`docs/reviews/REVIEW-2026-12-14-holistic.md` IMPORTANT "The job registry has two sources of truth"

**Clause 1 — MEASURED in `_register_locked`, which is the ONLY registrar (`register` delegates to
it): the snapshot is materialized FIRST, then the event appended.**
```python
_write_record(record_path, record)
event = {...}
_append_event(event_path, event)
```
An interruption between the two leaves a job **registered in the snapshot with no registration
event** — the snapshot is the source `job list` reads, the event is the source `follow` reads, and
neither can reconstruct the other. The review also claims the reverse ordering at line 181 for
other events (`appends other events before replacing the snapshot`), so **the two paths use
OPPOSITE orders**; that is the finding, not either ordering alone. One order cannot be right for
both unless one artefact is derived from the other.
Correction: make the EVENT the log and the SNAPSHOT a derived projection rebuilt from it, or
commit both under one rename.

**Clause 2 — `follow` DOES validate identity; the review's "a foreign event with a terminal word
can stop a subscription" is OVERSTATED. MEASURED: `follow` calls `_validate_id(job_id)` at `:292`
and `_read_record` at `:294` before reading events, so an unknown id is REFUSED.** What stands is
the asymmetry the review also names: `jobs_cli.py:89` in **snapshot** mode returns success and an
empty stream for an unknown id, while `--follow` refuses it. **Same id, same reader, opposite
verdicts by flag.** That is the live clause, and it is the one a script hits.
Witness: one invocation of each mode with a well-formed but unknown id, asserting the SAME exit
status and the same stderr; and a fixture that truncates between snapshot and event and asserts
`job list` and `follow` agree about whether the job exists.

---

## AGC-80 — `ctl restart` accepts `--compact` and `--new` together and silently lets the LAST one win

**State:** OPEN, MEASURED 2026-12-18 against `dd51d96a1` · **Severity:** medium (the two modes
differ in whether background jobs survive; the operator's choice is discarded without a word, and
`--compact --new` reads as "compact THEN new") · **Owner:** vbpub-agctl · **Links:**
`scripts/controller/ctl:165-168`, `docs/reviews/REVIEW-2026-12-14-holistic.md` IMPORTANT "ctl verbs
and the pass-through contract"

**MEASURED, LIVE:**
```bash
for arg in "$@"; do
  case $arg in --compact|--new) mode=${arg#--} ;; *) args+=("$arg") ;; esac
done
```
Each flag **overwrites** `mode`; there is no refusal and no warning. `ctl restart -H claude
--compact p %3 g p l --new` runs **`clear-resume.sh`** (clean slate, jobs lost) because `--new`
came last — and prints nothing about discarding `--compact`. The rest of `ctl` refuses conflicting
input (`refuse()` is used three times in this same case arm), so this is the exception, not the
house style.
Witness: both flags present → **exit 2 naming the conflict**, with the name of the mode that would
have won. The current code exits 0 and takes the last flag, so a fixture asserting only "--compact
dispatches compact" passes on today's defect.

### AGC-67 — OPERATOR DECISION RECORDED 2026-12-18: enumerate + opt-in reap, and NOTIFY through the digest

**Operator wording (verbatim):**
> "2 and/or 3 sound good. consider if our case would be have been prevented by both. consider
> notifying candidates to controller on our agctl monitor/event notifications as well so controller is
> made aware of issues and *can* act."

**DECIDED: options 2 AND 3 together, plus digest notification.** The verb is three verbs' worth of
strictness in one: it ENUMERATES by default (no `--confirm`, no signalling, ever), and signals only
`--confirm <pid>` per process, and refuses unless the parent is provably dead by the identity the
estate ALREADY RECORDS (pid + kernel start ticks + boot id from the `.lock`), and the target was
started by that dead run. **No glob, no pattern, no range, no `--all`.** A `--confirm` that names a
pid not provably orphaned is refused WITH the reason, so the caller learns which of the three facts
was missing rather than getting a bare "no".

**WOULD 2+3 HAVE PREVENTED OUR CASE? ANSWERED BY MEASURING IT, NOT BY ARGUING IT. The answer is
PARTLY, and the gap is the interesting part.**

| what the criterion needs | what our case actually had |
|---|---|
| parent provably dead | **the parent WAS gone** (started 2026-12-17 07:48, observed 20.8 h later) — this clause WOULD have matched |
| parent identity from the lock | **NO.** It came from a suite's `test_an_interrupted_lane_wait`, not from a run-gated lane; there is no `.lock`, no `pid=`, no start ticks on record for its parent |
| "started by that dead run" | **UNPROVABLE for the same reason** |
| the target is still running | yes — 20.8 h, 31.5 min CPU at a continuous 2.5% |
| **the condition is decidable from the PROCESS ITSELF** | **YES, and this is the clause that saves it.** It polls a sentinel under `/tmp/pytest-of-…/pytest-16137/`, and **the directory had been deleted** — so the file can never appear and the loop can never exit. That is provable from the child's own `/proc/<pid>/cmdline` plus a `stat` of the path it polls, requiring no knowledge of its parent at all. |

**So option 2 ALONE (lock identity) would NOT have caught this** — the leak had no lock to compare
against. **Option 1's proof is what makes it decidable**, and option 3's per-pid confirmation is what
makes it safe to act. The correction to the ticket's own proposed criteria: **the decidable fact in
our case is the CHILD's own argument, not the PARENT's identity.** A reap verb that only implements
options 2 would be a verb that cannot fire on the one leak that motivated it — filed as a defect in
this same ticket rather than discovered after it shipped.

**AND THE SIXTH TRIGGER, added to the digest at the operator's direction.** `DECISION-2026-12-16-
monitor-subscriptions.md` §2.4 lists four digest triggers. This leak ran **20.8 h unnoticed**, so
`agctl watch add` gains a fifth-class trigger: **orphaned-child candidates**, computed by the
collector (it already walks the estate) and delivered in the SAME batched digest as the pressure
ladder. **The digest INFORMS; it never reaps.** That is the operator's *"so controller is made aware
of issues and can act"* — awareness is the deliverable, the decision stays the controller's, and a
mechanism that killed on its own would be the `pkill`-by-pattern this estate forbids.

**CORRECTION IN MY OWN FILED CRITERIA, stated because it is the ticket's most useful output:** the
original "Witness" line demanded the verb refuse "a pid it did not start". With the child-argument
proof, that test is **too strong for the one real case** — no process can prove who started it, and
our leak's decidable fact lives entirely in the CHILD. The witness must instead assert the
CHILD-derived proof: a poll target whose DIRECTORY is gone ⇒ reapable; a poll target that EXISTS ⇒
refused with a reason; and a live lane's child ⇒ refused. **A witness asserting parent identity would
pass vacuously on exactly the leak that motivated the ticket.**

**Severity raised:** medium → **medium-high** (the "cannot fire on its own motivating case" clause).

## AGC-81 — `ctl compact` reads an IDE linked-file artifact as a half-typed draft and refuses to compact

**Status:** OPEN (filed 2026-12-22 by vbpub-truenas, at the operator's direction); Should-fix.

`ctl-compact.py:594` treats the prompt line as a draft whenever it matches

```python
DRAFT_RE = re.compile(r"^[│>❯]\s+[^\s?│❯].*$")
```

When the operator has a file open in VS Code, the harness renders a linked-file marker at the prompt
(`[⧉ In Untitled-2]`, `[⧉ 1 line selected]`). That line is `❯` + space + a non-space, non-`?` character, so
it **matches** the draft pattern. Measured with the shipped regex, on the real footer strings:

```
'❯ [⧉ 1 line selected]' -> draft: True      <-- harness chrome, not a draft
'❯'                    -> draft: False
'❯ hello'              -> draft: True      <-- a real draft
```

Consequence: `:614` sets `draft=True`, `:624`'s `idle_clean = … and not draft` therefore fails, and the verb
refuses with `pane %69 is not ready for compaction: busy (esc to interrupt); refusing to type into a running
turn`. **Self-compaction becomes impossible for any operator with a file open in the IDE — the normal case**
— and the refusal names the wrong cause: it says "busy" when the actual reason is a false draft.

Reported by the operator after a real refusal: *"the input area was idle, just the harness in VS Code auto-linked
an open file like `[⧉ In Untitled-2]` in the start. this might be a backlog for agctl (ignore/remove linked
file)"*.

**Two independent false signals, both worth a separate look:**

1. The **draft** match above (harness chrome vs typed text).
2. `BUSY_MARKERS` (`:578`) includes the bare phrase `"esc to interrupt"`. The captured footer also carried
   `← 10 agents`, so a footer line that merely *displays* an interrupt hint or an agent count may satisfy the
   busy test with no generating turn at all. The marker should require the generating-state form, not the
   phrase anywhere.

**Witness (the shape a fix must satisfy):** with the input line genuinely empty and an IDE-linked-file marker
present, `ctl compact` must COMPACT (or report the reason as something other than busy); with real text typed,
it must still refuse, naming `draft`; and a footer carrying only the agent/selection counters must not read as
busy. A test that only asserts "refuses when busy" is already satisfied by the defect and would pass vacuously.

**Why it matters beyond comfort:** this verb is the controller's own context-lifecycle mechanism, and the case
it exists for — a controller compacting its OWN pane — is exactly the case an IDE-linked file disables. The
workaround costs the controller a hand-off to the operator at a fixed byte threshold.

## AGC-82 — no proven-safe way to (self-)restart the harness without losing background agent work, and no route-change path

**Status:** OPEN (filed 2026-12-22 by vbpub-truenas, at the operator's direction); Should-fix.

Two distinct gaps, both measured today on a live run.

**(a) A route change requires a harness restart, and the restart's effect on in-flight agents is UNPROVEN.**
The operator needed to switch this controller's route from `opendesign_volker` to `opendesign_github2`
mid-campaign. A harness restart does **not** move the in-flight agent: `pi-impl.sh` records the route it
launched with, and the run reported `model: {'provider': 'opendesign_volker'}` after the operator proposed the
restart. To actually change an agent's route it must be **relaunched**, which discards its work. So "restart
the harness to change the route" is a real request that the tooling cannot satisfy for running agents.

What *is* measured about survival:
- the `pi-impl.sh` wrapper is a **session leader** (`ps -o pid,sid` → `PID 2592272, SID 2592272`) because the
  Bash tool setsids it, so it is detached and takes no terminal HUP;
- steering does **not** depend on controller memory — it goes through
  `pi-run-ctl.sh <run> steer`, which talks RPC to `pi-rpc-driver.py` via the runs dir, so a *resumed* controller
  can steer a run it did not launch in this process;
- but whether the harness, on exit, reaps its **tracked** background tasks by pid is **not established**.
  Detachment protects against terminal/session signals, not against a deliberate kill. Do not state either
  way without a test.

**Wanted.** A restart that is *proven* lossless for in-flight agents, or an explicit statement (in the doctrine
and the verb's help) of which holdings survive a harness restart and which do not (subagents, monitors, tracked
Bash tasks, detached wrappers, pi runs). Today the controller had to answer an operator's "can I restart you
safely?" from `/proc` inspection rather than from a documented guarantee.

**(b) Nothing watches the route's allowance and restarts the harness on a new route.** The operator's rule is
that a route hitting its limit should move to another route. Today that is entirely manual: a `USAGE-LIMIT`
death even writes `.done` (already recorded), so a run can "finish" having done no work, and nobody notices
until the controller next measures. A route-aware supervisor needs: a cheap allowance probe, a decision to
relaunch vs restart, and a refusal to launch on a route already known to be out (see the 2026-12-18
`ctl-limits.sh` finding that the routes invert).

**Witness a fix must satisfy:** with one tracked background agent and one detached pi run live, restart the
harness by the documented path and prove (i) the detached run still steers from the resumed session, (ii) the
tracked agent's fate is DETERMINED rather than assumed, and (iii) an exhausted route is detected before
launch, naming the route it switched to.

**MECHANICS MEASURED 2026-12-22, for whoever writes the restart path (a claim was stated too broadly and
corrected by measurement — the correction is the usable form):**

- **A `setsid nohup … &` inside an `&&` chain does NOT block its parent.** `true && setsid nohup sleep 30 &`
  returns the invoking shell to the NEXT LINE with a free `wchan`. A first report claimed this shape left
  the parent in `do_wait`; that is false as stated.
- **A `wait` blocks in `do_wait`.** `… & ; wait` gives `wchan=do_wait` on the parent whether or not
  the child was `setsid`'d. `wait` waits on a PID, not on a terminal.
- **`SID == PID` proves a child escaped the SESSION. It does NOT prove the parent stopped waiting.** The
  parent's `wchan` is the test; `do_wait` means a `wait` is outstanding SOMEWHERE in that shell. The
  actionable instruction is "find the `wait`", never "restructure the `&&` chain".
- **WHAT IS NOT ESTABLISHED, stated plainly so a later reader does not infer it:** a `wait` explains
  every case we could CONSTRUCT, but it does **not** account for the live instance that prompted this
  note. In that one the parent was in `do_wait` and **the `wait` was never located** — the run was
  released by killing the exact server pid, not by finding the culprit. So "find the `wait`" is
  guidance, not a diagnosis, and the cause of that instance remains **UNATTRIBUTED**. Two further
  control results narrow it: backgrounding the WHOLE `&&` chain with the foreground continuing does
  NOT block (`wchan=anon_pipe_read`, free), and `bash -c 'X & echo next; exit 0'` returns immediately,
  so Bash does not implicitly wait for background children at exit. **Do not record this instance as
  understood.**
- **A `timeout` wrapping a BACKGROUNDED server is a BLOCKED-BUT-ALIVE state that neither `.done` nor
  `pi-run-ctl state` expresses.** Measured on L2: `status: done`, `steer: {"status":"queued"}`, run
  neither over nor reachable. Released by killing the exact server pid (the wrapper then left `do_wait`,
  `tool_in_flight` went to `None`, and the steer became deliverable). **A restart path must have a
  documented recovery for this state; it is currently an improvisation, and killing by pid is exactly
  the operation the no-kill discipline makes hazardous.**

### AGC-82 ADDENDUM — the RECOVERY PATH is documented from what WORKED, while the cause stays unattributed

Measured 2026-12-22 on a live run (`L2-live-27.0.1`). The run's shell sat in `wchan=do_wait` on a backgrounded
`timeout 2700 python3 -m http.server`, and the run was unreachable: `state` reported `status: done`, a queued
steer returned `{"status":"queued"}` and could not land, and neither the `.done` marker nor a report existed.

**What DID work, in this order — and the ORDER is the load-bearing part:**

1. **Read `wchan` on the suspect shell**, do not infer from `SID == PID` or a cmdline pattern. `SID == PID`
   on the child proves session escape ONLY. The parent's `wchan` is the test; `do_wait` means a `wait` is
   outstanding somewhere.
2. **Identify the exact child pid** and verify it is the one being waited on (`ps -o pid,ppid,comm --ppid <parent>`).
3. **VERIFY THE ARTEFACT BEFORE KILLING.** The server was serving a bundle; killing it mid-serve is exactly
   where data would be lost. Measured intact first: 43,185 B, `sha256 9c2c7109…`, and `tar tzf` listed all
   five legacy patches. Only then:
4. `kill <exact child pid>` — after which the parent's `do_wait` released, the parent exited, the port closed,
   and the run's `tool_in_flight` went `None`, making the queued steer deliverable.

**WHAT IS NOT ESTABLISHED, stated so it is not read as solved:** the general statement "a `wait` blocks in
`do_wait`" explains every case we could CONSTRUCT (`true && setsid nohup X &` reaches the next line FREE;
backgrounding the whole chain leaves the parent in `anon_pipe_read`; `bash -c 'X & echo next; exit 0'` returns
in 0 s, so there is no implicit wait at shell exit) — but **it does not account for this live instance**, where
the `wait` was never located and recovery came from killing the server, not from finding the culprit.
**The cause of this instance is UNATTRIBUTED. Do not record it as understood.**

**Why this belongs here rather than in a mechanism ticket:** a `timeout` wrapping a backgrounded server is a
**blocked-but-alive** state that neither `.done` nor `state` expresses, and a supervisor deciding
relaunch-vs-restart needs a documented path to it. The path above is usable NOW; the mechanism is not.

## AGC-83 — self-compaction has no "harness restart after compaction" mode: it always executes the resume

**Status:** OPEN (filed 2026-12-22 by vbpub-truenas, at the operator's direction); Should-fix.

The operator wants a third outcome from self-compaction: **write me a resume prompt I can use to restart the
session manually (on a different route), and do NOT execute it.** Today the verb's only modes end in it
**launching the detached resume helper itself** — `ctl compact` writes the four files and starts
`compact-resume.sh`, and the controller's own doctrine (the `controller-handover` skill §3a) describes
detached self-launch as the DEFAULT and `/clear` as the alternative. There is no "prepare only" mode.

Consequence measured today: to switch accounts the operator had to ask *"can I do this by restarting your
harness?"* and the controller had to weigh an unproven restart against letting a live guest-driving agent
finish first — because the compaction path has no way to say "hand me the prompt, I will do the restart
myself". The gap is worse than inconvenience: the mode that is needed exists precisely for the case where the
harness must change (a new route), and the current verb always ends by launching a resume on the **old**
route.

Required additions (shape, not implementation):
1. A prepare-only mode — write `compact-{handover,guidance,prompt,state}` payload files, print the manual
   resume command line to the operator, execute nothing, launch nothing.
2. The prompt it emits must be **self-contained**: the exact harness command (account/route env included) plus
   the read order, so a human can restart on a different route without reconstructing flags.
3. The state it writes must be resumable **without** the helper: today `resume-read.sh <role>` already is that
   reader, so the prompt should name it rather than duplicate its content.

## AGC-85 — `agctl estate` reports a LIVE gate slot as `LEASES 0: none`, because `sources.py` reads `/proc/locks` — the method AGC-56 already proved unusable

**State: FIXED 2026-12-29 — `315712451` (worktree `.worktrees/agc85-flock-probe-20261229`),**
worked from the 2026-12-29 measure (a live held `v1001.slot1` with zero `/proc/locks` FLOCK rows).

**The measurement, and it is the whole ticket.** `agctl`'s estate header line read `LEASES 0: none` while
`remote-gate.sh status --occupancy r1002` reported `r1002 slot2: HELD pid=2224891 run=rgw-20261222T232013-
p2224891-r2-r1002 … pid-state=present` and r1002 carried a lane container `Up 3 hours`. **The same host, the
same minute, two contradictory answers — one of them mine.**

**The cause is a KNOWN one that this code still uses.** `sources.py:7-12,31,135` reads `/proc/locks` and
matches on `(device, inode)` via `LockTable.state_of` (`:76-92`). For `r1002.slot2` (`dev fd:00`, inode
30061904) there are **0 matching lines in `/proc/locks`** while the flock IS held — exactly AGC-56's
finding, recorded in this file 2026-12-16: *"`grep` on `/proc/locks` will tell you it is free when it is
not"*, and `flock -n "$slotfile" true` is the cheap sound read (`remote-gate.sh:42,124`).

**Why this matters beyond one wrong line.** The estate header is INJECTED INTO EVERY SESSION's context by
the PostToolUse hook. A false `LEASES 0: none` therefore tells the whole estate a host is idle when a lane
holds a slot — and my own incorrect `FREE` scan ran mid-investigation and came within one step of being
relayed to the peer as four free r1002 slots. AGC-56 solved the general problem in `remote-gate.sh` and
wrote the trap into its header, **but the agctl reader was left on the unusable method**.

**Fix shape (judgement, not prescription — see AGC-55's third precondition):** read occupancy the way
`remote-gate.sh` does (`flock -n` per slot, dropped at once), or read the holder RECORD only and report
`held`/none separately from `unknown`. Never print `none` when the method could not decide: the header
already has an `UNKNOWN` state for sources that fail, and a false "0 held" is worse than an honest unknown.

**Witness:** a fixture with a provably-held flock on a slot file must render its host as held; the same
fixture with a free flock must render free. The current code fails the first and my `/proc/locks` probe
pre-passed it (0 matches), so the test must use `flock` on a child process, not a static lock file.

**Cross-refs:** AGC-56 (`d72ca0dbf`, the general defect and the sound method), AGC-30 (per-HOME
reconciliation, still open). Raised by a consumer question, which is the cheapest kind of bug report.

**Witness a fix must satisfy:** in a scratch state dir, the prepare-only mode must (i) create all four payload
files, (ii) start NO process (`pgrep -af compact-resume` empty after the call), (iii) print a runnable command
line, and (iv) leave the pane's own input untouched. A test that only checks the four files exist is satisfied
by the current verb and would pass vacuously.

**Why it matters beyond this incident:** the whole point of a controller's context lifecycle is to choose the
moment of a context loss; a verb that can only end in a self-launch cannot express "stop here and let the
operator change the environment".

## AGC-84 — FEATURE: `agctl` hands out a HANDLE to a running, steerable agent (placement, not just resolution)

**Status:** OPEN 2026-12-22, operator-directed and DECIDED in shape. **Priority: EARLY** — the operator's
words were *"move it forward to get this feature early"*. Design record:
`docs/design/agctl/DECISION-2026-12-22-agctl-owns-the-session.md` (the three decisions and their
trade-offs). This EXTENDS `DECISION-2026-12-PRODUCT-SHAPE.md` §1 and supersedes the assumption that
`agctl` is only a resolver.

**The request, in the operator's words:** *"could we make the a optional path a controller can take,
just talk to agctl to 'give me a handle to a steerable impl agent' (agctl selects harness x provider x
account x model, start the tmux (or reuses given pane). we want agctl in the loop anyway for mechanical
monitoring the sessions (e.g. command approval,...)"*

**Shape:** `agctl` computes the tuple (the existing resolver, now the INNER call), ensures a session
exists for it (new tmux window, or the caller's given pane), and returns a handle that can be steered,
asked for state, and later restarted or compacted. `resolve` REMAINS as the pure compute-only form.
**A hard structural requirement, because it is the drift risk of having two entry points: placement
must CALL `resolve` internally, and a test must assert the handle's chosen tuple equals `resolve`'s
output for the same request.** One selection rule, two surfaces — never two implementations.

**The refusal rule is two-sided and must not be confused (operator, verbatim):** *"when specifically
named and impossible (like exhausted) do return a error. but suppose controller wants a openai sol
review, this would deviate from agctl default selection but honor the steering."*
- explicitly named and **impossible** → **error**, naming both the ask and the obstacle;
- explicitly named and **available but non-default** → **honoured**, never silently corrected;
- a bare **preference/hint** → substitution is allowed and MUST be reported with its reason.
The axis to encode is **NAMED vs HINTED**, not available vs unavailable. `selection.py` already holds
the first half ("an explicit pin is audited identity … never swapped for another route").

**Defaults this establishes:** the harness is PLUGGABLE and independent of provider/account/model (the
handle is requested by capability; harness is a placement decision, and `codex` is last because it
offers the least); on `opendesign`, `deepseek` (eco) is the DEFAULT model because it is offered at
special rates — a price policy, so it must be DECLARED, not inferred from registry ordering.

**What folds in rather than follows:** `AGC-82(b)`'s allowance-aware route supervisor (placement is
where "exhausted → move or refuse" is answered) and `AGC-83` (a prepare-only compaction, which is what
a handle path must offer when the harness has to change route). Also `CTL-152`'s finding: a supervisor
must not read `pi-run-ctl state`'s `status` as an outcome — it reads `done` for four meanings.

**Reframes an existing unit:** CTL-149's **T4** was "one declaration consumed by Bash". If Bash is no
longer the launcher, T4 shrinks to keeping the wrappers working while the handle path grows, and a full
Bash rewrite can wait for the feature that makes it unnecessary. T1–T3 are already landed and ARE the
selection brain this feature calls.

**What this does NOT include (own ticket):** agctl CREATING the per-provider harness config dirs. The
CURRENT BOUND, stated so nobody assumes otherwise: agctl ASSUMES a harness already exists and is
pre-configured with logged-in accounts; it reads `auth_home`/`key_var` and reports readiness, and it
never creates credentials or config dirs.

**Witness a fix must satisfy:** (i) a named-but-exhausted account REFUSES with exit 2 naming the
obstacle; (ii) a named available non-default route (an `openai` sol review) actually starts ON that
route; (iii) a hint with one candidate exhausted substitutes AND says so; (iv) the handle's tuple
equals `resolve`'s for the same request, asserted mechanically; (v) the handle can be steered and
asked about its own state from a session that did not create it.

## AGC-86 — `git commit --only` fails on an UNTRACKED file; the workaround (`git add` first) is rediscovered twice a session instead of being a step or a verb

**State: OPEN.** Hit TWICE inside session `5c5f14c4` (2026-12-22/23); that session noted *"twice is not
a surprise any more — `git add` first is a step, not a fix"*, and filed nothing. Raised by the audit of
that session.

**Measured.** `git commit --only -- <paths>` (the estate's shared-main commit idiom, AGENTS.md
"Committing from the shared main checkout") with a NEW file among `<paths>` refuses to commit it —
`--only` pathspec limits to changes ALREADY staged/tracked, and an untracked file is neither. The
session hit it on `docs/design/agctl/DECISION-2026-12-23-…md` and again earlier; each time it added the
file first and continued.

**Why it deserves a ticket, not a memory:** the failure is in the ONE command every controller runs to
land a decision record, and the recovery (`git add` the new paths, then `git commit --only`) is
correct but non-obvious, so it is re-derived under compaction pressure. It also interacts with the
handoff rule (record the decision AT the moment it is made) — a commit that silently drops the new
decision file is exactly the "decision recorded nowhere" failure the doctrine forbids.

**Fix shape (choose one):** (a) a `ctl commit` helper that `git add -N`/`git add`s a NEW named path
before `--only`, and refuses loudly if any path is untracked — naming the `git add` it will not do
itself; or (b) a documented resume-read/handover line that states "new files: `git add` first, then
`git commit --only`", carried in the controller-handover skill. (a) is preferred: one verb, no
rediscovery.

**Acceptance.** A test drives the helper over a NEW file plus a MODIFIED tracked file and asserts both
land in ONE commit; and a helper that would commit fewer than all named paths refuses, naming the one
it dropped. Positive control: today's bare `git commit --only` over the same inputs commits only the
modified file and returns success — the silent-drop this closes.

## AGC-87 — agctl must treat `main` as an ordinary controller role: no special plan/HANDOFF location, no "overseer" everyone reports to

**State: OPEN.** The agctl half of **CTL-163** (operator, 2026-12-23: a `main` "would be a controller
like every other, just having different tasks… no special deviating persistence"). Inventory:
`.controller-state/agctl/reports/MAIN-ROLE-STALE-REFERENCES-2026-12-23.md`.

**What agctl does today (special-casing `main`):** `resolve_plan_role` / `plan_path` / `resolve_handoff`
live in `scripts/controller/hooks/ctx-hooks.py` (CTL-163 owns that file), but agctl CONSUMES the
result through its `estate`, `ctl` and `resume-read` surfaces and must make the same judgment:
- `agctl estate`/`resume-read` advertise roles; the `main` role is special-cased (a distinct read, a
  distinct plan/HANDOFF path, a "MAIN CONTROLLER" slice list) that no project role has.
- Any agctl verb that resolves a role (relaunch, status, decisions) must resolve `main` like any other.

**The migration this ticket must land, from agctl's side:**
1. Once CTL-163 gives `main` `<state>/main/{plan,HANDOFF,STATE}`, agctl's role discovery/slices must
   present it exactly as a project role — `main (vbpub-main-controller)` beside `agctl (vbpub-agctl)`,
   same slice shape, same caps.
2. `agctl`'s decision surface must not special-case main's `operator-decisions.md`; a role's decisions
   are `<role>/DECISIONS.md` (decide with the operator whether the root file is main's or estate-wide).
3. Remove any "message the main controller" guidance from agctl-shipped skills (the
   `controller-handover` skill and installed copies under `~/.claude/skills` / `~/.agents/skills`).

**Not built here:** the CTL-163 code change is the owner (it edits `scripts/controller/**`); this
ticket is the agctl-side acceptance and the skill-text half. They land together, because a role that
is special in ONE of reader/tool/allow-list is the AGC-43 defect class.

**Witness.** `agctl estate --json` lists `main` among the roles with the SAME fields as any project
role; a fresh session whose role resolves to `main` gets the identical `resume-read main` slice shape
(no PROGRAM-*/PRIME-main-controller.md-only path); the controller-handover skill contains no
"message your main controller" line. Positive control today: the slice list differs and `ROLE_RULE`
names a main overseer.

**ADDENDUM (2026-12-23) — the PROSE half, and the one framing that must survive.** The exhaustive
inventory (report Appendix C) shows the special `main` is taught in DOCS and SKILLS, not only coded:
- **The `controller-handover` SKILL teaches main's special paths** (packaged
  `agctl/src/agctl/skills/controller-handover/SKILL.md:12,88` and the two INSTALLED copies
  `~/.claude/skills/…:18,94` and `~/.agents/skills/…`, byte-identical): "for the main controller it is
  its OWN session dir … the central `.controller-state/HANDOFF.md` is frozen pre-migration lineage";
  "`.controller-state/../plan.yaml` for the main controller". A successor reads THIS and is taught the
  paths CTL-163 removes. A packaged-skill change MUST be rolled out (`agctl skills install` →
  `skills check` on BOTH paths → `current`), or the installed copies keep the old rule.
- `agctl/docs/CONTROLLER-PRIMER.md:31-32,39-40,178-181` — "main is the coordinator", "a bare
  `plan.yaml` is MAIN's", and "tell MAIN the first unit you intend" (a report to a dead role).
- `DESIGN-GUIDE.md:75-77`, `CONSUMERS.md:42,52-53`, `README.md:148-150` document main's plan location
  and the `ctl new main` refusal as the RULE.
- **Distinguish DUTY from PERSISTENCE (operator 2026-12-23):** a `main` may exist as "a controller like
  every other, just having different TASKS". So merge coordination, push grants, the "2 main-wide"
  review budget (in `BRIEF-TEMPLATE.md:458-487`, `dev:485-498`, `agent-dev/DESIGN.md:43`) may remain a
  main TASK — but they must stop being worded as authority a dead session grants. Either they move to
  an EXISTING owner (the operator, or whichever controller currently holds merge coordination) or they
  are stated as duties of the role that HOLDS them, not "the main controller". The hidden reference set
  to sweep is enumerated in the report Appendix C (~40 prose sites across
  `BRIEF-TEMPLATE.md`, `README.md`, `dev`, `DESIGN-GUIDE.md`, `CONSUMERS.md`, `CONTROLLER-PRIMER.md`,
  `AGENTS.md`, the skill, and several `docs/design/**/DESIGN.md`).

## AGC-88 — a long subagent runs on to ~500k context because its context notes have no mechanical consequence (measured); the self-compaction / self-yield / forward-handoff combination for non-controller sessions

**State:** open (filed 2026-12-26, operator turn) · **Severity:** high (token cost) · **Owner:** vbpub-agctl · **Links:** `docs/design/agctl/RESEARCH-2026-12-26-subagent-context-lifecycle.md` (full measurements + design), `scripts/controller/hooks/ctx-hooks.py`, `scripts/controller/context-policy.json`, `docs/design/agctl/DESIGN.md` §11, `agctl/docs/DESIGN-GUIDE.md`, `agctl/docs/CONTEXT-ECONOMICS.md`

**Measured (session nginx-mariadb-cx, 2026-12-25/26).** Two subagents reached ~500k total input each: the Explore research agent `abc09bd8d74733a5a` (max 527,989; notes delivered at every ~50k from ctx 203k to ctx 508k, three SendMessage resumes of an already-large context) and the implementation fork `a41dbaee965209f45` (first call 235,201+6,144 — a fork inherits the parent context, so it starts above the 200k agent soft threshold; notes 241k→500k; ran 226 tool calls to the harness 200-turn limit, paused 6 h, resumed, max 506,329). `ctx-hooks.py` delivers the size note to subagents (verified `hook_additional_context` records, agent-role wording "Past 200k: at the next semantic boundary … return PARTIAL"), but the forced-yield deny and Stop backstop apply only to the top-level controller; subagents get marker-only notes, either marker-only rule, and auto-compaction is disabled (DEC-015). Prose alone did not stop either run. Provider usage rows at 10:31–10:36Z (≈495–500k input, cache-read dominated) are those continuation calls. A subagent has no `/compact`; `nyxloom-harness extract` can read its own transcript (`subagents/agent-<id>.jsonl`) for prose.

**Operator rule (2026-12-26, verbatim summary):** non-controller sessions should make smart use of self-compaction or the tool can use it, knowing `nyxloom-harness extract` extracts prose — a session can output probe/measurement results as prose (e.g. every ~20 tool calls) so it is picked up in a prose extract later for lossless information — and/or self-yield so a successor can resume on a sub-goal. The **forward-oriented** successor prompt/handoff must contain what will **not** be contained otherwise given the information a successor starts with; writing it just before the old session ends is the trick to know what will be needed for future work based on current knowledge. Combining these mechanisms smartly is the trick for efficient token usage with almost-lossless resume or fresh continuation.

**Wanted (agctl + hooks).**
1. Subagents get a mechanical consequence (a force line + deny / controller-side watch), not only notes; stronger wording at the 2nd/3rd note ("return PARTIAL NOW").
2. Flag/discourage `fork` when the parent context is past the soft threshold (the fork inherits it); prefer a fresh subagent with a brief.
3. A SendMessage resume of a subagent whose recorded last input is near the window is a cost decision: resume deliberately, or extract its prose and start a fresh successor.
4. A "prose checkpoint" convention for subagents (measurement/probe prose every ~N tool calls so a prose extract picks it up); document it.
5. The forward-handoff contract (what the successor will NOT otherwise have; written at the end) carried in AGENTS.md/AUTHORING.md + controller-handover skill; DESIGN §11 "Non-controller sessions" in `docs/design/agctl/DESIGN.md` and the DESIGN-GUIDE carry the combination.


**Addendum 2026-12-27 (operator, verbatim):** *"the self-compact/or self-yield (and have controller restart a follower) should not only work for the role controller, why did you self-compact and the impleneter did not yet?"* — measured in the `harness-audit` ctl-start rework: the controller self-compacted through `ctl compact --self` (HANDOFF #69) while its dispatched implementer subagent ran its context to **380,498 input tokens** (transcript `subagents/agent-a4428c2c943765667.jsonl`, last request 21:55:15Z) before the controller stopped it with a SendMessage self-yield directive. The lesson for AGC-88: the mechanism must cover EVERY session kind, not just the controller role — an Agent-tool subagent has no tmux pane and no `/compact`, so its path is self-yield + a forward report that the controller uses to restart a FRESH follower (SendMessage resume only when the context is still small). A mechanical Stop/PreToolUse guard for subagents (item 1) is the missing piece; a prose directive alone did not stop it again.

## AGC-89 — choosing the run environment must be a conscious routing decision: an Agent-tool subagent is pinned to the parent's worktree and cannot edit a different worktree (measured twice, 2026-12-26)

**State:** open (filed 2026-12-26, operator turn) · **Severity:** medium (work lost + token cost) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/h-claude-job.sh`, `scripts/controller/pi-impl.sh`, `scripts/controller/BRIEF-TEMPLATE.md` section 9, `docs/AGENT-INFRA-FACTS.md`, `agctl/docs/DESIGN-GUIDE.md` "Non-controller sessions", AGC-88, AGC-17

**Measured (session nginx-mariadb-cx, 2026-12-26).** Two controller-dispatched Claude Agent-tool subagents for work in ANOTHER worktree (`/workspaces/vbpub/.worktrees/cmru-getpy-root` while the parent was pinned to `/workspaces/vbpub/.worktrees/tls-edge-nginx-mariadb`) hit the harness worktree-isolation wall: `Edit`/`Write` of a path in a different worktree return `<tool_use_error> ... its writes are limited to that folder`, `git -C <other worktree>` / `cd <other> && git` are refused (`a session's git commands must stay in its own worktree`), `EnterWorktree` accepts only `.claude/worktrees/` of the repository. The earlier E2′ fork (`a41dbaee965209f45`, 2026-12-26 02:16Z–10:05Z) had already hit the same wall (transcript lines 6, 17, 29, 46-49, 381-406) and worked around it with Bash heredoc writes, `patch -p1` from a scratch copy, and a `/tmp/e2git.sh` wrapper script that `cd`s into the target worktree before `exec git` (the Bash tool's worktree check only inspects the literal command text). The second agent (`ad6b5afaf9c0b01ae`, 10:37Z) was dispatched as a fresh general-purpose agent with the target worktree in its brief, discovered the wall only after reading (~10 min), applied template edits via Bash anyway, was stopped and SendMessage-resumed twice with the workaround (11:20Z, 11:26Z, 11:31Z) — all measured 2026-12-26.

**Operator rule (2026-12-26, verbatim):** *"it should have been a conscious decision to chose a claude subagent instead of a tmux session and possibly pi, especially if the directory issue/limitation is known! so better not use SendMessage in the first place!"*

**Wanted (agctl + controller kit).**
1. **Record the harness limitation in the prime/handbook:** a Claude Agent-tool subagent (all subagent types) inherits the parent session's pinned worktree/cwd; it can read anywhere but can write/git only inside that worktree. Work in another worktree requires a tmux-session job launched IN that worktree (`h-claude-job.sh <wt> <brief> <run>` or `pi-impl.sh <wt> <brief> <run>`) or a Codex job (`codex-impl.sh <wt> <brief> <run>`), not an Agent-tool subagent. Put it in `docs/AGENT-INFRA-FACTS.md` (the first-doc agents read) and in the controller skills' dispatch guidance.
2. **Make the run-environment choice an explicit routing step** in the controller's dispatch guidance and `BRIEF-TEMPLATE.md` section 9: before `Agent(...)`, state the target worktree and compare with the parent's pinned worktree; if they differ, or if the tool limitation is known, choose a tmux-session job (pi/claude) instead. A one-line decision, recorded with the dispatch.
3. **Do not SendMessage-resume a subagent to work around a harness limitation** that a different launch environment would have avoided; a stopped-by-controller subagent resumes fine but the environment is unchanged by the resume. If the work must move to another worktree, relaunch the job there (tmux session / pi / codex) from the durable brief.
4. **Document the workaround that does work** (Bash writes + `patch` + a git wrapper script) only as a documented fallback for a job whose worktree was already chosen wrongly, not as the normal path.

## AGC-90 — resume context economics: a fresh resume is at 114k (65% harness base, 32% two reads, ~5% useful); state read-back was stale because the controller did not clean up; no phase markers exist (measured 2026-12-26)

**State:** open (filed 2026-12-26, operator-directed analysis) · **Severity:** medium (every resume pays it; 24k AGENTS.md + 9.7k re-injected skills are in every session's floor) · **Owner:** vbpub-agctl (+ content review of AGENTS.md and skills) · **Links:** `docs/design/agctl/RESEARCH-2026-12-26-resume-context-economics.md` (the lossless measurement, all numbers and appendix), `docs/design/agctl/DECISION-2026-12-PRODUCT-SHAPE.md` §4e/§4f/§4g, `docs/design/agctl/DECISION-marker-sidecar-or-transcript.md`, `scripts/controller/hooks/ctx-hooks.py`, `scripts/controller/resume-read.sh`, `scripts/controller/ctl-handoff.py`, `scripts/controller/ctl-persistence.py`, `scripts/controller/ctl-hygiene.sh`, `AGENTS.md`, `agctl/src/agctl/skills/controller-handover/SKILL.md`, AGC-39, AGC-71, AGC-88

**Measured (session `nginx-mariadb-cx`, Claude Code 2.1.358, 2026-12-26T11:39Z self-compact #9).** Full attribution in the research doc §1–§7. Summary:

- `[ctx 114k]` at the first Stop after the compact = usage `input 1,118 + cache_read 113,664 = 114,782`. First request after the boundary **74,203** (`input 58,459 + cache_read 15,744`); after `Read(HANDOFF.md)` + `Bash(resume-read)` **104,846**; after the second Bash **113,677**; Stop **114,782**. First-request totals after the 9 boundaries of this session: 38.7k (cold first), 63.4k, 65.1k, 77.4k, 67.6k, 67.5k, 73.0k, 75.2k, 74.2k.
- **Harness-injected base 74.2k (65 %)**: `instructions` AGENTS.md 96,321 B (~24.1k tok) + CLAUDE.md 4,819 B + MEMORY.md 19,297 B (~4.8k); **`invoked_skills` re-injected in full on resume** 38,945 B (~9.7k): cmru-cli 15,429 + controller-handover 20,000 + controller-self-compact 3,516; `skill_listing` 24,810 B (6.2k); compaction summary 27,212 B (6.8k); SessionStart hook 7,311 B (1.8k); agent_listing_delta 6,458 + deferred_tools_delta 2,502 (2.2k); system prompt + tool schemas ~17.3k residual.
- **Fetched by the resumed turn ~31.6k (28 %)**: `Read(HANDOFF.md)` IN FULL 81,024 B (~20.1k) where the newest block #9 is 7,630 B (1.9k) and blocks #1–#8 are 72,751 B (18.2k) superseded history; `resume-read.sh nginx-mariadb-cx` 19,522 B (4.9k) incl. the block served a second time (1.9k) and STATE standing sections that were 2026-12-25 stack-build state (stale); readback `readback-…-8.md` 27,711 B (6.6k) where the delta 17,961 B (4.5k) is 110 tool-call intent lines (8,937 B, 2.2k) + 9 junk lines `AGENT-OUT: Bash launch …` / `brief: (brief path not found)` (379 B, extractor bug) + other lines largely restating STATE/HANDOFF; three small Bash results 4.4 KB (1.1k); thinking ~5–8k.
- **Really useful ~5–8k (~5 %)**: block #9 (1.9k) + readback prose (2.0k) + useful delta (~2k) + hook pointers (1.8k) + job-status line (0.1k).
- **State read-back was stale — the controller's own cleanup failure** (operator 2026-12-26: *"if reading state back is mostly useless or stale, this is *your* problem as you did not clean up correctly before compact"*): `ctl-hygiene.sh` at 12:07Z reported P2 STATE 16,441 B > 13,424 cap (3,017 B not served; standing sections still the 2026-12-25 stack-build text incl. a next-step "retry cmru versions preview" completed 17 h earlier), P3 block #9 7,629 B > 3,835 cap (50 % not served), H1 HANDOFF 9 blocks, H2 HANDOFF 82,019 B, D1 DECISIONS 22,277 B / 83 % not served. Cleanup done in the same work item: blocks #1–#7 moved verbatim to `.controller-state/archive/nginx-mariadb-cx-2026-12-26/HANDOFF-blocks-1-7.md`, STATE rotated to Goal + Compacted #9, DEC entries DEC-021..026 written and DEC-019/020 archived.
- **`AGCTL_STATE v1` markers: zero, ever, and no channel.** 0 user-text marker lines in this transcript (15 raw string hits in tool results/docs) and 0 in 571 transcripts under `~/.claude/projects/`. The reader accepts marker lines ONLY in `message.role == "user"` text (`agctl/src/agctl/context/claude_session.py:183-188` refuses them in assistant/thinking/tool_result/attachment — so a hook's additionalContext and an AGENTS.md/skill text cannot carry one); no writer verb exists (`agctl context mark` absent; `agctl state emit` writes a different `STATE … phase=` record; `grep AGCTL_STATE scripts/controller` = 0); no controller-facing doc (CONTROLLER-PRIMER, the two skills, resume-read, the SessionStart hook, ctx-hooks) mentions them. `agctl context lifetime --claude-session T --role controller` also EXIT 2 on this transcript (model switch at line 603). ⇒ `orientation`/`productive`/`handoff` phases and the PRODUCT-SHAPE §4e "floor = harness + resume" split are unmeasureable today.

**Operator direction (2026-12-26, verbatim):** *"save this as lossless detalied analysis in a doc, put a pointer in agctl backlog so it can be revisited later. if reading state back is mostly useless or stale, this is *your* problem as you did not clean up correctly before compact. the backlog should contain your ideas for solutions as wel, but there is not simple 'just fix' for all of this. either way we also need to revisit contents of agents.md and skills, what is relevant and if we can compress content more into key points, principles, less prose."*

**Wanted (no single "just fix" — tool changes, content policy and harness facts separately).** The research doc §6 carries the detail; the ideas, in cost/benefit order:
1. **Block line range / one copy (tool text, cheap)**: the RESUME block's `FIRST ACTION` says "read this block in HANDOFF.md in full" and a Read with no offset returns the whole 9-block file; say the block's line range (block #9 = lines 3–23 here) or say "do not Read the file; `resume-read.sh` serves this block"; and stop serving the block twice (block 1.9k). Saves 18.2k + 1.9k here.
2. **Readback extractor** (nyxloom-harness `extract` readback preset): filter tool-call intent lines (2.2k here) and fix the `AGENT-OUT: … brief: (brief path not found)` junk matches (0.4k). Saves ~2.3k/resume and makes the 10k prose tail buy more.
3. **AGENTS.md content review** (repo doc, operator-backed): 96.3 KB / 24.1k tok in every session's floor; the controller section alone is 39,891 B (41 %) — compress to key points/principles + pointers to `docs/AGENT-INFRA-FACTS.md`, `scripts/controller/README.md`, `context-policy.json`, `agctl/docs/CONTROLLER-PRIMER.md`; move the pi-ctl manual (11.9k) and harness matrix to owning docs; one-line rule + LESSONS/backlog link instead of incident narratives; keep the MANDATORY principles.
4. **Skills content review**: controller-handover 23,950 B, controller-onboarding 18,970 B, hand-written CLI mirrors (cmru-cli 15,842 B) — same treatment; invoked skills are re-injected in full on every resume (38.9k / 9.7k tok here), so skill bytes are paid repeatedly. The re-injection itself is Claude Code harness behaviour (2.1.358) — report as an observation.
5. **`ctl handoff archive` verb** (tool gap): `ctl-hygiene.sh` H1 says "archive the older ones to .controller-state/archive/<topic>-<date>/" but no verb does it (`ctl handoff` only prepends/checks; `ctl state rotate` is STATE-only) — a verb that moves whole old blocks verbatim to the archive beside a pointer line removes the hand rewrite (the AGC-37/CTL-157 hazard class).
6. **Standing STATE freshness**: `--keep 'marker-prefix:## …'` keeps sections by heading regardless of currency; stale 2026-12-25 sections stayed live through 9 compactions. Controller discipline (fixed here), a `resume-read` staleness hint (heading/date older than the newest block), or extending the P-rules to date stale standing sections.
7. **Marker producer ruling** (owner decision already requested in `DECISION-marker-sidecar-or-transcript.md`): pick the sidecar writer/reader (`~/.agctl/sessions/<id>.events.jsonl`, hook-writable) or annotate the transcript-user-text shape and name the emitter, so `agctl context lifetime`/`advise` can measure orientation vs productive and the resume floor.
8. **ctx-hooks note shape**: show the PRODUCT-SHAPE §4e shape `floor = harness + resume` components (not only `[ctx Nk | +Nk over M tool calls]`) so a resume that costs 40k is visibly attributable.

**Not a defect of the harness alone:** the 65 % base is estate design context; the 18.2k full-file Read, the 1.9k duplicate block and the stale STATE/DECISIONS read-back were the controller's own doing — the cleanup now done is the standing per-compact rule (regenerate standing sections, keep only forward-relevant headings in `--keep`).

## AGC-91 — compaction point must be dynamic per session: per-model limits in config only, boundary-spacing extrapolation and the overshoot window, and finer markers for trimming (operator direction 2026-12-26)

**State:** open (filed 2026-12-26, operator turn after DEC-027 compaction-point re-evaluation) · **Severity:** medium (cost model, every session) · **Owner:** vbpub-agctl + vbpub-controller-kit (hooks/context-policy) · **Links:** `docs/design/agctl/DESIGN.md` §12, `agctl/docs/CONTEXT-ECONOMICS.md` "Dynamic compaction point", `agctl/docs/DESIGN-GUIDE.md` "The compaction point is dynamic per session", `agctl/docs/CONSUMERS.md` §9, AGC-90, `docs/design/agctl/DECISION-2026-12-PRODUCT-SHAPE.md` §4e–§4g, `scripts/controller/context-policy.json`, `scripts/controller/hooks/ctx-hooks.py`, `.controller-state/sessions/3b9a3f96-1ebc-4786-a422-2a03ff3b45fa/COMPACTION-POINT-2026-12-26.md`

**Operator direction (2026-12-26, verbatim excerpts):** *"i think what you didnt figure in is the amount and distance between semantic boundries. look at historic data (favoring recent activity) agctl should able to give a extrapolation, of course only if the controller has set state markers! so even if the optimal compaction is at x, it might be favorable to overshoot somewhat to x+n instead of compacting at x-m, because otherwise the cold resume+orientation would be somewhat paid extra vs included if you continue to finish next steps until next semantic boundry. the controller has to anticipate how much more context is needed to complete up to the next sematic boundry!"* — *"also the 328k limit is now moot for 2 reasons: 1. the hard limit always has been per model! 2. `deepseek/deepseek-v4.1-flash-1214` (and eco hosting variant) now has 1M limit. 3. the optimal limit is dynamic based on cost model! so config only contains the model limits, the rest and information/guideline to session (regardless of role) needs to be dynamic. the info injection on context should probably include the average growth per call (instead of totals), extrapolated optimal compaction point, plus point considering finishing earlier vs overshoot."* — *"all the reading/orientation after resume has to be added to determine the effective floor after resume. more fine grained state markers would help analysis what needs more agressive trimming."*

**What this asks for (wanted):**
1. **Per-model limit in config only.** Move the window limit to a per-model entry (`models.toml` / a limits table); `context-policy.json` carries NO shared absolute token thresholds; `inform`/`urge`/`force` and every hint derive from the model limit + cost model per session, regardless of role. The 328k figure is retired (it was a per-model assumption); `deepseek-v4.1-flash-1214` and eco are 1M (operator-stated; verify against the harness/provider).
2. **Effective resume floor.** `B` = harness base + resume package + the orientation reads actually performed after resume until `ready` (the `orientation` ledger), per session, not the static package alone (AGC-90).
3. **Boundary spacing and overshoot.** Estimate `(k, d)` = requests/tokens to the next semantic boundary from historic `semantic_boundary` markers (favour recent activity); `advise`/the calculator reports the extrapolated optimum and decides reset-now vs continue-to-boundary (including the cold resume + orientation; `finish_window = k * avg_growth_per_call`; only if it fits `context_window - output_reserve`). The controller anticipates how much context is needed to finish the next unit.
4. **Context note shape (any role).** The injected note carries measured dynamic figures: average growth per call (not totals), extrapolated optimal compaction point, next-boundary estimate, the overshoot comparison (`continue` vs `compact_now`), and the model limit. Advisory only; the harness hard limit stays authoritative.
5. **Finer-grained state markers** (with context size at the marker and per-source attribution of the resume package: HANDOFF block lines/B, STATE bytes served, DECISIONS, readback delta, skills/AGENTS base) so the analyzer can tell what needs more aggressive trimming. This depends on the missing marker producer (AGC-90 item 7; `DECISION-marker-sidecar-or-transcript.md`): today no live-session writer emits `AGCTL_STATE v1` markers.
6. **Calculator tool.** Extend `agctl context analyze` (or a new `advise` input) with boundary spacing and the overshoot window so the controller's compaction-point re-evaluation is mechanical, not a one-off scenario file.

## AGC-92 — the ctl start/resume contract (topic namespace, fresh-vs-same, prose seed pasted unsent, current-pane default; `ctl new` removed) must carry into the agctl handle path

**State:** open (filed 2026-12-27; operator interview recorded in
`docs/design/agctl/DECISION-2026-12-27-ctl-start-resume-topic.md`) · **Severity:** medium (contract;
two surfaces must not drift: ctl now, the agctl handle path AGC-84 later) · **Owner:** vbpub-agctl ·
**Links:** `docs/design/agctl/DESIGN.md` §13, `docs/design/agctl/DECISION-2026-12-27-ctl-start-resume-topic.md`,
`DECISION-2026-12-22-agctl-owns-the-session.md` §3 (the "reuse-versus-create of a pane" item it left
open — now settled), `scripts/controller/ctl`, `scripts/controller/ctl-start.py`,
`scripts/controller/claude-window.sh`, `scripts/controller/pi-ctl-launch.sh`,
`scripts/controller/ctl-resume-prose.py`, AGC-84

**Operator direction (2026-12-27, verbatim excerpts):** *"i think we need to clarify the meaning of
the verbs. my use case is: a operator is already in tmux pane that shall be used and wants to resume
there work on a existing controller role - so to resume work from existing state files, just a new
session in the chosen harness should be started. optionally a ols session id could be given so that a
prose readback could be generated/appended/included in the new session to carry over some prose
context."* — *"Current pane by default, optional `--pane %N|<paneName>` ... optional `--new-window`
... `Current pane by default` does require to be already running in a pane, if not, stop with error
unless `--ignore-tmux` is given, print WARN with list of unavailable functionlality due to
environemnt limitation ,then start harness directly ion this shell."* — *"`role` is reserved for the
high level operational mode controller/implementer/reviewer/series-reviewer, usually `ctl start`
would start a controller to work on a topic: lets use `topic` instead of the old `role` name ...
e.g. `--topic agctl-unify` would work in `.controller-state/<topicName>/`."* — *"1+2 but do not
migrate live state / other controller/session data yet. keep this for later. we also have older
migration pending for state file syntax change (introducing frontmatter i think), lets migrate
everything later together."*

**What the ctl layer now implements (the contract the handle path inherits):**
1. `start` = a NEW harness conversation bound to a controller TOPIC (auto-creates STATE/PRIME/
   session registration when the topic is absent); `resume` = the SAME old conversation. Never
   conjoin the two meanings in the handle path (the pre-2026-12-27 `ctl start` meant "new OR
   resumed window").
2. Topic = persistence namespace (`.controller-state/<topic>/`), distinct from the operational
   `-r|--role`; env `CTX_TOPIC` preferred over
   `CTX_ROLE`; marker `topic` written, `topic` then legacy `role` read; index.tsv unchanged; no
   live-data migration yet.
3. Prose seed from an old session: same `nyxloom-harness extract --prose-only` bound as `ctl
   resume-prose`, artifact `seed-prose.md`, composed as a fenced block with the operator's wording,
   pasted into the composer UNSENT (no Enter), only after the harness is ready; refused where no
   pane composer exists.
4. Pane targeting: current pane default; `--pane` replaceable only when dead or a configured shell
   (`CTL_PANE_SHELL_COMMANDS`); live agent pane refused; `--new-window`; outside tmux error unless
   `--ignore-tmux` (WARN + direct exec); `remain-on-exit` on for every path.
5. `ctl new` is REMOVED; auto-create on start replaces it.

**Fix direction:** when AGC-84's `agctl` placement/handle path lands, it must offer the same
five points (a test asserting the handle's start-vs-resume meaning, topic namespace, paste-unsent
seed and dead-or-shell-only pane rule equals the ctl contract — the same structural guard §1a of
`DECISION-2026-12-22-agctl-owns-the-session.md` requires for the tuple). Until the cutover the
bash launchers are the one implementation; do not start a second, diverging placement rule.
