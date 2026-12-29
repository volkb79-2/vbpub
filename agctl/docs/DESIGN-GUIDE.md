# agctl — design guide (why it works this way)

This file records **why** agctl's choices are the way they are, so the next agent does not
re-argue a settled question. It carries no code claims; the feature surface is in
`README.md`, adoption steps are in `CONSUMERS.md`, and the authoritative contract is
`docs/design/agctl/DESIGN.md` at the repository root.

## Every reader shares one rule

`agctl` reads what already exists and never invents a value. Every reader in this package is
built on the same rule: a field either has an authoritative source, or it says `unknown`
with that source and its observation time. A default is legitimate only when it is a policy
choice correct in the absence of information — never when it stands in for a fact that exists
somewhere else (root `AGENTS.md`, "Defaults and fallbacks are hazards").

## Review paths are classified before they can hide a run

The shell readers distinguish a regular `<run>.review` receipt from the legacy `<run>.review/`
material directory, and classify `<run>.review-d/` as current material. `agctl` must make the
same distinction before its generic directory/file scan: `Path.is_file()` and `Path.is_dir()`
follow links, while both return false for a dangling link, so skipping entries first would turn a
`.done` plus legacy directory or dangling receipt into an ordinary `ended` run. The scanner uses
`lstat` classification, exposes each spelling's class, annotates estate run details, and fails
closed for legacy material or anomalies. Current material alone is informational and does not
replace the child's `.done` result. The rejected alternative was treating every directory as
absence: it disagreed with the shell readers and certified the wrong ended state.

## Provider, account, route — three words, three jobs (DESIGN §5.1)

An account word alone (`volker`) was the old unit of routing, and it was the wrong unit: it
names a subscription, not a thing to launch. The operator's tuple is
`(harness, provider/account, model, effort)`, so the registries are split by lifetime and by
narrowness:

- **A provider** is a *service and its protocol* — `openai-codex`, `opendesign`,
  `openrouter`. It changes rarely and is the same for every operator.
- **An account** is a *subscription or credential within that service* — `volker`,
  `github2`. Two OpenDesign accounts do **not** become two provider ids; they are two
  accounts of one provider, because the service, its base URL and its protocol are identical.
  Splitting them into fake providers was rejected: it would make the capability table and
  every status row wrong about which service is being called.
- **A route** is an *assignment*: which provider, which account, which model, which effort,
  and which harnesses may consume it. It changes per machine and per subscription.

The rejected alternative was one flat `[route.*]` table carrying `harness`, `key_var`,
`family`, `window` and so on (rev 4). It hard-codes the harness into the identity, cannot
express "the same assignment is valid for pi now and Claude Code later", and duplicates the
service facts once per route.

## The registries are arrays of tables, so an id is never a key (`schema_version = 2`)

Every entry in both files is an **array-of-tables element** — `[[provider]]`,
`[[provider.account]]`, `[[route]]` — naming itself with `id = "..."`.

The reason is a measured TOML asymmetry. `tomllib` splits an unquoted table header on dots, and
the two id shapes do not behave the same way:

| header | parses to |
|---|---|
| `[provider.openai-codex]` | one provider key: a hyphen does not split |
| `[provider.gpt-6.2-sol]` | `provider.gpt-6` → `.2-sol`: two levels, no service fact |
| `[provider."gpt-6.2-sol"]` | one provider key |

So the rule "quote every dotted id" was written from one shape of id and was false for another;
it cost four commits in P01 and left a human remembering when quoting is mandatory. The rule was
correct, and it was still the wrong place to put the burden.

With arrays of tables the id is a **value** (`id = "gpt-6.2-sol"`), and a value has no
key-splitting rule. There is nothing to quote and nothing to get wrong, for any id, for any
future id — including model names, which appear as `model = "gpt-6.2-sol"` where they were always
a value.

