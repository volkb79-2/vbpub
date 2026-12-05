# agctl: agent control (design note, rev 5, 2026-12-05)

Status: DRAFT rev 5 (AGC-6; operator review pending); rev 4 is the prior reviewed design and rev 3 is in `archive/DESIGN-rev3.md`. Requirements: `docs/design/ctlstat/`, `nyxloom/docs/design-context-lifecycle*.md` (this note wins). Inputs: T1 plan §2 B9-B16, the 2026-11-24 controller-tooling review (H1-H7, M1-M6), and the operator's 2026-12-05 AGC-6 interview. Rev 5 supersedes rev 4 where provider/route identity, harness support, availability, effort and resume policy differ.

## 1. Scope

agctl owns controller identity and handover, the run registry, provider and route configuration, harness launch/resume, agent finalization and priming, and read-only status. The run identity is the tuple `(harness, provider/account, model, effort)`. Not owned: placement (fleetd), host protection (thrashguard), telemetry (hostobs), log extraction (`nyxloom extract`, a dependency), or route policy (the controller chooses among the candidates agctl reports).

**Transport is the fleetd client** (P-fd-05, CTL-51); `hx.sh` stays until then. Host/fleet availability is deferred; the first availability surface is provider/account/model only. Pi is the first launch harness, Claude Code follows as a later milestone, and Codex is deferred beyond Claude Code.

## 2. The package (exists now)

- **Created now, not after finalize/prime:** heredoc Python cannot be imported, so parsers exist 3-4 times (H3).
- **`agctl/` at the repo root**, cmru-managed: `src/agctl/{config,providers,routes,capability,runs,streams,state,handover,cli}.py`, `tests/` (pytest, recorded streams), README, CHANGES, backlog `AGC-NN`, lane `tests`. **Exists now:** the package skeleton (`config`, `cli`, `gitstate`, `bounded`, `runs`, `sources`, an `estate` verb that reads git, the legacy flat run records, the remote-gate results and slots, and the peer `STATE.md` package lines, each field naming its source and stating `unknown` for anything without a reader yet, plus `estate --header`). Rev 5 adds provider/route configuration, a load-time harness capability matrix, and the first Pi adapter; it does not move or edit `scripts/controller/**` before an agreed cutover. The package is registered in `cmru.orchestration.toml` at L1.
- **Stdlib plus cli-extended** (CLI, `register_skills_verbs`); until T2 P7.0b (P-core-05) puts the wheel in tester-unified, the lane and shims set `PYTHONPATH=libraries/cli-extended/src` (no vendored copy).
- **Bash freeze (B9):** no new bash in `scripts/controller/` beyond 50-line entry points (exception: P-plat-02).
- **Skills are package data** (`agctl skills install|check|list|uninstall`); `controller-handover` moves in, `skills-sync.sh` retires (operator 2026-11-18).
- **`agctl.streams` ports each parser once:** `lib.sh:228-344` (usage-limit and OD/pi 402 resets), `opendesign-accounts.py:202-283` (OD and pi resets) and `:317` (thread in stream), `pi-impl.sh:371` (pi session id, final message), and `job-check.sh:37` (thread recovery). Pi's outcome vocabulary (`pi-impl.sh:6-37,404-440`) becomes the shared classifier and `pi-live.py` becomes `live.json` for every supported harness. Pi is the first adapter. Claude Code is added later with separate controller-mode (compact) and agent-mode (yield) behavior; Codex parsing and launch are deferred until after that milestone.

## 3. Identity and controller state

