# agctl: agent control (design note, rev 5, 2026-12-05)

Status: APPROVED rev 5 — the operator approved corrected rev 5 at `689e043d6` on 2026-12-05 and authorized Phase 1; the configuration half has since landed (P01 merge `feefaaa36`, P02 merge `5c5a3d203`). Rev 4 is the prior reviewed design and rev 3 is in `archive/DESIGN-rev3.md`. Round 1 (peer review 2026-12-05, against the operator's verbatim 04:50-07:06Z interview) changed one contract — every route states its effort explicitly (§5.1, §5.4) — and turned three open questions into recorded decisions with measured sources: OpenDesign usage/reset stays `unknown` in milestone 1 plus a named phase 1b reader (§5.3), the Codex order is deliberate and parity is already on `main` (§8), and the literal agent directories and the effort-supported source are now facts (§5.4, §5.5). Requirements: `docs/design/ctlstat/`, `nyxloom/docs/design-context-lifecycle*.md` (this note wins). Inputs: T1 plan §2 B9-B16, the 2026-11-24 controller-tooling review (H1-H7, M1-M6), and the operator's 2026-12-05 AGC-6 interview. Rev 5 supersedes rev 4 where provider/route identity, harness support, availability, effort and resume policy differ.

## 1. Scope

agctl owns controller identity and handover, the run registry, provider and route configuration, harness launch/resume, agent finalization and priming, and read-only status. The run identity is the tuple `(harness, provider/account, model, effort)`. Not owned: placement (fleetd), host protection (thrashguard), telemetry (hostobs), log extraction (`nyxloom extract`, a dependency), or route policy (the controller chooses among the candidates agctl reports).

**Transport is the fleetd client** (P-fd-05, CTL-51); `hx.sh` stays until then. Host/fleet availability is deferred; the first availability surface is provider/account/model only. Pi is the first launch harness, Claude Code follows as a later milestone, and Codex is deferred beyond Claude Code.

## 2. The package (exists now)

- **Created now, not after finalize/prime:** heredoc Python cannot be imported, so parsers exist 3-4 times (H3).
- **`agctl/` at the repo root**, cmru-managed: `src/agctl/{config,providers,routes,capability,runs,streams,state,handover,cli}.py`, `tests/` (pytest, recorded streams), README, CHANGES, backlog `AGC-NN`, lane `tests`. **Exists now:** the package skeleton (`config`, `cli`, `gitstate`, `bounded`, `runs`, `sources`, an `estate` verb that reads git, the legacy flat run records, the remote-gate results and slots, and the peer `STATE.md` package lines, each field naming its source and stating `unknown` for anything without a reader yet, plus `estate --header`). Rev 5 adds provider/route configuration, a load-time harness capability matrix, and the first Pi adapter; it does not move or edit `scripts/controller/**` before an agreed cutover. The package is registered in `cmru.orchestration.toml` at L1.
- **Stdlib plus cli-extended** (CLI, `register_skills_verbs`); until T2 P7.0b (P-core-05) puts the wheel in tester-unified, the lane and shims set `PYTHONPATH=libraries/cli-extended/src` (no vendored copy).
- **No new logic in bash (B9, amended 2026-12-13):** the "50-line entry-point freeze" is REJECTED (CTL-40) — it was never enforced and is measurably not in force. New cross-cutting logic goes into `agctl`; a bash file may remain only as one harness's execution shim that owns no decision. Record: `.controller-state/agctl/DECISION-route-selection-and-roles-20261213.md` section 2.
- **Skills are package data** (`agctl skills install|check|list|uninstall`); `controller-handover` moves in, `skills-sync.sh` retires (operator 2026-11-18).
- **`agctl.streams` ports each parser once:** `lib.sh:228-344` (usage-limit and OD/pi 402 resets), `opendesign-accounts.py:202-283` (OD and pi resets) and `:317` (thread in stream), `pi-impl.sh:371` (pi session id, final message), and `job-check.sh:37` (thread recovery). Pi's outcome vocabulary (`pi-impl.sh:6-37,404-440`) becomes the shared classifier and `pi-live.py` becomes `live.json` for every supported harness. Pi is the first adapter. Claude Code is added later with separate controller-mode (compact) and agent-mode (yield) behavior; Codex parsing and launch are deferred until after that milestone.

## 3. Identity and controller state

- **`CONTROLLER_NAME`**, explicit in the launch environment (hook input has no session name); ctl-doctor warns when unset.
- **`~/controller-state/<name>/`** holds `HANDOFF.md`, `handoffs/` (the controller's own archive, distinct from `.controller-state/handovers/` successor briefs), `plan.yaml`, `operator-decisions.md`, `READY`, hook state. Outside every worktree. The main controller migrates last (today `.controller-state/` and `/workspaces/vbpub/plan.yaml`), leaving a pointer.
- **HANDOFF.md is the one current handover**, rewritten whole; `agctl handover archive` moves the previous one to `handoffs/NNNN-<utcYmdTHMS>.md`. It opens with a generated header (`agctl handover header`), then the skill's prose. Header sources: branches, heads and worktrees from `git worktree list --porcelain`; runs from the registry (non-ended); leases = held gate-slot and remote-gate lock files under `$CONTROLLER_HOME`; monitors are a SESSION subscription read by agctl (`agctl watch add|list|remove`, AGC-52), so the header prints a `MONITORS` line with every session's subscriptions instead of `monitors: see prose`. A successor never merges superseding prose (H7).
- **plan.yaml**, schema-checked by `agctl handover check` (ctl-doctor until then): top level `rules: [str]`, `items: [{id (unique), title, state, owner, next?, depends_on? [ids], source?, priority?}]`; `state` is `open|running|blocked|parked|done`; unknown keys are errors. Map: planned → open; awaiting-review, fix-round, mergeable, active, in_progress → running; decision → blocked; merged, released → done. PROGRESS entries move to `.controller-state/archive/plan-progress-2026-11.yaml`.
- **`$CONTROLLER_HOME`** (default `~/controller`, per devcontainer): env file, host table, gate slots, `agctl.toml`, live `providers.toml` and `routes.toml`, and `runs/`. The **shipped product defaults** are `providers.defaults.toml`, `routes.defaults.toml` and `accounts.defaults.toml` (package data, replaced per release — AGC-45); the operator's **live overrides** use the bare `providers.toml`/`routes.toml`/`accounts.toml` names under `~/.config/agctl/` (never in version control, never a `.local` suffix), and `$CONTROLLER_HOME` is the **legacy** location read second with a warning. One resolver, in this precise order: an explicit `--registry`/`AGCTL_TOML` value, then `~/.config/agctl/<name>`, then `$CONTROLLER_HOME/<name>` (WARN, naming the file), then the shipped `<name>.defaults.toml` (WARN, naming the default). If a custom `CONTROLLER_HOME` is placed inside the checkout, those live files must be gitignored. A provider/account credential table may name `key_var` and optionally `env_file`; an inherited environment value is used first, and the configured source file is the fallback. Without `env_file`, the key is read from the environment. The env file is trusted, sourceable shell-style configuration. Only the selected key is passed to the harness, and secret values are never printed or recorded in run metadata. No `.env.<name>` renames (CTL-34 dropped).

## 4. Run registry

- **One runs dir, `$CONTROLLER_HOME/runs`** (H1: three dirs made status read the wrong one).
- **Generated id `<label>-<utcYmdTHMS>-<rand4>`** (e.g. `p12-20261124T101502-3fa9`, rand4 hex from `secrets`); the caller passes only `--label`. Label `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`, no `..` (the legacy name grammar, so shims pass names through). The dir is created with exclusive `mkdir`; on EEXIST a new rand4 is drawn. Reuse is impossible (CTL-01), so FORCE/retire go away.
- **`runs/<id>/`:** `run.json`, `stream.jsonl`, `stderr`, `events.jsonl`, `last.txt` (always derived from the stream, every harness; CTL-38), `live.json`, `lock` (kernel flock held by the wrapper, fd closed before the child exec), later `finalization.json`.
- **`run.json`**, rewritten whole via temp file, fsync, rename. **Fields** (`schema: "agctl-run/1"`): `id, label, route, harness, provider, account, model, effort, owner` str; `thread, session_ref, resumes, report` str|null; `worktree, prompt` absolute paths; `prompt_sha256, base, head` hex (base and head resolved at start; `--base`, default `origin/main`); `pid, exit, continues` int|null; `resume_mode` `new|cached|cold`; `resume_source` str|null; `started, ended` ISO-8601 UTC `Z`|null; `state` `launching|running|ended`; `outcome` class|null. The record may carry an opaque harness session reference but never a credential or raw provider token. Only the lock holder writes it.
- **Outcomes:** pi's classes, CONCURRENCY-LIMIT (OD `tier_limit_exceeded`; fixture `edge-p01-053626.jsonl`; never marks the account blocked) and DIED, which readers derive (lock free, state not `ended`) and never write. USAGE-LIMIT and CONCURRENCY-LIMIT are the `on_limit` cases. A route's `continues` (in-run same-thread continues for EMPTY-COMPLETION / reasoning-only ends) stays inside one run and appends to `stream.jsonl` and `events.jsonl`; `--resume` is the only new-record path.
- **`agctl run --route R --label L --worktree W --prompt P [--harness H] [--effort E] [--base REF] [--report PATH] [--detach]`.** The resolved run tuple is `(harness, provider/account, model, effort)`: the route states the effort, and the controller may override it per use case with `--effort`. A provider contributes no effort value to a launch (§5.4). Every refusal (unknown route, unsupported harness/dialect pair, missing key, bad worktree, unreadable prompt, unreadable or unsafe catalog) is synchronous, exit 2, and creates no run dir. The parent takes `flock` on `runs/<id>/lock`, writes `state=launching`, prints `RUN <id>` as stdout line 1 (flushed), then forks. The child inherits the lock, calls `setsid` and takes stdin `/dev/null`; the parent exits. `--detach` replaces `nohup … &`. (H1)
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

- The shipped defaults are `providers.defaults.toml`, `routes.defaults.toml` and `accounts.defaults.toml` (AGC-45). The operator's live files are `~/.config/agctl/providers.toml` and `~/.config/agctl/routes.toml` (and `accounts.toml`), which win over them; `$CONTROLLER_HOME/…` is the legacy location, read with a warning naming the file. The shipped default is the LAST layer, read with a warning naming it — a fresh install must run on it, and a host must be able to see that it did. A malformed or schema-version-mismatched file in any layer is a configuration refusal naming the file and field.
- `providers.toml` declares `[provider.<id>]` service facts: `kind`, `base_url` where applicable, `api_dialect`, optional `default_effort` (**documentation only**, never inherited by a launch; see §5.4), and credential-source references. It may also declare account-specific subtables for account auth location (`auth_home`, such as a Pi agent directory) and/or credential-source references (`key_var`, optional `env_file`). `routes.toml` declares `[route.<id>]` assignments: `provider`, `account`, `model`, `effort` (**required** on every route), and `harnesses = [...]`; `[model.<id>]` may hold shared model metadata such as its commit trailer. Model names shown by status are the configured route models unless a provider's live catalog independently reports more.
- A provider or account credential table may name a `key_var` already present in the inherited environment and may additionally name an `env_file` from which that variable can be read. An inherited value wins; otherwise the optional configured file is consulted. Without `env_file`, resolution uses the process environment only. For a service with distinct account credentials (such as OpenDesign), the account credential table supplies its account-specific variable and may inherit or override the provider's `env_file`; it does not create another service/provider identity. The configured file is trusted, sourceable shell-style configuration. Only the selected key is passed to the harness; values are never printed or placed in run records.
- Configuration is strict and additive: the local registries add or override named entries but do not replace a provider or route by accident. Unknown keys, missing references, duplicate identities and invalid values fail at load with the file, table and field named. An alias never silently fails over to another account during a launch.

### 5.1a Controller configuration (`controller.toml`, the host source since 2026-12-29)

Controller operational policy (pane, transport, relaunch, launch, dispatch, messaging,
monitors, wakeups, paths, status, gate, release, dev, opendesign, context, readback) has a
typed schema owned by `agctl`: `controller.defaults.toml` ships with the wheel and one host
file `~/.config/agctl/controller.toml` (explicit: `AGCTL_CONTROLLER_TOML`) overlays it by
typed key — no legacy `$CONTROLLER_HOME` layer. Precedence: selected CLI overrides > caller
environment (documented key names) > host file > wheel default. `agctl.toml` stays strict
and unchanged; route/provider/account/model facts stay in their registries and a choice
names a route id. `controller-key-map.toml` maps each env key to its TOML key and class
(setting / owned derivation / external), records whether an empty caller value inherits or
clears, and keeps `@source` as migration traceability. A snapshot reports each key's value,
layer, source path or env name and controlling derivation (`agctl config show`; `ctl config`
appends it); projections are NUL-delimited Bash scalars or schema-versioned JSON. The
legacy `.env.controller.local` gets a read-only import preview that never evaluates shell
text and redacts secret-shaped values. **Status (Step 3, flipped 2026-12-29)**: the default
is the typed host TOML layer (`AGCTL_CONTROLLER_CONFIG_SOURCE=toml`); the legacy shell layer
is the documented rollback `AGCTL_CONTROLLER_CONFIG_LEGACY=1`; Bash reads the snapshot's NUL
projection; Python readers (`ctl-compact.py`,
`ctl-resume-prose.py`, `hooks/ctx-hooks.py`, `agctl estate`) read `snapshot` in-process; Node
readers (`pi-ctl/core.mjs`, `pi-ctx-extension.js`, `pi-ctx-note-extension.js`) read the JSON
projection through `scripts/controller/controller-config-projection.mjs`
(`AGCTL_CONTROLLER_CONFIG_JSON` -> `AGCTL_SRC`/checkout `agctl/src` via `python3 -I -c`
bootstrap of the stdlib `agctl.controller_config_main` -> deployed `bin/controller-config.json`
generated by `build-deploy-tree.sh` from wheel defaults only). `context-policy.json` is
RETIRED: Step 7C C1 deleted it (`0f6fdd866`); the typed snapshot/projection is the ONE source
of the context/worker thresholds and texts. Rollback: `AGCTL_CONTROLLER_CONFIG_LEGACY=1`.

### 5.2 Harness capability table

`harnesses` is a closed capability list, not part of route identity. `agctl run --harness H` selects one listed harness; when omitted, the first declared harness is the default. At config load, `capability.py` checks every `(harness, api_dialect)` pair against a code-owned table. An impossible pair is refused before launch and the error names the accepted pairs for that dialect.

| Harness | API dialect | Status in this design |
|---|---|---|
| `pi` | `openai-codex` | First Pi milestone; OpenAI subscription authentication stays in the account's Pi agent directory. |
| `pi` | `openai-compatible` | First Pi milestone; includes compatible API-key services such as OpenDesign and OpenRouter. |

Only pairs implemented and exercised by the corresponding adapter are enabled in a shipped capability table. Claude Code and Codex have no enabled pair in the Pi-only milestone; their exact dialect pairs are added only with their later adapters. All other pairs are refused with the current valid pairs listed. Provider/model claims are not inferred from protocol compatibility alone.

### 5.3 Read-only provider availability

The first availability surface is deliberately narrow: provider/account/subscription usability, the models configured or reported for it, the effort choices each model actually supports (with each route's stated value marked as the configured choice, never as an inherited default — §5.4), and any supported account limit/reset facts. The CLI is non-flat: `agctl status providers [--json]` shows provider and account rows; `agctl limits [--provider ID] [--json]` presents the supported limit/reset fields. It does not report hosts, fleetd, agent recommendations, or review-route policy in this milestone. The controller remains the policy owner.

- There is no local usage/remaining-limit source to treat as authoritative. A provider adapter may make only a documented, read-only live status/catalog/usage request; it never sends a model-generation prompt or tests a route by spending usage. `available` requires a positive response from a supported source. Unsupported sources and genuine indeterminacy are `unknown`, with the source and observation time shown; an authoritative refusal is reported as unavailable. Configured model IDs are labelled configured, not falsely certified as provider-available.
- **Credential readiness is not model availability (measured, 2026-12-05).** `pi auth check --model openai-codex/gpt-6.2-sol` returns `ready` on the `volker` agent dir, yet that subscription refuses `gpt-6.2-sol` at generation time with "not supported when using Codex with a ChatGPT account". The check resolves a credential; it does not ask whether the plan serves that model. Therefore `agctl status providers` reports auth readiness as **`credential: ready|not_ready`**, in its own field, and a model's availability stays `unknown` unless the provider's catalog or status response independently states it. A single combined "available" that folds auth readiness and model servability is exactly the false certification this section forbids; the two facts are never merged into one cell, and no launch is gated on either.
- **Milestone-1 decision (round 1, clarification 2): OpenDesign usage/reset stays `unknown`, deliberately.** The operator's own answer places per-provider usage queries in a *later layer* ("openrouter credits, opendesign needs website login/usage page parsing. this probably needs additional credentials and URL"). Milestone 1 still delivers three real OD facts without a website reader: (a) **credential readiness per account** from a documented non-generating check (`pi auth check --model <provider>/<model> --json` → `ready` / `not_ready` + reason, measured in §5.5); (b) the **per-model effort set** from the adapter's own introspection (§5.4); (c) **any reset the provider itself states** — the `insufficient_balance … resets at <utc>` and `tier_limit_exceeded` text `agctl streams` already parses, recorded as an observation with its source run and timestamp and reported as a known reset only while it is in the future. What it does **not** deliver is a current usage/remaining figure; that is `unknown` with source and observation time, so the controller chooses from readiness, model/effort sets and stated resets instead of a number. A local `~/.pi/agent/opendesign-accounts.json` or `$CONTROLLER_RUNS_DIR/opendesign-accounts.json` is machine state from earlier decisions, not usage evidence, and is never presented as the provider's state. **Phase 1b's first item is one supported OD usage reader** (website login / usage page, with its own credential and URL configuration); until it exists, the controller is told `unknown` rather than handed a stale local record.
- Status and limits are advisory and read-only. They never block, delay, or select a `run`; no usage preflight or automatic account failover is introduced. A service's generation endpoint remains the authority for whether an actual launch succeeds.

### 5.4 Effort and model metadata

**Every route states its effort explicitly** (operator 2026-12-05 06:22Z, "Every route fully explicit"). `effort` is a required field of every `[route.<id>]`; the loader refuses a route without it, naming the route and the field. The provider's `default_effort` is *documentation* — the value an operator would write, which `agctl status providers` labels "documented default (not inherited)" — never a value any launch reads. A route whose effort differs from the provider's documented default is a use-case choice, not an error. This round-1 correction deliberately supersedes the earlier rev-5 wording ("effort defaults on the provider; a route may declare its use-case default"): that sentence permitted exactly the inheritance the operator rejected, so no route may now omit `effort` and no launch may derive one. The reversal is recorded here rather than silently reinterpreted.

The controller may override it per run with `--effort`. Unsupported effort is a loud refusal, never ignored and never silently clamped; this reverses CTL-39's earlier proposal to ignore effort overrides. Model overrides do not implicitly change a route or provider; the selected model remains explicit in the route configuration.

**Where "supported" comes from — two declared sources, never a guess:**

1. **Closed vocabulary (code-owned).** Pi accepts exactly `off | minimal | low | medium | high | xhigh | max` (`pi --help`, pi 1.8.0 here). `capability.py` owns that set and refuses a route effort outside it at load, naming the valid values. A provider dialect may narrow it further; it may never widen it.
2. **Live per-model set (harness introspection, no generation, no usage spend).** For Pi the adapter sends `set_model(provider, modelId)` and then `get_available_thinking_levels` over the same RPC channel `agctl streams` already parses. Measured in this devcontainer 2026-12-05: `openai-codex/gpt-6-luna` (agent dir `~/.pi-codex-github2`) reports `off, minimal, low, medium, high, xhigh, max`; `opendesign_volker/deepseek-v4.1-flash-eco-1214` reports `low, medium, high` only. **The live RPC answer is authoritative over an agent dir's `models.json` `thinkingLevelMap`** — measured disagreement: that OD model's map hides `minimal`/`xhigh` and marks `medium` null, yet the RPC reports `medium`. So the loader never reads a thinking-level map to decide legality; the adapter's reported set decides. Where the adapter cannot report (no session, unavailable provider/model, RPC refusal) effort support is `unknown` with the reason, and a launch that needs the answer is refused rather than assuming it.
3. A launch takes a **fresh** introspection (sub-second, no tokens); the refusal cites the set the harness just reported. The read-only status view may cache the same answer per `(harness, provider, account, model)` **with its observation time**, and prints the age — a cached figure is a dated observation for display, never an input to a launch decision.

**Trailer rule (operator 2026-11-24):** the trailer names the MODEL only; the harness is irrelevant: `Co-Authored-By: <model display name> <noreply@<model provider domain>>`, e.g. `Co-Authored-By: DeepSeek V4.1 Flash <noreply@deepseek.com>` for every DeepSeek route. Shared model metadata lives once in `[model.<id>]`; route records reference it and `agctl check` reads the trailer from that source.

**Usage never blocks a launch** (operator 2026-11-18): no preflight. A concurrency/usage limit response is classified from the actual harness stream; it does not mark an account unusable unless the provider's authoritative status says so. Read-only reporting does not cause a fresh relaunch or an account switch.

### 5.5 Initial provider/account facts

These facts seed the first Pi routes; live status still needs an authoritative provider response and does not infer usability from this table.

Every path below is literal, not "a separate directory" (round-1 clarification 4). Both OpenAI-subscription dirs are seeded once from the codex CLI's `auth.json` and self-refresh; each holds a `README.md` stating its purpose, use line, model facts and the do-nots.

| Service | Account | Agent dir / credential source | Initial configured model facts | Notes |
|---|---|---|---|---|
| OpenAI subscription (`openai-codex`) | `volker` | **`~/.pi-codex-volker`** | `gpt-6-luna` only — the limited subscription; `gpt-6.2-sol`, `gpt-5.6-sol`, `gpt-6.1-sol` are refused at generation with "not supported when using Codex with a ChatGPT account". Route effort `xhigh`; `max` by difficulty. | Measured 2026-12-05: `pi auth check --provider openai-codex` → `ready` (credential only — it also returns `ready` for `gpt-6.2-sol`, which this subscription refuses: §5.3); seeded from `~/.codex/auth.json`. |
| OpenAI subscription (`openai-codex`) | `github2` | **`~/.pi-codex-github2`** | **The default route uses `gpt-6-luna` at `xhigh`** (or `max` by difficulty); the full catalog is served. A separate `gpt-6.2-sol` at `medium` route is the **rare second-opinion/escalation** exception; its effort follows task complexity (OpenAI models scale with effort but cost rises with it), so `medium` is the baseline and `xhigh` is a per-launch override. | Measured 2026-12-05: `pi auth check --provider openai-codex` → `ready`; live thinking set for `gpt-6-luna` is `off..max` (§5.4). Seeded from `~/.codex2/auth.json`. |
| OpenDesign (`openai-compatible`) | `volker`, `github2` | `key_var` `OPENDESIGN_API_KEY_VOLKER` / `OPENDESIGN_API_KEY_GITHUB2`; both live in `~/.env.ai` (sourceable), **not** in this devcontainer's inherited environment | `deepseek-v4.1-flash-eco-1214` (thinking set `low, medium, high`), `deepseek-v4.1-flash` | Measured 2026-12-05: `pi auth check --model opendesign_volker/deepseek-v4.1-flash-eco-1214` → `not_ready: credentials_not_configured` with the file unsourced, → `ready` after sourcing `~/.env.ai`. This is the env-first / `env_file` fallback contract's first real case: the key comes from the configured file, never from a package default. Website usage/remaining limits and reset parsing are deferred; see §5.3. |
| OpenRouter (`openai-compatible`) | Configured account IDs | `OPENROUTER_API_KEY_<ACCOUNT>` from the inherited environment or a configured `env_file` | The selected model and effort are declared in local route configuration (§5.4). | The provider/account registry supports it in the Pi milestone; no model, credential or quota fact is invented by agctl. |
| Anthropic | Later milestone | Configured when the Claude Code adapter is added | Configured then | Not launchable in the first Pi-only milestone. |


## 6. Controller context and handover

**Decision (operator 2026-11-18 22:50Z): the controller never relies on auto-compaction** (measured: no model turn follows the trigger; HANDOFF.md lagged one by 39 minutes).

1. **Below the soft threshold: keep working** (never idle); notes give fill, growth and projected calls.
2. **Past it: finish the current step, then once:** the `controller-handover` skill writes the prose (pointers, no re-attached files) under the generated header; sync `plan.yaml`; `agctl handover check` (drift against git, registry, worktrees or plan schema); `agctl handover ready` writes `READY` by atomic rename (name, handover path and sha256, repo head, session id, UTC); end the turn.
3. **Fresh session, started by the operator** (new session or `/clear`): a controller-only SessionStart[startup|clear] hook (only with `CONTROLLER_NAME`) checks `READY`'s hash and head, injects "read <handover> first (head <sha>, written <utc>)", and renames it `READY.consumed.<session>`; missing or mismatched, the note says so and gives HANDOFF's age.
4. **Auto-compaction is DISABLED in this estate (DEC-015, operator 2026-12-25)** — it is not the backstop: `autoCompactEnabled: false` in the harness settings, no `autoCompactWindow` value in the shipped/global Claude settings. The mechanical stops are the `PreToolUse` forced-yield deny at `force_tokens` (300k, grace 15 calls) and the Stop hook `decision:block` at the same threshold when a turn ends; SessionStart[compact] still warns the handover predates the compaction and asks for a new one.

## 6a. Successor restart (the mechanism of the handover cycle)

Step 3 of section 6 ("fresh session, started by the operator") has a mechanical form today (tmux; bash, grandfathered under the CTL-40 freeze as proven entry points sharing `resume-lib.sh`). **Default (ONE call, AGC-46):** `scripts/controller/ctl compact --pane <pane> --state-dir <dir> --guidance <name> --prompt <name> --spec -` takes the handover, the STATE section, the guidance (usually empty) and the resume prompt as `=== ... ===` sections on STDIN, preflights the pane, persists every file with its cap checks and launches the helper detached — atomic against auto-compaction, which can fire between two of the four writes the hand-assembled path needed. **What it launches:** `h-claude-compact.sh`, which waits for an idle pane, sends `/compact <guidance>`, waits for the compaction to end and types the prompt file; the context stays as a summary and background work survives (measured 2026-11-24: 442k -> ~60k in ~46 s). **FALLBACK, where the verb cannot run (another harness):** `scripts/controller/compact-resume.sh <pane> <guidance-file> <prompt-file> <log>`, the same helper's contract, launched detached. **Clean slate:** `clear-resume.sh <pane> <prompt-file> <log>` sends `/clear` instead (proven 5 times). A session or its controller can thus restart it after `agctl handover ready` without a click; the prompt is the "read <handover> first" line the SessionStart hook would otherwise inject. Footer markers tied to Claude Code 2.1.331; the message gap is untested (AGENTS.md "Successor restart of an interactive session"). **Future verb:** `agctl successor <pane> <prompt-file> [--clear]` (Python port, compact by default, `--clear` for the clean slate, the same idle/type contract and exit codes, the markers in `agctl.toml`).

## 7. Agents: return contract, finalization, priming (slice 2)

- **Implementers and reviewers are bounded and succeeded, never compacted.**
- **Return contract** (docs now, P-plat-03): `DONE|PARTIAL|BLOCKED`; BLOCKED = external obstacle only, never a budget stop. PARTIAL at a mechanical boundary (commit landed, tree clean, focused tests green) with done-up-to, deferred, read-first list, resume commands, next step; `runs/<id>/finalization.json` is authoritative.
- **`agctl finalize`** (P-plat-21) collects commits, dirty state and test commands mechanically and asks the agent only for judgement; `--from-log` uses `nyxloom extract --successor-brief`, the classifier and git. **`agctl prime <id> --mode fresh`** starts a new run from the brief; refuses an incomplete finalization.

## 8. Phases and migration order

The transition is additive, not a cliff. `scripts/controller/**` remains owned by rollback until a separate cutover agreement. Every code phase has tests and a registered `tests` lane; no Phase-1 implementation begins until the operator has reviewed this rev-5 design.

0. **Design gate; first commit is docs only.** Record the rev-5 deltas here, update `agctl/CHANGES.md`, and move AGC-6 ownership from `platform` to `vbpub-agctl`. No code in this commit. The operator reviews rev 5 before implementation.
1. **Pi-first provider availability and launch.** Add strict `providers.toml`/`routes.toml` loaders and committed `*.defaults.toml` shipped defaults; add `providers.py`, `routes.py`, `capability.py`, and `state.py`; enable only exercised Pi dialect pairs. Implement `agctl status providers` and `agctl limits` as read-only live views, with unsupported facts explicitly `unknown` and no launch preflight. Add the Pi adapter, run registry integration, stream parsing, effort introspection (§5.4), and strict cached resume with explicit `--cold-resume-allowed --cold-prompt`. The user-facing README, design guide, consumer guide and config examples must ship in sync with this capability. **Exit criterion for the availability ask:** credential readiness, model facts and effort sets per account, plus provider-stated resets; a current OpenDesign usage/remaining figure is explicitly out of scope here (phase 1b, §5.3).
1b. **One supported provider usage reader (OpenDesign first).** A documented read-only usage page or endpoint per provider, with its own credential and URL configuration, so `agctl limits` can replace `unknown` with a dated figure for at least one OD dimension. Nothing in phase 1 may assume this reader exists; when it is absent the answer stays `unknown`.
2. **Claude Code adapter.** Add Claude Code and only the harness/dialect pairs verified by its adapter. The controller-mode path uses compact/restart semantics; agent-mode returns/yields rather than compacting. The host/fleetd status subject remains deferred until a supported reader exists.
3. **Codex adapter, deferred — deliberate, and parity is not sliding (round 1, clarification 3).** The operator's origin framing ("parity for codex but also a python impl") is already satisfied on the *wrapper* side: `codex-impl.sh` carries the implementer contract (CTL-102, `48a33b676`, on `origin/main`, pinned by `test-codex-parity.sh`). What this phase defers is the Codex **adapter** (agctl launch, stream parsing and resume for Codex), not Codex scaffolding. The order Pi → Claude Code → Codex is the operator's own priority ("getting pi working should have prio"; Claude Code is where the controllers run today), and the Codex wrappers stay supported and untouched in the interim: no agctl phase may degrade the existing Codex route. The adapter is gated on *exercised* `(codex, codex-responses)` and `(codex, openai-completions)` capability pairs, never on protocol compatibility alone.
4. **Shim seam and cutover proposal.** Once Pi launch/status/resume behavior is covered, propose the exact ownership transfer to rollback. Only after agreement may the Pi wrapper bodies become compatibility shims; do not edit `scripts/controller/**` as part of the agctl implementation.
5. **Retirement and remaining verbs.** Retire legacy bash bodies only after agctl coverage and tests are accepted. Handover/plan, finalize/prime, successor, skills and worktree routines remain their own AGC-6 packages, each with a lane and bounded review rounds.

## 8a. The hook: one threshold

The tracked `scripts/controller/hooks/ctx-hooks.py` is wired (operator re-wires `settings.local.json`); `.controller-state/hooks/ctx.py` is deleted after one clean day (H6: untracked, contradicted 22:50Z).

- **Config** (superseded 2026-11-24 by the shipped `scripts/controller/hooks/ctx-hooks.py`: controller INFORM 200k, URGE 250k, FORCE 300k with a 15-call grace and a `PreToolUse` deny (plus the Stop `decision:block` backstop), each from `CTX_INFORM_AT`/`CTX_URGE_AT`/`CTX_FORCE_AT`/`CTX_FORCE_GRACE` and the typed `context.controller.*` keys in `controller.defaults.toml`; the `context-policy.json` that used to hold them is RETIRED, Step 7C C1; the 650k controller soft threshold below is gone): `$CONTROLLER_HOME/agctl.toml` (override `CTX_AGCTL_TOML`): `[context.controller] soft = 650000`, `[context.spawned] soft = 200000` (tokens) is HISTORICAL, read by nothing shipped. `CTX_SOFT` overrides the session's own kind (`CTX_SESSION_KIND`); `CTX_CONTROLLER_SOFT` stays an alias for the controller kind. A bad or missing file is logged once; defaults apply. The soft threshold is the only decision point (M6).
- **Harness window** (historical; no window value is set in the harness settings since DEC-015, operator 2026-12-25, auto-compact is disabled): `autoCompactWindow` was previously read from `modelSettings.<model>.autoCompactWindow` in `~/.claude/settings.json`, else the top-level value; no shipped hook reads it.
- **Constants:** arm 100000, a note every 50000, growth = mean per tool call over the session's own last 20 calls, projection `(soft - fill) / growth` tool calls.
- **Notes:** below soft "Context {fill}k of soft {soft}k (harness window {win}k); growth {g}k per tool call; about {n} tool calls to the soft threshold." Controller past soft: "Past the soft threshold. Finish the current step, then write the handover (controller-handover skill), sync plan.yaml, run `agctl handover check` and `agctl handover ready`, and end the turn. Do not start new work." Spawned past soft: "Reach a semantic boundary and return PARTIAL with a finalization; a budget stop is never BLOCKED." The read order comes from the handover's read-first list, never hard-coded plan ids.
- **Estate header** (§8 1d): implemented as `agctl estate --digest` (the header text unchanged, then one section of the four "needs a look" triggers, each naming its evidence file, cap 4 KB). The same hook appends it to `additionalContext` on change only: the collector result is cached in `<state>/hooks/estate-<session>-<who>.json`, refreshed at most once per `estate_batch_seconds` bucket (a `context.controller.estate_batch_seconds` integer in `controller.defaults.toml`, caller override `CTX_ESTATE_BATCH_SECONDS`); the first successful collection is a silent baseline; a digest is emitted only when its text changed, and a collector that cannot deliver prints `ESTATE FAILED: <reason>` rather than nothing (AGC-52 decision §5: silence must be earned).
- **Learning log** `steering-log.jsonl` beside `hook-log.jsonl` (ts, kind, fill, growth, projected calls, note id, later outcome), reviewed before automation is trusted.

## 9. Deferred, limits, unverified

- **Deferred:** provider-specific OpenDesign website usage/remaining-limit and reset parsing (separate credentials may be required) — **phase 1b's first item**, §5.3; host/fleetd availability; Claude Code until after Pi; Codex until after Claude Code; OpenCode; `agctld` (including claiming READY by rename); the TUI; fork/resume priming; name lease/adopt and `binding.json` duplicate-session detection; a Rust session extractor; a successor without the operator's click is AG-2 E6 (P-plat-20); external `/compact` of a live session: never.
- **Limit:** provider status is only as complete as a verified, read-only provider endpoint. It reports `unknown` rather than inferring current usage or reset from stale/local evidence. It is advisory and never a launch gate. Estate-wide OD concurrency is not counted in v1 (`concurrency` sees only this devcontainer's registry); per-sub-controller budgets remain the controller's mechanism.
- **Unverified:** exact read-only status/catalog/usage endpoints per provider must be established before an adapter claims `available`, a model is provider-verified, or a quota/reset is known. Unsupported providers and endpoint failures remain explicitly distinguishable from unavailable accounts.

## 10. Decisions and implementation gates

- **Operator decisions, 2026-12-05:** provider/account/model/effort are a tuple; providers and routes are separate registries; `harnesses = [...]` is a validated capability list; **every route states its effort explicitly** (06:22Z) and the controller overrides it per use case; availability is read-only and non-flat; Pi is first, Claude Code next, Codex later; live usage/reset facts require a source and OpenDesign website parsing is deferred to a later layer; cached resume is tuple/session-bound; cold fallback must be explicitly permitted and surfaced to the controller.
- **Round-1 review decisions (2026-12-05):** route `effort` is required and no launch reads a provider default (§5.1/§5.4); OpenDesign usage/reset is `unknown` for milestone 1 with three named delivered facts and one named phase 1b reader (§5.3); the Codex adapter follows Claude Code deliberately while Codex wrapper parity already stands on `main` (§8); agent directories are `~/.pi-codex-volker` and `~/.pi-codex-github2`, whose `settings.json` defaults to luna at `xhigh` for *interactive* pi use — that is a harness setting, **not** a route default, and every route still restates its effort; the effort-supported set comes from the harness's own introspection, not from a config map (§5.4/§5.5).
- **Before provider status can claim `available`:** verify the provider's documented, non-generation status request and its response semantics. A local key's presence is not account availability, an unsupported endpoint is not zero usage, and an API error is not an empty model list.
- **Before release:** examples use the shipped schema and loader; public vocabulary, docs and anchors are checked together; the exact tuple and cached/cold resume behavior are exercised by the registered tester-unified lane.

## 11. Non-controller sessions — context-economy rule (operator 2026-12-26)

A subagent / spawned session receives the same `ctx` size notes, but marker-only: the
PreToolUse forced-yield deny and the Stop backstop belong to the top-level controller.
Measured 2026-12-25/26 (nginx-mariadb-cx): two subagents ran to ~500k total input despite
notes at every ~50k (`ctx 203k … 508k`), and a `fork` subagent started at the parent's
235k context on its first call. Full record: `docs/design/agctl/RESEARCH-2026-12-26-subagent-context-lifecycle.md`
(AGC-88). The rule for a non-controller session, combining the mechanisms:

1. **Self-compaction via prose + extract.** `nyxloom-harness extract` reads a session's
   prose (a subagent's own `subagents/agent-<id>.jsonl` included). Emit probe/measurement
   results as prose at a cadence (e.g. at each sub-goal boundary or every ~20 tool calls):
   the lossless facts a summary would compress away. The later prose extract carries them
   into the successor.
2. **Self-yield at a sub-goal boundary.** Return PARTIAL with the exact next step; the
   controller then compacts the session externally or starts a fresh successor scoped to
   the next sub-goal. Long work is sequenced into sub-goals that each end in a handoff.
3. **Forward-oriented successor prompt/handoff, written at the end.** Content = only what
   the successor would NOT otherwise have given its starting information (repo files,
   state files, readback, prior prose): in-flight identifiers, traps already hit, operator
   turns received, the exact next action. Writing it just before the old session ends is
   the trick — only then does the session know what was learned and what will be needed; a
   handoff written at the start is a guess.
4. **Fork discipline.** A `fork` inherits the parent context: do not `fork` a long subtask
   from a controller past the soft threshold (use a fresh subagent with a brief), and treat
   a SendMessage resume of a subagent near the window as a new cost decision.

AGC-88 tracks the mechanical consequences (subagent force line / deny, fork flag, prose
checkpoint convention).

**Scope (operator 2026-12-27, verbatim):** *"the self-compact/or self-yield (and have controller
restart a follower) should not only work for the role controller, why did you self-compact and the
impleneter did not yet?"* — the self-compact / self-yield / controller-restarts-a-follower
mechanism belongs to EVERY session kind, not only the controller role. A controller session can
self-compact (`ctl compact --self`, HANDOFF + STATE + resume prompt in one call); a non-controller
session (an Agent-tool subagent or a job/review implementer) has no tmux pane and no `/compact`, so
its path is **self-yield at a sub-goal boundary** with a forward-oriented report (what the
successor would NOT otherwise have: exact next actions, traps hit, open files, test commands), and
the controller then restarts a FRESH follower briefed from that report — a SendMessage resume only
when the session's context is still small. The controller therefore writes the yield recipe INTO
the dispatch brief of every follower (when to yield, what the report must contain) and watches the
follower's context, as measured in the 2026-12-27 addendum to AGC-88 (a subagent reached 380k
before a prose directive stopped it; the mechanical subagent guard is still missing).

### 11a. Shared context policy and orientation modules (Step 6, review row 6)

The live context surfaces share ONE evaluator and ONE wording builder in agctl:

- **`agctl/src/agctl/controller/context_policy.py`** (mirrored by `scripts/controller/context-policy.mjs`
  for the Node adapters, differential-tested against the Python engine):
  - canonical event schema `agctl-context-event/1` — types `startup`, `request_usage`, `tool_call`,
    `ready`, `boundary`, `compaction`, each with a measured `origin` (`claude-hook` /
    `pi-extension`) and a non-negative `seq`; accepted user-text `AGCTL_STATE v1` marker lines map
    through the shared marker vocabulary (`agctl.context.transcript.marker_tag`);
  - decision schema `agctl-context-decision/1` naming its policy, ladder, origin and per-key
    `source`; the ONLY active policy is the declared compatibility ladder **named `legacy`**
    (`legacy_policy`), which reads `context.controller.*` and `context.worker.*`/`context.texts.*`
    from the typed snapshot (`agctl.controller_config.snapshot`: wheel defaults < one host
    `controller.toml` < caller env) and reports each threshold's layer;
  - one engine, `PolicyEngine`, with the controller ladder (inform/urge/force + grace band:
    handover calls never counted, below-force and startup/compaction reset), the marker-only
    `agent` ladder (never a forced yield) and the preserved E-021 `worker` ladder (window clamp
    `min(hard, max(window - reserve, window//2))`), normalising the Claude hook and Pi extension
    observation shapes to the same canonical event;
  - derived inputs computed and REPORTED but never enabled in `legacy`: `hard_ceiling` from the
    resolved model window, a verified smaller harness limit and the reserve; `force_line` from
    the measured cost of the grace; `voluntary_advice` / `boundary_fit` from the measured resume
    floor, recent growth per request and `semantic_boundary` spacing with evidence and confidence
    (unavailable when absent, never invented); `CanonicalFeed` replay through
    `agctl.context.live.Observer` with duplicate, late and conflicting-seq accounting.
- **`agctl/src/agctl/controller/orientation.py`** is the one builder for the words:
  `growth_note` (the `ctx-hooks.py` marker wording), `next_action` (per-ladder imperative; None on
  markers and the agent ladder), `PendingWork` / `Delivery` / `Orientation` (jobs, wake-ups and
  monitors that survive a supported compaction; an orientation delivered exactly once per
  `(session_id, event_id)`; `on_compaction` re-emits them as a NEW event with the compaction
  header), `bound` / `build_orientation` (fixed order, tail-truncated), `orientation_cost`
  (source-attributed ledger reusing `agctl.context.model.orientation_cost_for_steps`),
  `spawned_advice` (marker-only, no forced yield ever, carrying `FORWARD_HANDOFF_PATH` and
  `WEIGH`) and `WEIGH` (equal to the hook's sentence).
- **Adapter wiring (thin feeds, mirrored advisory only).** `scripts/controller/hooks/ctx-hooks.py`
  delegates `growth_marker` to `orientation.growth_note` and exposes the engine decision through
  `controller_policy_decision` (guarded: a deployed tree without agctl keeps the legacy wording);
  `scripts/controller/context-policy.mjs` is the Node mirror `pi-ctl/core.mjs`'s force guard and
  `pi-ctx-note-extension.js`'s ladder text selection consume through the shared projection
  (`controller-config-projection.mjs`); the E-021 worker contract stays in `pi-ctx-extension.js`
  and its worker policy is the typed projection (`context.worker.*`; the legacy
  `context-policy.json` is RETIRED, deleted by Step 7C C1, no threshold flip, no
  `PI_CTL_COMPACT_AT` behavior change). `scripts/controller/tests/test-context-adapter-parity.mjs`
  and `agctl/tests/test_controller_policy_differential.py` hold the real adapters and the two
  evaluators to the same decisions on the same canonical events.
- **Advisory-first rollout, enable steps, rollback.** Until measured event parity, the verified
  ceiling inputs and a verified native stop exist on a route, derived thresholds stay reported
  and `legacy` stays active. Enable, per route: (1) verify the ceiling inputs in
  `models.toml`/role profile (resolved window) and the verified harness limit; (2) verify the
  native stop per harness (native auto-compaction disabled, mechanical stop owned by the hook /
  pi-ctl guard); (3) flip the route's policy to derived; (4) re-run the differential and replay
  witnesses. Rollback: switch the route back to `legacy` and keep the old adapter delivery with
  the same persisted handover — the canonical event log and handover files are unchanged.

## 12. Dynamic compaction point (operator 2026-12-26)

The compaction point is NOT a shared token constant and not a per-role habit; it is derived per
session from a configuration fact and three dynamic inputs:

1. **Model limit is configuration, per model.** The hard window belongs to the model. Operator
   stated 2026-12-26: `deepseek-v4.1-flash-1214` and its eco hosting variant are 1,000,000
   tokens, and the old 328k figure was always a per-model assumption, not an estate fact. The
   config carries only model limits; everything else is computed per session regardless of role.
2. **Effective resume floor after resume.** The floor is the harness base + resume package +
   the orientation reads actually performed before `ready` (`orientation_read` … `ready`), not
   the static package alone.
3. **Growth per call and boundary spacing.** Growth is the recent AVERAGE per tool call, not
   session totals. Semantic boundaries are the feasible reset points; their spacing in requests
   and tokens is estimated from historic `semantic_boundary` markers, favouring recent activity.
4. **Overshoot window.** A compaction pays cold resume + orientation, so the optimum is over
   boundaries, not over an arbitrary token: when the continuous optimum `x*` falls between two
   boundaries, a later boundary `b` (the costs to reach it: `k` requests of expected growth `d`)
   can beat compacting just below `x*` if finishing that unit fits inside the model limit minus
   reserve. The controller must anticipate how much context is needed to reach the next
   semantic boundary; `advise` reports the extrapolated optimal compaction point, the estimate
   to the next boundary, and a `compact_now` vs `continue_to_boundary` verdict.

The context note injected into a session (ANY role) carries the dynamic figures rather than a
verdict: average growth per call, extrapolated optimal compaction point, the overshoot
alternative (tokens to the next boundary and whether finishing is cheaper), and the model
limit. The harness pressure ladder remains the mechanical stop, and its thresholds derive from
the model limit and the cost model rather than a fixed shared token number.

**Finer-grained markers are the measuring surface for trimming** (AGC-90, AGC-91): every phase
marker should carry, or join to, the context size at the marker and the reader-slice
attribution of the resume package (bytes per source: HANDOFF block, STATE, DECISIONS, readback
delta, skills, AGENTS.md), so the analyzer can say which part of the floor is worth trimming
and how many tokens remain to the next boundary. Only the user-text marker channel exists
today; no writer verb emits live-session markers (AGC-90 item 7, AGC-91).

**Shared implementation (Step 6, review row 6).** This section's per-session calculation is
computed by `agctl/src/agctl/controller/context_policy.py` (the one evaluator described in §11a):
`hard_ceiling(model_window, reserve, harness_limit)` turns the resolved model window, a verified
smaller harness limit and the reserve into the ceiling (unavailable with a reason when the window
is unknown); `force_line(ceiling, grace_calls, growth_per_call)` places FORCE so the measured cost
of the grace still fits below the ceiling; `boundary_fit` / `voluntary_advice` compute the
voluntary stop point from the measured resume floor (`ready` marker), recent growth per request
and `semantic_boundary` spacing, reporting `fits`, `voluntary_from`, `recommendation`
(`continue`/`wrap_up`) and confidence with its evidence — and `unavailable` with the absent input
named rather than an invented figure. Under the active compatibility policy named `legacy` these
figures are reported only; enabling them on a route follows the advisory-first enable steps and
rollback in §11a. The free growth marker is `orientation.growth_note`, delivered in a session's
note exactly as §11a describes.

## 13. Starting controllers: topic, start vs resume, prose seed, pane targeting (operator 2026-12-27)

Supersedes the 2026-12-11 `ctl new` flow and the narrower "reuse-versus-create of a pane" item
left open by `DECISION-2026-12-22-agctl-owns-the-session.md` §3. Binding record with the
operator's verbatim wording: `DECISION-2026-12-27-ctl-start-resume-topic.md`.

1. **`ctl start` = a FRESH conversation bound to a controller TOPIC; `ctl resume` = the SAME old
   conversation.** The operator's use case is sitting in a tmux pane and continuing work on an
   existing controller from its persisted state files — that is a new harness session, so it is
   `ctl start`, not `ctl resume`. `claude` fresh start passes `--session-id <uuid>` (the
   pre-registered session id equals the harness id; the SessionStart hook resolves the topic and
   `ctl compact`/state reads work out of the box); resume passes `--resume <id>`, never
   `--session-id`. Pi: `start` always fresh, `resume` continues the recorded session.
2. **A topic is the persistence namespace; `role` is reserved.** `-r|--role implementer|reviewer|
   series-reviewer` stays the high-level operational mode (`AGENT_ROLE`). The controller namespace
   (formerly called role everywhere) is **topic**: `.controller-state/<topic>/` (STATE, plan,
   HANDOFF, DECISIONS, PRIME) plus the session registry; several controllers may work on parts of
   a project, each with its own topic directory. `ctl start`/`ctl resume` take `--topic NAME`.
   The topic is the ONLY controller-namespace carrier (topic-only, 2026-12-28: the legacy
   `--role` flag, `CTX_ROLE` env carrier and `<session>/role` marker are removed -- `--role`
   there is REFUSED and the old carriers are ignored): `CTX_TOPIC` is the env carrier; the
   session marker is `topic` only; `sessions/index.tsv` format unchanged (`topic<TAB>dir`),
   ownership still by REGISTRATION row, never by the marker; `PI_CTL_NAME` stays.
3. **Unknown topic auto-creates; `ctl new` is removed.** `ctl start --topic X` on an absent topic
   publishes STATE.md from the packaged skeleton (`agctl/src/agctl/templates/controller-state.md`),
   renders PRIME.md from the generic template when absent (never overwriting), and
   creates/registers the new session dir through the ONE writer `ctl-compact.py:register_session`.
   An existing topic's STATE/HANDOFF/DECISIONS/PRIME is never rewritten by a start. The creation
   code lives in `scripts/controller/ctl-start.py` (the old `ctl-new.py`).
4. **Prose seed from an old session (`--prose-from OLD-ID`) is a paste, UNSENT.** The bounded prose
   is rendered by the SAME extractor `ctl resume-prose` uses (`nyxloom-harness extract <transcript>
   --format <fmt> --prose-only --max-words N`, byte refit, whole records, overshoot noted; claude,
   pi and codex stores resolvable by explicit session id), saved under the new session dir as
   `seed-prose.md`, and after readiness pasted into the composer inside a fence longer than any
   fence in the prose, prefixed (operator wording) "Below you find the last prose/summaries from
   the last session. We will continue its work in the context of your controller role <topic>:"
   — via `tmux load-buffer` + `paste-buffer -p`, **no Enter**. The operator types its own
   instructions after the quote block and presses Enter; a report says "pasted unsent". The
   `--prose-from` option is refused with `--ignore-tmux`.
5. **Pane targeting (both claude and pi controller launchers).** Default target is the caller's
   CURRENT tmux pane (`$TMUX_PANE`); outside tmux that is an error (exit 2) unless `--ignore-tmux`
   is given, which prints a WARN listing the unavailable functionality (prose seeding, pane
   survival/remain-on-exit, pane read/steer/restart/compact) and execs the harness in this shell.
   `--pane %N|NAME` targets an existing pane that may be replaced ONLY when dead (`pane_dead=1`) or
   running a configured shell (`CTL_PANE_SHELL_COMMANDS` in `.env.controller`); a live pane running
   another program (claude, pi, codex, node, ...) is REFUSED (exit 2), including the current pane.
   `--new-window` creates a new detached window in the caller's tmux session. `remain-on-exit on`
   is set for every path (AGC-22). Claude's readiness probe (idle prompt box, exit-3 classes) is
   kept; prose is pasted only once the harness is ready and the composer empty.
6. **Harness boundaries (decoupled from the role, CTL-236 2026-12-28).** The harness is a
   launch PARAMETER, not the role: `ctl -H <harness> start` starts a topic-bound controller
   session on pi (`pi-ctl-launch.sh`), claude (`claude-window.sh`) and codex (`codex-window.sh`,
   which reuses the codex-tmux composer/remain-on-exit machinery with NO brief paste: topic prep
   via `ctl-start.py`, `CTX_TOPIC`/`CTL_SESSION_DIR`/`CTL_SESSION_ID`/`CTX_STATE_DIR`/
   `RESUME_READ_STATE`/`CTL_REGISTER_DEFERRED=1` in the pane env, `CODEX_HOME` from
   `account-home.py`, model from config, registration committed after the composer is observed,
   `--prose-from` pasted UNSENT after commit). `ctl -H codex job/review` stay the implementer
   paths (`codex-impl.sh`/`codex-review.sh`); `codex-tmux.sh` stays the brief-pasting
   interactive implementer launcher. Codex `resume` is NOT implemented (the CLI accepts no
   launch-time session id): `ctl -H codex resume` refuses naming `--prose-from`, so a codex
   controller successor is a FRESH topic session seeded from the old prose, and self-compaction
   uses `ctl compact --self --no-resume` (the save path) with a fresh session. opencode is
   refused for controller start/resume (see `ctl harness`).
7. **`agctl` inherits this contract.** When agctl's handle path (§ `DECISION-2026-12-22-agctl-owns-
   the-session.md`) starts a controller, "start" means fresh topic-bound conversation and "resume"
   means the same conversation; the dead-or-shell-only pane rule and the paste-unsent prose seed
   apply identically.
8. **Launch receipts, deferred ownership, and prepared publication (review #2 findings 4-6).**
   Both launchers emit the same ordered stderr receipts (`process-started`, `session-ready` bound to
   the launch generation, `registration-committed`, `seed-pasted-unsent` or `seed-not-pasted
   reason=<slug> artifact=<path>`); the order is readiness -> commit -> paste, paste refusal exits 2
   with the saved artifact kept. A current-pane waiter writes its remaining receipts plus
   `final status=ok|failed rc=<n> reason=<slug>` atomically to the `receipt-file=` path. Managed
   panes export `CTL_REGISTER_DEFERRED=1` so the Claude `SessionStart` hook (matcher
   `startup|resume|compact`) and Pi's `recordRoleForSession` deliver orientation without writing
   `sessions/index.tsv` before the commit. Pi compaction consumes only a prepared publication
   receipt: `ctl compact --self --no-resume --session-id <sid> --operation-id <op>` writes
   `compact-prepared/<sid>.json` (schema `agctl-compact-prepared/1`) after the handover and STATE
   land; `core.mjs` validates the session bind, operation id and handover block, confirms success
   only by a measured post-reset fill `< compactAt` (else `[Compaction INEFFECTIVE]`), and treats
   `PI_CTL_EMERGENCY_COMPACT=1` as the explicit emergency bypass. `ctl-start.py commit` accepts an
   optional `--operation-id` echoed in its TSV result; the row comparison remains the retry guard.

Implemented at `scripts/controller/`: `ctl` (dispatcher/help), `ctl-start.py`, `claude-window.sh`,
`pi-ctl-launch.sh` + `pi-ctl-wait.sh` + `pi-ctl/core.mjs`, `ctl-resume-prose.py`, `hooks/ctx-hooks.py`,
`ctl-session*.py|sh`, `ctl-compact.py`, `resume-read.sh`, `.env.controller`; README, docs and the
controller-onboarding skill updated in the same change.

## 14. Lifecycle and handle interface + adapter boundary (AGC-84, 2026-12-28)

The placement path (slices 1–3, merged: `agctl.controller.lifecycle`, `agctl.controller.handles`,
`agctl.harnesses.{pi,claude,codex}` and the `agctl handle` CLI). One selection rule, one resolved
spec, a durable handle record, and a thin per-harness adapter boundary.

### 14.1 The resolved launch specification (`agctl.controller.lifecycle`)

`build_launch_spec(request, inputs)` is the **ONE** builder; dry resolution and real placement
both call it, and it calls `selection.select` internally — it never re-implements the selection
rule, so the placed `(route, provider, account, model, effort)` tuple equals `agctl select`'s
for the same request by construction.

- **Inputs:** the loaded provider/route/account registries, the `[[selection]]` policy in
  `agctl.toml`, the caller environment, any already-collected allowance observations and `now`.
- **`LaunchRequest`:** `operation` (`start` | `resume`), `topic` (non-empty), `role`
  (`controller|implementer|reviewer|series-reviewer`), `session_kind` (`controller` | `spawned`),
  plus at most one of `route` (NAMED) or `hint` (HINTED), and optional `policy_role`,
  `state_root`, `conversation`, `pane`.
- **The NAMED/HINTED refusal rule (operator wording in AGC-84):**
  - a **NAMED** route that cannot be served (exhausted, credential not ready, undeclared, or with
    candidate exclusions) **refuses** (exit 2), naming both the ask and the obstacle;
  - a **NAMED** route that can be served though it is not the policy default is **honoured**;
  - a **HINT** may be substituted by the policy winner; the substitution and its reason are
    carried on the spec in `substitution` (and printed by `agctl handle start`), so nothing is
    silently corrected. A hint that is undeclared or ineligible with no placeable fallback
    refuses naming both obstacles.
- **Harness is a placement decision, not part of identity:** chosen by
  `HARNESS_PREFERENCE = ("pi", "claude", "codex")` from `route.harnesses`, and checked against
  `account.harness`; a route declaring none of the placement harnesses or a mismatched account
  harness refuses.
- **`Credential` is a reference only (`agctl-credential-reference/1`):** account label, harness,
  provider, and the declared locator fields `home` (`auth_home`), `key_var`, `env_file`,
  `credential_file` — **never credential material**. The adapter receives this data; it never
  derives a credential home from a naming convention.
- **`config_revision`:** a content hash (sha256 over the sorted route and account facts plus the
  policy, first 16 hex chars) — never an env value.
- **`LaunchSpec` fields:** `operation, topic, role, session_kind, harness, provider, account,
  model, effort, credential, state_root, conversation, pane, config_revision, route,
  selection_source, substitution`; `tuple()` returns `(route, provider, account, model, effort)`.

### 14.2 The durable handle store (`agctl.controller.handles`)

One JSON record per handle at `<CONTROLLER_HOME>/handles/<id>.json` (same directory-and-atomic-write
pattern as the run/job registries):

- **Schema:** `schema = "agctl-handle/1"`, `protocol_version = 1`, `id`, `status`
  (`starting | running | exited | lost`), `spec` (the `LaunchSpec.as_dict()`), `pid`, `pane`,
  `conversation`, `run`, `runs_dir`, `driver`, `python`, `pi_bin`, `journal`, `created`, `updated`.
- **Refusals:** a plain-name id only (no path), a corrupt or wrong-schema record, an id whose
  content disagrees with its file name, and a record created on another `protocol_version` (a
  handle stays tied to its creating protocol) are refused by name, never guessed.
- **Writes** are atomic (mkstemp + `os.replace`) under a per-record `flock` (`<id>.json.lock`);
  `create` refuses an existing id (two handles never share one); `list()` is read-only, newest
  `updated` first, and an unreadable record appears as a `status = "unreadable"` row instead of
  vanishing.
- **`start`** takes the already-built `spec` (it never builds one itself), obtains the child's
  environment DATA from the adapter (secret values never enter argv or the record), spawns the
  driver detached, and writes the record.
- **`steer`** sends the note through the driver's `send --action steer` and returns a **positive
  delivery receipt** (`agctl-handle-receipt/1`): `delivered = true` **only** when the driver's
  journal (`<run>.control.journal`) carries a `phase = "delivered"`, `ok = true` line for that
  command id within `wait`. An accepted-but-unconfirmed steer is returned `delivered: false` with
  its reason; `agctl handle steer` exits 2 in that case.
- **`state`** merges the durable record with the driver's live answer (`agctl-handle-state/1`); a
  dead or refusing driver reads `lost` with its detail, never a guessed status; an `exited` record
  stays `exited`.
- **`exit_handle`** sends the adapter's exit action (`abort` for Pi) and marks the record `exited`
  when the driver accepted it, `lost` otherwise (`agctl handle stop` exits 2 unless `exited`).
- **Reconnect:** a second process reads the record alone and queries the same driver (the driver
  path, runs dir and journal are in the record), so state/steer/stop need no in-memory handle.

### 14.3 Adapter boundary and capability table (`agctl.harnesses`)

Each adapter declares `Adapter(name, capabilities, supported, reason)` with the closed capability
names `launch, steer, state, abort, resume, readiness, compact`. `require(capability)` refuses an
unsupported harness, an undeclared capability name, or a capability the adapter does not offer,
naming the ask and the obstacle.

| adapter | launch | steer | state | abort | resume | readiness | compact | supported |
|---|---|---|---|---|---|---|---|---|
| `pi` (`harnesses/pi.py`) | yes | yes | yes | yes | yes | yes | yes | **yes** — over `scripts/controller/pi-rpc-driver.py` |
| `claude` (`harnesses/claude.py`) | no | no | no | no | no | no | no | no — capability-only; `claude-window.sh` remains the launch owner |
| `codex` (`harnesses/codex.py`) | no | no | no | no | no | no | no | no — capability-only, no qualified placement transport yet |
| `opencode` (`harnesses/__init__.py`) | no | no | no | no | no | no | no | no — no qualified controller transport |

The table above is the capability declaration for **placement** only. Separately, from review
step 5, `harnesses.claude` and `harnesses.pi` each own a native compaction OPERATION
(`compact_argv`, `compact_preflight`, `compact_confirmed`, `COMPACT_HELPER`) reached through
`harnesses.compact_adapter(harness)`; the `compact` column in the table is unchanged (Claude is
still `supported=false` as a placement adapter), and any other harness goes through
`get(h).require("compact")` and refuses with its named obstacle (Codex: no qualified native
compaction). See §15.3 for the operation and §15.4 for the refusal matrix.

`get(name)` refuses an unknown harness naming the declared ones. The Pi adapter translates the
spec to native argv and DATA: `provider_token` (a subscription account's declared `home` keeps the
provider id; a key account spells `<provider>_<last key_var component, lowercased>`),
`environment` (`PI_CODING_AGENT_DIR` from `Credential.home`, or the resolved `key_var` — the value
never enters argv or the record), `child_argv` (`pi --mode rpc --provider --model --thinking`,
so effort reaches the child), `driver_argv`, `send_argv`, `readiness`, `resume_argv` (same child
argv bound to the conversation id) and `exit_action` (`abort`).

### 14.4 CLI surface (`agctl handle`)

`agctl handle list` (read-only), `agctl handle start` (mutating: resolve via
`build_launch_spec`, then start through the Pi adapter), `agctl handle steer --id --text` (exit 2
unless the journal confirms delivery), `agctl handle state --id` (record + live), `agctl handle
stop --id` (exit action; exit 2 unless the record became `exited`). Every refusal is exit 2 naming
its reason. The driver path defaults to `scripts/controller/pi-rpc-driver.py` under the discovered
repository root (`--driver` overrides it). Worked examples: `agctl/docs/CONSUMERS.md` §11.

### 14.5 What remains (explicitly not in this change)

- **Other adapters:** Claude Code and Codex are declared capability-only; OpenCode is unsupported
  for controller placement. No Claude/Codex placement driver yet. The shell controller launchers
  are owner-owned beside them: `claude-window.sh` (claude) and `codex-window.sh` (codex,
  CTL-236); an agctl placement adapter for either does not change those launch paths.
- **`start` is a detached driver process** with `pane` recorded as data; creating or reusing a real
  tmux pane/window is not yet performed by `agctl handle start`.
- **Caller migration:** `route-resolve.sh` callers move to `build_launch_spec` in a separate
  follow-up (agent H); the shell wrappers stay the launchers until then.
- **Deploy ownership:** the cmru verb / deploy ownership (CTL-158) and the host flip are outside
  this package; `scripts/controller/**` stays owned by rollback until the cutover agreement.

### 14.6 Read side: transcripts, read geometry, sessions (AGC-84 slices R2/R3)

Three shared Python modules/entry points replace per-script transcript lookup and shell-side
read geometry; the shell readers keep their bodies as fallbacks.

- **Transcript stores (`agctl.controller.transcripts`, `agctl/src/agctl/controller/transcripts.py`).**
  `Store(kind, root, source)` with kinds `claude-code`, `pi`, `codex`. `default_stores(home, env)`
  gives `~/.claude/projects`, `~/.pi/agent/sessions` (`PI_CTL_SESSION_DIR` overrides), and
  `~/.codex/sessions`; `alternate_stores(home, env)` reads the account registry's `accounts.toml`
  `auth_home` directories (credential-free: only the registry path and each `auth_home` are used;
  a missing/malformed registry contributes nothing) and **probes each home's layout** — `projects/`
  is Claude Code; a `sessions/` directory's files decide `rollout-*` or a 4-digit year directory
  as Codex, flat `*.jsonl` or `--<cwd>--` as Pi — because the registry's `harness` field is the
  provider registry, not the transcript writer (`codex:github2` declares `harness="pi"` yet holds
  Codex `rollout-*` files). The declared harness is only the fallback for an empty `sessions/`
  directory. `all_stores` is defaults followed by alternates deduplicated by resolved root.
  `find(session_id, stores, harness="")` searches `store_hits`, takes the **newest hit by mtime**
  within one store, and **refuses ambiguity**: the same id matching transcripts in more than one
  store raises `Refusal` naming every store unless `harness` (e.g. the session's `binding.json`)
  selects one; zero matches also refuses naming the searched roots. `session_id_from_name` and
  `pi_uuid` are the filename-id rules (a pi filename's tail after the last underscore must be a
  36-char four-dash uuid; namespaced pi ids keep their plain suffix). `ctl-resume-prose.py`
  delegates resolution to `transcripts.find` (keeping its store seams and `DEFAULTS`).
- **Read geometry helper (`scripts/controller/ctl-read-geometry.py`; `agctl.controller.persistence`).**
  `persistence.state_base(state_dir, role, honour_exports=False)` is the STATE-base predicate:
  write side is `role_base`; `honour_exports=True` ports the reader's `CTL_SESSION_DIR` /
  `RESUME_SESSION_DIR` arms (honoured only when the directory holds `STATE.md` AND is one of the
  role's registered `sessions/index.tsv` rows — ownership by registration, never a `topic` marker),
  then the first registered row holding `STATE.md`, then `<root>/<role>`. `handoff_base(...,
  honour_exports=True)` is the parallel HANDOFF predicate (`RESUME_HANDOFF_DIR` existence-gated,
  exports ownership-gated, first row with `HANDOFF.md`). `ctl-read-geometry.py` is the
  stdlib-only entry point loading `persistence.py` by path: `state-dir <role> <state>`,
  `handoff <role> <state>`, and `derive-topic <state>` print one path line (exit 0) or exit 2.
  `derive-topic` follows the no-argument `resume-read.sh` order: carriers (`AGCTL_TOPIC`,
  `CTX_TOPIC`, `PI_CTL_NAME` with `vbpub-` alias), then `resolve_session` with
  `CTL_SESSION_ID`/`CLAUDE_CODE_SESSION_ID` (binding → index row → `topic` marker, `main` alias;
  **`conflict` evidence exits 2 — never guessed**; `absent` → empty), then a cwd inside a topic
  directory holding a readable regular `STATE.md`. `resume-read.sh` calls it where present and
  falls back byte-identically to its bash bodies when the helper is absent (a deployed `flat/`
  copy) or exits nonzero; legacy `role` markers and `CTX_ROLE` are ignored. AGC-87 (ordinary-topic
  semantics for `main`) remains separate.
- **Sessions read half (`agctl.sessions`).** `discover(root=None, *, home=None, accounts=False)`
  keeps the flat + `--<cwd>--` project stores of `~/.pi/agent/sessions` and reuses
  `transcripts.session_id_from_name` (the old `_session_id_from_name` name stays an alias). With
  `accounts=True` (and no explicit `root`) it also lists the registry's **pi** transcript stores
  (alternate stores of other kinds are skipped; the layout probe classifies them), reported with
  the same flat/project labels. `agctl sessions --accounts` is the CLI option.

## 15. Prompt templates and compaction execution (review step 5, 2026-12-28)

The shared lifecycle gains two modules from review step 5: `agctl.controller.templates` (prompt
blocks packaged with provenance and composed by role/workflow) and `agctl.controller.compaction`
(one compaction operation id across validated spec, receipt, native request, completion and
delivery). No `agctl` CLI verb exposes them yet. The Step 7A wiring moved the `h-*-job.sh`
wrappers' rule paragraphs and yield block onto `templates` through `scripts/controller/ctl-templates.py`
(§15.5); the Step 7B wiring made `ctl compact`'s main flow execute through
`agctl.controller.compaction.compact()` (default executor `compaction`; rollback
`AGCTL_COMPACT_EXECUTOR=legacy`), and the flat originals stay as the fallback.

### 15.1 Packaged prompt blocks (`agctl.controller.templates`)

**Blocks.** Thirteen versioned Markdown blocks live under `agctl/src/agctl/templates/blocks/`
(`rules`, `brief-template`, `implementer-prompt-rules`, `review-prompt-rules`,
`series-review-prompt-rules`, `implementer-yield-block`, `implementer-run-and-selfcheck-block`,
`implementer-successor-block`, `backlog-burn-generic`, `continue-empty-completion`,
`finisher-generic`, `finisher-audit`, `sonnet-continuation-preamble`). Each carries three
provenance header lines — `<!-- block: NAME -->`,
`<!-- source: scripts/controller/<file> -->`, `<!-- block-version: 1 -->` — and its body is
byte-identical to the `scripts/controller/` original they were packaged from (the originals
are untouched). The DELIVERED text is the body with those three lines removed; a missing or
mismatched header refuses by name. `agctl/pyproject.toml` package-data ships `templates/blocks/*`.

**Composition.** `block(name)` loads one block (validating its provenance). `render_block(name,
values)` fills every `@NAME@` placeholder from `values` and refuses an unsupplied one by name.
`compose(role, workflow, *, include_yield=False, values=None)` selects the ordered blocks from a
closed role/workflow table: `implement` -> implementer/`implementer-prompt-rules`, `review` ->
reviewer/`review-prompt-rules`, `series-review` -> series-reviewer/`series-review-prompt-rules`,
`controller-brief` -> controller/(`rules`, `brief-template`). A role/workflow pair outside the
table refuses naming the expected role; the yield block is appended ONLY for the implement
workflow, and requesting it without the placeholder values it renders refuses (an implementer
prompt that omitted the thresholds would state none). `compose_prompt(role, workflow, brief, ...)`
returns the brief unmodified, one newline, then the composed rule text — the wrappers' own
`printf '%s\n%s' brief rules` construction byte for byte.

**Provenance and self-review.** `Composition` carries `role`, `workflow`, `blocks` (each a
`Block` with `name`, `version`, `source`, `body`), a `self_review` flag (True when a composed
block carries the internal self-review marker) and the prompt. `provenance()` returns one
`{block, version, source}` row per block; `text()` is the rule blocks joined by one newline;
`delivered()` is the full prompt when one was composed, else `text()`.

**Builders for later consumers.** `next_action(action)` returns one `NEXT ACTION: <text>` line
(refusing an empty action). `growth_note(current_tokens, *, soft_tokens, hard_tokens)` returns
the context growth note for a fill and its thresholds (validating positive integers and soft <=
hard as the wrappers do). `bounded_orientation(role, first_action, read_first, *, limit_bytes)`
builds a byte-bounded `ROLE` / `NEXT ACTION` / `READ FIRST` orientation, truncating only at a
line boundary with a marker naming the limit (and a positive `limit_bytes`). The Step 7 wiring
uses these instead of assembling prose on its own; `agctl/controller/orientation.py` already
renders its NEXT ACTION line through `next_action`.

### 15.2 One operation id (`agctl.controller.compaction`)

`compaction.compact(ctl, state_dir, payload, *, operation_id, harness="claude", pane="", role="",
session_id=None, save_only=False, ...)` is ONE compaction operation under ONE operation id:
**validate -> plan -> publish -> native request -> outcome**. `ctl` is the
`scripts/controller/ctl-compact.py` module, loaded by path as one module object per process
(`AGCTL_CTL_COMPACT` overrides the path, else the repository root is discovered); the module
never reimplements the script's `parse_spec`, `check_texts`, `resolve_write_targets`,
`prepend_handover_block`, `append_state_section`, `write_atomic`, `claimed` or its decisions
module. The operation result carries schema `agctl-compact-operation/1`.

- **Validate before write.** `plan(ctl, state_dir, payload, ...)` validates the `=== SECTION ===`
  spec (missing/duplicated/unknown markers, an empty handover, prompt or STATE section, the
  content checks `check_texts` applies, decision ids), resolves role/write targets the way
  `ctl compact` does, checks any decision archive plan, and dry-runs the handover and STATE
  steps (`write=False`) before a byte changes. A refusal here reports `landed_steps == []`.
- **Targets and the write base.** `write_targets(ctl, state_dir, role)` resolves the role's
  write base and file names exactly like the ctl verb (role from `--topic` or derived, the
  handoff base as an override where it differs, a redirected/colliding/escaping target refused
  before anything changes, the base must exist and be writable).
- **Receipts.** The per-session receipt (`agctl-compact-receipt/1`) lives at
  `<write_base>/receipts/<operation_id>.json` and is written atomically (`write_atomic`) under the
  `ctl-compact` claim: BEFORE the first element (`completed: false`, `landed_steps: []`) and
  again after each step lands. Its fields include `schema`, `operation_id`, `role`, `session_id`,
  `started_at`, `guidance_mode` (`bare` when no guidance text, else `typed`), `handover_number`,
  `landed_steps`, `targets`, and then the outcome detail (`state`, `handover`,
  `decisions_archived`, `native`, `completed`, `completed_at`). A save-only operation also writes
  the prepared receipt `agctl-compact-prepared/1` at `<write_base>/compact-prepared/<session>.json`
  (shape of `ctl-compact.py`: `session_id`, `operation_id`, `role`, `prepared_at`,
  `handover_number`, `handover_path`, `state_path`, `prompt_path`), only when a session id is
  known.
- **`landed_steps`.** `STEP_ORDER = (handover, state, decisions_archive, guidance, prompt,
  receipt)`. Every outcome reports exactly which of these landed; a refusal never claims a step
  it did not cause.
- **Idempotent replay.** A receipt with `completed: true` naming the same session and role is
  returned as `replayed: true` with nothing re-applied and `native.kind = "replayed"`. A replay
  also carries `native.launched_pid` from the original receipt's launch (never a new launch). In
  `ctl-compact.py`, a replayed operation reports `"replayed": true` on its reader-facing receipt,
  `launched_at` from the receipt's `completed_at`/`started_at` (never `now_utc()`), and a `next`
  naming the replay; a fresh operation reports `"replayed": false`.
- **Self fold and report facts (Step 7B).** The `--self` fold (`ctl state rotate`, keeping the
  `--keep` selectors) runs AFTER the validate-before-fold `plan()` and BEFORE publication, in
  `ctl-compact.py`; the fold's result (`fold`) and the report facts (`elements`, `read_geometry`,
  `decision_dispositions`, `write_base_source`, `handoff_source`) are attached to the receipt by
  `_report(ctl, ...)`, which reuses the script's own `ctl.file_report` and `geometry_report` so
  the reader-facing numbers are identical to `ctl compact`'s legacy output.

### 15.3 Native execution through the adapters (`agctl.harnesses.compact_adapter`)

`harnesses.compact_adapter(harness)` returns the adapter module that owns native compaction:
`claude` or `pi`. Any other declared harness goes through `get(harness).require("compact")` and
refuses with its named obstacle (`codex`: cannot serve `compact`); an unknown harness refuses
naming the declared ones. `harnesses.run_helper` is the default injectable runner seam (a
synchronous `subprocess.run`; `TimeoutExpired` returns exit `-1`, and an `OSError` is NOT caught
here so the caller tells an unlaunchable helper from one that exited).

- **Claude** (`harnesses/claude.py`, `COMPACT_HELPER = h-claude-compact.sh`): `compact_argv(helper,
  *, pane, guidance, prompt, log)` returns `[helper, pane, guidance, prompt, log]` (an empty
  guidance is the bare compact, AGC-39); `compact_preflight(ctl, pane)` reuses `ctl.preflight`
  (idle-pane; a busy or unknown pane refuses before anything is typed); `compact_confirmed`
  judges a changed session-bound `SessionStart(compact)` JSON receipt — missing or unchanged
  content is no receipt, a changed receipt naming ANOTHER session is flagged `wrong_session`,
  and a JSON object bound to the expected session id confirms.
- **Pi** (`harnesses/pi.py`, `COMPACT_HELPER = pi-compact-resume.sh`): `compact_argv` has the
  same contract as the Claude one; `compact_preflight(ctl, pane, capture=None)` requires a `%N`
  pane whose captured footer reads `NN.N%/NNNk` and is not busy (Pi's busy markers; a fresh
  `0.0%` or unknown `?` footer refuses); `compact_confirmed` reads the helper's own exit status
  first (0 confirms a drop and the sent resume prompt; 9 is the documented unconfirmed
  fallback; 4/8 are unconfirmed), then a supplied fill/threshold pair (a fill not below the
  threshold is an ineffective reset even at exit 0), then the supplied footer percentages and
  thresholds (the percent must have dropped).
- **`native_request(ctl, harness, *, pane, targets, guidance_mode, session_id, root=None,
  capture=None, controller_home=None, runner=run_helper, timeout=3900)`** runs the helper
  synchronously and returns the raw facts (argv, preflight, exit code, stderr, receipt
  before/after for Claude). The helper receives `COMPACT_RESUME_SESSION_ID` and the controller
  home; the pane preflight runs BEFORE the request. No live pane is touched in the module's own
  tests (`runner` and `capture` are the injectable seams), and `judge_native` turns the raw facts
  into `confirmed` or a named failure kind via `adapter.compact_confirmed`.
- **Detached launch (Step 7B, wired).** `compact()` accepts `detached=True` and a `spawn`
  callable; `native_request` then uses `spawn`, defaulting to `agctl.harnesses.spawn_helper`
  (`subprocess.Popen(argv, env=env, stdout=DEVNULL, stderr=DEVNULL, start_new_session=True)`,
  returning the launched pid; `OSError` is not caught in the seam so a launch failure stays
  distinguishable). `judge_native` returns `kind = "launched-detached"` with `launched_pid` and
  `argv` (completion is not observed by the call), and `compact()` records `mode = "detached"`,
  `completed = None` and writes the receipt with the full published prefix, which
  `_check_receipt` treats as a replay if the same operation id is re-invoked. `ctl-compact.py`
  passes its own `_executor_spawn` (same `Popen(start_new_session=True, env=env,
  stdout/stderr=DEVNULL)` shape via the script's `subprocess`, so test shims stay confined to
  that module) as the `spawn` seam; the synchronous `runner` path remains for non-detached use.

### 15.4 Refusal matrix, save-only, and recovery flows

Every refusal is a `CompactionError` (exit 2) with a `kind`; the matrix, each class tested:

| kind | when |
|---|---|
| `invalid-spec` | the spec fails `parse_spec` / `check_texts`, an empty section or bad decision id, or a redirected/colliding/escaping target |
| `stale-plan` | the handover block number is not the next one, or the payload is already applied (`prepend_handover_block(write=False)` refuses) |
| `interrupted-publication` | a receipt records a published prefix without `completed: true`; the refusal names the exact `landed_steps` and what has not landed, or an unreadable/wrong-schema receipt |
| `wrong-session` | a receipt names another session or role; or the changed Claude receipt names another session; or a native receipt is bound to a different session |
| `partial-launch-failure` | no pane given, the helper is missing or could not be launched, the pane preflight refuses, or the helper exited without confirming |
| `ineffective-reset` | the Pi helper exited 0 (or 4/8) but the fill was not measured below the threshold or the footer percent did not drop |
| `unconfirmed-fallback` | the Pi helper's exit 9 sent the resume prompt without a confirmed compaction |

- **Native failure never hides publication.** Publication is complete before the native request;
  a native failure leaves `completed` false/true and the full `landed_steps` in the result and
  receipt. The refusal kinds at the receipt level (`invalid-spec`, `stale-plan`,
  `interrupted-publication`, `wrong-session`) and an unsupported harness refuse BEFORE any write.
- **Save-only.** `save_only=True` publishes and finalises the receipt independently of native
  compaction (no pane, no helper), reporting `native.kind = "save-only"` and writing the
  `agctl-compact-prepared/1` receipt when a session id is known.
- **Recovery (DEC-017).** `recovery_flows(handoff_text, prompt_path)` reports the two flows from
  the newest `## RESUME HERE #N` block's FIRST ACTION and READ FIRST pointers (both the bare
  `FIRST ACTION: ...` / `READ FIRST: ...` lines and the divider style's `## FIRST ACTION` /
  `## READ FIRST` headings are read): `fresh-session` (a new session runs `resume-read.sh <role>`,
  which serves those pointers) and `reopen-pane` (the compacted pane is reopened and the resume
  prompt file is pasted). A block with neither label reports `pointers_ready: false` rather than
  inventing pointers.
- **DEC-018** (declared order and whole-section STATE rotation) is delegated to the reused
  `append_state_section` in `ctl-compact.py`; the module adds no second rule.

### 15.5 What remains (explicitly not in this change)

- **Not exposed yet:** no `agctl` CLI verb calls `templates` or `compaction`, and
  `controller/__init__.py` does not export them. No `agctl` verb wraps `ctl compact` either.
- **Wiring (Step 7A, done 2026-12-28):** `h-claude-job.sh`, `h-codex-job.sh` and `h-pi-job.sh`
  compose the role rule paragraph and the implemented E-021 yield block through
  `scripts/controller/ctl-templates.py`, which calls `templates.compose(role, workflow).text()`
  and `templates.render_block(YIELD_BLOCK, values)` and prints the delivered text. The shell side
  is `lib.sh`'s `controller_rules_text` / `controller_yield_block_text`: they use the helper when
  it and `agctl/src` are beside the kit (`AGCTL_SRC` overrides a copied kit), and fall back
  unchanged to the flat `scripts/controller/*.md` files otherwise. **The flat files are kept on
  disk as the no-agctl fallback and rollback** (a deployed flat `bin/` tree has no `agctl/src`
  beside it); they are not yet retired. `h-claude-job.sh` still renders the Codex trailer example
  to the Claude trailer AFTER composition, exactly as before. The native helpers
  `compact-resume.sh` (a symlink to `h-claude-compact.sh`) and `pi-compact-resume.sh` are the
  two `compaction.py` wraps.
- **Compaction executor (Step 7B, done 2026-12-28):** `ctl-compact.py`'s main flow (`compact()`)
  now dispatches through `compact_executor()`: env gate `AGCTL_COMPACT_EXECUTOR`, default
  `compaction` (the shared `agctl.controller.compaction.compact()` operation), rollback
  `legacy` (`_compact_legacy`, the former inline flow), any other value refuses exit 2. The
  shared module is imported from `agctl/src` beside the kit; without it the script falls back to
  the legacy flow. `plan()` validates the spec/targets/receipt BEFORE any fold or write; the
  `--self` fold (`ctl state rotate` with `--keep`) still runs before publication; `--no-resume`
  stays save-only (no pane, no helper, prepared receipt `agctl-compact-prepared/1`); the
  operation id is `--operation-id` else `random-hex-<session>-<digest>` where `<digest>` is the
  first 12 hex chars of SHA-256 over the canonical payload text (`=== HANDOVER ===` /
  `=== GUIDANCE ===` / `=== PROMPT ===` / `=== STATE ===`, plus any `=== DECISIONS ===`, each body
  `rstrip("\n")`-normalized) — the SAME derivation the legacy flow uses, computed after the payload
  is known. The id is PER BOUNDARY, not per session (Step 7E): a retry of the same payload in one
  session replays; the next block (different payload) gets a fresh id and runs (the former
  per-session id silently replayed the first run's receipt for every later compaction). The
  detached helper is launched through `_executor_spawn`
  (`Popen(start_new_session=True, env=env, stdout/stderr=DEVNULL)`) and reported as
  `native.kind = "launched-detached"` with `launched_pid`/`argv`; the reader-facing receipt is
  rebuilt as `agctl-compact/1` from the operation result, carrying an `operation` block
  (`agctl-compact-operation/1`). The `Pi` controller's `--cwd` harness selection is not wired
  here (`ctl-compact.py` remains Claude preflight/helper; `compaction` supports `harness=pi`).
  Rollback keeps `AGCTL_COMPACT_EXECUTOR=legacy`.
- **Docs:** `docs/design/agctl/DESIGN.md` §15 (this section) and `agctl/README.md` "Prompt
  templates and compaction execution (DESIGN §15)" are the user-facing surface for this step;
  `agctl/docs/CONSUMERS.md` was not changed.

## 16. Limit-aware route picking (CTL-238, 2026-12-28)

The launchers used to ship static account/model/effort defaults (`.env.controller`), so an
account that hit a 402 or had an exhausted window kept being chosen until the operator passed
`--account opendesign:github2` by hand. CTL-238 joins the existing selector, the existing
allowance readers, and the launchers: a **deterministic, probe-free picker** (`scripts/controller/ctl-pick.py`,
`ctl pick`) ranks the candidates a role's selection policy declares by their allowance class and
the soonest usable reset, and the fresh job/review/controller launches consult it unless the
caller named a route key.

### 16.1 Selection policy defaults (`selection.defaults.toml`)

`agctl/src/agctl/selection.defaults.toml` is the shipped `[[selection]]` policy set a fresh
install runs on when `agctl.toml` declares no `[[selection]]` (`schema_version = 1`). It is read
through the ONE resolver (`config.resolve("selection.toml")`): live `~/.config/agctl/selection.toml`
> legacy `$CONTROLLER_HOME/selection.toml` (WARN) > the shipped default (WARN, naming the file).
The warning is HELD on the loaded `Config` and emitted only by `config.selection_policies(config)`,
so verbs that do not select stay silent; a user `agctl.toml` carrying any `[[selection]]`
replaces the shipped defaults entirely. Unknown top keys, a missing `schema_version`, a duplicate
role and an empty routes list refuse at load (exit 2).

The shipped roles are the placement roles `agctl/controller/lifecycle.py`'s `ROLES` declare, and
their shipped routes (ids from `routes.defaults.toml`, which gained `od-eco-github2` and
`impl-volker-luna` in slice 1):

| policy role | shipped routes | meaning |
|---|---|---|
| `controller` | `od-eco`, `od-eco-github2` | the two Open Design accounts of the eco route |
| `implementer` | `impl-github2-luna`, `impl-volker-luna` | the luna subscription accounts (github2 full catalog, volker free plan) |
| `reviewer` | `review-sol` | the independent second-opinion route |
| `series-reviewer` | `review-sol` | same route, separate policy role |

`routes.defaults.toml` `review-sol` states `gpt-6.2-sol`/`medium`, and since the 2026-12-29
operator alignment `.env.controller` carries the SAME pair (`CODEX_MODEL_SOL=gpt-6.2-sol`,
`CODEX_REVIEW_EFFORT=medium`). The operator ruling: OpenAI models scale with effort, but cost
rises with it, so effort follows task complexity — `medium` is the baseline and `xhigh` is a
per-launch special-case override (`CODEX_EFFORT` / `CODEX_REVIEW_EFFORT` caller env or the
picker `--effort`). The picker applies the policy's pair for the launch it picks; the codex job
wrapper prints a divergence line only when the picked pair actually differs from the configured
default (see `h-codex-job.sh`).

### 16.2 The `ctl pick` contract (`scripts/controller/ctl-pick.py`)

`ctl pick --role <role>` (dispatched by `scripts/controller/ctl`'s `pick` verb) is the ONE
deterministic, probe-free picker. It reads and ranks; it never starts a pane, writes a file,
launches anything or generates a token — it never calls `ctl-limits.sh --probe`.

```
ctl pick [--role controller|implementer|reviewer|series-reviewer]
         [--account A] [--model M] [--effort E] [--hint H] [--harness H] [--route R]
         [--json] [--now EPOCH]
```

- **Role:** `--role` is one of `lifecycle.ROLES`; an unknown role refuses (exit 2). Unset, the
  role is `AGENT_ROLE` (`review` maps to `reviewer`) and an unset `AGENT_ROLE` means `controller`;
  an `AGENT_ROLE` that is not a placement role refuses (never guessed).
- **Observations (non-generating):** `AGCTL_LIMITS_JSON` is the test seam: when set, it IS the
  observation set (no RPC, no shell reader). It accepts either an `agctl-limits/1` document
  (`observations`) or a `ctl-limits.sh --json` document (`routes`, joined through
  `limits_shell`). When unset, the picker merges the live `agctl limits` read-only Codex RPC
  with the document produced by `ctl-limits.sh --json` (the shell reader is
  `CTL_PICK_LIMITS_SHELL` when set, and is bounded to 15 s; it never probes). Open Design local
  block/window state is a hint, never a percentage. Hints are NOT yet used by the selector
  ranking — a documented limit, not a silent behaviour.
- **Ranking:** `selection.select` ranks inside the suitability class (effort floor, credential
  ready, capability check, earliest usable reset — a reset in the past is usable now; an
  exhausted window with a near reset is no winner). An `unknown` allowance stays eligible and is
  LABELLED. Tie-break is the route id, so dict order never decides.
- **Overrides:** explicit `--route`/`--hint` go to `selection.select`; `--account`, `--model`,
  `--effort` and `--harness` are overrides honoured as given and stated in `reason`, never
  silently substituted (an unknown account label is labelled, not refused, so a launcher can
  still act on it). `source` is `override` when any explicit tuple flag is set, `hint` for a
  hint, else the selector's own `policy`.
- **Output:** `--json` prints only the JSON object (`role, route, harness, provider, account,
  model, effort, source, reason, candidates`). Without `--json`, one receipt line
  `receipt: pick role=… route=… account=… model=… effort=… source=… reason=…` plus the candidate
  table. Launchers always pass `--json` and print their own receipt line on stderr.
- **Exit codes:** `0` a choice was made; `2` usage, an unreadable/invalid injected limits
  document, or NO eligible route and no override. Exit 2 is the fallback contract: the caller
  keeps its static default.
- The picker reads `<repo>/agctl/src` (the code beside it), never a venv-installed copy.

### 16.3 The document join: `agctl limits --from-shell <file>`

`ctl-limits.sh --json` and `agctl limits --json` answer the same question in two shapes. The
shell reader reports four Codex routes keyed by `codex_home` with `five_hour`/`weekly` windows;
the selector consumes `Observation`/`Hint` records keyed by the account registry's
`prefix:account` label. `agctl/src/agctl/limits_shell.py` (`agctl limits --from-shell <file>`,
`--json`) is the ONE pure join between them: it starts no process (never `--probe`), takes the
shell's JSON object as input and emits an `agctl-limits/1` document (`observations` + `hints`),
readable directly by `agctl select --limits-json`.

- **Attribution is by HOME, not by route name.** A shell row's `codex_home` is matched against
  the account registry's `auth_home` (expanded and compared equal). A row whose home matches no
  declared account is reported in `unmapped`, never guessed at and never dropped.
- **One home, several labels.** When several accounts declare the same home, the observation is
  emitted under every label the home declares, with the same facts (picking one would leave the
  other looking `unknown`, an eligible class that could silently win).
- **A renewed window is carried honestly.** `resets_at_epoch` is absolute even when the window
  has renewed; then `used_percent` describes the previous window and is emitted as `None`
  (`unknown`), keeping the future reset epoch as the window's own fact.
- **The observation time is the document's own `generated_at`**, parsed to an epoch, never "now".
- **Hints stay hints.** `blocked_until_epoch` becomes a `Hint` only when it is in the future at
  `generated_at`.

### 16.4 Job/review wiring and the fallback rule

The shared seam is `scripts/controller/lib.sh` `controller_pick_query <role> <mode> <explicit>`
(plus `controller_pick_field` and `controller_pick_receipt`):

- It reads `CTL_PICK` (`.env.controller`, shipped `on`; anything but `on|off` refuses the launch,
  exit 2).
- It returns 1 **silently** for a deliberate skip: `CTL_PICK=off`, a non-`new` mode (a resume), or
  `explicit=1` (the caller named a route key). It returns 1 with **ONE explanation line** on
  stderr when the picker was consulted and refused (`ctl-pick: the picker refused for role …;
  keeping the configured static default`). It prints the picker's JSON and returns 0 when the
  picker answered.
- The wrappers decide caller-explicitness with `agent_role_origin <KEY>` (lib.sh: returns
  `caller` for a key the calling process exported, `default` for `.env.controller`, `host` for a
  host file, `unset` otherwise). A host-file value is a default for launches that name none, so
  it yields to the picker; only caller-origin values skip the pick.
- **Fallback rule:** the picker is optional. A refusal, an absent or malformed picker, a resume,
  `CTL_PICK=off` or a caller-named key always leaves the wrapper's configured static default in
  place; a picked tuple applies to THIS launch only (assigned to the wrapper's own variables,
  never written to config) and prints one `receipt: pick …` line on stderr.
- **Review wrappers skip automatically:** `h-codex-review.sh` exports `CODEX_ROUTE`,
  `CODEX_MODEL`, `CODEX_EFFORT`, `CODEX_HOME_OVERRIDE`, and `h-pi-review.sh` passes
  `PI_ROUTE="$review_route"`; those are caller-origin to the child wrapper, so the picker is
  never consulted and the review account choice stays explicit. A direct job launch with
  `PI_RUN_MODE=review` still picks, with role `reviewer`.

Per-wrapper mapping (`mode=new` and no caller-key origin only):

| wrapper | gate | pick role | picked account → wrapper route | notes |
|---|---|---|---|---|
| `h-pi-job.sh` (`pi-impl.sh`) | `CTL_PICK=on && mode==new && PI_ROUTE/PI_MODEL/PI_THINKING origin != caller` | `agent_role_canonical "${requested_role:-$run_mode}"` | `opendesign:<acct>` → `PI_ROUTE=deepseek-pi-<acct>`; `codex:<acct>` → `PI_ROUTE=openai-codex-<acct>` + `PI_COROUTE_MODEL/PI_COROUTE_THINKING` when `$HOME/.pi-codex-<acct>/auth.json` is readable | the picked model/thinking must be non-empty and in the pi thinking whitelist `off|minimal|low|medium|high|xhigh|max`; a subscription route with no seeded pi credential home keeps the static default + one explanation line |
| `h-codex-job.sh` (`codex-impl.sh`) | `CTL_PICK=on && mode==new && CODEX_ROUTE/CODEX_MODEL/CODEX_EFFORT/CODEX_HOME_OVERRIDE origin != caller` | `run_mode` | by route id first: `impl-github2-luna` → `luna` + `$HOME/.codex-github2`; `impl-volker-luna` → `luna` + `$HOME/.codex-volker`; `review-sol` → `sol` + github2 home + picked `CODEX_MODEL`/`CODEX_EFFORT` for this launch + a divergence line only when that pair differs from the configured `CODEX_MODEL_SOL`/`CODEX_REVIEW_EFFORT`; `od-eco` → `deepseek-volker`; `od-eco-github2` → `deepseek-github2` (pinned, never `od_start_kind=auto`). Unknown route ids fall back by account (`opendesign:*`, `codex:*`) | subscription home must be `-s auth.json`; effort must be in `minimal|low|medium|high|xhigh|max`; `--harness` is never passed to `ctl-pick.py` |
| `h-claude-job.sh` | `CTL_PICK=on && -z $resume && ANTHROPIC_MODEL/CLAUDE_OD_ACCOUNT/CLAUDE_JOB_ROUTE/CLAUDE_JOB_EFFORT origin != caller` | `role` | `opendesign:<acct>` → `CLAUDE_OD_ACCOUNT=<acct>`, `ANTHROPIC_MODEL=<picked>`, `claude_launch=(env CLAUDE_OD_ACCOUNT=<acct> claude-od)` unless `CLAUDE_JOB_CLAUDE` is set; `anthropic:*` → model applied, plain `claude`; any other account (the shipped policies give `codex:*`) → static default + one explanation line | no shipped policy admits an anthropic route today, so the shipped default keeps the static default |
| `claude-window.sh` (controller start) | `CTL_PICK=on && mode==start && no explicit --account` | `controller` | `opendesign:*` or `anthropic:*` → `account=<picked>`; anything else → static default + one explanation line | explicit `--model/--effort/--hint/--route` are forwarded/explained; resume never re-picks |
| `pi-ctl-launch.sh` (`--fresh`) | `CTL_PICK=on && fresh==1 && no explicit --provider/--model/--thinking` | `controller` | `opendesign:volker|github2` → `provider=opendesign_volker|opendesign_github2`; anything else → static default + one explanation line | model/effort applied only when valid |

Resume never re-picks: the session keeps the account/model it was launched on. `ctl start`
remains a pure pass-through to the launchers (no pick in the dispatcher), so the
`test-ctl.sh` byte-identity witness holds.