The quoted-key guard is **deleted**, not kept as a belt: it can no longer fire, and a check whose
message states more than its predicate is worse than no check at all (the "a check is only as
strong as what it actually compares" rule). The old root-table shape (`[provider."a"]`) is not
silently accepted either — it is refused as the *schema 1 shape*, with the arrays to write
instead.

**What the grammar takes away, and how it is paid for.** `tomllib` refuses a repeated *key*
(`[provider."a"]` written twice), but two `[[provider]]` elements carrying `id = "a"` are two
distinct array elements and both parse. The loader's docstring used to describe the *parser's*
guarantee; under this grammar the module must own the check, so a duplicate provider id, a
duplicate account id *within one provider* and a duplicate route id are refused by predicates
this package writes and tests. The same account id under two different providers stays legal —
two services really do have an account called `volker` — because a check that refused both
directions would refuse a legitimate document to protect nothing. An orphaned
`[[provider.account]]` (written before any `[[provider]]`, which TOML attaches to nothing) is
refused by its own **name**, never by array index: an index is not something a reader can act
on, and the neighbouring failure mode — an account silently joining the *previous* provider — is
exactly what naming it prevents.

Rejected alternatives: **YAML** (PyYAML is a third-party dependency in a stdlib-only package,
and YAML adds implicit-typing hazards of its own for no gain); **auto-migrating schema 1 to
schema 2** (it turns a deliberate operator decision into an invisible rewrite, so the file is
refused with the version found and the shape to write); **keeping quoted root tables** (the rule
they impose is the defect this grammar removes). The measurement table and the operator's
decision are recorded in `.controller-state/agctl/DECISION-rev6-array-of-tables.md`.

## `effort` is required on every route, and `default_effort` is documentation (DESIGN §5.4)

The operator chose **"Every route fully explicit"** (2026-12-05 06:22Z). The earlier rev-5
wording ("effort defaults on the provider; a route may declare its use-case default")
permitted exactly the inheritance that answer rejects, so it was superseded on the record
rather than quietly reinterpreted: `effort` is a required field, and the loader refuses a
route without it.

`default_effort` survives on a provider for one honest reason — a human writing a new route
wants to know what the operator would pick — and it is labelled documentation that no launch
reads. The status view says "documented default (not inherited)" so nobody can mistake it for
a live value. The rejected alternative was deleting the field; keeping it as labelled
documentation is cheaper than re-deriving the operator's intent per route.

## The capability table refuses instead of trusting configuration (DESIGN §5.2)

"Which services can this harness even speak to" is a property of the **pair**, not of the
route and not of the provider. A route listing `harnesses = [...]` is a claim; the table
decides whether the claim is possible, at load, naming the accepted pairs. The one
`HARNESS_DIALECTS` table in `capability.py` owns these claims: Pi accepts `openai-codex` and
`openai-compatible`, Claude Code accepts `anthropic` and `openai-compatible`, and Codex has no
enabled pair in this milestone. Protocol compatibility alone proves nothing: an
`openai-completions`-shaped endpoint that accepts a request is not evidence that a harness's
stream parser, resume handling and outcome classifier work against that provider.

Provider validation needs the dialect names used by at least one pair, so `DIALECT_NAMES` is
derived from `HARNESS_DIALECTS` rather than maintained as a second literal. This is the boundary
that prevents a supported pair from being rejected by provider loading. Route loading still
checks the specific `(harness, provider.api_dialect)` pair; a provider's protocol is not a blanket
capability for every harness. The effort vocabulary is independent and is not widened by this
change. The [harness matrix](HARNESSES.md#1-launch-and-drive-a-session) records both surfaces.

Rejected alternatives: duplicating the dialect list would let provider validation drift from
the pair claims; trusting route configuration and letting a bad pair fail at launch converts a
synchronous, cheap refusal into a run that burns quota to discover the mismatch.

## Credentials: inherited environment first, optional file second (DESIGN §5.1)

The operator's rule is env-first with an explicitly referenced file as an additional source
(`~/.env.ai` today). The order is fixed: if the variable is already in the inherited
environment, that value is used and the file is not consulted. The file is a fallback for a
context that does not export it (a fresh shell, a cron-like launcher), not an override.

Only the selected variable is ever passed on, and no value is printed, recorded or placed in
a run record — including in error messages, which name the variable and the file but never
the value. A missing credential is a refusal, never an empty string: an empty API key fails
later at the provider with a message that does not say which variable was missing.

Rejected alternatives: (a) the file wins — an inherited, deliberately set value would be
silently ignored; (b) resolving every key up front — it widens the process environment for
no gain and invites a leak into a child.

## Shipped defaults, live overrides, and the legacy layer (DESIGN §5.1)

`providers.defaults.toml`, `routes.defaults.toml`, `accounts.defaults.toml` and
`models.defaults.toml` are committed as the **product defaults** and ship as package data. The
name is the contract: `*.sample` read as "copy this before you can start", while
`.defaults.toml` says what the file is — shipped with the wheel, replaced on every release,
overridden per file in `~/.config/agctl/`. `models.defaults.toml` carries the per-model price
table (DEC-016); it is resolved on demand and its legacy/shipped-default warning is emitted
only when a `[[role_profile]]` actually resolves its price from it.

`config.resolve` is the ONE place a named file is chosen, and its order is the decision:

1. `--registry` / `AGCTL_TOML` — an explicit caller value beats everything (L8);
2. `~/.config/agctl/<name>` — the operator's live-config home, and it wins;
3. `$CONTROLLER_HOME/<name>` — the legacy location, read with a `[WARN]` naming the file and
   again naming the pair when `~/.config/agctl/` shadows it;
4. the shipped `<name>.defaults.toml` — read with a `[WARN]` naming the default.

Why this order, and what each alternative cost:

- **`~/.config/agctl/` first is the operator's decision (2026-12-16)** and it is what makes
  the layer honest. Before AGC-45 nothing in `src/agctl/` mentioned `XDG_CONFIG_HOME`; the
  code read `$CONTROLLER_HOME` and a file placed in the agreed home did nothing — *silently*.
  An ignored override is worse than no override, because the operator believes it took effect.
- **The legacy layer is read, not refused.** A migration that stops working the moment the
  package updates is a migration nobody runs on a live host. Reading it second, with a warning
  that NAMES the file, keeps every existing host working while making the move visible; the
  warning stops when the host moves its own files, which is the operator's to do (AGC-45's
  "not in scope": the tool does not move them).
- **The shipped default is the last layer, with its own warning.** This is the one place the
  earlier rule ("a missing live file is a refusal") changed: a fresh install must be able to
  price and launch the models it lists with no operator action, so absence resolves to the
  shipped default. The warning is what keeps the old refusal's *value*: a host that believes
  it configured something it never did sees `[WARN] … is the SHIPPED DEFAULT` on every run.
  "Refuse on absence" and "invent on absence" were the two rejected alternatives: the first
  makes a first run fail, the second is the silent-invention anti-pattern with no name attached.
- **`--registry /x/routes.toml` keeps its own pairing rule.** An explicitly named routes
  registry takes `providers.toml` from *that* file's directory and refuses by name when it is
  absent: the caller named a directory, so the companion is a fact, not a guess. Joining
  `routes_path.parent` for the *live* case would be a second rule — and it reads the wrong
  name once the path is the shipped `routes.defaults.toml` (which is how the two readers would
  drift apart).

The warnings go to stderr, never into the data stream, so `--json` stays parseable.

## Two flat verbs, not a `providers show` hierarchy

This package registers `agctl providers` and `agctl routes` as two flat read-only verbs,
deliberately not `agctl providers show` / `agctl routes show` sub-commands. The approved design
names `agctl status providers` and `agctl limits` as the *later* availability surface
(DESIGN §5.3), and a nested `show` verb now would either pre-empt that vocabulary or force a
rename later. A flat verb that prints the loaded registry is the smallest surface that lets an
adopter check their two files, and it keeps the JSON schema ids aligned with the ones the
package already uses (`agctl-estate/1`, `agctl-run/1`, so `agctl-providers/1` and
`agctl-routes/1`).

Rejected alternative: one `config` verb with `--providers/--routes` switches. It hides two
documents with different lifetimes behind one name, and makes an unknown-selector refusal
ambiguous.

## Availability is read-only and never gates a launch (DESIGN §5.3)

The operator needs to choose efficiently several times a day, which makes a status view
necessary; it does not make it authoritative. A status surface that blocks or selects a
launch turns an advisory observation into a gate, and the service's generation endpoint
remains the only authority on whether an actual launch succeeds. Readiness, model facts and
stated resets are reported with source and observation time; a figure without a reader is
`unknown`, never inferred from an old local record.

## The digest is a subscription of the SESSION, not a watcher

A controller's monitors used to be prose: a gate verdict, a run that ended and nobody acted on,
a stalled run, a blocked tool call — each had to be POLLED, and each died with the context
window. Three pieces already existed and nothing JOINED them: `estate.py::render_header` is
deterministic by construction (fixed order, bucketed ages, no moving timestamp), so an unchanged
estate prints byte-identical text; the `PostToolUse` hook already injects bounded
`additionalContext` on every tool call; and `jobs.py` is a registry that outlives a session.

The join is `agctl estate --digest` plus a record of what the session cares about, and the
delivery happens on the hook that exists. What that buys is the claim the whole design rests on:
**silence means nothing changed** — not "nobody looked".

Rejected alternatives:

- **A detached watcher per session** needs a delivery path anyway, adds a process per session,
  and a fixed poll re-reports the same FAIL every minute: noise, not signal.
- **A `watch` verb the controller runs** is polling again, and a busy controller forgets — it
  fails exactly when it matters.
- **Per-event delivery** taxes every turn for one fact. The bucket (`context.controller.estate_batch_seconds`
  in `agctl/src/agctl/controller.defaults.toml`, overridable per caller
  with `CTX_ESTATE_BATCH_SECONDS`) is what makes a gate finishing, a branch merging and a lease
  freeing in the same minute ONE digest.
- **A second format** for the digest: it is the SAME `render_header` text plus its section, so
  the two readers cannot drift.

Two consequences are binding rather than nice:

- **Silence must be earned.** An unchanged estate is silent, so a collector that cannot run,
  exits non-zero, prints nothing, or times out would be indistinguishable from a dead watcher.
  The hook prints `ESTATE FAILED: <bounded reason>` once per distinct failure instead.
- **The hook runs on every tool call**, so the collector result is CACHED in
  `<state>/hooks/estate-<session>-<who>.json` and refreshed at most once per bucket; the first
  successful collection records a silent BASELINE, so "silent" always has a collected fact
  behind it. A blocked tool call is recorded by `PreToolUse` as ONE content-free line (tool and
  a bounded reason, never the call's arguments) and reported in the next digest; nothing in the
  hook ever auto-approves it.

**Status:** steps 1-5 of `docs/design/agctl/DECISION-2026-12-16-monitor-subscriptions.md` are
implemented; no controller session has yet run with the hook wired (that is a live-host fact,
not a gate one).


## Context economics uses explicit cold starts and finite boundaries

`agctl context analyze|advise|replay` reads scenario JSON or normalized event JSONL named by the
caller. The guide for what ships is [`README.md`](../README.md), copy-ready configuration and
commands are in [`CONSUMERS.md`](CONSUMERS.md), and the full equations and examples are in
[`CONTEXT-ECONOMICS.md`](CONTEXT-ECONOMICS.md).

### Pi session adapter

The persisted Pi transcript adapter makes the observer reproducible from a named file through
`advise --pi-session PATH --role ROLE`. It accepts Pi session version 3 and refuses other
versions. It requires `--role`, since the transcript does not identify agctl's role. It selects
the model active before the first finalized assistant request, refuses a missing model change,
and refuses a later model switch because one observer session has one model. Only the six
versioned `AGCTL_STATE v1` lines
in user messages become observer markers; malformed lines with that prefix are rejected with
their transcript line. Pi's `usage.output` is used as output as documented, including reasoning
tokens; `input`, `cacheRead`, and `cacheWrite` map exactly to their exclusive input counts.
A locally computed `cost.total` (`totalFromProvider: false`) and a zero total are unavailable,
not observed zero-cost requests. The adapter stays offline and leaves the observer's report
schemas unchanged.

### Claude session adapter

Claude Code's JSONL records contain the same four priced usage classes, so its reader maps
those fields into the canonical request shape rather than widening `Observer`. Its role comes
from the caller, while `sessionId` and the first assistant model come from the transcript;
mixed session ids or a later model switch inside the observed segment are refused. Marker
extraction remains limited to exact `AGCTL_STATE v1` lines in user text.

**One request per response, not per line.** Claude writes one assistant line per content
block of one API response and repeats that response's whole usage on every line. The reader
therefore keys a request on `message.id` and emits that row at the group's first line; a line
number is the fallback only for an entry that carries no id, where the group is that one line.
The group's usage is its first member with non-zero `input_tokens`: Anthropic repeats identical
usage on every block line, while the estate's deepseek route writes the counts on the first line
and zero on the later ones. A single-member group is used as it stands, because its counts can be
zero in the input class while still carrying cache or output work. A group whose every member is
zero usage did no work and becomes no request, and a later zero-usage line must never become a
phantom prompt-0 row. Measured on a real
controller transcript: 18,074 assistant lines against 8,860 distinct ids, 2.04x inflation if
counted per line. The committed fixture used to carry no `message.id` at all, so no branch
existed for coverage to flag this.

**Placeholders are not model switches.** Claude writes API-error and empty entries with
`message.model: "<synthetic>"` and zero usage, and **17%** are not flagged `isApiErrorMessage`
(measured 2026-12-17: 17 of 98 such rows across 65 real session files — AGC-58 corrected the old
"about half"); 6 of those 65 files begin with one. Such an entry carries no model identity, so
it is skipped before the one-model assertion and never prices the session. A real model change
is still refused: a normalized observer session has one model.

**A transcript begins warm, so the caller names the segment.** Claude reuses a cached system
prompt across sessions, so a real transcript's first request is warm (measured `input 2 /
cache_read 26,577 / cache_creation 27,094`). `Observer` models a cold successor after a boundary;
a transcript begins mid-life, and these are different objects. Two tempting repairs were rejected:
a warm-start allowance inside `Observer` would weaken an invariant that guards every
live-observer caller for one reader's convenience, and folding the cached prefix into
`orientation` would hide warm tokens inside a number meaning "context before work began".
Instead `--claude-session` takes a START POINT, `--start-point LINE|UUID`, and observes only the
segment from that entry onward; the boundary belongs to the caller, and without a start point the
refusal names the option rather than silently guessing a segment. A start point does not excuse a
warm segment: the observer still refuses a segment whose own first request is cached.

`compactMetadata` is deliberately split: the event stream emits the existing `in_place_compaction` marker, whose Observer behavior invalidates the
session for cross-session matching, while `read_claude_compactions` exposes trigger, pre/post
tokens and duration separately. A new `compaction` tag would duplicate one meaning and bypass
the established invalidation behavior; `session_end` would claim the session finished, which a
compaction does not establish.

The earlier context sketch treated compaction as one fixed handoff charge and used one
break-even count for both long-running and nearly complete work. That hides two different
facts: each productive request rereads a retained prefix at the cache-read or miss price, and
each request also bills new growth plus any replaced fresh tail. A new logical successor starts
cold, so orientation has a multi-request ledger; `B` and reset cost `K` can change with each
successor. The continuous renewal optimum is only a local comparison under a fixed profile.
Finite assignments compare finite forecast totals and do not pay for an unnecessary terminal
successor.

The strict `[context]` table contains only the sample-count defaults
`min_growth_samples = 5`, `recent_requests = 30`, and `min_reset_samples = 3`. They choose how
much evidence advice waits for; they do not declare a token threshold. Each `[[role_profile]]`
names `id`, `role`, `model`, `effort`, `context_window`, `output_reserve`, and
`history_miss_fraction`; its prices resolve from the per-model table `models.toml`
(`models.defaults.toml` shipped, `~/.config/agctl/models.toml` overriding it, resolved through
the same four layers): `[model."<id>"]` carries `input`, `output`, `cache_read` (USD per million
tokens) and an optional `factor` multiplying all rates (DEC-016), and
`[provider."<p>".model."<id>"]` overrides factor and/or rates per provider. A profile names
`provider = "<p>"` to select a provider override; a profile that repeats a price key for a
model the table already prices refuses (one price for one model has one home), and an unknown
model with neither a table entry nor explicit profile prices refuses naming the file, table and
key. Optional `cache_write` and `write_fraction` describe the cache-write tariff. A profile
stores operator-supplied facts and is selected explicitly with `--profile`. It does not discover
the current model or alter harness enforcement. JSON values explicitly supplied on `--config`
take precedence over profile values.

Advice can report an urgent headroom condition without a calibrated economic model, but its
economic recommendation remains advisory. Existing harness policy is the only hard limit.
Unknown pending input, growth samples, successor cost or cache miss rate carries an explicit
unavailable reason. No model result writes state, reads a live session, or contacts a provider.

### Sidechain scoping: `is_sidechain` on every event, and where its value comes from

A consumer that compares lifetimes needs to know whether a span belongs to a subagent or to the
agent that dispatched it, because pooling the two measures a distribution nobody runs. Both
readers therefore put `is_sidechain` on EVERY canonical event, including `session_start` and
every marker, not only on requests.

**Claude's value is the entry's own flag, not a heuristic.** MEASURED 2026-12-17 on this host's
transcripts, keys only: a MAIN transcript carries `isSidechain: false` on its `user`,
`assistant`, `system` and `attachment` entries and no such key on its filler entries
(`file-history-snapshot`, `mode`, `api-request`, ...); a SUBAGENT transcript (Claude writes them
as `<sessionId>/subagents/agent-*.jsonl` beside the session, 984 files here) carries
`isSidechain: true` on those same four types. Absence therefore means "not sidechain traffic",
which is the only reading the file supports, and a present value that is not a boolean is
refused with its line rather than read as truthy. `session_start` takes the flag of the first
entry in the observed segment that states one, so a subagent transcript's own start says `true`;
one response may not mix sidechain and main-chain line groups, because that would make one
request's scoping a guess.

**Pi has no such flag, and the adapter says so.** MEASURED 2026-12-17 over 12 real Pi v3 session
files (3,433 records): the entry types are `session`, `model_change`, `thinking_level_change`,
`message`, `context_edit`, `custom_message` and `compaction`, and no key marks a subagent, a
separate chain or a thread. The only parent-like key is `parentId`, the entry-tree link INSIDE
one session; a tool call is a `toolCall` block on the finalized assistant message with its
`toolResult` message beside it. Pi therefore emits `is_sidechain: false` on every event and a
consumer partitioning on it gets one Pi chain. Reporting `false` here is a measured negative, not
a default: the reader's docstring carries the same measurement.

Requests also carry `tool_calls`, so an interval's tool count is measured rather than assumed:
Claude's `tool_use` blocks summed over the response's content-block lines (1 to 11 per response
measured), Pi's `toolCall` blocks on the finalized assistant message (19 of 19 `toolUse`
messages carried exactly one, and 19 `toolResult` messages matched them), with a `pending`
streaming message skipped before the count so it never counts a call twice.

### Lifetimes: grouping events by resume-to-yield interval

The decision record (§4g of `docs/design/agctl/DECISION-2026-12-PRODUCT-SHAPE.md`) makes a
LIFETIME, not a session, the analysable unit: "the span from a resume (initial or successor)
through productive work to a self-yield, a self-compaction or a session end", with every
`AGCTL_STATE` marker a boundary INSIDE it. `agctl context lifetime` implements exactly those
three enders and nothing else, reusing the vocabulary the adapters already emit:
`handoff_complete` (a completed self-yield), `in_place_compaction` (a self-compaction) and
`session_end` (an end).

`preparing_handoff` is deliberately NOT an ender. §4g calls it a boundary inside the lifetime
and the start of the yielding phase; closing on it as well would report the handoff request as a
lifetime of its own, which measures a handoff rather than a span of work.

An interval is measured by its REQUESTS, because markers carry no token counts. It opens at a
chain's first request or its first request after the previous end, and closes at the next ender;
the ender's own seq becomes the interval's `last_seq`. An ender that arrives before any request
closes nothing, and consecutive enders (`handoff_complete` then `session_end`) close one interval
rather than one plus an empty one. An interval still open at the end of the input is reported with
`closed: false`: a truncated live transcript is a fact about the sample, not an error to hide.

Two smaller choices, and why. The verb takes no `--start-point`: the cold-successor invariant is
a property of `Observer`, which `advise` needs and this verb does not, so observing a whole
transcript's segments is legitimate here and asking a caller for a segment would invent a
requirement. And the verb reads events, never a transcript's raw entries: one boundary concept
(the marker vocabulary) and one event shape serve both adapters, so a second parser cannot
disagree with the first about what a request is.

**The grouping key never guesses.** `role` and `model` come from that chain's own
`session_start`. `effort`, `blocks` and `task class` are reported as the literal `unknown` with
a stated reason, because the canonical event surface carries none of them: Claude does record
`effort`/`perTurnEffort` beside a response (38,038 of 38,051 assistant entries in a measured
sample) and Pi records `message.thinkingLevel`, but neither adapter emits it, and neither harness
records which instruction block or task class produced a session. Emitting effort is a named
follow-up; inventing it -- from the model name, a profile default, or the caller's role -- is
the defect this estate keeps finding, and a comparison keyed on a fabricated effort would pool
the very distributions §4g says must stay apart. `tool_calls` follows the same rule: the literal
`unknown` when any request in the interval omits the count (a hand-authored event file can).

## Non-controller sessions — context economy (DESIGN §11, operator 2026-12-26)

A subagent/spawned session gets the `ctx` notes but no forced yield (marker-only). Measured
2026-12-25/26: two subagents ran to ~500k input; a fork starts at the parent's context.
The combination that keeps tokens efficient with almost-lossless resume or fresh
continuation: (1) prose checkpoints — emit measurement/probe results as prose every ~20
tool calls or at sub-goal boundaries, since `nyxloom-harness extract` can read them later;
(2) self-yield at a sub-goal boundary (PARTIAL + exact next step) so the controller can
compact externally or start a fresh successor for the next sub-goal; (3) a forward-oriented
successor prompt/handoff written just before the session ends, listing only what the
successor will NOT otherwise have (in-flight ids, traps, operator turns, next action) —
written at the end because only then the session knows what was learned and needed;
(4) no `fork` from a large parent context for long subtasks, and weigh a resume of a
near-window subagent against extract-prose + fresh successor.
(5) choose the run environment as a conscious decision before dispatching: an Agent-tool
subagent inherits the parent's pinned worktree and cannot write or git in another worktree, so
work in a different worktree is a tmux-session job launched IN that worktree (`h-claude-job.sh`,
`pi-impl.sh`, `codex-impl.sh`); a SendMessage resume does not change the environment (AGC-89).
Details: `docs/design/agctl/RESEARCH-2026-12-26-subagent-context-lifecycle.md`, AGC-88, AGC-89.

## The compaction point is dynamic per session, not a shared token (DESIGN §12, operator 2026-12-26)

Three reasons the fixed 328k window and a single shared threshold were wrong: the hard limit
is per MODEL; `deepseek-v4.1-flash-1214` and its eco host are stated 1M; and the optimum is a
function of the cost model, not a constant. So the config carries only per-model limits, and
the session message (any role) carries measured, dynamic figures instead of a verdict:
average growth per call, extrapolated optimal compaction point, the overshoot alternative and
the model limit. The practice: at a semantic boundary, weigh finishing the next unit
(`k * growth_per_call` tokens) against paying the cold resume + orientation; an overshoot to
the next boundary can be cheaper than a stop below the continuous optimum when it fits the
window. Finer-grained markers (with context size at each marker and per-source attribution of
the resume package) are what tell the analyzer how far the next boundary is and which part of
the floor is worth trimming (AGC-91).

## Selection policy defaults ship with agctl, and the picker never generates (DESIGN §16, CTL-238)

A fresh install had no `[[selection]]` policy until the operator wrote one, so `agctl select` had
nothing to rank. The shipped `selection.defaults.toml` is a default in the only legitimate sense:
a policy choice correct in the absence of information, read through the SAME resolver as every
other file and named in a `[WARN]` line when used. The alternative (an inline policy table in
`config.py`) was rejected because it would be un-overridable, un-reviewable data in code. One
home, however, is the `routes.defaults.toml` fact `review-sol` = `gpt-6.2-sol`/`medium`: since
the 2026-12-29 alignment it AGREES with `.env.controller`'s `CODEX_MODEL_SOL=gpt-6.2-sol` and
`CODEX_REVIEW_EFFORT=medium` (both configs carry the same review-sol pair). The operator ruling
behind the pair: OpenAI models do scale with more effort, but cost rises with it, so effort
follows task complexity — `medium` is the baseline, and a harder task gets higher effort
(`xhigh`) as a per-launch override (`CODEX_EFFORT` / `CODEX_REVIEW_EFFORT` in the caller env or
the picker's `--effort`), never as a second static default. The picker applies the policy pair
for the launch it picks; the codex job wrapper prints a divergence line only when a picked pair
actually differs from that configured default (so the normal equal pair prints none).

The picker (`ctl pick`, DESIGN §16.2) is probe-free by construction: a selector that probed for
allowance would spend the very window it is choosing against. It reads only already-collected
documents or the read-only Codex RPC; `AGCTL_LIMITS_JSON` replaces live collection so tests and
fixtures never touch the network, and `ctl-limits.sh --probe` is never called. The document join
(`agctl limits --from-shell`) is PURE and attributes by the account's `auth_home`, not by a
route name: naming a home twice must not make one label `unknown`, because `unknown` is an
eligible class that could silently win, and a renewed window's old percentage must not be read
as the present state.

The picker's exit 2 is a FALLBACK contract, not a launch failure: no eligible route, an
unusable limits document, or an absent picker leaves the launcher's configured static default.
`CTL_PICK=off`, a resume, and a caller-named route key all skip the picker deliberately (silent);
only a consulted-and-refused picker prints ONE explanation line. Caller-origin is decided by
`agent_role_origin` rather than by variable non-emptiness, because a `.env.controller` or host
value is a default that a picker may replace, while a value a caller or a review wrapper
exported is the caller's decision. The review wrappers skip the picker for exactly that reason.