- **`CONTROLLER_NAME`**, explicit in the launch environment (hook input has no session name); ctl-doctor warns when unset.
- **`~/controller-state/<name>/`** holds `HANDOFF.md`, `handoffs/` (the controller's own archive, distinct from `.controller-state/handovers/` successor briefs), `plan.yaml`, `operator-decisions.md`, `READY`, hook state. Outside every worktree. The main controller migrates last (today `.controller-state/` and `/workspaces/vbpub/plan.yaml`), leaving a pointer.
- **HANDOFF.md is the one current handover**, rewritten whole; `agctl handover archive` moves the previous one to `handoffs/NNNN-<utcYmdTHMS>.md`. It opens with a generated header (`agctl handover header`), then the skill's prose. Header sources: branches, heads and worktrees from `git worktree list --porcelain`; runs from the registry (non-ended); leases = held gate-slot and remote-gate lock files under `$CONTROLLER_HOME`; monitors are not readable by agctl, so the header prints `monitors: see prose`. A successor never merges superseding prose (H7).
- **plan.yaml**, schema-checked by `agctl handover check` (ctl-doctor until then): top level `rules: [str]`, `items: [{id (unique), title, state, owner, next?, depends_on? [ids], source?, priority?}]`; `state` is `open|running|blocked|parked|done`; unknown keys are errors. Map: planned → open; awaiting-review, fix-round, mergeable, active, in_progress → running; decision → blocked; merged, released → done. PROGRESS entries move to `.controller-state/archive/plan-progress-2026-11.yaml`.
- **`$CONTROLLER_HOME`** (default `~/controller`, per devcontainer): env file, host table, gate slots, `agctl.toml`, live `providers.toml` and `routes.toml`, and `runs/`. The tracked starter examples are `providers.sample.toml` and `routes.sample.toml`; live values use the bare `providers.toml`/`routes.toml` names outside version control under `$CONTROLLER_HOME`, never a `.local` suffix or package default. If a custom `CONTROLLER_HOME` is placed inside the checkout, those live files must be gitignored. A provider/account credential table may name `key_var` and optionally `env_file`; an inherited environment value is used first, and the configured source file is the fallback. Without `env_file`, the key is read from the environment. The env file is trusted, sourceable shell-style configuration. Only the selected key is passed to the harness, and secret values are never printed or recorded in run metadata. No `.env.<name>` renames (CTL-34 dropped).

## 4. Run registry

- **One runs dir, `$CONTROLLER_HOME/runs`** (H1: three dirs made status read the wrong one).
- **Generated id `<label>-<utcYmdTHMS>-<rand4>`** (e.g. `p12-20261124T101502-3fa9`, rand4 hex from `secrets`); the caller passes only `--label`. Label `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`, no `..` (the legacy name grammar, so shims pass names through). The dir is created with exclusive `mkdir`; on EEXIST a new rand4 is drawn. Reuse is impossible (CTL-01), so FORCE/retire go away.
- **`runs/<id>/`:** `run.json`, `stream.jsonl`, `stderr`, `events.jsonl`, `last.txt` (always derived from the stream, every harness; CTL-38), `live.json`, `lock` (kernel flock held by the wrapper, fd closed before the child exec), later `finalization.json`.
- **`run.json`**, rewritten whole via temp file, fsync, rename. **Fields** (`schema: "agctl-run/1"`): `id, label, route, harness, provider, account, model, effort, owner` str; `thread, session_ref, resumes, report` str|null; `worktree, prompt` absolute paths; `prompt_sha256, base, head` hex (base and head resolved at start; `--base`, default `origin/main`); `pid, exit, continues` int|null; `resume_mode` `new|cached|cold`; `resume_source` str|null; `started, ended` ISO-8601 UTC `Z`|null; `state` `launching|running|ended`; `outcome` class|null. The record may carry an opaque harness session reference but never a credential or raw provider token. Only the lock holder writes it.
- **Outcomes:** pi's classes, CONCURRENCY-LIMIT (OD `tier_limit_exceeded`; fixture `edge-p01-053626.jsonl`; never marks the account blocked) and DIED, which readers derive (lock free, state not `ended`) and never write. USAGE-LIMIT and CONCURRENCY-LIMIT are the `on_limit` cases. A route's `continues` (in-run same-thread continues for EMPTY-COMPLETION / reasoning-only ends) stays inside one run and appends to `stream.jsonl` and `events.jsonl`; `--resume` is the only new-record path.
- **`agctl run --route R --label L --worktree W --prompt P [--harness H] [--effort E] [--base REF] [--report PATH] [--detach]`.** The resolved run tuple is `(harness, provider/account, model, effort)`: the provider supplies the default effort, the route may refine it, and the controller may override it per use case with `--effort`. Every refusal (unknown route, unsupported harness/dialect pair, missing key, bad worktree, unreadable prompt, unreadable or unsafe catalog) is synchronous, exit 2, and creates no run dir. The parent takes `flock` on `runs/<id>/lock`, writes `state=launching`, prints `RUN <id>` as stdout line 1 (flushed), then forks. The child inherits the lock, calls `setsid` and takes stdin `/dev/null`; the parent exits. `--detach` replaces `nohup … &`. (H1)
- **Cached resume is strict by default.** `agctl run --resume REF` creates a new registry run linked by `resumes=<id>` and must preserve the original harness, provider/account, model and effort, plus the same harness session id/token where the harness requires it. REF is a run id or an opaque session reference found in a run record; `--prompt` is required. If the harness authoritatively reports that the cached session is unavailable, the run ends with `RESUME-UNAVAILABLE` and no fresh session is started. A timeout, transport failure or otherwise indeterminate result is an error, not evidence that the cache is absent, and never triggers cold fallback.
- **Cold fallback is explicit:** `--cold-resume-allowed --cold-prompt P` permits agctl to start a new harness session with the separately supplied cold-start prompt only after cached resume is unavailable. The original `--prompt` is never silently reused for a cold start. A caller may supply a different route, harness or effort for that cold start only when this flag is present; absent an explicit replacement, the source tuple is retained. Fallback is triggered only by an authoritative cache-miss/session-expired result, never by a timeout or transport error. The run record sets `resume_mode=cold` and `resume_source=<source run>`, and an event is appended to `events.jsonl`; `agctl status runs` renders a prominent cold-resume marker for the controller. A foreground invocation may also print `COLD-RESUME <id> source=<source>`, but the record/event are authoritative so detached callers do not depend on child stdout. No silent fallback, cross-account failover, or fresh-session relaunch is allowed without this flag. Raw session tokens remain in the harness's protected session store, never in the record or output.
- **Exit codes:** `run`: 2 refusal; `--detach` 0 after `RUN`; foreground: the child's exit. `check`: 0 clean, 1 red flag, 2 usage. `handover check`: 0, 1 drift, 2 usage. `route show`/`status`/`limits`: 0 for a rendered view (including explicitly unknown facts), 2 for an unknown subject/route or bad config.
- **Readers** take an id or a label (label → newest run): `agctl status runs` (one row per run); `agctl check` (job-check's evidence half: trailer, report, clean tree, reviewed head vs run.json head as a field compare; flags direct `hx.sh`/docker/pytest/cargo in implementer streams, CTL-46); `agctl status providers` and `agctl limits` (read-only account availability, models, and any supported quota/reset facts). A status view never selects a route or blocks a launch.
- **Additive transition, then cutover:** readers also read legacy flat `<name>.*` files in `[runs] legacy_dirs` (`agctl.toml`), default `CONTROLLER_RUNS_DIR`, `$CONTROLLER_HOME/runs` (flat files) and `~/c5-runs`; `runs/` subdirs without a valid `run.json` are ignored. In the later cutover, `pi-impl.sh` and `pi-review.sh` become thin shims first; no shim is changed by the Phase-0/Phase-1 work. The Pi shim maps `PI_ROUTE` to `--route`, run name to `--label`, `PI_REPORT` to `--report`, and `PI_THINKING` to `--effort`; model overrides not represented by the selected route remain an explicit refusal or warning, never a hidden route change. Claude Code support is a later milestone; Codex shims remain untouched until the deferred Codex milestone. The legacy `job-status` and `ctl-status` continue to see legacy records during the transition.

## 4a. Estate-wide state (operator 2026-11-24, P-plat-22d0)

agctl state must answer estate-wide questions, not only questions about one implementer's run:
- what runs where;
- which package is in which state, across sub-controllers and hosts.

**`agctl estate [--json]`** is read-only. It prints one row per package:
- the id and the owning sub-controller;
- the plan state (the §3 map);
- the worktree branch and head, and whether that head is merged into `origin/main`;
- its runs: id, route, state or outcome, live context, and the yield chain (`<run>-y<N>`, from the E-021 `YIELD`/`READY` lines in `last.txt`);
- its gates: host, lane, slots held or free, result.

Every row names the source of each field and its mtime. Inputs are aggregated in place, never copied:
- **Plans and state:** each sub-controller's `.controller-state/<name>/STATE.md` (assay, core, edge, hostobs, platform, rollback today) and its `.controller-state/PROGRAM-2026-11-24/PLAN-<name>.md`. After the §3 migration the input is `~/controller-state/<name>/plan.yaml`, the machine source. Until then STATE.md is prose: agctl shows only the lines that name a package id, marked `unverified`.
- **Runs:** the legacy flat records `$CONTROLLER_RUNS_DIR/<name>.{done,live,wt,route,thread,last.txt}`, plus `runs/<id>/run.json` and `live.json` (§4). A free lock on a run that has not ended reads as DIED.
- **Gates:** `$CONTROLLER_HOME/remote-gate-locks/` (`remote-gate.sh:180`) and `$CONTROLLER_HOME/remote-gates/` (results, `:221`).
  - The locks are bare flocks (`<host>.admit`, `<host>.slot<N>`, `:184-191`) and record no holder, so agctl can probe only held or free.
  - Follow-up: remote-gate.sh writes a holder line (run or session, lane, start) beside each slot it takes.
- **Git:** `git worktree list --porcelain` and `git branch --merged origin/main`.

**Join key: the package id.** Branch names carry it already. Run labels must also start with it, which is a label convention that `agctl run` warns about.

**Hosts.** The run registry is per devcontainer. Remote-host state comes only from the gate records; agctl reaches no host directly until the fleetd transport (§1) exists.

**Relation to the estate header.** The estate header (§8 1d) is the compact, injected-on-change view of the same aggregation, so both share one reader module.

## 5. Providers, routes and availability (rev 5)

### 5.1 Two registries, one launch tuple

The launch identity is the operator's tuple `(harness, provider/account, model, effort)`. A **provider** describes a service and its protocol; an **account** identifies a subscription or credential within that service; a **route** assigns an account and model to one or more compatible harnesses. These are separate concepts: `volker` alone is never a route or provider identity.

- The committed starter schemas/examples are `providers.sample.toml` and `routes.sample.toml`. The live files are `$CONTROLLER_HOME/providers.toml` and `$CONTROLLER_HOME/routes.toml`; they are not package defaults and are never silently substituted with the samples. A missing, malformed or schema-version-mismatched file is a configuration refusal naming the file and field.
- `providers.toml` declares `[provider.<id>]` service facts: `kind`, `base_url` where applicable, `api_dialect`, optional `default_effort`, and credential-source references. It may also declare account-specific subtables for account auth location (`auth_home`, such as a Pi agent directory) and/or credential-source references (`key_var`, optional `env_file`). `routes.toml` declares `[route.<id>]` assignments: `provider`, `account`, `model`, `effort` (optional route default), and `harnesses = [...]`; `[model.<id>]` may hold shared model metadata such as its commit trailer. Model names shown by status are the configured route models unless a provider's live catalog independently reports more.
- A provider or account credential table may name a `key_var` already present in the inherited environment and may additionally name an `env_file` from which that variable can be read. An inherited value wins; otherwise the optional configured file is consulted. Without `env_file`, resolution uses the process environment only. For a service with distinct account credentials (such as OpenDesign), the account credential table supplies its account-specific variable and may inherit or override the provider's `env_file`; it does not create another service/provider identity. The configured file is trusted, sourceable shell-style configuration. Only the selected key is passed to the harness; values are never printed or placed in run records.
- Configuration is strict and additive: the local registries add or override named entries but do not replace a provider or route by accident. Unknown keys, missing references, duplicate identities and invalid values fail at load with the file, table and field named. An alias never silently fails over to another account during a launch.

### 5.2 Harness capability table

`harnesses` is a closed capability list, not part of route identity. `agctl run --harness H` selects one listed harness; when omitted, the first declared harness is the default. At config load, `capability.py` checks every `(harness, api_dialect)` pair against a code-owned table. An impossible pair is refused before launch and the error names the accepted pairs for that dialect.

| Harness | API dialect | Status in this design |
|---|---|---|
| `pi` | `openai-codex` | First Pi milestone; OpenAI subscription authentication stays in the account's Pi agent directory. |
| `pi` | `openai-compatible` | First Pi milestone; includes compatible API-key services such as OpenDesign and OpenRouter. |

Only pairs implemented and exercised by the corresponding adapter are enabled in a shipped capability table. Claude Code and Codex have no enabled pair in the Pi-only milestone; their exact dialect pairs are added only with their later adapters. All other pairs are refused with the current valid pairs listed. Provider/model claims are not inferred from protocol compatibility alone.

### 5.3 Read-only provider availability

The first availability surface is deliberately narrow: provider/account/subscription usability, the models configured or reported for it, the effort choices with the default, and any supported account limit/reset facts. The CLI is non-flat: `agctl status providers [--json]` shows provider and account rows; `agctl limits [--provider ID] [--json]` presents the supported limit/reset fields. It does not report hosts, fleetd, agent recommendations, or review-route policy in this milestone. The controller remains the policy owner.

- There is no local usage/remaining-limit source to treat as authoritative. A provider adapter may make only a documented, read-only live status/catalog/usage request; it never sends a model-generation prompt or tests a route by spending usage. `available` requires a positive response from a supported source. Unsupported sources and genuine indeterminacy are `unknown`, with the source and observation time shown; an authoritative refusal is reported as unavailable. Configured model IDs are labelled configured, not falsely certified as provider-available.
- OpenDesign website usage/remaining-limit parsing, which may require separate credentials, is out of scope. Until a supported reader exists, OpenDesign usage/reset is `unknown`; it is not inferred from an old local record or from the absence of an error.
- Status and limits are advisory and read-only. They never block, delay, or select a `run`; no usage preflight or automatic account failover is introduced. A service's generation endpoint remains the authority for whether an actual launch succeeds.

### 5.4 Effort and model metadata

Effort defaults on the provider; a route may declare its use-case default, and the controller may override it per run with `--effort`. The resolved effort is part of the tuple and must be supported by the selected provider/model/harness. Unsupported effort is a loud refusal, never ignored. This reverses CTL-39's earlier proposal to ignore effort overrides. Model overrides do not implicitly change a route or provider; the selected model remains explicit in the route configuration.

**Trailer rule (operator 2026-11-24):** the trailer names the MODEL only; the harness is irrelevant: `Co-Authored-By: <model display name> <noreply@<model provider domain>>`, e.g. `Co-Authored-By: DeepSeek V4.1 Flash <noreply@deepseek.com>` for every DeepSeek route. Shared model metadata lives once in `[model.<id>]`; route records reference it and `agctl check` reads the trailer from that source.

**Usage never blocks a launch** (operator 2026-11-18): no preflight. A concurrency/usage limit response is classified from the actual harness stream; it does not mark an account unusable unless the provider's authoritative status says so. Read-only reporting does not cause a fresh relaunch or an account switch.

### 5.5 Initial provider/account facts

These facts seed the first Pi routes; live status still needs an authoritative provider response and does not infer usability from this table.

| Service | Account | Initial configured model facts | Notes |
|---|---|---|---|
| OpenAI subscription (`openai-codex`) | `volker` | `gpt-6-luna`; no other model is supported on this subscription. Default effort `xhigh`; `max` may be selected by difficulty. | Pi uses its native `openai-codex` provider and a separate account agent directory. |
| OpenAI subscription (`openai-codex`) | `github2` | Default `gpt-6-luna` at `xhigh` (or `max` by difficulty); broader catalog available. `gpt-6.2-sol` at `medium` is a rare second-opinion escalation. | Pi uses a distinct account agent directory; model/effort are explicit route/use-case choices. |
| OpenDesign (`openai-compatible`) | `volker`, `github2` | DeepSeek eco models as declared in the local route registry. | Account credential tables reference the respective key variable in `~/.env.ai`; website usage/remaining limits and reset parsing are deferred and reported `unknown` until a supported reader exists. |
| OpenRouter (`openai-compatible`) | Configured account IDs | The selected model and effort are declared in local route configuration. | The provider/account registry supports it in the Pi milestone; no model, credential, or quota fact is invented by agctl. |
| Anthropic | Later milestone | Configured when the Claude Code adapter is added. | Not launchable in the first Pi-only milestone. |

## 6. Controller context and handover

**Decision (operator 2026-11-18 22:50Z): the controller never relies on auto-compaction** (measured: no model turn follows the trigger; HANDOFF.md lagged one by 39 minutes).

1. **Below the soft threshold: keep working** (never idle); notes give fill, growth and projected calls.
2. **Past it: finish the current step, then once:** the `controller-handover` skill writes the prose (pointers, no re-attached files) under the generated header; sync `plan.yaml`; `agctl handover check` (drift against git, registry, worktrees or plan schema); `agctl handover ready` writes `READY` by atomic rename (name, handover path and sha256, repo head, session id, UTC); end the turn.
3. **Fresh session, started by the operator** (new session or `/clear`): a controller-only SessionStart[startup|clear] hook (only with `CONTROLLER_NAME`) checks `READY`'s hash and head, injects "read <handover> first (head <sha>, written <utc>)", and renames it `READY.consumed.<session>`; missing or mismatched, the note says so and gives HANDOFF's age.
4. **Auto-compaction is only the backstop** (window above soft); SessionStart[compact] warns the handover predates it and asks for a new one.

## 6a. Successor restart (the mechanism of the handover cycle)

Step 3 of section 6 ("fresh session, started by the operator") has a mechanical form today (tmux; bash, grandfathered under the CTL-40 freeze as proven entry points sharing `resume-lib.sh`). **Default:** `scripts/controller/compact-resume.sh <pane> <guidance-file> <prompt-file> <log>` waits for an idle pane, sends `/compact <guidance>`, waits for the compaction to end and types the prompt file; the context stays as a summary and background work survives (measured 2026-11-24: 442k -> ~60k in ~46 s). **Clean slate:** `clear-resume.sh <pane> <prompt-file> <log>` sends `/clear` instead (proven 5 times). A session or its controller can thus restart it after `agctl handover ready` without a click; the prompt is the "read <handover> first" line the SessionStart hook would otherwise inject. Footer markers tied to Claude Code 2.1.331; the message gap is untested (AGENTS.md "Successor restart of an interactive session"). **Future verb:** `agctl successor <pane> <prompt-file> [--clear]` (Python port, compact by default, `--clear` for the clean slate, the same idle/type contract and exit codes, the markers in `agctl.toml`).

## 7. Agents: return contract, finalization, priming (slice 2)

- **Implementers and reviewers are bounded and succeeded, never compacted.**
- **Return contract** (docs now, P-plat-03): `DONE|PARTIAL|BLOCKED`; BLOCKED = external obstacle only, never a budget stop. PARTIAL at a mechanical boundary (commit landed, tree clean, focused tests green) with done-up-to, deferred, read-first list, resume commands, next step; `runs/<id>/finalization.json` is authoritative.
- **`agctl finalize`** (P-plat-21) collects commits, dirty state and test commands mechanically and asks the agent only for judgement; `--from-log` uses `nyxloom extract --successor-brief`, the classifier and git. **`agctl prime <id> --mode fresh`** starts a new run from the brief; refuses an incomplete finalization.

## 8. Phases and migration order

The transition is additive, not a cliff. `scripts/controller/**` remains owned by rollback until a separate cutover agreement. Every code phase has tests and a registered `tests` lane; no Phase-1 implementation begins until the operator has reviewed this rev-5 design.

0. **Design gate; first commit is docs only.** Record the rev-5 deltas here, update `agctl/CHANGES.md`, and move AGC-6 ownership from `platform` to `vbpub-agctl`. No code in this commit. The operator reviews rev 5 before implementation.
1. **Pi-first provider availability and launch.** Add strict `providers.toml`/`routes.toml` loaders and committed `*.sample.toml` examples; add `providers.py`, `routes.py`, `capability.py`, and `state.py`; enable only exercised Pi dialect pairs. Implement `agctl status providers` and `agctl limits` as read-only live views, with unsupported facts explicitly `unknown` and no launch preflight. Add the Pi adapter, run registry integration, stream parsing, and strict cached resume with explicit `--cold-resume-allowed --cold-prompt`. The user-facing README, design guide, consumer guide and config examples must ship in sync with this capability.
2. **Claude Code adapter.** Add Claude Code and only the harness/dialect pairs verified by its adapter. The controller-mode path uses compact/restart semantics; agent-mode returns/yields rather than compacting. The host/fleetd status subject remains deferred until a supported reader exists.
3. **Codex adapter, deferred.** Add Codex only after the Claude Code milestone and its own tested capability pairs. Until then, existing Codex wrappers and behavior remain untouched.
4. **Shim seam and cutover proposal.** Once Pi launch/status/resume behavior is covered, propose the exact ownership transfer to rollback. Only after agreement may the Pi wrapper bodies become compatibility shims; do not edit `scripts/controller/**` as part of the agctl implementation.
5. **Retirement and remaining verbs.** Retire legacy bash bodies only after agctl coverage and tests are accepted. Handover/plan, finalize/prime, successor, skills and worktree routines remain their own AGC-6 packages, each with a lane and bounded review rounds.

## 8a. The hook: one threshold

The tracked `scripts/controller/hooks/ctx-hooks.py` is wired (operator re-wires `settings.local.json`); `.controller-state/hooks/ctx.py` is deleted after one clean day (H6: untracked, contradicted 22:50Z).

- **Config** (superseded 2026-11-24 by the shipped `scripts/controller/hooks/ctx-hooks.py`: controller INFORM 200k, URGE 250k, FORCE 300k with a 5-call grace and a `PreToolUse` deny, each from `CTX_INFORM_AT`/`CTX_URGE_AT`/`CTX_FORCE_AT`/`CTX_FORCE_GRACE`; the 650k controller soft threshold below is gone): `$CONTROLLER_HOME/agctl.toml` (override `CTX_AGCTL_TOML`): `[context.controller] soft = 650000`, `[context.spawned] soft = 200000` (tokens). `CTX_SOFT` overrides the session's own kind (`CTX_SESSION_KIND`); `CTX_CONTROLLER_SOFT` stays an alias for the controller kind. A bad or missing file is logged once; defaults apply. The soft threshold is the only decision point (M6).
- **Harness window** (ceiling, informational; operator set 800k): `modelSettings.<model>.autoCompactWindow` in `~/.claude/settings.json`, else the top-level value; shown in notes, warning when at or below `soft`.
- **Constants:** arm 100000, a note every 50000, growth = mean per tool call over the session's own last 20 calls, projection `(soft - fill) / growth` tool calls.
- **Notes:** below soft "Context {fill}k of soft {soft}k (harness window {win}k); growth {g}k per tool call; about {n} tool calls to the soft threshold." Controller past soft: "Past the soft threshold. Finish the current step, then write the handover (controller-handover skill), sync plan.yaml, run `agctl handover check` and `agctl handover ready`, and end the turn. Do not start new work." Spawned past soft: "Reach a semantic boundary and return PARTIAL with a finalization; a budget stop is never BLOCKED." The read order comes from the handover's read-first list, never hard-coded plan ids.
- **Estate header** (§8 1d): the same hook appends it to `additionalContext` on change only, digest in its state dir, cap 4 KB.
- **Learning log** `steering-log.jsonl` beside `hook-log.jsonl` (ts, kind, fill, growth, projected calls, note id, later outcome), reviewed before automation is trusted.

## 9. Deferred, limits, unverified

- **Deferred:** provider-specific OpenDesign website usage/remaining-limit and reset parsing (separate credentials may be required); host/fleetd availability; Claude Code until after Pi; Codex until after Claude Code; OpenCode; `agctld` (including claiming READY by rename); the TUI; fork/resume priming; name lease/adopt and `binding.json` duplicate-session detection; a Rust session extractor; a successor without the operator's click is AG-2 E6 (P-plat-20); external `/compact` of a live session: never.
- **Limit:** provider status is only as complete as a verified, read-only provider endpoint. It reports `unknown` rather than inferring current usage or reset from stale/local evidence. It is advisory and never a launch gate. Estate-wide OD concurrency is not counted in v1 (`concurrency` sees only this devcontainer's registry); per-sub-controller budgets remain the controller's mechanism.
- **Unverified:** exact read-only status/catalog/usage endpoints per provider must be established before an adapter claims `available`, a model is provider-verified, or a quota/reset is known. Unsupported providers and endpoint failures remain explicitly distinguishable from unavailable accounts.

## 10. Decisions and implementation gates

- **Operator decisions, 2026-12-05:** provider/account/model/effort are a tuple; providers and routes are separate registries; `harnesses = [...]` is a validated capability list; effort can be overridden per use case; availability is read-only and non-flat; Pi is first, Claude Code next, Codex later; live usage/reset facts require a source and OpenDesign website parsing is deferred; cached resume is tuple/session-bound; cold fallback must be explicitly permitted and surfaced to the controller.
- **Before provider status can claim `available`:** verify the provider's documented, non-generation status request and its response semantics. A local key's presence is not account availability, an unsupported endpoint is not zero usage, and an API error is not an empty model list.
- **Before release:** examples use the shipped schema and loader; public vocabulary, docs and anchors are checked together; the exact tuple and cached/cold resume behavior are exercised by the registered tester-unified lane.
