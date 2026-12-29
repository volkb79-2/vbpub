# agctl — adopting context economics and the provider/route registries
## Controller configuration: `agctl config show`

The controller's operational settings resolve from `controller.defaults.toml` (wheel),
`~/.config/agctl/controller.toml` (one host override, or `AGCTL_CONTROLLER_TOML`), the
caller environment (documented env names such as `PI_TRANSPORT`) and `--set KEY=VALUE`,
in that order of precedence. Since 2026-12-29 the shell launchers read this typed host
override by default; the legacy `.env.controller.local` host file is read only through
the documented rollback `AGCTL_CONTROLLER_CONFIG_LEGACY=1`.

```bash
agctl config show                         # every key: value, layer, source, derivation
agctl config show --json                  # agctl-controller-config/1 payload
agctl config import-preview               # classify ~/.config/agctl/.env.controller.local (or $CONTROLLER_HOME) read-only
agctl config projection --format nul      # NUL-delimited ENV=value scalars for a Bash consumer
agctl config projection --format json     # schema-versioned JSON for Node
```

The env-key mapping lives in `src/agctl/controller-key-map.toml` (shipped package data).


Paste these examples; they are the shapes the shipped loader accepts. The reasoning behind
each rule is in [`DESIGN-GUIDE.md`](DESIGN-GUIDE.md); the context formulas are in
[`CONTEXT-ECONOMICS.md`](CONTEXT-ECONOMICS.md), and the shipped command list is in
[`README.md`](../README.md). The launch registry contract is
`docs/design/agctl/DESIGN.md` §5.

**Start here for the two docs that are CANONICAL and must not be restated:**

- [`HARNESSES.md`](HARNESSES.md) — the feature comparison per harness (Claude Code vs pi):
  launch, gates, context pressure, compaction, the prompt cache. It states a gap you must know
  before planning pi work: **the shipped code supports `pi` only**
  (`agctl/src/agctl/capability.py:36`), while Claude is the estate's first-grade harness by
  operator decision. All three shipped routes declare `harnesses = ["pi"]`.
- [`CONTROLLER-PRIMER.md`](CONTROLLER-PRIMER.md) — the canonical prompt an operator pastes to
  bring a fresh controller session into its role. General by design (no project, package or sha):
  it tells the session which slices to read, what the toolkit is for, and which rules bind.

## 1. Where the files are read from (do nothing for a first run)

The four shipped defaults are **package data**, so a fresh install already works: create no
files and `agctl providers` / `agctl routes` load the defaults and print a `[WARN]` line naming
the default they used (`models.defaults.toml` is read the same way when a `[[role_profile]]`
resolves its price from the model table).

To **override** anything, put a file in the live-config home `~/.config/agctl/`:

```bash
mkdir -p ~/.config/agctl
# optional: seed a live file from the shipped default, then edit it
install -m 0644 agctl/src/agctl/providers.defaults.toml ~/.config/agctl/providers.toml
install -m 0644 agctl/src/agctl/routes.defaults.toml    ~/.config/agctl/routes.toml
install -m 0644 agctl/src/agctl/accounts.defaults.toml  ~/.config/agctl/accounts.toml
install -m 0644 agctl/src/agctl/models.defaults.toml    ~/.config/agctl/models.toml
```

One resolver reads every named file, in this order; the first match wins:

1. `--registry PATH` / `AGCTL_TOML` — an explicit caller value;
2. `~/.config/agctl/<name>` (or `$XDG_CONFIG_HOME/agctl/<name>`) — **the live-config home**;
3. `$CONTROLLER_HOME/<name>` (`~/controller`) — the **legacy** location, read with a `[WARN]`
   line naming the file (and a second warning when `~/.config/agctl/` shadows it);
4. `agctl/src/agctl/<name>.defaults.toml` — the **shipped default**, read with a `[WARN]` line
   naming it. Those files are replaced on every release, so never edit one.

`agctl.toml` (prices, roles, selection) resolves the same way, at `~/.config/agctl/agctl.toml`.
A `[WARN]` line goes to stderr, so `--json` output stays parseable. This prints the directory
holding the shipped defaults, from a checkout or an installed wheel alike:

```bash
python3 -c 'import agctl.providers as p, pathlib; print(pathlib.Path(p.__file__).parent)'
```

## 2. `providers.toml` — the services

