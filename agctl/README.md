# agctl — agent control
## Controller configuration (live since 2026-12-29)

`agctl config show` prints the effective controller configuration per key with its
layer and source (`controller.defaults.toml` < `~/.config/agctl/controller.toml` < caller
environment < `--set`); `agctl config import-preview` validates a legacy `.env.controller.local`
without evaluating it; `agctl config projection --format nul|json` emits the typed projection.
The shell and Node launchers read this typed snapshot (Step 6, 2026-12-29: the default host
configuration source is `toml`; the legacy host file is read only under
`AGCTL_CONTROLLER_CONFIG_LEGACY=1`; see `docs/CONSUMERS.md` and
`scripts/controller/docs/CONFIGURATION.md`).


`agctl` gives a controller the estate picture in one read-only command: which package is in
which state, which branch and head a worktree holds, whether that head is merged into
`origin/main`, which runs are live, which gate slots are held and which recorded gate result
belongs to which head — each field naming the source it came from and that source's age.

**Status:** the read-only estate and launch-registry views are shipped, as are the
first-party context economics library and `agctl context` verbs. `run`,
`status`/`check`/`limits`, live provider availability, `plan.yaml` and handover verbs remain
later packages (backlog AGC-4 and AGC-6). `agctl estate --header` prints the compact block
DESIGN section 8 item 1d describes. Design: [`docs/design/agctl/DESIGN.md`](../docs/design/agctl/DESIGN.md)
sections 2, 4a, 5 and 8 item 1d.

## Context economics

`agctl context` is a deterministic, read-only model over files the caller names. It does not
discover a live session or checkout, contact a provider, or change the harness's hard limits.
Advice can say `continue`, `plan_yield`, `seek_boundary`, `yield_at_boundary`, `urgent` or
`unavailable`; it never blocks or triggers a handoff.

```bash
agctl context analyze --scenario examples/context/scenarios.json --json
agctl context advise --config examples/context/advice.json \
  --events examples/context/events.jsonl --session impl-live --json
agctl context advise --config examples/context/advice-pi.json \
  --pi-session tests/context/fixtures/pi-session-v3.jsonl --role implementer --json
agctl context advise --config examples/context/advice-pi.json \
  --claude-session tests/context/fixtures/claude-session-clean.jsonl --role implementer \
  --start-point 4 --json
agctl context lifetime --claude-session \
  tests/context/fixtures/claude-session-lifetimes.jsonl --role controller --json
agctl context replay --config examples/context/replay.json --json
```

Claude Code writes one line per content block of one response and repeats that response's
usage on each line, so the adapter emits one request per `message.id`. A transcript that begins
**warm** — its first real request carries a nonzero `cache_read_input_tokens`, the reused cached
prefix — is refused whole and told to pass `--start-point LINE|UUID`; a transcript that begins
**cold** (cache_read 0 on that first real line) reads end-to-end with no start point. Measured
2026-12-17: 29 of 65 real transcripts begin warm and 22 begin cold, so "a whole transcript is
refused" was too general. Placeholder `<synthetic>` entries are not model switches.

`analyze` accepts one scenario or a `{"scenarios": [...]}` batch and emits
`compaction-batch/1` with nested `compaction-simulation/1` results. `advise` reads normalized
event JSONL, a version-3 Pi session, or a Claude Code session; transcript inputs require `--role`
and explicit economic assumptions. Each request row states its fresh, cache-read,
cache-write (including an explicit zero) and output counts. It emits `compaction-advice/1`.
`lifetime` reads the same three inputs with no configuration and emits `context-lifetime/1`: a
**lifetime** is the decision record's resume-to-yield interval (decision §4g) -- one chain's
requests between two `(session_id, is_sidechain)` grouping boundaries, ending at
`handoff_complete`, `in_place_compaction` or `session_end`. Each interval reports its four token
classes, its tool-call count, whether it is closed and by which marker, and the grouping key
`(role, model, effort, blocks, task class)`; a component the canonical events do not carry is
the literal `unknown` with its reason in the report's `derivation`, never a substituted guess.
A subagent's interval is reported separately from its parent's, because the chain is keyed by
`is_sidechain` as well as `session_id`.
`replay` compares finite boundary policies and emits `compaction-boundary-replay/1`. An
infeasible forecast has `feasible: false`, `cost_usd: null` and a reason; an unavailable input
has `null` plus a status reason or an `urgency: "unavailable"` explanation. Missing price,
growth or headroom is never silently priced as zero.

