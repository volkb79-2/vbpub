# Route selection: findings and delivery plan

**Status:** DONE  
**Investigated revision:** `5bbf06cc3eafec69b4f9b0819a358b20bb5f4c8b` on `main`  
**Date:** 2026-12-13

## Executive summary

1. **No duplicate controller work exists.** No route/limit branch exists, no active controller worktree implements allowance-aware selection, and the only `select_route` implementation found is nyxloom's separate dispatch selector.
2. **The adapter half exists, but selection does not.** agctl can load and display provider and route identity tuples, yet no allowance reader, suitability policy, ranker, or selection result is registered in its CLI.
3. **Allowance is partial and uneven.** Codex has recorded `rate_limits` snapshots with reset timestamps; Open Design has only local blocking/fairness state plus provider-stated 402 resets; Pi subscription and Claude plan allowance/reset data are not available from a supported reader.
4. **“Suitable route” is still controller judgment.** Today it is encoded in a manual README table, static launcher defaults, and the controller's route-name choice; there is no deterministic role/task policy or explained selection.
5. **Recommendation:** keep `scripts/controller/**` untouched under the active bash freeze and ownership boundary; build the reader and selector in agctl in the CTL-40 / AGC-6 order, retain explicit route names as pins and audit identities, and add launch mode/transport as a separate eligibility axis because steering differs by how the same harness is launched.

## 1. Scope, evidence, and duplicate-work check

This brief answers five separable questions: what route identities exist, what allowance evidence exists, how task suitability is decided, what steering each harness can actually provide, and where the implementation belongs. It does not implement either half.

### 1.1 Prior art and what it already settles

| Record | What it already says | What remains |
|---|---|---|
| **CTL-39** | Routes are spread across roughly nine consumers; the intended shape is `routes.toml` plus a local overlay read by launchers, `job-check`, the limits reader, and docs; the filed text says “no effort override” (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:1597-1603`). | The broad consolidation is unfiled. The no-effort-override sentence is superseded by rev-5: every route states its own effort, and the controller may override it per run (`docs/design/agctl/DESIGN.md:102-104`). |
| **CTL-40** | Put controller logic in a stdlib Python package on cli-extended; keep bash frozen (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:1605-1609`). It explicitly orders the first ports as `opendesign-accounts` and `ctl-limits` (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:1609`). | The port has not moved that reader into agctl; the current reader remains a bash-embedded Python program (`scripts/controller/ctl-limits.sh:138-568`). |
| **CTL-42** | Limits-reader and Open Design ordering work remain open. The limits reader must consume the planned route registry and run registry and cover Pi routes; Open Design's local `blocked_until` must become an ordering hint, with the provider's 402 as authority (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:1642-1648`). | This covers two necessary inputs to the operator's ask, but not task suitability or a cross-route ranker. |
| **AGC-6** | The phase-1 configuration half landed: strict provider/route loaders, required route effort, capability refusals, credential resolution, and read-only `providers`/`routes` verbs (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:106-115`). Still open are live provider availability, per-model effort introspection, Pi launch/resume, and `agctl limits` (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:117-121`). Phases are design gate, Pi availability/launch, OpenDesign usage reader, Claude adapter, then Codex adapter (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:126`). | The current vectors do not include role/task suitability or an allowance-aware picker. The filed text also still says no further Phase-1 code starts before operator review (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:126`), while the design header records that rev 5 was approved and Phase 1 authorized (`docs/design/agctl/DESIGN.md:3`). Treat the new selection design as requiring a fresh operator review before continuation. |
| **AGC-8** | Pi route readiness and run mode are currently flag decisions a caller can get wrong. The measured harm is that an agent concluded reviewer routes were dead while github2 was ready (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:27-39`). The intended owner is one agctl entry point that probes with `PI_CODING_AGENT_DIR` and owns run-vs-review mode (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:46-61`). | It covers two launch-preflight correctness problems, not allowance, reset ordering, or task suitability. |
| **CTL-120** | The route/account/model surface is split across `start_job` enums, `model-defaults.json`, wrappers, and docs; `start_job` cannot start the Pi subscription routes that `pi-impl.sh` implements; `model-defaults.json` omits those accounts (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:3212-3247`). It sketches the exact resolver shape: role plus constraints, reading effort defaults, entitlement, account state, wrapper routes, `start_job` routes, and recorded limits (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:3249-3258`). | It is a filed problem statement and proposed direction, not an implementation or accepted design. It does not define ranking semantics, selection explanations, steering eligibility, or where the policy schema lives. |

### 1.2 Re-verification of duplicate work

The duplicate-work result is **no duplicate controller implementation**:

- `git branch -a --list '*route*' '*limit*'` returned empty.
- Ref-subject search found only unrelated matches: a CMru P6b “route and evidence corrections” merge and a Debian “resource limits” documentation branch.
- Worktrees containing files matching `route|limit|allowance` contained hostobs resource-limit code, remote-gate test maintenance, the already-landed agctl registry work, or the parked `plat-27-policy` branch. None contained a controller allowance-aware route selector.
- All-history search for `RouteRegistry`, `allowance-aware`, or `routes.toml` found the agctl P01/P02 registry series and the CTL-42 part-one documentation, not a selection implementation.
- The apparently relevant nyxloom `select_route` is a separate product's dispatch selector; it filters by provider health and prior “declined incapable” state, then takes declared order (`nyxloom/src/nyxloom/config.py:1096-1135`). It is not vbpub controller work.