`schema_version = 2` is an **array of tables**: one `[[provider]]` element per service, and one
`[[provider.account]]` element per subscription or credential. Each entry names itself with
`id = "..."`, and an id is a value — so no id needs quoting, whatever it contains. A dot in an
id (`gpt-6.2-sol`) splits nothing.

```toml
schema_version = 2

[[provider]]
id = "openai-codex"
kind = "openai-subscription"
api_dialect = "openai-codex"
default_effort = "xhigh"          # documentation only; never inherited by a route

[[provider.account]]
id = "volker"
auth_home = "~/.pi-codex-volker"

[[provider.account]]
id = "github2"
auth_home = "~/.pi-codex-github2"

[[provider]]
id = "opendesign"
kind = "openai-compatible"
api_dialect = "openai-compatible"
base_url = "https://amr-link.open-design.ai/v1"

[[provider.account]]
id = "volker"
key_var = "OPENDESIGN_API_KEY_VOLKER"
env_file = "~/.env.ai"
```

`[[provider.account]]` attaches to the most recently declared `[[provider]]`, so write the
provider element first: an account before any provider is refused by its own id. Within one
provider an account id must be unique; the same id under a different provider is allowed
(`volker` is an account of both services).

## 3. `routes.toml` — the assignments

Every route states `effort`. There is no inherited value to omit.

```toml
schema_version = 2

[[route]]
id = "impl-github2-luna"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "xhigh"
harnesses = ["pi"]

[[route]]
id = "review-sol"
provider = "openai-codex"
account = "github2"
model = "gpt-6.2-sol"
effort = "medium"
harnesses = ["pi"]

[[route]]
id = "od-eco"
provider = "opendesign"
account = "volker"
model = "deepseek-v4.1-flash-eco-1214"
effort = "high"
harnesses = ["pi"]
```