`agctl.toml` may carry `[context]` sampling settings. When that table is absent, the defaults
are `min_growth_samples = 5`, `recent_requests = 30`, and `min_reset_samples = 3`. These are
sample counts, not token thresholds. `[[role_profile]]` entries provide role, model, effort,
context window, output reserve and `history_miss_fraction`; prices come from the per-model price
table (`models.defaults.toml` shipped, `~/.config/agctl/models.toml` overrides), where
`[model."<id>"]` carries `input`/`output`/`cache_read` USD per million tokens plus an optional
`factor` multiplying all rates, and `[provider."<p>".model."<id>"]` overrides per provider (a
profile names `provider = "<p>"` to pick it). Select a profile with `advise --profile ID`.
Advice JSON names `pricing` (effective, factor-applied), `context_window`, `output_reserve`,
optional `pending_prompt_tokens` and `successor`; missing pending input remains unknown with a
reason.
`AGCTL_TOML` selects the file as it does for the other agctl settings.
The compaction point is dynamic per session (DESIGN §12): the config carries only per-model
limits; the session message carries the recent average growth per call, the extrapolated optimal
point, the estimate to the next semantic boundary and the model limit.

The live controller pressure ladder and orientation wording come from the shared modules
`agctl.controller.context_policy` and `agctl.controller.orientation` (DESIGN §§11a, 12): the
canonical event schema `agctl-context-event/1` (types `startup`, `request_usage`, `tool_call`,
`ready`, `boundary`, `compaction`), the `agctl-context-decision/1` decision named by its policy,
and ONE evaluator fed by both the Claude hook and the Pi extension observation shapes. The only
active policy is the declared compatibility ladder **named `legacy`** (thresholds read from the
typed controller configuration, each reporting its source layer); derived thresholds are computed
and reported but enabled only per qualified route. The orientation builder delivers the growth
note, next action, pending jobs/wake-ups/monitors surviving a supported compaction (exactly once
per event), and marker-only spawned-session advice (`spawned_advice`, never a forced yield).
See the paste-ready [`CONSUMERS.md`](docs/CONSUMERS.md) example, the formulas and assumptions in
[`CONTEXT-ECONOMICS.md`](docs/CONTEXT-ECONOMICS.md), and the reasons for these boundaries in
[`DESIGN-GUIDE.md`](docs/DESIGN-GUIDE.md), including the
[`Pi session adapter`](docs/DESIGN-GUIDE.md#pi-session-adapter) and
[`Claude session adapter`](docs/DESIGN-GUIDE.md#claude-session-adapter) designs.

Harness adapters may emit the documented `AGCTL_STATE v1` markers `orientation_read`, `ready`,
`subtask_start id=...`, `semantic_boundary id=... next=...`, `preparing_handoff`, and
`handoff_complete`. Pi accepts exact marker lines in user messages; malformed lines beginning
`AGCTL_STATE` are refused with their transcript line number. It requires `--role`, refuses
versions other than 3, sessions without a model change before the first assistant request, and
later model switches. Claude also requires `--role`, maps its four usage classes to the same
canonical events, emits one request per `message.id` group, skips `<synthetic>` placeholders,
checks one `sessionId` and one model within the segment selected by `--start-point`, and reports
`compactMetadata` measurements separately while emitting the existing `in_place_compaction`
marker. Every canonical event carries `is_sidechain`: Claude's own entry flag, read as `false`
when an entry states none; Pi records no sidechain boundary at all, so its reader states
`false` and says so. Every request also carries `tool_calls` (Claude's `tool_use` blocks over
the response group; Pi's `toolCall` blocks on the finalized message). A Pi `cost.total` with
`totalFromProvider: false` is absent, never free. The example commands above use only synthetic
fixtures.

## Install

```bash
python3 -m pip install --no-index --find-links . agctl-*.whl cli_extended-*.whl
```

`cli-extended` is a real wheel dependency (never vendored). Until it ships inside
`tester-unified`, the gate and any source-tree use put it on `PYTHONPATH`:
`PYTHONPATH=src:../libraries/cli-extended/src`.

## Use

```bash
agctl estate             # human rows, one per package, with field provenance
agctl estate --json      # the same rows as agctl-estate/1 JSON
agctl estate --header    # the compact injected block (merge queue, leases, live runs, ages)
agctl estate --digest    # the same header, then the four "needs a look" triggers
agctl watch add --kind gate --selector tests   # subscribe this session to a thing it cares about
agctl watch list         # every session's subscriptions (a successor reads its predecessor's)
agctl providers          # the loaded provider registry: service facts and credential readiness
agctl routes             # the loaded route registry: each route's own model, effort, harnesses
agctl handle list        # durable placement handles, newest update first (read-only)
agctl handle start --topic demo --role implementer --prompt 'carry on'  # resolve + place (Pi)
agctl sessions --accounts  # pi sessions in the default stores AND account-registry auth_home stores (DESIGN §14.6)
```

### The two launch registries (DESIGN §5)

A launch identity is the operator's tuple `(harness, provider/account, model, effort)`, and
it is spelled by two files under `$CONTROLLER_HOME` (`~/controller` by default), both written
by the operator and both gitignored:

| file | declares | verb |
|---|---|---|
| `providers.toml` | `[[provider]]` elements: `id` plus the service facts (`kind`, `api_dialect`, `base_url` where applicable, the documentation-only `default_effort`), and one `[[provider.account]]` element per subscription/credential | `agctl providers` |
| `routes.toml` | `[[route]]` elements: `id`, then the assignment `provider`, `account`, `model`, **`effort`**, `harnesses = [...]` | `agctl routes` |

Both files are `schema_version = 2`, an **array of tables**. Every entry names itself with
`id = "..."`, a value in its own right: `id = "gpt-6.2-sol"` is one id, exactly like
`id = "openai-codex"`. No id ever needs quoting.
- **Every route states its own `effort`.** A route without it is refused at load, naming the
  route and the field; a provider's `default_effort` is documentation the view labels
  "not inherited" and no launch ever reads. A route whose effort differs from the provider's
  documented default is an ordinary use-case choice, not an error (DESIGN §5.4).
- **The load is strict.** An unknown key, a missing or dangling `provider`/`account`
  reference, a duplicate identity, an `api_dialect` outside the supported set, an effort
  outside the seven Pi accepts (`off, minimal, low, medium, high, xhigh, max`), a duplicate
  `id`, an orphaned `[[provider.account]]`, or a `schema_version` other than `2` refuses the
  whole file with exit 2, naming the file, table and field; no partially built registry is ever
  used. Absence is a refusal naming the path, never "no providers".
- **Schema 1 is refused, never translated.** A file still written as root tables
  (`[provider."openai-codex"]`, `[route.<id>]`) or declaring `schema_version = 1` is a
  configuration error naming the file, the version found and the arrays to write instead. It
  is never auto-migrated: a silent rewrite would turn a deliberate operator decision into an
  invisible edit.
- **Capability is checked per `(harness, api_dialect)` pair.** Pi is enabled with
  `openai-codex` and `openai-compatible`; Claude Code is enabled with `anthropic` and
  `openai-compatible`; Codex has no enabled pair yet. Refusals name the rejected pair and all
  accepted pairs. The [harness matrix](docs/HARNESSES.md#1-launch-and-drive-a-session) lists the
  closed vocabulary; the [design guide](docs/DESIGN-GUIDE.md#the-capability-table-refuses-instead-of-trusting-configuration-design-52)
  explains why compatibility is not inferred from protocol names.
- **No id needs quoting, ever.** Entries are array elements, and an `id` is a value rather
  than a dotted table key, so TOML has nothing to split — the retired rule that a dotted id
  had to be quoted (`[provider."gpt-6.2-sol"]`, because `[provider.gpt-6.2-sol]` splits into
  `provider.gpt-6` + `.2-sol`) has no counterpart here. A `[[provider.account]]` attaches to
  the most recently declared `[[provider]]`, so an account written before any provider is
  refused by its own id rather than silently left on no provider.
- **`agctl providers` reports credential readiness, not model availability.** Each account
  gets `credential=ready` or `credential=not_ready:<reason>` in its own field: a subscription
  is ready when its agent directory holds the `auth.json` pi reads, a key account when its
  variable resolves. A credential that resolves does not prove the account serves a model
  (DESIGN §5.3, measured 2026-12-05), so the two facts are never merged and no message or view
  ever prints a credential value.
- **`--registry PATH`** names a file instead of the controller-home default, **`--provider`/
  `--route`** restrict the view to one entry and refuse an undeclared id with exit 2 naming it
  and the declared ids, and `--json` prints `agctl-providers/1` / `agctl-routes/1`. Both verbs
  are read-only: nothing is written, no lock is taken, no host or network is reached and no
  subprocess runs.

A `providers.toml` in the shipped shape:

```toml
schema_version = 2

[[provider]]
id = "openai-codex"
kind = "openai-subscription"
api_dialect = "openai-codex"
default_effort = "xhigh"      # documentation only; never inherited by a route

[[provider.account]]
id = "github2"
auth_home = "~/.pi-codex-github2"
```

A `routes.toml` in the shipped shape, resolved against the provider registry beside it:

```toml
schema_version = 2

[[route]]
id = "impl-github2-luna"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "xhigh"
harnesses = ["pi"]
```

The four `providers.defaults.toml`, `routes.defaults.toml`, `accounts.defaults.toml` and
`models.defaults.toml` files beside the modules are the **shipped product defaults**, not
examples to copy: they travel with the wheel, are replaced on every release, and are what a fresh
install runs on. Override any of them per file in **`~/.config/agctl/`** (`providers.toml`,
`routes.toml`, `accounts.toml`, `models.toml`, and `agctl.toml` for roles and selection). One
resolver reads every named file, in this order:

1. the caller's own `--registry` / `AGCTL_TOML` value — it beats everything;
2. `~/.config/agctl/<name>` — the live-config home, and it **wins**;
3. `$CONTROLLER_HOME/<name>` (`~/controller`) — the **legacy** location: read, and a `[WARN]`
   line on stderr names the file, so a host that has not migrated can see it;
4. the shipped `<name>.defaults.toml` — read, and the `[WARN]` line names the default used.

A value in `~/.config/agctl/` is therefore never silently ignored, and a shipped default is never
silently believed either. Adoption steps and pasteable examples:
[`docs/CONSUMERS.md`](docs/CONSUMERS.md); why it works this way: [`docs/DESIGN-GUIDE.md`](docs/DESIGN-GUIDE.md).

### Selection policy defaults and the limit-aware picker (CTL-238)

`agctl/src/agctl/selection.defaults.toml` is the shipped `[[selection]]` policy set a fresh
install runs on when `agctl.toml` declares no `[[selection]]` (`schema_version = 1`; read
through the same resolver as every other file, so `~/.config/agctl/selection.toml` overrides it
and a legacy `$CONTROLLER_HOME/selection.toml` or the shipped file names itself in a `[WARN]`
line). The shipped roles are the placement roles and their shipped routes:

| policy role | shipped routes |
|---|---|
| `controller` | `od-eco`, `od-eco-github2` |
| `implementer` | `impl-github2-luna`, `impl-volker-luna` |
| `reviewer` | `review-sol` |
| `series-reviewer` | `review-sol` |

A user `agctl.toml` with any `[[selection]]` replaces these defaults entirely. `routes.defaults.toml`
gained `od-eco-github2` and `impl-volker-luna` in the same change so the default policies have
routes to rank.

**The picker (`ctl pick`, `scripts/controller/ctl-pick.py`)** is the ONE deterministic,
probe-free route picker: for a placement role it collects allowance observations (the live
read-only Codex RPC and/or the document produced by `scripts/controller/ctl-limits.sh --json`,
joined by `agctl limits --from-shell <file>` into an `agctl-limits/1` document), asks
`selection.select` to rank the role's policy routes, and prints the chosen
`(role, route, harness, provider, account, model, effort, source, reason)` tuple as JSON
(`--json`) or as one `receipt: pick role=… route=… account=… model=… effort=… source=… reason=…`
line. It never generates a token (`--probe` is never called), writes nothing and launches
nothing. `--account/--model/--effort/--harness/--route/--hint` are explicit overrides honoured
and explained (`source=override` or `hint`); `AGCTL_LIMITS_JSON` is the test seam that replaces
all live collection. Exit 0 means a choice was made, exit 2 a refusal or an unusable limits
document — the launchers treat exit 2 as "keep the configured static default". The full contract
is DESIGN §16; adoption steps are in [`docs/CONSUMERS.md`](docs/CONSUMERS.md); the rationale is
in [`docs/DESIGN-GUIDE.md`](docs/DESIGN-GUIDE.md).

### Placement handles (`agctl handle`)

`agctl handle` gives a controller a durable handle to a placed, steerable agent (AGC-84, DESIGN §14):
`list` shows the store under `<CONTROLLER_HOME>/handles/` (schema `agctl-handle/1`,
`protocol_version` 1); `start` resolves ONE launch spec through the same `selection.select` rule
`agctl select` uses (a named route is honoured-or-refused naming the obstacle; a hint may be
substituted and the substitution is printed), then starts the handle's Pi driver over
`scripts/controller/pi-rpc-driver.py`; `steer` reports a **positive delivery receipt** (exit 2
unless the driver's journal confirms delivery); `state` shows the durable record beside the live
driver answer; `stop` sends the adapter's exit action and marks the record `exited`. The Pi adapter
is the only supported placement adapter today: Claude Code and Codex are capability-only and
OpenCode is unsupported for controller placement. The `pane` is recorded as data; creating a real
tmux pane is not yet performed here, and the shell wrappers stay the launchers until the cutover.

### Prompt templates and compaction execution (DESIGN §15)

Two shared modules carry prompt assembly and compaction execution; neither is exposed through an
`agctl` verb yet (module API only).

- **`agctl.controller.templates`** packages the 13 role/workflow prompt blocks under
  `agctl/src/agctl/templates/blocks/` (each with `block`, `source` and `block-version: 1`
  provenance header lines; the originals in `scripts/controller/` are untouched). `block(name)`
  loads one block, `render_block(name, values)` fills `@NAME@` placeholders and refuses a missing
  one, `compose(role, workflow, include_yield=False, values=None)` selects the ordered blocks by
  role and workflow, and `compose_prompt(role, workflow, brief)` returns the brief then the rule
  text; `Composition.provenance()`, `text()`, `delivered()` and `self_review` report what was
  composed. The small builders `next_action`, `growth_note` and `bounded_orientation` replace
  prose assembled on the fly. The job wrappers (`h-claude-job.sh`, `h-codex-job.sh`,
  `h-pi-job.sh`) now compose the rule paragraph and the implementer yield block through this
  module via `scripts/controller/ctl-templates.py`; the flat `scripts/controller/*.md` files are
  kept as the no-agctl fallback (DESIGN §15.5).
- **`agctl.controller.compaction`** runs one compaction operation under one operation id
  (`agctl-compact-operation/1`) across the validated spec, the per-session receipt
  (`agctl-compact-receipt/1`, `<write_base>/receipts/<operation_id>.json`), the native request and
  its completion. It reuses `scripts/controller/ctl-compact.py`'s own validation, rotation and
  archive functions (loaded by path, not reimplemented). The refusal matrix is `invalid-spec`,
  `stale-plan`, `interrupted-publication` (naming the exact `landed_steps`), `wrong-session`,
  `partial-launch-failure`, `ineffective-reset` and `unconfirmed-fallback`; a complete receipt for
  the same operation id and session replays as `replayed: true` with nothing re-applied.
  `save_only=True` publishes without touching a harness and writes the prepared receipt
  `agctl-compact-prepared/1`; `recovery_flows()` reports the two DEC-017 flows (`fresh-session`
  and `reopen-pane`) from the newest handover block's FIRST ACTION and READ FIRST pointers.
  Native execution goes through `agctl.harnesses.compact_adapter`: Claude and Pi own a `compact`
  operation (helper argv, idle-pane preflight, session-bound receipt or footer-drop confirmation),
  Codex refuses `compact` with its named obstacle, and the capability table stays capability-only.
  Step 7B wired `ctl compact`'s main flow through this module: default executor `compaction`,
  rollback `AGCTL_COMPACT_EXECUTOR=legacy`, detached launch via `spawn_helper` /
  `launched-detached`. See DESIGN §15 for the full contract.

### Rows: what the key is, and what a row is not

One row per **package key**, and the key is derived per input because the inputs' own keys
differ:

- **A branch or a run label** loses only what identifies a *launch*: the generated stamp
  (`-20261125_031456`, `-20261125T042108`) and the yield-chain suffix (`-y<N>`). Everything else
  stays, because everything else is what tells two packages apart:
  `core-ciu-r2fix`, `core-cmru-ki208` and `core-thrashguard-design` are three rows, never one
  `core` row.
- **A run joins the row of the branch whose worktree it ran in** when its `.wt` record names
  that path — a path is a fact, not a convention. A run whose worktree is gone falls back to
  the name convention above, and **still gets a row**: a package with runs and no worktree
  reports `missing` git cells, not silence. A run is reported whether or not its branch exists.
- **A gate result joins a row only on that row's head**: `meta.json` names a project
  *directory* (`cmru`, `agctl`), never a package, so a project-name match would print a
  different branch's verdict as this row's. The result's commit id must equal the row's head,
  or be a prefix of at least 7 characters. Anything else is `unknown`, and the newest result
  for the same project directory is *named in the `detail`* rather than printed as the value.
- **`STATE.md` prose joins on the topic** (`plat`, `core`, `edge` — the first stage of the key),
  or on an exact package id when one exists. A `STATE.md` line names a *designator*
  (`P-core-08`), which a branch slug cannot carry, so the designator gets its own cell
  (`plan_id`) and the join itself stays `unverified` with its file and line.

`--header` is deterministic: fixed section order, fixed age buckets (`<1h`, `1-6h`, `6-24h`,
`>24h`), a **bucketed** live-context figure (`<50k`, `50-150k`, `150-250k`, `>250k`) and no
timestamp that moves between two calls, so an unchanged estate prints byte-identical text even
while a writer updates its `.live` file. Every line is bounded where it is composed (8 items
plus `+N more`), so the block fits; the 4096-byte cap is a backstop and `[truncated]` is never
reached on a real estate. `--header` and `--json` are refused together with exit 2: one
question, one shape of answer.

### A session's monitors are a subscription, and the digest delivers them

`agctl estate --digest` prints the header text UNCHANGED and then one digest section of the four
triggers a controller must act on: a gate verdict that is not PASS (with `BUDGET_EXCEEDED`
marked `UNPROVEN` when the lane log shows `0 SURVIVED`/`0 FAIL`), a run that ENDED and nobody
acted on, a run that STALLED or a tool that HUNG past its threshold, and a launch that is
unsteerable (`.transport` = `print`) or a tool call that a permission check BLOCKED. Every row
NAMES the evidence file to open; none restates a verdict as its own authority. Two calls on an
unchanged estate print byte-identical text, which is the whole point: the controller hook
(`scripts/controller/hooks/ctx-hooks.py`) runs the collector at most once per
`estate_batch_seconds` bucket, compares it with its state-dir copy and injects it only when it
CHANGED — so silence means "nothing changed", and a collector that could not deliver says
`ESTATE FAILED` instead of being silent.

Monitors are declared ONCE against the session id (`agctl watch add --kind gate|run|lease|launch
--selector TEXT [--batch-seconds N]`), so a successor reads its predecessor's watches out of
`MONITORS` in the header instead of inheriting prose. `watch list` is read-only; `add` and
`remove` write only the caller's own record. The reasoning and the alternatives are in
[`DESIGN-GUIDE.md`](docs/DESIGN-GUIDE.md#the-digest-is-a-subscription-of-the-session-not-a-watcher).

## Sources, and what is unverified

| Input | Where it comes from | State |
|---|---|---|
| worktrees, branches, heads | `git worktree list --porcelain` (`--no-optional-locks`) | read |
| merged into `origin/main` | `git branch --merged origin/main --format=%(refname)` | read |
| repository root | `$CONTROLLER_REPO` when set, else the caller's cwd | read; `CONTROLLER_REPO` that names no checkout is a stated error, and the **controller home is never asked** |
| run records | `$CONTROLLER_RUNS_DIR`, `$CONTROLLER_HOME/runs`, `~/c5-runs`, `[runs].legacy_dirs` in `agctl.toml` | read: `.done` outcome, `.live` context, `.wt`/`.route`/`.thread`, `.last.txt` READY/YIELD position, `<run>-y<N>` chains, `.lock`, and review paths (`.review` receipt/legacy-material; `.review-d` material; symlinks/unsupported shapes anomalous). Review classifications appear in estate run details; legacy material and anomalies cannot be shown as an ordinary ended run. See [`DESIGN-GUIDE.md`](docs/DESIGN-GUIDE.md#review-paths-are-classified-before-they-can-hide-a-run). |
| provider and route registries | `$CONTROLLER_HOME/providers.toml` and `routes.toml`, or `--registry PATH` | read, strictly: a missing, malformed, mismatched or partly invalid file is a refusal (exit 2), never a partial registry |
| account credential readiness | the account's `auth_home`/`auth.json`, else its `key_var` from the inherited environment or its `env_file` | read as a yes/no readiness fact; never a value, never a model-availability claim |
| registry records | `<runs>/<id>/run.json` | read when present, parseable, schema `agctl-run/1` and id == its directory; ignored otherwise |
| run liveness | a non-blocking `flock(LOCK_EX\|LOCK_NB)` probe on the run's `.lock` file (opened read-only, locked, unlocked and closed at once) | read: `active` (flock held), `DIED` (flock free and no `.done`), `undecided` (no lock file, or one that cannot be opened or probed) |
| gate slots | `$CONTROLLER_HOME/remote-gate-locks/*.admit`, `*.slot<N>` | read: held/free from the same non-blocking `flock` probe (`remote-gate.sh status --occupancy`'s read), `unknown` when the file cannot be opened or probed |
| gate results | `$CONTROLLER_REMOTE_OUT`, else `$CONTROLLER_HOME/remote-gates/<run>/` | read: `lane.log`'s own verdict line for this lane, else `result.json.verdict`, else `unknown` |
| merge queue | the last `MERGE QUEUE` line of the current `.controller-state/HANDOFF.md` | **unverified**: prose, quoted as the header's `MERGE QUEUE` line; absent means the unmerged worktree branches and heads are used instead (`MERGE`) |
| plan and owner | each `.controller-state/<name>/STATE.md` line naming `P-<topic>-<designator>` | **unverified**: prose, reported with its file and line; the designator is its own cell |
| handover age | `.controller-state/HANDOFF.md` and each peer's `HANDOFF.md` mtime | read; the age is printed as a bucket |

**A source that cannot be listed costs its own cells, never the others.** An unreadable runs,
lock, gate or state directory is reported with its reason (`estate: gate slots UNKNOWN (…)`,
a `unreadable run directory: …` in the runs cell, `sources.*_detail` in JSON); an unresolvable
git repository leaves the git cells `unknown` and prints the run, gate and peer rows anyway.

Two things the output never does: it never invents a value for a field it could not read (it
prints `unknown` or `missing` with the reason), and it never guesses an age it never measured.
A malformed `agctl.toml` is refused with exit 2 rather than silently ignored, because a
`[runs].legacy_dirs` the caller set is a fact worth failing for.

### Limits a reader should know

- **`STATE.md` is prose.** A package line is quoted as `unverified` with its file and line
  number; it is never read as a machine state. `plan.yaml` (DESIGN section 3's machine source)
  is not read yet — AGC-4(a).
- **The topic join is a convention, not a derivation.** A branch carries a topic and a slug;
  `STATE.md` names a designator. Nothing derives one from the other, so a row joined on its
  topic reports `owner`/`plan` from prose that may be about a *sibling* package of the same
  topic — which is why the designator has its own cell and the join says `unverified`.
- **Gate results carry `project_dir`, not a package id.** A result whose commit id is not a
  row's head is `unknown` for that row, and the colliding result is named in the `detail`.
- **`/proc/locks` is not read**: it reports provably held bash `exec {fd}` flocks as free
  (AGC-56, AGC-85). Held/free comes from the kernel `flock` probe itself — a non-blocking
  `LOCK_EX` taken and dropped at once on the lock file, exactly as
  `remote-gate.sh status --occupancy` reads occupancy. A lock another process holds on a file
  in another namespace is still a fact about that file in the kernel, so the probe sees it;
  a probe sees this machine's kernel only.
- **The holder pid is the lock file's own `pid=<n>` record when it has one** (a run lock writes
  `pid=<n> started_epoch=…` via `lib.sh`), else omitted — a bare gate slot names no holder in
  its lock file, and the probe does not invent a pid.
- **A lock file that cannot be opened or probed** (absent, unreadable, not a regular file, any
  probe error) is `unknown`, never `free`.
- **A peer is a directory holding `STATE.md` or `HANDOFF.md`.** Other directories under the
  state home (`archive`, `hooks`, `runs`, `handovers`, `e021`, `scratch-*`) are not controllers
  and are not printed as peers.
- **DIED is derived, "undecided" is not "alive".** A run with no `.lock` file at all — or one
  whose `.lock` cannot be opened or probed — cannot be decided, so it is `undecided` and
  excluded from `LIVE`; the header states how many runs it excluded and why
  (`(excluded: 2 died, 1 undecided)`).
- **The cost is one pass per call**: every record set opens ~4 small files and every gate
  directory streams its `lane.log` for the verdict line. That is fine per invocation, but the
  header is meant to run on every tool call through the hook; DESIGN section 8 wires it in
  a later package, where a cache is worth adding.

## Safety contract

Read-only by construction: no file is written, and held/free comes from a non-blocking `flock`
probe on each lock file — opened read-only, locked with `LOCK_EX | LOCK_NB`, unlocked and closed
at once, exactly as `remote-gate.sh status --occupancy` does. The lock is held for microseconds
and never blocks; a file that cannot be opened or probed is `unknown`, never `free`. No host
and no network is contacted, and the only subprocess is `git` with `--no-optional-locks` and an
allow-listed environment (never the caller's whole one: an exported `GIT_DIR` would make
`worktree list` describe another repository).

The registry files are read whole (they are small and human-sized, one document each) and the
credential file is read as data, not sourced: `KEY=VALUE` lines with an optional `export`, no
shell expansion and no subprocess, and a line that is neither is refused by its **line number**,
never by its content.

Every read is bounded: record files at 4 KB, `STATE.md` at 256 KB, and the two files whose *last*
matching line is the answer (`last.txt`'s READY/YIELD position, `lane.log`'s verdict,
`HANDOFF.md`'s MERGE QUEUE line) are scanned in a streaming pass rather than read from a tail
window — a window can hold only a suffix of the file, and "no line in the window" is not "no
line in the file". A source too large to read whole is reported as `unknown` rather than read
as a prefix. Run streams, prompts, credentials and session transcripts are never read or
echoed: only the named record files and only their first lines or their READY/YIELD/verdict
tails.

## Development

```bash
cd agctl && run-gate tests     # tester-unified, pytest, 100 % line+branch coverage floor
```