The named worktrees `ctl-remote-gate-workroot-20261118` and `ctlstat-20261109` do not currently exist in this checkout. The active `hostobs-availability` worktree is at `main` itself, and `hostobs-design-debt` contains only a hostobs design-debt proposal.

## 2. What exists today

There are now four relevant representations, with different ownership and completeness:

| Representation | What it contains | What a consumer can learn | Limits |
|---|---|---|---|
| **agctl route registry** | A route is `(id, provider, account, model, effort, harnesses)`; effort is mandatory and is never inherited (`agctl/src/agctl/routes.py:58-73`, `agctl/src/agctl/routes.py:111-163`). | Complete configured identity tuples, provider-scoped account references, and configured harness names. | No role/task suitability, steering, availability, allowance, reset ordering, or selection result. |
| **agctl provider registry** | Provider service facts and accounts with `auth_home`, `key_var`, and optional `env_file` (`agctl/src/agctl/providers.py:57-90`, `agctl/src/agctl/providers.py:66-90`). | Which providers/accounts are configured and where credentials are expected. | No live account state, remaining allowance, model entitlement, or reset facts. |
| **controller `model-defaults.json`** | Empirical model effort defaults and account entitlement/catalog sets; it says effort is model-specific and availability account-specific (`scripts/controller/model-defaults.json:1-5`). It includes Codex accounts and Anthropic/OpenDesign/Pi entries (`scripts/controller/model-defaults.json:27-95`). | A second, currently useful file view of models, accounts, entitlement, and effort defaults. | Its identifying Pi subscription accounts are absent and `codex:github2` entitlement is stale (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:3237-3247`). It is not read by agctl, and its authority overlaps the agctl registry. |
| **README route decision table** | Human-readable “job, route, launcher, provider/account, model, effort, start_job support” (`scripts/controller/README.md:805-821`). | The intended use-case mapping today: large implementation, independent review, cheap implementation, Pi implementation/review, subscription routes. | It is prose, not a selector input; it already records `start_job` gaps (`scripts/controller/README.md:821`). |

### 2.1 The main launchers still own static route arms

`codex-impl.sh` selects one of `luna`, `sol`, `deepseek`, `deepseek-volker`, or `deepseek-github2` through a `case`, with inline `default_model` and `default_effort` (`scripts/controller/codex-impl.sh:254-297`). `pi-impl.sh` separately selects `deepseek-pi`, pinned Open Design accounts, or `openai-codex-volker|github2`, then requires ambient `PI_MODEL` and `PI_THINKING` (`scripts/controller/pi-impl.sh:1256-1299`). The `start_job` tool publishes yet another closed set: `luna`, `sol`, `deepseek-pi`, `deepseek-pi-volker`, `deepseek-pi-github2` (`scripts/controller/pi-ctl/core.mjs:2123-2136`), and its `pi-impl` validation mirrors that list (`scripts/controller/pi-ctl/core.mjs:1290-1304`).

`git grep 'routes.toml' -- scripts/controller/*.sh` returns no matches. The static arms above are therefore the operative reason the launcher cannot answer “is github2 alive?” or “which provider/model is the better fit?”

### 2.2 agctl has only the registry half

The CLI registers `estate`, `providers`, `routes`, `context`, and `job` (`agctl/src/agctl/cli.py:275-389`). `providers` reports registry facts plus a credential-readiness field (`agctl/src/agctl/cli.py:104-140`), and `routes` resolves route identity against the adjacent provider registry (`agctl/src/agctl/cli.py:143-171`). There is no `limits`, `status providers`, route recommendation, or selection verb.

Political readiness is also deliberately narrow: subscription readiness means `auth.json` exists, and key readiness means the credential resolves; neither claims provider availability (`agctl/src/agctl/cli.py:77-101`). AGC-6 says the registry views currently say nothing about model availability (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:117-121`).

The live-registry provisioning is also incomplete in this container: a direct read-only check found `$HOME/controller/routes.toml` and `$HOME/controller/providers.toml` missing, and `agctl` was not on `PATH`. This agrees with the earlier harness documentation that agctl was planned but not installed (`mdt-cockpit/docs/AI-HARNESSES.md:334-338`). The implementation is in-tree, but no live file-backed selection catalogue is currently provisioned.

## 3. Allowance state and reset ordering

### 3.1 What `ctl-limits.sh` actually covers

The reader's header says “four Codex routes” (`scripts/controller/ctl-limits.sh:4-10`). Its accepted and enumerated set is exactly luna, sol/review, deepseek-volker, and deepseek-github2 (`scripts/controller/ctl-limits.sh:20-21`, `scripts/controller/ctl-limits.sh:62-69`, `scripts/controller/ctl-limits.sh:131-136`). Its route/home table is also those four (`scripts/controller/ctl-limits.sh:219-244`).

It does **not** read `routes.toml`; the shell-launcher grep returned no references. It attributes facts through a run's own `<run>.route` and `<run>.thread` files and then searches the configured Codex session home for the matching rollout (`scripts/controller/ctl-limits.sh:7-10`, `scripts/controller/ctl-limits.sh:254-275`, `scripts/controller/ctl-limits.sh:500-515`). This safeguards account attribution when two profiles share a session store.

It also does **not** cover Pi routes: `deepseek-pi*` and `openai-codex-*` do not normalize or appear in its route table (`scripts/controller/ctl-limits.sh:62-69`, `scripts/controller/ctl-limits.sh:219-244`). `--probe` always chooses the Codex implementation or Codex review wrapper (`scripts/controller/ctl-limits.sh:93-128`).

### 3.2 Codex facts and their reliability

For a matching rollout, the reader extracts `rate_limits.primary` and `secondary`, validates 300-minute and 10,080-minute windows, and reports `used_percent`, `resets_at`, credits, and plan (`scripts/controller/ctl-limits.sh:278-292`, `scripts/controller/ctl-limits.sh:373-429`, `scripts/controller/ctl-limits.sh:511-515`). A reset timestamp in the past is explicitly labelled “window renewed: usage since then unknown”, which correctly refuses to carry stale usage into a new window (`scripts/controller/ctl-limits.sh:398-409`).

The reliability caveats matter for ranking:

- It selects the newest matching `.route` by sidecar mtime, then the rollout event sequence; the run age is based on `<run>.done` mtime (`scripts/controller/ctl-limits.sh:254-275`, `scripts/controller/ctl-limits.sh:490-501`). It does not print the observation time of the latest `rate_limits` event, so a “94% used” fact can be old while its run is recent.
- A rollout shared by resumes under different routes can be inherited by the earlier route; README records that limitation (`scripts/controller/README.md:451-455`).
- Report-generation failure is printed but the command deliberately exits 0 (`scripts/controller/ctl-limits.sh:569-574`). Any selector must inspect the `unknown` fields or JSON success, not treat process exit 0 alone as an allowance fact.
- `--probe` is a real one-token generation through a launcher (`scripts/controller/README.md:457-461`). It is not a credential/status check and should not become an automatic selection preflight.

This is still the strongest current remaining-allowance source: it has both a percentage and timestamped reset order for the four Codex routes. It is a **dated observation**, not a continuously current provider fact.

### 3.3 Open Design facts and their reliability

Open Design's local account file is selection state, not a usage source. `opendesign-accounts.py` stores `last_used_epoch`, `blocked_until_epoch`, optional `window_end_epoch`, and thread-account mappings (`scripts/controller/opendesign-accounts.py:16-18`, `scripts/controller/opendesign-accounts.py:49-95`). It can persist a future block from provider 402 text or pi error JSON (`scripts/controller/opendesign-accounts.py:212-292`, `scripts/controller/opendesign-accounts.py:499-520`).

Current automatic selection:

- filters out accounts whose local `blocked_until_epoch` is still in the future (`scripts/controller/opendesign-accounts.py:143-155`);
- optionally prefers the earliest manually recorded `window_end_epoch` (`scripts/controller/opendesign-accounts.py:157-185`);
- otherwise chooses least recently used (`scripts/controller/opendesign-accounts.py:186-189`);
- refuses when both look locally blocked (`scripts/controller/opendesign-accounts.py:149-155`), and resumes on the other account when the recorded one looks blocked (`scripts/controller/opendesign-accounts.py:198-209`).

That refusal is the bug CTL-42 already names: stale local state is being treated as authority (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:1642-1648`).

There is no supported current remaining-quota reader. `window_end_epoch` is manually filled from the dashboard or inferred from an observed reset (`.`) plus whole seven-day windows, and the documentation says the wrapper cannot see remaining quota (`scripts/controller/README.md:574-590`). The design explicitly defers an OpenDesign usage reader to phase 1b and says the local state file is not usage evidence (`docs/design/agctl/DESIGN.md:97`, `docs/design/agctl/DESIGN.md:156`).

**Exact OpenDesign remaining-quota/API endpoint:** UNKNOWN — would need a documented, authenticated, read-only usage-page or endpoint check plus response semantics and observation timestamp.

### 3.4 Pi subscription, Claude, and other providers

For Pi's OpenAI subscription routes, `pi auth check --provider openai-codex --json` proves credential readiness only (`scripts/controller/pi-impl.sh:1382-1395`). Design says this can return `ready` for a model the plan later refuses, so credential readiness must not be presented as model availability (`docs/design/agctl/DESIGN.md:96`). Per-model effort support is intended to come from pi RPC `get_available_thinking_levels`, not from a local map, but that status adapter has not landed (`docs/design/agctl/DESIGN.md:106-110`; `agctl/KNOWN_ISSUES_TODO_BACKLOG.md:117-121`).

For Claude, the harness comparison records lifecycle and live steering but no controller-readable session-limit/reset fact (`mdt-cockpit/docs/AI-HARNESSES.md:285-299`). Nyxloom records `output-format-json` as a per-run usage/cost source (`nyxloom/routes.host.toml:182`), not an account session allowance.

**Claude Code remaining plan allowance and reset source:** UNKNOWN — would need a documented non-generating quota/status surface for the relevant subscription or gateway account.

### 3.5 How “reset first” should be interpreted

Three timestamps currently have different meanings:

| Fact | Meaning | Correct selection use |
|---|---|---|
| Codex `resets_at` | The asserted window resets at that time (`scripts/controller/ctl-limits.sh:399-408`). | With nonzero usable capacity, rank earlier reset first inside an equivalent suitability class; when already exhausted, do not pretend it is usable before the reset. |
| OpenDesign `blocked_until_epoch` | An observed 402 remains blocked until that time (`scripts/controller/opendesign-accounts.py:499-520`). | Penalise/order against it; never refuse solely from an old local value. |
| OpenDesign `window_end_epoch` | The operator-recorded end of expiring allowance (`scripts/controller/README.md:574-590`). | Prefer earlier expiry among acceptable usable accounts. It is a hint unless refreshed from a supported reader. |
| `last_used_epoch` | Local fairness/selection history (`scripts/controller/opendesign-accounts.py:192-195`). | Tie-break or fairness, not availability. |

“Resets first” must not mean “always choose the currently blocked account with the nearest future reset.” That would choose the account unusable now. It means: among routes already suitable and currently plausible, prefer the one whose usable allowance expires first. Existing memory doctrine is stricter still: a route runs until the provider's actual limit, usage reporting is advisory, and no generation probe is a launch preflight (`AGENTS.md:99-100`; `docs/design/agctl/DESIGN.md:95`, `docs/design/agctl/DESIGN.md:98`, `docs/design/agctl/DESIGN.md:114`).

## 4. Task suitability

There is no machine suitability model today. agctl reports route identities and explicitly leaves route policy to the controller (`docs/design/agctl/DESIGN.md:7`, `docs/design/agctl/DESIGN.md:93`). The current suitability signal is the README table: large implementation → luna/xhigh, independent review → sol/xhigh, cheap implementation → OpenDesign at high, Pi implementation/review, and subscription routes (`scripts/controller/README.md:816-821`).

The controller chooses a **route name** in the environment today (`scripts/controller/README.md:169-186`). Route names then persist as `<run>.route` sidecars and provide the key for resume, review-account derivation, limits attribution, and job checks (`scripts/controller/ctl-limits.sh:7-10`; `scripts/controller/pi-review.sh:10-18`; `scripts/controller/job-check.sh:20-29`). They should survive because they are both explicit operator pins and audit identities; they should stop being the only way to express suitability.

The correct model is three layers:

1. **Controller intent / policy:** role (`implement`, `review`, `controller`, `manual`), task class (`mechanical`, `standard`, `deep`, maybe `diagnostic`), independence requirement, permissible provider/account, quality floor, cost posture, and required steering/mode.
2. **Eligibility:** the chosen harness/provider pair is implemented, the model and effort are legal, credentials are not affirmatively missing, the requested run mode and steering capability exist, and the account is not authoritatively unavailable.
3. **Deterministic rank:** explicit pin first; otherwise accepted task/role policy class, then allowance/reset opportunity within that class, then freshness/readiness, then fairness (`last_used`). No learned “smartness” should be introduced before there is data and an oracle for it.

Task suitability itself is a policy decision, not a provider fact. A route should carry stable facts about itself (identity, harnesses, task/role tags, relative quality/cost class, and launch modes); a controller-owned policy should decide which classes are acceptable for a task. The controller may override route, model, or effort explicitly, with the override and reason recorded in the run.

## 5. Steering is a launch-mode property, not just a harness property

The requested tuple `harness x provider/account x model x effort` is the current identity tuple (`docs/design/agctl/DESIGN.md:7`, `docs/design/agctl/DESIGN.md:73`), but steering adds another operational axis: **run mode / transport**. The same harness can be unsteerable in one invocation and steerable in another.

| Harness / mode | What is possible | Evidence |
|---|---|---|
| Codex `exec` | No live progress sidecar or steering; the wrapper states `codex exec` has no RPC input channel equivalent to pi (`scripts/controller/codex-impl.sh:38-40`). Resume is supported (`scripts/controller/codex-impl.sh:617-636`). | A steering requirement cannot be promised here. |
| Codex interactive TUI in tmux | Readable with `tmux capture-pane` and steerable with buffer/paste/Enter; the helper explicitly exists because `codex exec` cannot be steered afterwards (`scripts/controller/codex-tmux.sh:10-15`). | A manual/interactive launch mode can satisfy steering, but it is not the same detached `codex exec` run contract. |
| Pi print mode | `pi -p --mode json` runs and exits; nothing can reach it while it runs (`scripts/controller/pi-impl.sh:98-103`). | No live steering. |
| Pi RPC mode | `PI_TRANSPORT=rpc` owns the pi child and accepts `state`, `steer`, `abort`, and `compact` command files (`scripts/controller/pi-impl.sh:104-120`); the driver implements those operations (`scripts/controller/pi-rpc-driver.py:1-57`, `scripts/controller/pi-rpc-driver.py:594-657`). | Fully steerable controller/implementer mode when the adapter uses RPC. |
| Pi sub-controller in tmux | tmux pane plus pi-ctl inbox messaging provides an interactive controller channel (`scripts/controller/pi-ctl-launch.sh:161-191`; `scripts/controller/README.md:1239-1244`). | Steering of a controller session, distinct from a headless implementer job. |
| Claude Code | Interactive session is steerable via tmux send-keys in the measured harness comparison (`mdt-cockpit/docs/AI-HARNESSES.md:285-299`). The repository keeps Claude sessions resumable rather than one-shot (`AGENTS.md:113-123`). | Tmux/interactive steering is possible; the exact non-tmux headless steering channel for this controller needs an adapter check. **UNKNOWN** for a headless current-launch path. |
| Manual | Operator is the channel. | No automation promised. |

Consequences:

- A selector must not store one global `steering=true` bit on a harness. It needs eligible `launch_mode` values such as `codex-exec`, `codex-tui-tmux`, `pi-print`, `pi-rpc`, `claude-headless`, `claude-interactive-tmux`.
- The same route can have one model/effort tuple with multiple launch profiles. The selected run record should capture both the identity tuple and the launch profile.
- A `steerable=true` task constraint should remove `codex-exec`, Pi print, and any unverified Claude headless mode from eligibility. It may offer `codex-tui-tmux` as a distinct fallback requiring operator/controller interaction.
- tmux remains optional, not a universal wrapper. It is a real steering capability for interactive Codex/Claude/Pi, while Pi RPC offers programmatic steering without tmux.

## 6. Relationship to nyxloom's route matrix

nyxloom already has a different, more mature dispatch matrix. It models task tiers (`[tiers.implement-1]`, `[tiers.implement-2]`, `[tiers.review-3]`) separate from swappable model-named routes (`nyxloom/routes.host.toml:7-14`, `nyxloom/routes.host.toml:75-85`). Routes carry not only CLI/model/effort but probes, resume argv, usage sources, prompt hints, trust, and secret allowlists (`nyxloom/routes.host.toml:110-165`, `nyxloom/routes.host.toml:174-210`). Its selector currently filters provider health and declined-incapable routes and picks declared order; expected cost and confidence are deliberately `None` because the needed catalog and price data are not production inputs (`nyxloom/src/nyxloom/config.py:1040-1093`, `nyxloom/src/nyxloom/config.py:1096-1135`).

**Recommendation:** keep the nyxloom file/schema and implementation separate. It is reusable as a design precedent for task tiers, explicit candidate ordering, health filtering, and explained exclusions, but not as the controller's registry:

- its schema is consumer-specific: daemon argv templates, sandbox, containment trust, secret allowlists, and usage parsers (`nyxloom/routes.host.toml:18-40`, `nyxloom/routes.host.toml:142-165`);
- its identity and migration model differ: handoffs name a tier and the tick resolves the route (`nyxloom/docs/SPEC.md:37-38`, `nyxloom/docs/routing-model-redesign.md:156-179`);
- agctl already has a strict controller-specific schema with required per-route effort and harness/dialect capability checks (`agctl/src/agctl/routes.py:1-31`, `agctl/src/agctl/capability.py:1-20`).

Sharing the file would couple two products' rollback histories and containment semantics. Reuse the concepts, not the code or schema.

## 7. Gap table

| Operator requirement | What exists today | What is missing | Filed coverage | Coverage verdict |
|---|---|---|---|---|
| One catalogue of harness/provider/account/model/effort | agctl route and provider registries (`agctl/src/agctl/routes.py:58-73`; `agctl/src/agctl/providers.py:66-90`); empirical `model-defaults.json` (`scripts/controller/model-defaults.json:1-95`); static wrapper arms (`scripts/controller/codex-impl.sh:254-297`; `scripts/controller/pi-impl.sh:1256-1299`) | One live source consumed by all launchers; identifiable Pi subscription accounts; stale entitlement repair; no overlap between agctl and `model-defaults.json` | CTL-39, CTL-40, CTL-120, AGC-6 | **Partial:** registry exists, consumer cutover does not. |
| Actual model availability and effort support | Closed effort vocabulary and Pi-only capability table (`agctl/src/agctl/capability.py:29-38`, `:82-90`); measured defaults in `model-defaults.json` (`scripts/controller/model-defaults.json:4-5`) | Live credential-vs-model distinction and pi per-model effort introspection; Claude/Codex adapters not yet in agctl | AGC-6, AGC-8, CTL-120 | **Partial.** |
| Remaining allowance and reset timestamp | Codex rollout percentages and resets (`scripts/controller/ctl-limits.sh:278-292`, `:373-429`); OpenDesign observed 402 resets and local windows (`scripts/controller/opendesign-accounts.py:212-292`, `scripts/controller/README.md:574-590`) | Unified normalized observation store with source/observation time/staleness; Pi routes in limits; OpenDesign current usage; Claude allowance | CTL-42, AGC-6, CTL-40 | **Partial:** Codex only; no cross-provider ranker. |
| “Use quota that resets first” | OpenDesign optional manual `window_end_epoch` preference (`scripts/controller/opendesign-accounts.py:157-185`); isolated `rate_limits` data in `ctl-limits` | A documented ordering rule across providers and reset kinds; tie-break vs eligibility semantics | CTL-42 covers stale blocking, not the full rule | **Partial/no complete owner.** |
| Treat stale OpenDesign blocking as a hint | Current code hard-filters unavailable local accounts and refuses if both are marked (`scripts/controller/opendesign-accounts.py:143-155`, `:198-209`) | Ordering penalty, staleness/authority rules, and actual-attempt 402 remains authoritative | CTL-42 | **Fully described, not implemented** in the filed item. |
| Controller-chosen task suitability | Manual route table and controller route-name choice (`scripts/controller/README.md:805-821`; `scripts/controller/README.md:169-186`) | Machine role/task classes, policy, eligibility constraints, deterministic ranking and explanation | CTL-120 broadly; AGC-6 explicitly excludes recommendations from its current milestone (`docs/design/agctl/DESIGN.md:93`) | **No filed item fully covers it.** |
| One launch decision from the chosen route | `start_job` can launch a subset (`scripts/controller/pi-ctl/core.mjs:2123-2136`); wrappers implement more routes (`scripts/controller/pi-impl.sh:1262-1295`) | A single resolver/launcher that can start every selected route; model/subscription enum repair | CTL-120, AGC-6 | **Partial.** |
| Steering-aware choice | Pi RPC steering (`scripts/controller/pi-impl.sh:104-120`); Codex tmux steering (`scripts/controller/codex-tmux.sh:10-15`); no steering in Codex exec (`scripts/controller/codex-impl.sh:38-40`) | `launch_mode` capability in the route/availability model and eligibility/ranking | CTL-102 notes missing Codex steering (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:97`); AGC-8 covers mode safety but not selector eligibility | **No filed item fully covers steering-aware selection.** |
| Explanation/audit of why a route was chosen | Run records persist the chosen route and thread/session (`scripts/controller/ctl-limits.sh:7-10`; `scripts/controller/README.md:864-865`) | Selection request, candidate set, exclusions, evidence freshness, rank reason, registry revision, launch profile | None | **No filed item.** |
| Avoid a dead-account hand probe | `--probe` exists and spends one generation (`scripts/controller/README.md:457-461`); credential checks exist but prove only credentials (`agctl/src/agctl/cli.py:77-101`; `scripts/controller/pi-impl.sh:1391-1395`) | Non-generating availability reader plus readiness/allowance observations; fallback policy when facts are unknown | CTL-42, AGC-6, AGC-8 | **Partial.** |

## 8. Recommended design

### 8.1 Ownership split

Keep the layer boundary explicit:

- **agctl owns mechanism:** strict registries, launch-mode capability, read-only observation readers, deterministic eligibility/ranking, JSON/text explanation, and later harness adapters.
- **Controller owns policy values and intent:** role/task class, quality floor, cost/reliability posture, independence constraints, provider/account restrictions, and explicit override. These are configuration, not literals in code.
- **Launchers own execution only:** the existing bash launchers remain execution compatibility shims until an agreed cutover (`docs/design/agctl/DESIGN.md:152`, `docs/design/agctl/DESIGN.md:159`).

This satisfies CTL-40's bash freeze (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:1605-1609`) and AGC-6's “scripts/controller remains rollback-owned” rule (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:123-126`).

### 8.2 Data model

The selector needs three distinct records, none of which should be collapsed into a default:

1. **Candidate route definition** — stable identity: route id, provider/account, model, explicit effort, supported harnesses/dialects, applicable roles/task classes, and a quality/cost/reliability class. Identity fields already exist (`agctl/src/agctl/routes.py:58-73`); suitability and launch modes are additive.
2. **Observation** — dated external/local fact: credential readiness, model entitlement/availability, supported efforts, usage used/remaining if known, reset at, local `blocked_until`, source (rollout, provider 402, auth check, manual window, supported API), observed-at, and freshness. Unknown is a value, not zero and not unavailable.
3. **Selection request/result** — requested role/task/constraints plus the chosen route, launch profile, ordered runners-up, exclusion reasons, policy revision, registry revision, observation ages, and a human-readable reason line.

All dynamic data lives outside the route registry. A countdown is not route configuration; putting it in `routes.toml` would make a mutable cache look like committed policy.

### 8.3 Selection algorithm

Use a deterministic two-stage algorithm, not a free-form model recommendation:

1. **Resolve intent.** An explicit route pin wins, but is still validated and explained. Without a pin, load the controller-owned policy for role/task. Derive any required constraints: review independence, no steering, read-only, provider/account limit, effort floor.
2. **Filter hard impossibilities.** Unknown route, unimplemented harness/dialect, unconfigured credentials, illegal model/effort pair, unavailable required launch mode, or a policy-required incompatibility becomes a typed exclusion. Usage alone is not a hard filter under the no-preflight doctrine (`docs/design/agctl/DESIGN.md:95`, `docs/design/agctl/DESIGN.md:98`, `docs/design/agctl/DESIGN.md:114`).
3. **Group by suitability.** A controller policy maps `(role, task class)` to a quality/cost/reliability class or ordered route tags. A cheap mechanical task cannot be silently won by the strongest route merely because it has a reset first; a deep implementation cannot be silently won by the cheapest route merely because it is available.
4. **Rank inside an equivalent class.** First prefer an explicit controller preference, then:
   - an account with known usable allowance whose `window_end`/`resets_at` is earliest;
   - a reset already passed is a renewed window with unknown usage, not old usage;
   - unknown usage with ready credentials and no authoritative block remains eligible;
   - recent provider 402 `blocked_until` and stale local block are penalties, never permanent facts;
   - `last_used_epoch` breaks ties and avoids hammering one account.
5. **Explain and return; do not launch.** `agctl route select` (name illustrative) returns the launch tuple, launch mode, and evidence. The generation starts only when the controller or a later adapter invokes `run`.
6. **Record the snapshot.** Persist the selected route and launch mode with the exact policy/registry revisions and observation ages. If the actual attempt returns 402/limit, that becomes the authoritative new observation.

When all allowance facts are unknown, the selector must say so. It can still return the policy-best known-ready candidate. It must not invent remaining counts, treat a missing endpoint as zero, or automatically spend a probe to prove a route alive.

### 8.4 Route names and `start_job`

Keep route names for:

- explicit operator/controller pins and backward compatibility (`scripts/controller/README.md:169-186`);
- the `<run>.route` identity used by resume and review derivation (`scripts/controller/pi-review.sh:10-18`);
- limits attribution and job checks (`scripts/controller/ctl-limits.sh:7-10`; `scripts/controller/job-check.sh:20-29`).

Add intent-based selection above them. A selection returns an existing route id plus launch profile; it does not create an untracked anonymous tuple. The current `start_job` gap remains a separate fix: the resolver must not propose a route the tool cannot start (`scripts/controller/pi-ctl/core.mjs:1290-1304`, `scripts/controller/pi-ctl/core.mjs:2123-2136`).

### 8.5 Policy placement

Recommended repository/config split:

- route identity, task/role tags, quality/cost classes, and eligible launch modes belong with the controller route registry;
- controller policy values, such as which classes a role/task may use and which posture wins, belong in controller-owned configuration consumed by agctl;
- per-run controller overrides are explicit inputs and recorded in the selection result.

The exact schema may be a versioned extension of `routes.toml` or one adjacent controller policy table. That is a product decision (question 1 below), but there must be one authority for each fact and no package default substituted for a missing live value.

## 9. Phased plan

The order follows CTL-40 (ports first) and AGC-6 (availability/usage before later harness adapters). Every package changes only the named agctl surfaces. No package in this plan edits `scripts/controller/**`; that directory is owned by the rollback/controller session and remains under the CTL-40 freeze (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:1605-1609`; `agctl/KNOWN_ISSUES_TODO_BACKLOG.md:123-126`; `docs/design/agctl/DESIGN.md:152`).

| Package | Delivers | Allowed files | Gate / acceptance |
|---|---|---|---|
| **P0 — selection design gate** | Extend the agctl design and backlog with the selection request/result, launch-mode axis, observation model, reset-ranking rule, and ownership split. No code. | `docs/design/agctl/DESIGN.md`, `agctl/KNOWN_ISSUES_TODO_BACKLOG.md`, `agctl/CHANGES.md`, optionally one design decision record under `.controller-state/agctl/` | Operator review. No Phase-1 continuation until accepted, as AGC-6 states (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:126`). |
| **P1 — port accounts and limits read-only** | Port `opendesign-accounts` state handling and `ctl-limits` evidence into agctl. Normalize Codex run/thread/rollout facts, OpenDesign local block/window facts, and Pi 402 observations. Preserve legacy flat run records. Add a read/view verb; no launch or picker. | `agctl/src/agctl/accounts.py`, `agctl/src/agctl/limits.py`, `agctl/src/agctl/cli.py`, new bounded stream/record helper modules if needed, `agctl/tests/test_accounts.py`, `agctl/tests/test_limits.py`, fixtures, `agctl/README.md`, `agctl/docs/*.md`, `agctl/CHANGES.md` | Registered agctl `tests` lane in tester-unified, 100% line+branch (`agctl/run-gate.toml:1-31`). Oracles: source attribution, unknown-vs-unavailable, reset renewal, stale age, all four Codex routes, Pi route coverage, and local OpenDesign block as a hint. |
| **P2 — registry consolidation and observation schema** | Make agctl's provider/route definition the one machine catalogue. Bring the still-valid facts from `model-defaults.json` into the agctl migration, add Pi subscription accounts, correct stale entitlement, and define dated observations separately from route config. Keep an additive compatibility reader if needed. | `agctl/src/agctl/routes.py`, `agctl/src/agctl/providers.py`, `agctl/src/agctl/accounts.py`, registry samples, tests, consumer docs. A legacy `model-defaults.json` reader may remain in agctl only until migration is proven. | agctl `tests` lane. Oracles: every launcher-proposed route resolves to one registry tuple; no duplicate authority; schema migration refusal; no dynamic allowance stored in the static registry. |
| **P3 — deterministic selector** | Implement eligibility, role/task policy input, launch-mode constraint, allowance/reset tie-break, unknown handling, explicit override, and JSON/text explanation. Read-only; no generation. | `agctl/src/agctl/selection.py`, `agctl/src/agctl/routes.py`, `agctl/src/agctl/cli.py`, policy/sample config, `agctl/tests/test_selection.py`, docs, `CHANGES.md` | agctl `tests` lane. Oracles: suitable class bounded; earliest usable reset wins inside a class; blocked future reset never wins for current use; unknown remains eligible but labelled; stale block is ordering only; explicit pin is explained; no candidate is hidden or silently defaulted. |
| **P4 — Pi availability and launch adapter** | AGC-6 Phase 1: provider/account readiness, model facts, live effort introspection via Pi RPC, strict cached resume/cold opt-in, and launch-mode-aware run records. The selector can now execute through Pi. | `agctl/src/agctl/harness_pi.py`, run registry/stream modules in agctl, `agctl/src/agctl/cli.py`, tests/fixtures, docs, sample config | agctl `tests` lane, including fake Pi RPC and run records; fake `PI_CODING_AGENT_DIR` readiness states; zombie/no-session, model-not-served, effort-introspection, review mode, and steering `state/steer/compact` oracles. |
| **P5 — OpenDesign supported usage reader** | AGC-6 Phase 1b: one documented, authenticated, read-only usage/reset source with its own URL/credential config. Replace OpenDesign `unknown` only with a dated figure; keep local windows as hints. | `agctl/src/agctl/limits.py`, provider/config reader, tests with sanitized fixtures, docs and config samples | agctl `tests` lane plus an operator-authorized live read-only smoke. Oracle: unsupported/empty/HTML/login/error responses stay `unknown`, not zero usage. No generation and no retry loop. |
| **P6 — Claude Code adapter** | AGC-6 Phase 2, after Pi: verified harness/dialect pairs, headless vs interactive/tmux launch modes, review/implementer separation, and steering capability. Claude quota remains explicitly unknown until a supported reader is identified. | `agctl/src/agctl/harness_claude.py`, agctl run-registry/stream/selection modules, tests, docs | agctl `tests` lane plus a safe operator live smoke. Oracles: interactive steering capability is represented distinctly; no invented quota; review mode cannot select writable mode. |
| **P7 — Codex adapter** | AGC-6 Phase 3, after Claude: Codex exec and interactive/tmux modes, resume and stream parsing; keep existing wrappers untouched and non-degraded. | `agctl/src/agctl/harness_codex.py`, agctl run-registry/stream/selection modules, tests, docs | agctl `tests` lane plus live smoke. Oracles: `codex-exec` fails a steering requirement; `codex-tui-tmux` can satisfy it; model/effort tuple is preserved. |
| **P8 — shim/cutover proposal** | Make bash launchers thin compatibility shims only after coverage and agreement. Not part of any phase above. | Proposal first; actual files in `scripts/controller/**` belong to the controller/rollback owner, not an agctl package | Separate owner-approved cutover package and registered controller gate. This plan explicitly does not grant that ownership. |

### 9.1 Hard blockers and sequencing constraints

- **Bash freeze:** CTL-40 says no new bash beyond small entry points and moves logic to Python (`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md:1605-1609`); implement the selector in agctl.
- **Design review:** AGC-6 still records “No Phase-1 code starts until the operator reviews the rev-5 design” (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:126`). The rev-5 header records approval of the existing design (`docs/design/agctl/DESIGN.md:3`), but this new selection/launch-mode extension needs explicit review as P0.
- **Controller ownership:** `scripts/controller/**` is rollback-owned until a separate cutover (`agctl/KNOWN_ISSUES_TODO_BACKLOG.md:123-126`; `docs/design/agctl/DESIGN.md:152`, `docs/design/agctl/DESIGN.md:159`). This session must not edit it.
- **Live registry provisioning:** the implementation exists, but `$CONTROLLER_HOME/routes.toml` and `providers.toml` are absent in this container. P2's acceptance must include provisioning from samples or migration, with no package defaults silently substituted (`docs/design/agctl/DESIGN.md:75`).
- **No usable OpenDesign remaining-quota source yet:** P5 is a real prerequisite for a complete account-level remaining figure. Until P5, the selector must return `unknown` for that dimension.

## 10. The three highest-value operator questions

1. **Where should task-suitability policy live?**
   Recommended default: separate controller-owned policy values consumed by agctl, with route definitions carrying role/task tags and launch modes. Keep the deterministic mechanism in agctl and allow per-run controller override.
   Alternative rejected as the default: let any controller/model freely score routes; that would produce unexplained, non-reproducible choices.

2. **Should “resets first” rank across all viable routes or only within an equivalent suitability class?**
   Recommended default: only within a policy-accepted quality/cost/reliability class. Unknown or future-blocked allowance is an ordering/penalty fact, never a sole reason to refuse or silently switch; the provider's eventual result remains authoritative.
   Alternative rejected as the default: always pick the nearest reset globally; it can route a deep task to a cheap model and can choose an account that is currently exhausted.

3. **Should the existing route names disappear?**
   Recommended default: keep them as stable route ids, explicit pins, resume/audit keys, and backwards-compatible launch selectors. Add intent-based selection that returns those ids plus launch mode, rather than replacing them with anonymous tuples.
   Alternative rejected as the default: allow only `role + task` with no named route; it breaks explicit operator choice and the existing run/review/limits evidence joins.

## 11. Self-review and conclusion

Self-review of this document: it changes only this session document, proposes no code or commits, distinguishes configured identity from dated observations, keeps stale OpenDesign blocking below provider authority, and treats steering as a launch-mode capability. The only unresolved product/design point is the policy schema/location above; the data-source unknowns for OpenDesign remaining quota and Claude session allowance are labelled rather than guessed.

The evidence does not support waiting for a “smart model” to choose a route. It supports building one deterministic resolver over explicit registries, dated observations, controller-owned suitability policy, launch-mode constraints, and an audit explanation, in agctl, after the existing accounts/limits ports.

DONE