Each route is its own `[[route]]` element with a unique `id`; `model` is a value, so a
`gpt-6.2-sol`-shaped name needs no quoting either. A route may name `claude` when its provider
declares `anthropic` or `openai-compatible`; `claude` with `openai-codex` is still refused.
See the [harness matrix](HARNESSES.md#1-launch-and-drive-a-session) for the complete accepted
pairs and the separate effort policy.

## 4. Inspect what loaded

```bash
agctl providers                    # human rows; credential readiness labelled, never a value
agctl providers --json             # {"schema": "agctl-providers/1", ...}
agctl providers --provider opendesign    # one provider, or exit 2 naming the id
agctl routes                       # each route's resolved effort, marked as its own choice
agctl routes --json                # {"schema": "agctl-routes/1", ...}
agctl routes --registry ~/.config/agctl/routes.toml
agctl routes --route impl-github2-luna   # one route, or exit 2 naming the id
```

`agctl providers` prints one block per provider and one row per account:

```text
provider openai-codex
  kind=openai-subscription api_dialect=openai-codex
  documented default (not inherited)=xhigh
  account volker
    credential=ready
  account github2
    credential=ready
```

`agctl routes` prints each route's own assignment, and its effort is marked as the route's
stated choice rather than as a default it inherited:

```text
route review-sol
  provider=openai-codex account=github2 model=gpt-6.2-sol
  effort=medium (route's own stated choice)
  harnesses=pi
```

Exit 0 renders a view; exit 2 is a refusal or an unknown subject, and the message names the
file and field. Like every reader in this package, nothing is written and no network or
subprocess is used.

## 5. Two real credential cases

**The subscription key is inherited** — the OpenAI-subscription route needs no credential
entry at all; pi reads the account's agent directory.

**The service key is in a file** — OpenDesign's keys live in `~/.env.ai`, which this
development container does *not* export by default:

```bash
# inherited environment first; the file is consulted only when the name is absent
agctl providers           # credential=not_ready: OPENDESIGN_API_KEY_GITHUB2: ...
set -a; . ~/.env.ai; set +a
agctl providers           # credential=ready
```

The reason names the variable and the file; it never prints a value. `credential=ready` means a
credential resolves. It is **not** a claim that the account
serves a particular model: `pi auth check` reports ready for a model a limited subscription
refuses at generation. The two facts are deliberately reported separately (DESIGN §5.3).

## 6. What a refusal looks like

Each is exit 2, synchronous, and names the file and field:

| you wrote | the refusal names |
|---|---|
| a route without `effort` | the route id and the missing `effort` field |
| `api_dialect = "anthropic-messages"` | the provider id and the three valid dialects: `anthropic`, `openai-codex`, `openai-compatible` |
| `harnesses = ["codex"]` | the refused `(harness, dialect)` pair and the enabled pairs |
| `provider = "nope"` on a route | the route id and the unresolved provider |
| a key absent from the environment and the file | the variable name and the file (never the value) |
| two `[[provider]]` elements with `id = "a"` | the duplicated provider id and the file |
| two `[[provider.account]]` elements with one id under one provider | the provider, the duplicated account id and the file |
| two `[[route]]` elements with one `id` | the duplicated route id and the file |
| `[[provider.account]]` before any `[[provider]]` | the orphaned account id, never an array index |
| `schema_version = 1` | the file, the version found (`1`), and the arrays to write instead |

## 6a. Read review paths in the estate view

From the repository checkout, read the run summary with:

```bash
agctl estate
```

Run details append a class for each present review path. A normal in-flight review can show both
`[.review=receipt]` and `[.review-d=material]`; `.review` directories show
`[.review=legacy-material]`; dangling symlinks and unsupported path types show `anomaly`. Legacy
material and anomalies are never reported as an ordinary ended run, even beside a successful
`.done`. A `.review-d` material directory by itself is informational and does not override `.done`.
The distinctions and rationale are in [`DESIGN-GUIDE.md`](DESIGN-GUIDE.md#review-paths-are-classified-before-they-can-hide-a-run).

## 6b. Subscribe a session to what it cares about, and let the hook deliver it (AGC-52)

Declare the monitors ONCE, against the session id, instead of writing them into prose that dies
with the context window. The session id defaults to `$CTL_SESSION_ID`, then
`$CLAUDE_CODE_SESSION_ID`; pass `--session` to name another one (a successor reading its
predecessor's watches):

```bash
agctl watch add --kind gate  --selector tests      # this session's next tests gate
agctl watch add --kind run   --selector agc52-monitor-20261216a
agctl watch add --kind launch --selector impl-1    # a launch whose .transport says print
agctl watch list                                   # one line per subscription, every session
agctl watch remove --id gate:tests                 # the id is `kind:selector`
```

`watch list` on a home with no registry is EMPTY, not an error, and `remove` of an unknown id
refuses and lists the ids it knows. A second `add` for the same session MERGES: it adds a
subscription and never overwrites the others.

See what a controller would be told, and what a successor can read back:

```bash
agctl estate --digest
```

That prints the header (its `MONITORS` line lists every session's subscriptions) and then the
digest section: one line per trigger, each with the path of the evidence file to open, for
example `GATE tests BUDGET_EXCEEDED v1001 6af1201 [...]/lane.log (629 KILLED 0 SURVIVED 0 FAIL
-- UNPROVEN (AGC-51))`. Run it twice on an unchanged estate and the two texts are identical —
that is what lets the hook say nothing.

The delivery is the controller hook, already registered for `PostToolUse`:
`scripts/controller/hooks/ctx-hooks.py` collects the digest at most once per
`estate_batch_seconds` bucket, keeps the last emitted copy in
`<state>/hooks/estate-<session>-<who>.json`, and injects it only when it changed. To point it at
a different collector (a wrapper, a fixture) set `CTX_ESTATE_CMD`; to change the bucket set
`CTX_ESTATE_BATCH_SECONDS`. A collector that cannot deliver prints `ESTATE FAILED: ...` — silence
is never a failure. Why this shape and not a watcher per session: see
[`DESIGN-GUIDE.md`](DESIGN-GUIDE.md#the-digest-is-a-subscription-of-the-session-not-a-watcher).


## 7. What is intentionally not here yet

This package ships the registries, the capability table and credential resolution. Live
provider status, `agctl run`, `agctl limits` and cached/cold resume are later phases (backlog
AGC-6); the design's Phase 1b adds the first supported provider usage reader.

## 7a. Select a route deterministically (`agctl select`, AGC-12)

`agctl select --role <role>` ranks the candidate routes a `[[selection]]` policy declares and
prints the chosen route with an explanation of every candidate's fate — the route it chose, each
one it excluded and why, and each one's allowance class. It is **read-only and probe-free**: the
allowance classes come from a document a caller already collected with `agctl limits --json`,
never from a query the verb makes itself. A selector that probed would spend the very window it
is selecting against.

Add a policy per role to the operator-owned `$CONTROLLER_HOME/agctl.toml`:

```text
[[selection]]
role = "impl"
routes = ["impl-github2-luna", "od-eco"]
min_effort = "xhigh"
hint = "impl-github2-luna"
```

`routes` are route ids declared in the route registry; `min_effort` is a quality floor (a route
stating a lower effort is excluded by name, never downgraded); `hint` is the controller's route
hint. Unknown keys, a policy with no routes or a role twice for one role refuse at load, exit 2.
`examples/context/agctl-selection.toml` is a synthetic example; copy its tables into the live
file, do not point `AGCTL_TOML` at it.

The resolution order is the operator's, and it is binding: **hint > policy > availability**. A
hint is honoured as given for the controller's lifetime even when the config default would say
otherwise; the report may SAY the hint's route is over cost or excluded, but it never substitutes
another route for it. Without a hint the selector ranks deterministically inside the accepted
class — the **soonest usable reset** first (an exhausted account with a nearer reset is no
candidate at all, not a winner), then known readiness, then the route id, so dict order never
decides. An account whose allowance is `unknown` stays eligible and is LABELLED `unknown`, never
rendered as a figure or as `0%`.

```bash
agctl select --role impl
agctl select --role impl --hint impl-github2-luna
agctl limits --json > /tmp/limits.json
agctl select --role impl --limits-json /tmp/limits.json --json
```

Exit 0 selects a route; exit 2 selects none (every candidate excluded) or refuses an undeclared
role. JSON emits `agctl-selection/1` with a class, a usable-reset figure and its exclusions for
every candidate.

### 7b. Convert the shell limits document (`agctl limits --from-shell`)

`scripts/controller/ctl-limits.sh --json` reports the Codex routes keyed by `codex_home` with
their `five_hour` and `weekly` windows. `agctl limits --from-shell <file> [--json]` converts that
already-collected document into the `agctl-limits/1` observations and hints the selector consumes
— a pure document join that starts no process and never probes. A row whose home matches no
declared account is listed in `unmapped`; a renewed window carries `used_percent: null` (the old
percentage is not carried as the present state); the observation time is the document's own
`generated_at`.

```bash
scripts/controller/ctl-limits.sh --json > /tmp/ctl-limits.json
agctl limits --from-shell /tmp/ctl-limits.json --json
agctl select --role implementer --limits-json <(agctl limits --from-shell /tmp/ctl-limits.json --json)
```

The launchers' picker (`ctl pick`, DESIGN §16) uses this join internally; a controller who wants
a pick by hand runs `ctl pick --role <role> --json` from `scripts/controller/` instead.

## 8. Configure and run context economics

`agctl context` accepts caller-named JSON or normalized event inputs. It does not find a live
session, read a checkout, contact a provider or write a sidecar. Add these tables to the
operator-owned `~/.config/agctl/agctl.toml` (the same four layers as the registries: `AGCTL_TOML`,
then `~/.config/agctl/`, then the legacy `$CONTROLLER_HOME/agctl.toml`, then a shipped default when
one exists), or name a different file with `AGCTL_TOML`. Prices live in the per-model price table
`agctl/src/agctl/models.defaults.toml` (shipped default; override at `~/.config/agctl/models.toml`,
resolved with the same four layers) — see `[model."<id>"]` and the per-provider override
`[provider."<p>".model."<id>"]` there, with `input`, `output`, `cache_read` in USD per million
tokens and an optional `factor` multiplying all rates (default 1.0). The shipped table prices the
deepseek models (eco at `factor = 0.27`). The profile below is synthetic fixture data; replace the
role/model/effort with verified values before using a profile for advice.

```text
[context]
min_growth_samples = 5
recent_requests = 30
min_reset_samples = 3

[model."illustrative-deepseek"]
input = 0.30
output = 1.20
cache_read = 0.006

[[role_profile]]
id = "impl-example"
role = "implementer"
model = "illustrative-deepseek"
effort = "high"
context_window = 320000
output_reserve = 8000
history_miss_fraction = 0
```

`[context]` keys are positive sample counts. If the table is absent, the loader uses exactly
`min_growth_samples = 5`, `recent_requests = 30`, and `min_reset_samples = 3`; these are not
token or yield limits. A `[[role_profile]]` requires `id`, `role`, `model`, `effort`,
`context_window`, `output_reserve`, and `history_miss_fraction`. It does NOT carry prices: they
resolve from `[model."<model id>"]` in `models.toml` (or the model id's `[provider."<p>".model."<id>"]`
override when the profile names `provider = "<p>"`), and the effective `factor`-scaled rates are
what advice uses. A profile that repeats a price key (`fresh`, `cache_read`, `output`,
`cache_write`, `write_fraction`) for a model the table already prices refuses (one price for one
model has one home); explicit price keys are accepted on the profile only for a model the table
does not declare, and an unknown model with neither a table entry nor explicit prices refuses
naming the file, table and key. Optional `cache_write` is its total per-million price and
requires an explicit `write_fraction`; a positive `write_fraction` requires `cache_write`. The
effort enum is `off|minimal|low|medium|high|xhigh|max`. Unknown keys or tables, duplicate
profile ids, invalid numbers and invalid enums refuse at load with exit 2 and a message naming
the file, table and key. If `[[role_profile]]` is absent, no model profile is assumed.

Run the verbs against the committed reference inputs:

```bash
agctl context analyze --scenario examples/context/scenarios.json --json
agctl context advise --config examples/context/advice.json \
  --events examples/context/events.jsonl --session impl-live --json
agctl context advise --config examples/context/advice-pi.json \
  --pi-session tests/context/fixtures/pi-session-v3.jsonl --role implementer --json
agctl context advise --config examples/context/advice-pi.json \
  --claude-session tests/context/fixtures/claude-session-clean.jsonl --role implementer \
  --start-point 4 --json
AGCTL_TOML=examples/context/agctl-context.toml agctl context advise \
  --config examples/context/advice-profile.json \
  --events examples/context/events.jsonl --session impl-live --profile impl-example --json
agctl context replay --config examples/context/replay.json --json
agctl context lifetime --claude-session \
  tests/context/fixtures/claude-session-lifetimes.jsonl --role controller
agctl context lifetime --events examples/context/events.jsonl --json
```

`context lifetime` needs no configuration and emits `context-lifetime/1`. It reports one row
per resume-to-yield interval (decision §4g), keyed by `(role, model, effort, blocks, task
class)`; an interval that belongs to a subagent is its own row. The committed Claude fixture,
which carries one subagent request between two main-chain intervals, prints:

```text
synthetic-lifetime-session sidechain=no: interval 1 seq 2-6 closed by handoff_complete; 2 requests, tool_calls 2; fresh 30 cache_read 10 cache_write 0 output 3; role=controller model=synthetic-lifetime-model effort=unknown blocks=unknown task_class=unknown
synthetic-lifetime-session sidechain=no: interval 2 seq 9-10 closed by handoff_complete; 1 requests, tool_calls 0; fresh 30 cache_read 0 cache_write 0 output 3; role=controller model=synthetic-lifetime-model effort=unknown blocks=unknown task_class=unknown
synthetic-lifetime-session sidechain=yes: interval 3 seq 7-8 closed by handoff_complete; 1 requests, tool_calls 1; fresh 5 cache_read 0 cache_write 0 output 1; role=unknown model=unknown effort=unknown blocks=unknown task_class=unknown
```

The subagent row says `sidechain=yes` and is not pooled with the parent's rows. Its
`role`/`model` are `unknown` because a sidechain interleaved into a main-chain transcript has
no `session_start` of its own -- the parent's identity is not borrowed for it. `effort`,
`blocks` and `task_class` are `unknown` for every row today, with the reason in the JSON
report's `derivation`: neither adapter emits them, so the verb states what it cannot derive
instead of substituting a guess. `tool_calls` is `unknown` in `examples/context/events.jsonl`
because that reference file states no tool-call counts; the transcript adapters always do.

Without `--profile`, advice JSON must include `pricing`, `context_window` and `output_reserve`;
`history_miss_fraction` must be supplied unless measured `new_tail_tokens` make it identifiable.
With `--profile`, profile values fill only fields omitted by the advice JSON. JSON values take
precedence. The event session's role and model must match the selected profile. Every command
supports agctl's global `--json`: `analyze` emits `compaction-batch/1` with nested
`compaction-simulation/1`, `advise` emits `compaction-advice/1`, `replay` emits
`compaction-boundary-replay/1`, and `lifetime` emits `context-lifetime/1`. An unknown observation is `null` with a reason; an infeasible
forecast has `feasible: false`, `cost_usd: null` and a reason. Advice never changes hard harness
policy.

The paste-ready Pi and Claude commands above read committed **synthetic** fixtures; neither
uses an operator transcript. `--events`, `--pi-session`, and `--claude-session` are mutually
exclusive. Both transcript inputs require `--role` because neither file declares agctl's role;
`--session` is optional and, when supplied, must match the transcript's session id. Pi accepts
version 3 and refuses missing model changes or later model switches. Claude maps its four usage
classes directly, emits one request per `message.id` (one line per content block is one
response), skips `<synthetic>`/API-error placeholders, refuses mixed session ids and model
switches inside the observed segment, and treats omitted cache counters as zero. A real
transcript begins warm (a cached system prompt reused across sessions), so the observer needs
a segment: `--start-point LINE|UUID` takes a 1-based line number or the `uuid` of one entry,
and the segment boundary is the caller's; without it the cold-successor refusal names that
option. The fixture command above starts the observed segment at line 4.

Claude `compactMetadata` numbers are read separately with `read_claude_compactions`; its canonical marker is `in_place_compaction`, which invalidates
cross-session matching. Marker strings in thinking/tool-result blocks or attachment/system
entries are refused; only exact `AGCTL_STATE v1 ...` lines in user text become markers. These
failures and malformed JSON or marker lines exit 2 with the transcript file and line.

Pi `usage.output` is mapped directly to normalized output, with `usage.reasoning` already
included in that documented output count; `input`, `cacheRead`, and `cacheWrite` remain the
exact exclusive input counts. A cost total with `totalFromProvider: false` is a local estimate
and is treated as absent, never free. Provider-confirmed zero is also absent. Reports preserve
the unavailable-cost reason and reprice from the configured assumptions. The adapter does not
change the `--json` schemas.

The advice JSON accepts the sample-count overrides `min_growth_samples`, `recent_requests`, and
`min_reset_samples`. `pending_prompt_tokens` is optional and is reported unavailable when absent.
`successor` may state direct `ready_context` and `orientation_cost_usd`, or a planned `orientation`
array of `fresh_tokens`/`output_tokens` plus `orientation_miss_fraction`. It may also state
`handoff_mode` (`embedded` or `separate`), `handoff_output_tokens`, `handoff_fresh_tokens`, and
`extra_cost_usd`. An absent successor is estimated from complete paired handoff/orientation
history; insufficient pairs report unavailable.

An analyze scenario requires `name`, `pricing`, `orientation`, `workload`, `context_window`,
`output_reserve`, `current_context`, `horizon`, and `orientation_miss_fraction`. Pricing requires
`fresh`, `cache_read`, and `output` per-million rates; `cache_write` is its total rate and needs
`write_fraction`. Workload requires `growth`, `output_tokens`, `miss_probability`, and
`miss_fraction`; `extra_fresh_tokens` states any replaced fresh tail. Each orientation step names
`fresh_tokens` and `output_tokens`.

Replay JSON names `pricing`, `context_window`, `output_reserve`, `current_context`,
`history_miss_fraction`, `initial_growth`, `fixed_threshold`, and `units`. Each unit names `steps`,
`successor`, `estimated_requests`, and `estimated_growth_tokens`; each step names `growth` and
`output` (plus optional `replaced_tail`). A replay may contain at most 500 units.

Each normalized request event must state `fresh_input`, `cache_read`, `cache_write`, `output`,
and `prompt_tokens`; use an explicit `cache_write = 0` when none were billed. An omitted count is
unknown and the event file is refused rather than priced as zero.

## 9. Dynamic compaction point inputs (DESIGN §12, planned)

There is no paste-ready command for this yet; the shape the planned advice accepts is the one
the model in [`CONTEXT-ECONOMICS.md`](CONTEXT-ECONOMICS.md) already reads: a per-model limit
(`context_window`, `output_reserve`), the effective resume floor `B` after orientation, the
recent average growth per call, and the boundary spacing `(k, d)` derived from historic
`semantic_boundary` markers. The session message the hook will emit for any role carries the
dynamic figures:

```text
[ctx 155k | floor 85k (harness 38k + resume 47k) | growth 1360/call | optimal compact 187k |
 next boundary +9k (7 calls) | overshoot cheaper: continue | ceiling 1M model limit]
```

Config carries only the per-model limits; `inform`/`urge`/`force` thresholds and the optimum
are computed per session. Do not put a second fixed token number in a script or in `agctl.toml`
(one source, no literal defaults).

## 10. A controller's own compaction: prepared publication (Pi) and deferred registration

**Pi controller at a boundary** — persist the handover and end the turn; `agent_end` compacts only
against the prepared publication receipt:

```bash
scripts/controller/ctl compact --self --no-resume \
  --state-dir .controller-state/<topic> --topic <topic> --keep 'marker-prefix:## <heading>' \
  --session-id "$CTL_SESSION_ID" --operation-id "compact-$(date -u +%Y%m%dT%H%M%SZ)" \
  --guidance compact-guidance.txt --prompt compact-prompt.txt --spec - <<'SPEC'
=== HANDOVER ===
## RESUME HERE #<next> (<UTC stamp>, <topic>) SUPERSEDES #<prev>
FIRST ACTION: <exact next step>
=== GUIDANCE ===
=== PROMPT ===
FIRST ACTION: read .controller-state/<topic>/HANDOFF.md (newest block) in full, then run scripts/controller/resume-read.sh <topic>.
=== STATE ===
## <dated heading> — <this boundary>
SPEC
```

That writes `<write_base>/compact-prepared/<sid>.json` (schema `agctl-compact-prepared/1`) after the
handover and STATE landed, and echoes its path as `prepared_receipt` in the JSON receipt. `agent_end`
consumes it only when it is bound to this session (`CTL_SESSION_ID`), has a non-empty `operation_id`
and a positive `handover_number`, and the handover file still carries `## RESUME HERE #N`; without it,
the extension refuses to compact on fill alone and says so. Success is confirmed only by a measured
post-reset fill below the shared threshold (`PI_CTL_COMPACT_AT`, else `force_tokens`); an ineffective
reset reports `[Compaction INEFFECTIVE]`. `PI_CTL_EMERGENCY_COMPACT=1` is the operator-authorized
bypass with its own explicit `emergency` outcome.

**Managed launches and deferred registration.** `claude-window.sh`, `pi-ctl-launch.sh` and
`pi-ctl-wait.sh` continue the `ctl-start.py commit` contract after readiness: the pane exports
`CTL_REGISTER_DEFERRED=1`, so the Claude `SessionStart` hook (matcher `startup|resume|compact`) and
the Pi extension deliver orientation without writing `sessions/index.tsv` or seeding the prepared
session directory until the waiter commits. `ctl-start.py commit --operation-id <id>` echoes the id
in its TSV result for a retrying caller (the row-comparison guard still decides).

## 11. Placement handles: `agctl handle list|start|steer|state|stop`

`agctl handle` places a steerable agent through the ONE selection rule (DESIGN §14). `start`
builds the resolved launch spec (the same `selection.select` call `agctl select` makes), starts the
handle's Pi driver and writes one durable record at `<CONTROLLER_HOME>/handles/<id>.json` (schema
`agctl-handle/1`, `protocol_version` 1). `list` and `state` are read-only; `steer` reports a
positive delivery receipt and exits 2 unless the driver's journal confirms delivery; `stop` exits
2 unless the record became `exited`. Every refusal exits 2 naming its reason.

```bash
agctl handle list
agctl handle start --topic review --role reviewer --prompt 'review the change'
agctl handle start --topic demo --role implementer --route review-sol \
  --id demo-impl --prompt 'carry on' --json
agctl handle steer --id demo-impl --text 'keep going with the review' --wait 60
agctl handle state --id demo-impl --json
agctl handle stop --id demo-impl
```

`--route` is a NAMED route: honoured when it can be served, refused (exit 2) naming the ask and
the obstacle (exhausted account, credential not ready, undeclared) otherwise. `--hint` is a
HINTED route: the policy winner may substitute for it and the substitution with its reason is
printed on the start line and stored on the spec under `substitution`. `--role` is one of
`controller, implementer, reviewer, series-reviewer`; `--session-kind` is `controller` or
`spawned` (default); `--policy-role` picks the `[[selection]]` policy role when it differs from
the role. `start` needs `[[selection]]` policies and the provider/route/account registries in
`agctl.toml` and the usual layers; `--registry`, `--routes-registry` and `--accounts-registry`
override each file, `--limits-json PATH` supplies allowance observations collected earlier, and
`--driver`, `--runs-dir`, `--pi-bin`, `--session-dir`, `--pane`, `--conversation`, `--state-root`,
`--python` adjust the placement recorded on the handle. Only the Pi adapter supports placement in
this change; a route that places on `claude`, `codex` or `opencode` refuses naming the obstacle.
