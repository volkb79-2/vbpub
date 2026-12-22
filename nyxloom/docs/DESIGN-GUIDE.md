# Nyxloom design guide

The README describes the shipped surface; [`CONSUMERS.md`](CONSUMERS.md) shows
how to adopt it. This document records the reasoning behind the release-facing
test contract.

## Why the broad CLI lane measures branch coverage

Nyxloom's primary lane covers the complete CLI package in `tester-unified` and
is judged by Assay. Line coverage alone can execute a decision while leaving
one outcome untested, so the lane now passes `--cov-branch` and requires the
same 100% whole-source floor for both lines and branches. The narrower
`session-extract` lane already carried branch, mutation, and canary evidence;
the broad lane now has a consistent minimum reach contract.

Hypothesis remains appropriate for pure CLI and configuration invariants where
input families are broad. Schemathesis is outside the CLI-only lane because
Nyxloom does not expose an owned HTTP/OpenAPI contract there.

## The cli-extended wheel ownership boundary

Nyxloom 0.10.0 included `cli_extended/` files in its wheel while the separately
installed `cli-extended` distribution installed those same paths. Pip records
each wheel's file list independently; it does not track shared-file ownership.
On upgrade, pip removed Nyxloom 0.10.0's files and kept the `cli-extended`
distribution metadata because its version still satisfied the dependency. The
metadata then described a package whose import files had been deleted.

Nyxloom 0.10.1 removed the duplicate files from its wheel, which is the correct
steady-state ownership model. An environment that already has 0.10.0 must
reinstall the trusted `cli-extended` wheel after upgrading Nyxloom once. Later
upgrades from a clean 0.10.1 install do not need this repair. The
[consumer guide](CONSUMERS.md#upgrade-from-nyxloom-0100) gives the ordered
commands.

## CLI identity, help, and bootstrap

Each human command has one cli-extended registry that owns its parser, help,
usage, and dispatch. `nyxloom`, `nyxloom-harness`, and `nyxloomctl` report the
same Nyxloom wheel version with their own executable names. Bare invocation
prints complete help and exits 0, matching the shared CLI contract. `--help`,
`help`, `help <verb>`, command help, and version paths do not create host log
files; `-h` is intentionally absent. Command-local errors include the relevant
generated help, so examples and accepted syntax share one declaration source.

The parser finishes before logging setup. Local authoring and harness commands
use an in-memory diagnostic path; `nyxloomctl` uses the host log for actual
operator work. This keeps `nyxloom lint`, session extraction, and display paths
usable from a project checkout without creating unrelated host state.
`--debug` and `--verbose` select debug verbosity, while `--log-level` accepts
`error`, `warn`, `info`, or `debug`; `NYXLOOM_LOG_LEVEL` supplies the default.
`--traceback` controls unexpected-exception tracebacks separately.

The large `nyxloom-harness extract` option set is grouped by the operator's
task: session source, window selection, included content, output, redaction
and task context, and live following. This uses cli-extended's native option
groups, so parsing and grouped help still come from the same declaration.

## CLI grammar and closed values

Parser declarations derive closed values from their owning sources: backlog
statuses come from the managed-entry model, finding kinds and severities come
from the finding registry, and notification/event sequence cursors are parsed
as integers. Finding `--field` values are checked for `KEY=VALUE` syntax with
a non-empty key before dispatch. This keeps generated help, accepted syntax,
and domain validation aligned; a typo or malformed value gets a usage error
with command help instead of looking like an empty result or reaching a
partially prepared handler. The [CLI reference](CLI-REFERENCE.md#option-declaration-matrix)
lists each option's effective omission, type, choices, placement, and effects.

## CLI boundaries and safety choices

The user-facing command surfaces follow who is working and which files the
command targets:

- `nyxloom` edits one project's trove and offers the read-only `usage report`
  query over local Claude Code transcripts. Both work without project
  registration or a daemon.
- `nyxloom-harness` searches, discovers, and extracts session files and
  stores. It does not load the Nyxloom project registry or initialize host
  state.
- `nyxloomctl` handles local host operations such as registry, workflow state,
  routes/models, credentials, all-project lint, and local `daemon` control.
  It is not a remote API client. The dashboard remains the HTTP/SSE client.
- `nyxloomd` is a service-manager executable that starts the existing daemon
  lifecycle in the current container; it is not another interactive CLI.
  Its only arguments are side-effect-free `--help` and `--version`; unknown
  options fail before registry or daemon initialization, so a diagnostic typo
  cannot accidentally start service work.

The split keeps common skill entrypoints dependable when the daemon is down,
while making host-wide actions visibly distinct from project-local authoring.
The exact command ownership and old-to-new command map are in the
[CLI reference](CLI-REFERENCE.md#current-command-and-option-contract).

`nyxloom lint` checks the current checkout, discovered from the working
directory or explicit file paths. `nyxloomctl lint` preserves the registered
project scan. A project author therefore does not need to register the project
with a local daemon host just to validate a handoff.

## Local usage report

`nyxloom usage report` is a read-only analytics query over Claude Code's local
project transcripts. It is a separate workflow from `nyxloom-harness
extract-report`: that command summarizes one selected source file, while this
command selects a UTC time window across session files and attributes requests
to sessions and nested subagents. D-022 deliberately selects the additive
`nyxloom usage report` spelling. Its handler calls the pure
`session_extract.usage` query service; it does not initialize project or daemon
state. Reports are query results; the only persisted usage state is an
explicitly entered, private operator UI anchor, recorded as the narrow D-023
exception to D-022.

File-local stream blocks are grouped by request ID, falling back to message ID
only when request ID is absent. The loader verifies model, effort, usage and
other request metadata before choosing the final stream row. A conflict
excludes the group and appears in `conflicts` and coverage warnings. Request
IDs are never global: copied prefixes are merged across files only when
session ID, message ID, normalized UTC timestamp, model and the complete usage
tuple all match. The call retains opaque source IDs, line provenance, stream
block count, all distinct request-ID aliases, copied-source count and whether
any copy came from a fork.

Parent edges use the shared resolver also used by `list_agents`: a consistent
`parentAgentId` wins, then a unique `toolUseId` owner. Missing and ambiguous
edges remain in `lineage_edges` and in an explicit unattributed tree branch;
`spawnDepth` describes a node but never invents its parent. `isFork` and
sidechain calls are retained.

The frozen JSON `usage-report-v1` contract is the renderer source. Its top-level
`calls` array is the exact deduplicated ledger, including every token class,
model, effort, speed, service tier, inference geo, context size, timestamp,
opaque provenance and stable call ID. `nodes` reference those call IDs and
carry exact self and subtree totals. `lineage_edges`, `events`, conflicts,
coverage warnings, labels and reserved price, anchor and chart extension slots
are also part of the versioned shape. CSV is intentionally a flat call ledger:
one report metadata row followed by one row per call; it does not substitute
overlapping subtree rows for calls. Its `conflicted` column exposes the
deterministic representative status. Table, HTML and PDF show conflicted-call
counts on visible node rows; JSON and CSV retain call-level identity.

CSV quoting alone does not stop spreadsheet formula evaluation. At the CSV
serialization boundary, Nyxloom prefixes every text cell beginning with `=`,
`+`, `-`, `@`, tab, or carriage return with one single quote. This covers
labels and identifiers across all text columns; numeric values remain numeric,
and JSON output is unchanged. The [consumer guide](CONSUMERS.md#report-claude-code-usage)
shows the CSV export and its spreadsheet-safe text behavior.

Coverage diagnostics retain both lost-data warnings and successful merge
counters. `partial` is true when malformed, unavailable, incomplete, or
unattributed source data prevents a complete report. Ordinary stream-block and
copied-prefix deduplication remain visible diagnostics but do not make an exact
merged call ledger partial by themselves.

The v1 event-kind vocabulary is `compaction`, `api_rejection`, and
`unexplained_drop`. A compaction event comes only from a structural
`system.compact_boundary` record; a `user.isCompactSummary` record is paired by
`parentUuid`, with only its timestamp retained. An API rejection comes from an
`isApiErrorMessage` record. Structured `quotaLimits` or
`apiErrorParams.rate_limit_info` values map exact `five_hour` and `seven_day`
values to five-hour and weekly threshold events and preserve their observed
`resetsAt` epoch. A rejection remains a threshold event, never a percentage or
capacity anchor. Other rejection classes remain unknown. A context-size drop of at least 30% between consecutive calls is an
`unexplained_drop` unless a structural compaction boundary lies between them
by timestamp and source-line tie order. It never becomes a confirmed
compaction by heuristic.

Node kinds are `main`, `subagent`, `fork`, `unattributed`, and `other`.
Lineage statuses distinguish `resolved_parent_agent_id`,
`resolved_tool_use_id`, `resolved_tool_use_id_parent_metadata_conflict`,
`unresolved_ambiguous_tool_use`, `unresolved_missing_lineage_metadata`,
`unresolved_missing_tool_use_owner`, `unresolved_missing_parent_source`,
`unresolved_parent_conflict`, `unresolved_unknown_parent`, and
`unresolved_cycle`; roots use `root` and the grouping node uses
`unresolved_group`. Conflict kinds are `duplicate_conflict` and
`cross_file_conflict`. Stream-level conflicts exclude their ambiguous
candidates. A cross-file copied-prefix conflict keeps a deterministic
representative call, marks it `conflicted`, and records its call ID with opaque
source/line provenance.

The loader parses each transcript once, only through its initial byte-size
snapshot, and keeps usage metadata rather than transcript records. It never
uses file modification time to decide which requests fall in a time window.
Source and project paths are represented by opaque identifiers. Path-bearing
free-text labels and path-valued identity metadata are omitted. Message,
thinking, tool input and tool results are not fields in the report. Optional
title/topic labels come from title and agent metadata; `--no-labels` removes
them before serialization. `agent_type` remains, and `project_id` is a stable hash
of the recorded cwd that stays stable across reports. This
permits project-level correlation while keeping the filesystem path out of the
artifact.

The report keeps three measures separate. Raw token units sum input,
cache-read, cache-write 5-minute, cache-write 1-hour, unclassified cache-write,
and output tokens. Thinking tokens are a subset of output. The dated default
price table uses exact Anthropic model IDs, token classes and documented
modifiers; its values are API-equivalent list-price estimates, not billed
costs or subscription-limit measurements. Unknown models and modifiers remain
unpriced rather than matching a model prefix. The Haiku 5.5 tier is selected
from prompt length, including input, cache reads and writes; the documented
fast and US inference rates are explicit. No undocumented `priority` price is
invented.

Fast and prompt-length tiers are independent price modifiers in the source
table. Since no precedence is defined for a model that declares both, the
loader refuses a custom profile with both `fast` and `over_threshold` rates
instead of silently replacing one rate set with the other.

The E-009 weights remain a named experimental profile: input 1, output 5,
cache-read 0.1, cache-write 5m 1.25 and cache-write 1h 2. The 1h value is an
explicit historical assumption, not a verified provider weight. `weighted`
and API USD are separate columns; `OBS LOCAL SHARE` is only the ratio of local
weighted units to the local report total. Existing `share_of_total` and
`--min-share` remain raw-token shares to preserve `usage-report-v1` semantics.

`cost-state` has no top-level snapshot timestamp and often lacks a 5m/1h
creation split. It is therefore diagnostic, not the price source of truth.
`usage prices --fit` uses source-line order only within one file and returns
coefficients only when final counters reconcile exactly to the deduplicated
transcript family, counters are monotonic, TTL classes are complete and
identifiable, the design matrix has full rank, modifiers are known, and the
maximum residual is within the declared bound. Otherwise it reports `unfit`
without coefficients. This avoids fitting a plausible but underidentified
cache-write rate.

For Max plans, Anthropic's account window is modeled from observed reset
markers: consecutive five-hour session reset times, and the fixed weekly reset
time assigned to the account. Other plan semantics remain unverified. A
rolling five-hour query is an analysis range with its own label;
it is not an account session. A single rejection's `resetsAt` cannot establish
the preceding interval start. A reset event or rejection never means 100%.
`usage windows` applies the requested half-open UTC range to calls, rejection
events, reset evidence timestamps, reset timestamps, and interval metrics.
Reset evidence and its reset timestamp must both fall inside the range.
Interval metrics use the intersection of the observed interval and query
range; rolling analysis is clipped to the same range.
Operator readings therefore include kind, observation time, reset time, source
and coverage assumption in a private `usage-anchors-v1` store. Fitting a local
weighted activity ratio to a UI percentage gives only a lower bound when
other devices or shared account surfaces may contribute. Without enough
consistent readings and an identifiable coverage assumption, the limit
percentage remains unknown. D-023 records this minimal persistence exception;
the call ledger and report remain transient query products.

Report, chart and windows commands may select that store with
`--anchor-file FILE` and otherwise read the default XDG path. Invalid anchor state produces
a structured `usage_anchors_unreadable` warning and the command continues
without anchors. JSON status is `unreadable`, so a damaged optional store
cannot look like an available empty store or block a read-only query. An absent
default anchor store is normal; a missing explicitly selected anchor file is
unreadable. This keeps first use of the default store quiet while making a
misspelled selected path visible. `usage anchor add` can create an alternate
store from an observed UI reading.

## Session-family usage

`nyxloom-harness extract-report` summarizes one selected transcript and its
`↳agents` rows are block-level aggregates. `extract-usage` exists for the
operator question that those rows cannot answer: which parent, subagent, and
controller run used which tokens, and when did context growth and compaction
occur. It resolves a family, reads source records incrementally, and never
retains transcript or tool text. For Claude, resolving conflicting message IDs
before aggregation requires buffering one content-free usage record per safe
ID plus ordered references for retained non-ID events; memory is O(normalized
source rows) in the worst case, independent of transcript text size.

Token dimensions stay unknown when their source values are absent or withheld
for an unidentified/conflicted Claude row; the issue reports the cause.
Context is derived from input plus cache creation and cache read, while `codex exec
--json` supplies cumulative thread snapshots: `thread_totals` uses the latest
cumulative snapshot and earlier snapshots are superseded, each linked run-file
session row contains the increment since the prior linked snapshot, and model/day
totals use successive deltas. There is no per-call context observation for those
runs. A dimension the latest snapshot omits is unknown, not zero. Pi
compaction events use the source `reason`, `tokensBefore`, and
`estimatedTokensAfter` fields; failed or aborted attempts are not presented as
completed compactions. A latest family
compaction is named only when all compaction timestamps carry timezones.
Codex fresh input subtracts each cache subset that the source reports. If a
subset is absent, the derived fresh-input value can be overstated; that cache
dimension remains unknown in the report.
Codex exec streams commonly omit model, effort, and timestamp on
`turn.completed`, so model/day totals use `unknown` and the session timestamps
remain unavailable. Codex model/day deltas begin at the first snapshot observed
in the stream. If the stream starts mid-thread, that first row can include
earlier cumulative usage and is not a precise per-model or per-day attribution.
Cross-file snapshot deduplication requires a thread ID; unscoped snapshots are
compared only within each source file and can overcount if the same thread
resumes in another file. A successfully read source with no recognized usage
records has unknown token totals and an informational `no_usage_recorded` note;
explicit zero snapshots remain measured zeros.
Claude rows sharing a safe `message.id` collapse to one API usage observation.
Claude usage rows are read in one pass. Content-free usage records and ordered
event references are buffered so duplicate IDs can be resolved before
aggregation while keeping context and compaction order. A two-pass index was
rejected because its snapshot can be stale by aggregation: a later conflicting
copy can be discarded after the ID is marked consumed, leaving a falsely
complete numeric total. One-pass resolution closes that race at the cost of
O(normalized source rows) content-free memory in the worst case. The removed
`claude_usage_index_mismatch` issue code described that two-pass design and was
removed before release. Usage belongs to a safe `message.id`, so `extract-report`
attributes it once to the first rendered non-boundary row and marks every other
rendered row for that message as a non-owner (a boundary row that renders
before the owner included), not missing usage; if no non-boundary event
renders, no boundary row owns that usage. A reused row UUID withholds usage
when two or more usage-bearing rows under that marker map to different message
IDs (including a missing ID alongside a safe ID), because that marker no
longer identifies one message; repeats that map to the same safe ID remain
ordinary message duplicates. Identical copies collapse informationally.
Conflicting usage signatures make that call's token and cost
values unknown, retain metadata from its first row, and make the family
indeterminate. Boundary-only message usage has no owning row and is absent
from block/session aggregates. The condensed table reports the number of
unowned boundary rows in each block and in its footer; a block with no counted
trailing calls shows `—` for those agent-row totals instead of numeric zeroes.
Those omissions do not null totals for usage assigned to rendered rows. Usage
is message-level, while tool names and
timestamps remain source-row facts. Distinct marker copies retain their tool
occurrences; identical tool-name sequences for the same marker, message
identity, and sidechain status collapse once, while repeated tool blocks
within one row remain separate occurrences. An `AskUserQuestion` tool name
stays on its Q&A boundary row when the same source row also contains prose.
Rows without a safe ID remain separate calls with unknown token and cost values.
In `jsonl-metrics.py`, if the first copy of a safe message ID has no usable
timestamp, the first timestamp-qualified copy supplies its call-index time.
Conflicted and unidentified costs are withheld from the
reported-cost subtotal, not counted as observed zeroes. A source-reader IO
failure produces an indeterminate
`unreadable_*` issue and reports how many normalized records were read before
it; a parse or format error produces a partial `unsupported_*` issue with the
same count. Skipped malformed JSONL lines and malformed OpenCode message rows
produce a partial `malformed_source_record` issue with their count and first
one-based physical line or per-session query row; the issue contains no row
content. Skips do not increment `missing_records` or null numeric dimension
totals, so consumers should check `family.status` before treating those totals
as complete. A live JSONL transcript can end while its final write is in
progress, making `partial` expected during an active session. An unavailable
`--runs-dir` is reported as an indeterminate issue without discarding readable
family sessions.
The CLI rejects nonpositive `--every` values during argument parsing.

Each linked `codex exec --json` file remains a separate session row. Its token
totals are the increment since the preceding linked snapshot for the same
thread; `thread_totals` separately exposes the latest full cumulative snapshot.
Session rows expose the source path and observed thread IDs so deltas can be
traced. For a family-linked run reference, an explicit `--runs-dir` candidate
with the same resolved basename is authoritative even when the derived sibling
exists. If the candidate resolves to the same physical path, it is used without
a relocation issue. A different physical path is a filename-only match,
reported as a partial `run_source_relocated` resolution because source identity
is unverified. With no matching candidate, the prior derived-reference
behavior is preserved. Only family-linked run names are read; unrelated or
unlinked pool files are never ingested.

The controller owns `CONTROLLER_RUNS_DIR` in host configuration, so the
consumer passes that configured directory with `--runs-dir`. Launch metadata
can name a run, but the transcript does not control where the controller
stores it. A filename match lets the report read the linked run's available
contents; when the configured candidate is a different physical path, the
partial relocation issue records that its identity is unverified. The
directory is not scanned for unrelated transcripts. A same-basename file can
belong to another run, and two distinct missing references can collapse onto
that one file. The `session-family-usage-v1` JSON schema distinguishes missing usage
from explicit zeroes and gives each token dimension a nullable total plus
recorded and missing counts. `usage_observed` and `usage_records_observed`
separate absent usage from explicit zeros; `source_path` and `thread_ids` retain
source traceability. Its issue records carry a stable code, disposition,
source path, and detail; `no_usage_recorded` is informational, while missing,
unsupported, and unreadable sources affect coverage status. See the
[complete nested JSON Schema](../src/nyxloom/schemas/session-family-usage-v1.schema.json) and
[consumer recipe](CONSUMERS.md#extract-a-session-family-usage-report).

## Usage chart data

`usage-report-v1` remains the single exact ledger and tree contract. Its
reserved `extensions.chart_data` slot can carry `usage-charts-v1`; the
standalone `nyxloom usage charts` command writes that same section. Chart data
is derived from the windowed full node model before `--depth` or `--min-share`
folds the displayed tree, so presentation choices cannot remove cost from a
chart. HTML attributes a hidden series to its visible folded `other` row or
nearest displayed parent; hidden points remain selectable through that owner.
The exact call ledger remains available for arithmetic and hover lookup.

Cost groups partition deduplicated call self-cost. Nodes rank by their own
experimental weighted units, and a report group with descendants never enters
the same stacked bucket as those descendants. Top-N selection breaks ties by
stable group ID; one exact `other` group collects the residual for each
grouping. Cost buckets start at the report window and use deterministic
five-to-fifteen-minute intervals. They retain call IDs for drill-down.

Context datasets are visual views only. A global swim lane selects up to the
top N nodes by self weighted units and uses greedy inclusive-interval packing;
each node's line keeps its own absolute context values. Joined context panels
select the three busiest sessions and up to top N self-cost nodes per session
on one shared y scale. Time-bucket min/max decimation retains each line's
endpoints, global peak, compaction/drop neighbors, and switch points. Explicit
structural compaction events stay distinct from `unexplained_drop` events.

Model hues derive from the exact model ID, and effort selects a fixed
dash/lightness style, so renderer choices are stable. Every plotted call point
keeps its stable call and node IDs. Rejection `resetsAt` values and operator
reset readings are emitted as observed boundary markers; a lone marker never
creates a start time, percentage, or capacity. The cumulative line is omitted
unless calibration covers the complete report interval. It is labeled either
as a conditional account estimate under explicit all-account coverage or as a
local contribution lower bound.

The chart contract is data-only and introduces no runtime library. Weighted
cost remains the named experimental profile; API-equivalent USD and raw token
classes remain separate fields. Chart totals use self calls only, while table
subtree totals remain display rollups. See [how to export chart data](CONSUMERS.md#export-usage-chart-data).

## Offline HTML usage report

`nyxloom usage report --format html --out FILE` is a renderer of the frozen
`usage-report-v1` contract and its `usage-charts-v1` extension. It does not
scan transcripts independently or change either JSON schema. The page embeds
the report data, inline CSS, and vanilla JavaScript in one file so it opens
without internet access or a local web server. A restrictive content policy
blocks network connections. Report JSON escapes HTML-sensitive characters
and Unicode line separators; labels and tooltips are created as text nodes.

The table and filters use the exact call ledger. Model, effort, topic, cost
measure, and selected time range recompute self and subtree values from calls;
decimated chart series never supply arithmetic. A call point retains its call
and node identity for tooltips, while selecting a node in the table or a chart
isolates it in both views. Chart cost groups still partition call self-cost,
so a parent's subtree is never stacked with a child's calls.

The window brush and zoom controls select half-open UTC ranges inside the
report's original interval. Model hues come from the chart contract and effort
uses its fixed dash styles. Structural compactions and model/effort switches
remain event markers. The page includes an accessible hierarchy, keyboard
controls, responsive light/dark colors, and a print layout for A4 or Letter
landscape that includes collapsed tree rows and lets long reports span pages.

Labeled reports are sensitive local files and are written privately. The
in-page anonymize control changes visible labels only; `--no-labels` removes
topic text before serialization. The footer keeps API-equivalent USD,
experimental weighted units, and local activity shares separate from billed
cost and account-limit usage.

## PDF usage report

The PDF feasibility spike confirmed that PWMCP's existing Python `BrowserLease`
can open a page, render supplied HTML, wait for a readiness signal, apply print
media, and return `page.pdf()` bytes. A synthetic 120-row table produced a
five-page PDF. The implementation passes the generated HTML with
`page.set_content`; it needs no file URL or PWMCP server/MCP change. The
optional `nyxloom[report]` extra uses the already-operated browser service, so
Nyxloom's default install gains no browser or PDF dependency.

This route was selected over ReportLab or Matplotlib because those would add a
separate layout and chart renderer, while the existing HTML already supplies
the report table and SVG charts. It was selected over browser-print instructions
alone because the CLI needs to produce a named, reproducible PDF itself. The
spike measured a valid five-page, searchable PDF from a synthetic 120-row table;
the managed browser and the released PWMCP client contract supply the runtime.

The PDF renderer consumes the same frozen report and HTML, preserving vector
text and SVG charts. Pagination is flow-based: A4 landscape, repeating table
headers, row-preserving breaks, and every tree row visible. Long reports use as
many pages as required; the layout does not assume a fixed page count. Labeled
HTML is sent to the managed browser in memory and may contain sensitive sidecar
descriptions, so `--no-labels` strips those values before serialization when
they are not needed. The output remains a mode-0600 local file. The consumer
setup and error remedies are documented in [PDF export](CONSUMERS.md#pdf-export).

The public `nyxloom` grammar is registered once in `cli_registry.py`. Its
generated surface inventory and semantic decisions are maintained through
`cli-extended` in `docs/cli-surface.json`, the marked section of `docs/SPEC.md`,
and `docs/cli-review.toml`; parser probes link every generated grammar case to
a collected test. The minimum runtime floor for this review contract is
`cli-extended>=0.4.0`.

The interval is half-open `[since, until)` in UTC. Relative `--since` values
are measured backwards from `--until` when supplied, otherwise from the single
invocation-time sample. Each API call is timed by its own timezone-aware
record timestamp; missing or invalid timestamps are excluded and counted as a
coverage warning. Output timestamps are normalized to UTC. Nodes expose
`clipped_before` and `clipped_after` when calls from their source lie outside
the selected interval. Project selection uses the recorded `cwd` (exact
normalized path or an unambiguous basename) and includes the matching session
tree. The report discloses scanned files, malformed or truncated lines,
missing fields, conflicts, lineage gaps, and concurrent changes.

Wall duration is the first-to-last call span. `ACTIVE SPAN SUM` adds the spans
within activity bursts; a gap strictly greater than 3,600 seconds starts a
new burst. A subtree sums node-local active spans. Active span can exceed wall duration
when subagents overlap. Both values and every tie use deterministic
timestamp, session, opaque source, line and call-ID ordering. IDs use truncated SHA-256 over
canonical source and record identity; JSON keys are sorted and share fractions
are rounded to eight decimal places. Tests inject the clock and compare the
complete versioned output. The invocation samples `now` once and reuses it for
window resolution and `generated_at`.

The writer creates missing parent directories with mode `0700`, refuses a
symlink output file, and atomically replaces the destination with mode `0600`.
Usage artifacts can contain sensitive labels, so both directory entries and
report contents stay private when the caller chooses a new output directory.

The hierarchy is shown directly in the table: session rows contain their own
calls, child-agent rows, and subtree totals. `--depth` limits visible levels;
`--min-share` folds small child trees and session roots into explicit “other”
rows; `--flat` sorts visible nodes globally. The query and output contract are
documented in the [consumer guide](CONSUMERS.md#report-claude-code-usage) and
[canonical CLI reference](CLI-REFERENCE.md#current-command-and-option-contract).

Mutations keep Nyxloom's existing safeguards as consent: explicit verbs,
state-transition validation, role checks, `--apply` plus confidence flags,
and store protections. The registry accurately marks mutating commands but
disables cli-extended's generic confirmation requirement; adding a second
prompt would make automation less clear without improving those domain checks.
Options that were accepted but ignored now fail with a clear usage error, and
read-only paths such as `backlog list` do not write indexes.

## Interactive backlog authoring

`nyxloom backlog new TITLE` remains scriptable. When users need to create or
edit a structured entry by hand, `new --interactive [TITLE]` and `edit
ENTRY_ID` use cli-extended's optional Questionary prompt API. The optional
`nyxloom[interactive]` extra keeps the core wheel free of UI dependencies;
ordinary help, lint, harness work, and noninteractive backlog commands work
without it.

The prompt layer owns TTY checks, cancellation, and typed choices. Nyxloom
owns metadata meaning, validates the full frontmatter candidate with its
shipped schema, and performs the file write only after validation. Edit keeps
metadata outside the form, including transition-owned state, and copies the
Markdown body bytes unchanged. Creation retains the body template and
`--body-from`. This reduces hand-written prompt boilerplate without moving
backlog policy into a generic wizard library.

## Session extraction selection and boundaries

`extract` has two use-case profiles. `operator-review` is the default: it
selects the newest `/clear` epoch, then walks backward until it reaches any of
five classifier-detected assistant checkpoints or the 10,000-word cap. A
checkpoint is a scored assistant prose message that helps anchor a review; it
is not a semantic boundary and does not certify that older context can be
discarded safely. The classifier looks for report-like structure and whether
the assistant turn was followed by an operator pause. A message's line count
or line breaks alone are not checkpoint evidence: single-line status updates
can matter, and multiline text can still be incidental.

`all` relaxes the stop conditions: it has no checkpoint, word, time, or
compaction limit and selects all epochs the adapter can identify. It emits
ordinary operator, Q&A, and assistant prose, including short messages. API
transport errors remain hidden unless `--show-api-errors` is used; tool calls,
thinking, and compaction summaries or prompt payloads remain controlled by
their separate options. This gives a broad fresh-agent resume without mixing
compaction internals into the prose transcript.

The backward walk crosses real compaction boundaries by default. An optional
`--max-compactions N` stop limits how many automatic compaction boundaries it
crosses; it does not count an explicit `/compact` command or a compaction
summary echo. `/clear` is different: where the adapter exposes it, it starts
a new epoch because the next context is empty, so the default operator review
never concatenates pre-clear history. Claude Code transcript `/clear` records
are tagged explicitly. Codex starts a new rollout/session ID after `/clear`,
so one Codex file cannot span that reset. OpenCode and Reasonix currently
expose no verified clear marker and therefore appear as one epoch each.
`--epochs N`, `A:B`, and `all` select one epoch, an inclusive range, or all
epochs the adapter reports. Epoch selection is independent from checkpoint
and budget stops.

### Codex question replies

Codex records each interactive question in a
`response_item.function_call` named `request_user_input_async`. Nyxloom renders
every item from that call at its source position as `INTERVIEW:` prose, with
the question title/text and offered choices. This is the authoritative prompt
record: it remains visible when no assistant-prose copy exists. If Codex also
writes an identical `AgentMessage` copy, nyxloom deduplicates it. When a call is
before a `--since` boundary but its prose copy is after it, the copy becomes
the marked prompt for that delta. Live follow starts from a one-shot prefix
that already rendered calls through its anchor, so a later prose copy is
suppressed without repeating the prefix prompt.

The submitted answer arrives later as a `UserMessage` containing a
`send_user_message_question_reply` JSON envelope. Each reply row carries its
question text, answer, and `questionItemId`; nyxloom uses that ID to recover the
matching choices without depending on adjacency or recency. Exact choice text
and arbitrary free text are both retained verbatim as `OPERATOR:` prose. A
multi-question reply is split into one marked question/answer pair per row.
Malformed envelopes remain visible as the original operator text rather than
being partially decoded. If the user answers through ordinary chat instead,
that text remains operator prose; nyxloom does not infer a question link where
the source record has no question ID.

### Claude Code question replies

Claude Code records each `AskUserQuestion` UI request as an assistant
`tool_use`. Nyxloom emits every question and its offered choices at that
source position as `INTERVIEW:` prose, including its header, option
descriptions, and multi-select behavior, whether or not the request has a
matching answer record or tool-use ID. When a recognized result arrives, its
position carries a second marked question/answer block so the operator's choice
or free text remains attached to the question it answers. This keeps a pending
prompt visible in an extract and keeps an answer understandable when an extract
starts after the prompt.

The usual tool result flattens rows as `"question"="answer"`. A rejected
question batch can instead contain a `Questions asked:` section with per-row
`Answer:` or `(No answer provided)` entries. Nyxloom uses the original tool
request to match those rows and renders both answered and explicitly
unanswered rows with `INTERVIEW:` and `OPERATOR:` labels. If the rows do not
match the original prompt batch, the source text stays intact; partial parsing
could otherwise drop an answer or attach it to the wrong question.

Profiles carry use-case policy for selection and gap reporting. Explicit
selection or gap flags override the corresponding profile values. Timestamp
placement, metadata placement, tool-call visibility, Markdown rendering,
syntax highlighting, and ANSI color remain separately controlled. Rendering
consumes Markdown characters for reading; `--highlight` colors source while
preserving them. ANSI color follows stdout's TTY state and `NO_COLOR` by
default, `--color` forces ANSI, and `--no-color` disables it without changing
the selected rendering mode.

Snapshot cursors are source markers rather than timestamps. `--since-file`
reads the marker embedded in a previous text or JSON extraction and resumes
after it. `--since` also accepts an ISO-8601 timestamp with an explicit
timezone or a compact relative duration (`s`, `m`, `h`, or `d`). ISO values
mean strictly after the instant so they compose with the existing marker's
after-cursor rule; relative values resolve once at invocation time and include
that instant. The command prints the resolved UTC cutoff on normal text output
and adds `resolved_since` to JSON. Records without a source timestamp are
excluded by a time bound instead of being silently inferred into the window.
The output cursor still names the end of the full source parse, not the last
timestamp-filtered event, so a later `--since-file` chain remains correct.
`--until` remains marker-only and pins an inclusive upper marker for
reproducible historical spans. The marker is the end of the source parse,
even if selection omitted records, so snapshot chains do not repeat material
already considered. A live `--follow` stream appends a post cursor after each
emitted event; pre-only metadata is refused there because that cursor could
not track the growing stream. Codex records with an ordinal use it directly.
In older ordinal-less rollouts, legacy `event_msg` cursors keep their numeric
form, while surfaced `response_item` prompts use a
namespaced `response_item-<position>` marker.

### Agent communication and bounded readback

Agent communication is a distinct evidence class. Claude Code records outbound
`Agent`, `Task`, and `SendMessage` calls as assistant tool calls and returns
subagent completion in user-role `<task-notification>` envelopes. Neither
belongs in operator prose, and neither should inflate every default extract.
`--agent-comms off` therefore preserves the pre-feature path, including
one-line tool intent and notification suppression. `summary` emits
whitespace-collapsed, character-bounded `AGENT-OUT:` and `AGENT-IN:` records;
`full` retains the textual prompt/message, notification summary and result
within a per-item safety bound. Envelope metadata such as task id, status,
referenced output file, and run name stays visible. Pure `Monitor expired`
notifications and byte-identical repeated envelopes are dropped. The
`--agent-launch-pattern` option adds launcher names; the defaults are
`codex-impl.sh` and `opencode-impl.sh`. A Bash command's leading `cd` directory
scopes a relative launcher, and the launcher's sibling `runs/` directory is
where the named run's `<run>.last.txt` or last `agent_message` JSONL result is
read. No arbitrary filesystem search or model call is involved.

`readback` is intentionally a budget contract rather than another name for
word-window selection, and since the operator decision of 2026-11-15 it is a
LAYOUT contract too: a compaction-resume artifact, not a delta alone. It can
open with a goal anchor (`--goal-prompt`: the first genuine user prompt, or a
pinned `--goal-file`; included once per read-back by design and never
truncated), then the NEWEST user/assistant prose of the session at the moment
the read-back is built (`--tail-prose-tokens`, 10,000 in the preset; taken from
the end of the transcript and limited to what follows the previous marker, per
the operator's ruling of 2026-11-15: "the most recent prose of maybe 10k tokens
... plus the delta"), then the delta since the previous read-back's marker minus
every record the anchor and the tail already carry. The rejected alternative is
the prose BEFORE the marker: it repeats the end of the previous read-back and is
empty on the first one. The last line is a `[readback marker: ...]` cursor, so the next
read-back never repeats what this one carried. `--budget-tokens N` defaults to
50,000 for the preset and uses the documented `rendered characters / 4`
estimate. It reserves a bounded footer allowance plus the layout's own fixed
scaffolding, then truncates in a fixed order: the `--state-file` STATE section
is bounded first -- it outranks the delta, because a successor ACTS on it, and
it is cut at a paragraph boundary, then at a line boundary, then at a hard
character cut (never to the marker alone: a primer that shows a state file's
existence but none of its content is the worst of both), with a marker naming
the omitted size and the file to read, and the footer's `state_truncated=` /
`state_chars=` accounting repeating that fact -- while the tail keeps a reserve so the session's own
last words cannot be pushed out entirely; then the tail prose (newest
records kept whole; it also yields to the delta's protected operator/interview
material, so the tail cannot push the document past the budget by a whole tail);
then the delta, with the goal anchor last and never. The state file is
rendered verbatim, never summarized (a summary of a state file is exactly the
second-hand account this section exists to replace), and it applies
`--redact-pattern` itself. The tail applies
`--redact-pattern` itself, because it is rendered before the delta's own redaction. It
then fills complete delta records by class: operator turns and answered
interviews, assistant prose, agent communication, explicit intent lines, and
external run results. Operator/interview material is protected rather than
budgeted: it is emitted in full even when that class alone exceeds the content
budget, lower-priority classes yield first, and the footer reports the
protected-class overrun plainly. A budget below the anchor-plus-scaffolding
floor is likewise disclosed, never silently satisfied by cutting the anchor.
Within each lower-priority class it starts at the newest item and continues
toward older records; a record that does not fit is skipped whole rather than
truncated, and the next complete record is tried. The footer names every
class's kept/dropped counts, dropped character/token cost and dropped timestamp
span, the source time span, the layout accounting (anchor source and cost, tail
budget/kept/dropped, the delta's remaining content budget), and whether agent
communication was disabled or budget-dropped. The preset runs on the harnesses
whose adapter provides the intent and communication surface it needs
(`presets.py`'s per-preset `formats` tuple): Claude Code and pi. The
`successor`/`review`/`ledger` presets stay Claude Code-only because their
whole-session ledger is still Claude-specific.

Sections above the delta are each opt-in, and the STATE file is the one
addition that serves EVERY harness: it belongs to the agent (a living
markdown file the agent rewrites as it works), not to a CLI's storage format,
so `--state-file PATH` is accepted whatever `--format` the session uses. The
operator decision of 2026-11-16 put the state file BETWEEN the goal anchor
and the recent prose on purpose: orders first, then the history that explains
them, then the delta of what happened since the previous read-back.

The anchor is OPT-IN for a reason the preset cannot guess: the operator
refinement of 2026-11-15 distinguishes two session kinds (root `AGENTS.md`).
A CONTROLLER session's anchor is its `plan.yaml` and its goal shifts over
time, so its readback carries recent prose plus the delta and would be
MISLED by its first prompt; a SPAWNED or targeted session's anchor is the goal
it started with, so it passes `--goal-prompt` (or `--goal-file`). Making the
flag a preset default served the second kind by breaking the first, which
would be the "silent-invention default" anti-pattern in the other direction:
the preset cannot know the session kind, so it does not decide.
`successor` also enables full agent communication; `--prose-only` continues to
exclude it.

An opencode session ID can be resolved directly when it is unique across the
known stores. `--opencode-session` still selects a particular row when the
operator starts from an explicit multi-session database path. Session
discovery uses environment-aware defaults (`CLAUDE_CONFIG_DIR`, `CODEX_HOME`,
and `OPENCODE_DB`/XDG); directory discovery recurses by default so nested
Codex rollouts are found.

Report output types make the audience explicit. `report-sheet` is the compact
operator overview, `report-detailed` is a readable row per rendered event, and `csv`
is the stable-column form for spreadsheets or scripts. The legacy
`--detailed` flag remains an alias for CSV.

### Mechanical Codex stall detection

`extract --stall-check` answers a controller question that wall-clock
liveness cannot answer: did this Codex run end with a result, or did it stop
while only narrating what it would do next? The detector reads the durable
rollout and the controller-facing `codex exec --json` stream through separate
adapters because their schemas differ. Both expose the same mechanical facts:
completed assistant prose, completed call IDs, terminal errors, and calls
still open at EOF.

The verdict is a closed vocabulary (`ok`, `intent-only-ending`,
`tool-call-as-text`, `empty-run`, `ended-mid-wait`) plus two optional report
verdicts (`report-missing`, `report-skeleton`). It deliberately does not use a
fixed timeout, process mtime, log size, or host load. Those facts say whether
a producer is alive; they do not say whether the last answer contains an
outcome, and a load-sensitive detector would be a deterministic test hazard.

The prose checks are bounded and lexical. A non-negated explicit wait phrase
wins over an announced next action because it names the reason the run is
stopped; “no campaign is in progress” and “nothing is still running” are
complete prose, not wait signals. A negated completion (“not yet finished”)
does not satisfy the completion escape for an active wait.
Negation is scoped to the wait predicate itself, so “No, the gate is still
running” remains an active wait even though it begins with the discourse
opener “No,”.
Otherwise the detector looks at the last intent marker in the final three
sentences and searches only its suffix for an outcome word. Intent markers
include announced next actions and observed present-continuous narration such
as "I'm running R3 now" or "I'm replacing the report now." This prevents an
earlier "tests pass" from masking a final "I'm moving into the next phase"
with no completion after it. A serialized tool call in the final prose wins
before prose intent because the model failed to execute the intended action.
Genuinely unresolved call records are visible as `ended-mid-wait`, including a
terminal error/abort with no assistant message, but a completed file change is
removed from the open-call set by its own ID rather than being mistaken for a
command that never returned.

Report checking is separate because a run can end `ok` while its promised
artifact is absent. Missing reports, non-files, files below 1,500 bytes, and
more than three explicit pending/TBD markers are red. The report result
becomes the primary verdict while `run_verdict` remains visible, so a
controller can distinguish bad prose from a missing delivery.

The false-positive boundary is explicit. Positional outcome masking is the
main lexical limitation: a final "I'll inspect the report next" contains the
outcome noun "report" after the intent verb, and "I'll wait for the gate to
complete" contains "complete", so both currently classify `ok` even though
neither states a result. Conversely, a report written below the size floor is
red even if all of its content is complete. These outcomes are deterministic
and visible in JSON, not silent guesses. Extending the vocabulary or changing
the regexes requires new fixtures from real runs so the mechanical contract
remains reviewable.

## Local session search

`nyxloom-harness search` answers “which local session should I inspect?” by
searching the text-bearing records in the existing Claude Code, Codex, Pi, and
OpenCode stores. It stays local and prints identifiers, source paths, matched
query words, dates, scores, and short prompt/snippet excerpts; it does not send
session content to a service. Matching is case-insensitive and punctuation
splits words, so `cli-extended` searches for both `cli` and `extended`.

The default searches **operator messages** and matches any query word with
exact token matches. `--role` filters conversation records: `user` selects
operator messages, `assistant` selects assistant messages, and `any` includes
assistant, tool, and other conversation records. Title and first-prompt
metadata remain searchable for every role and are not counted as turns.
`--word-match all` requires every query token; `--term-match prefix` lets a
query token match the beginning of a longer token (`qcow` matches `qcow2`). These are
separate choices because “which sessions mention any of these clues?” and
“which sessions mention every clue?” are different operator questions.
Repeated `--client` values form the selected harness list. Repeated
`--source-root` values form the locations searched by each selected client.
Codex, Claude Code, and Pi use directory roots; OpenCode uses a database file
or a directory containing `opencode.db`. Roots with a different path type are
ignored for clients not explicitly selected. If `--client` names a format,
the roots must include a compatible path for every selected client. With no
source roots, each adapter uses its existing configured/default store
discovery. A Pi root with no Pi session records contributes zero sessions; a
Pi `session` record with an invalid identity remains an indeterminate store.

The default CLI maintains a private SQLite FTS5 cache at
`$XDG_CACHE_HOME/nyxloom/harness-index.db` (or `~/.cache/nyxloom/`). The source
transcripts remain authoritative. Each source is keyed by client, resolved
path, size, and modification time; OpenCode also includes its WAL in the change
fingerprint because recent messages may not yet be checkpointed into the main
database. Changed sources are re-read as a unit, unchanged sources reuse their
indexed rows, and disappeared sources are pruned under the selected roots. When
`--source-root` is omitted, pruning covers every cached source for each selected
client.
`--reindex` forces a source rebuild. The first indexed search reads every
selected source and can take time and disk space; `--no-index` runs the basic
streaming search without retaining transcript text. The database directory is
mode 0700, the index file mode 0600, and SQLite's `-journal` sidecar mode 0600.
It stores full searchable transcript-record text
and metadata, so
the cache is sensitive local data and should be protected like the source logs.

Each record is indexed into separate title, first-prompt, operator,
assistant, tool, and other fields. OpenCode messages and their parts form one
record. Pi's session header is used for discovery but is not searchable
conversation evidence. Pi file-entry metadata and duplicate run-stream events
declared in the adapter's deliberate-skip set are also excluded. `context_edit`
remains searchable lifecycle evidence because the Pi adapter emits it as a
lifecycle marker. FTS5 narrows candidates; Nyxloom applies token
boundaries, role, phrase, synthetic-record, and activity-date filters to the
indexed content. SQL narrows candidates by role, and Python checks the role
again before accepting each record; that second check is intentional defense
in depth against stale or mismatched index content. With `--include-synthetic`,
synthetic records remain matching evidence but do not count as operator turns
or add to the operator-breadth ranking bonus. This includes Pi extension
`custom_message` and `system` records, Codex `compacted` records, and Claude
records with `isCompactSummary: true`, `isMeta`,
`isVisibleInTranscriptOnly`, `interruptedMessageId`, or
`isApiErrorMessage`, or tag-only slash-command echoes. Cards mark a best
snippet drawn from a synthetic record, and JSON carries `snippet_synthetic`
for the same distinction.
Nyxloom's own search invocation remains indexed for current-session detection,
but it does not contribute to the session's turn or record totals.
Codex conversation prose comes from the adapter's canonical `event_msg`
projection across old flat events and newer `item_completed`
UserMessage/AgentMessage events. Raw `response_item.message` copies,
Reasoning items, runtime instructions, and machine events are excluded; the
`session_meta` record still supplies title and other session metadata.
Claude's `isMeta`, `isVisibleInTranscriptOnly`, and
`interruptedMessageId` user records, plus `isApiErrorMessage` assistant
records, are classified as synthetic. Inline `<system-reminder>` blocks are
stripped from indexed Claude prose. Title events and Codex session metadata
update the session row and remain searchable through metadata fields, but do
not become conversation records or affect the record count.
`--fast` and `--no-index` bypass this indexed projection and retain their
documented broader raw-search behavior.
`--phrase` requires an exact phrase in one field of a record that matches at
least one query term.
The default `any` word-match can match any query word; `--word-match all`
requires every word across the session. `--role` narrows conversation records
to operator or assistant evidence, and defaults to `user` (operator) records. Title and
first-prompt metadata remain eligible under every role. `--on` and
`--from`/`--to` bound conversation-record timestamps and exclude title/prompt
metadata. `--active-on`
selects sessions with matching operator records on one day, so metadata alone
does not qualify; it cannot be combined with `--role assistant` or
`--on`/`--from`/`--to`. Cards include the matched operator-record count and
first/last matching times for that date.
Synthetic summaries are omitted unless explicitly included.

The ranked search weights title, first-prompt, operator, assistant, tool, and
other evidence at 8, 6, 4, 1.5, 0.5, and 0.25. It uses length-normalized
BM25 over distinct records, then adds bounded operator-breadth, same-record,
and phrase bonuses. `--explain` reports the per-term field counts behind the
card. By default, matching subagent evidence rolls into its parent session;
the family score adds a fraction of the strongest child score, and the card
reports matched member IDs and total subagent count. Long member lists are
bounded in text cards; JSON retains the full list. `--include-subagents`
returns separate session cards instead.

Text cards include the session title, project, date range, first operator
prompt, strongest matching snippet, role, turn/record counts, subagent context,
resume command, extract command, score, and source. `--table` selects a compact
view, while `--json` emits structured fields. `--limit` defaults to ten cards;
`--all` removes that display limit. `nyxloom-harness show '#N'` opens a
bounded session sheet from the last indexed search and reports its query, UTC
save time, and mode; an unavailable handle names the last search. It reads an
existing current-schema index without creating or changing it; run search first
if the index is absent or stale. A session ID selects any indexed session; a
source path selects file-backed sessions. OpenCode database
paths require a session ID because the database contains multiple sessions.
Show output caps prompt/record excerpts and replaces terminal control
characters before printing.

Search uses cli-extended's existing progress renderer on stderr with the
standard `--progress` modes. It probes stores before the longer index pass;
unusable default stores are reported while available stores continue, and a
partial search exits 3. An explicit incompatible `--client` selection fails
instead of silently omitting that store.

`--fast` is an opt-in approximate path for raw JSONL stores. It requires
ripgrep, ASCII query words, and an explicit `--client codex` and/or
`--client claude`; it refuses OpenCode and refuses the all-client default
instead of silently omitting a client. Ripgrep emits complete matching
serialized records, and Nyxloom counts at most one hit per record for each
query term, up to 2,000 records per session and term. The same cap applies to
the basic `--no-index` streaming search. Candidate records that
may contain the search call or a paired result are parsed for self-filtering;
a separate record-count pass supplies BM25 document lengths. Neither pass
reads matched-file activity tails. File modification time supplies the date
sort and is labeled `FILE MTIME (UTC)`; it is a filesystem proxy for activity,
not the transcript's recorded last activity.

Raw mode searches serialized JSON, including keys and metadata, so a match may
come from text the regular search deliberately excludes. Escaped query letters
and Unicode case-fold expansions may be missed. Those tradeoffs are why raw
mode is opt-in. It bypasses the index and does not support phrase, role,
synthetic, family, date, or ranking filters. Session discovery still reads the
small identifying metadata needed to map source paths to session IDs and
deduplicate aliases. For text-field matching, use the default search path.

`--no-index` uses the non-indexed streaming parser when SQLite or FTS5 cannot
be used. It supports basic word matching and client/source selection, but not
role, phrase, synthetic-record, date, family, or explain filters. Both
`--fast` and `--no-index` omit `show '#N'` handles and clear old handles when
the existing cache is writable.

Codex homes can be aliases of one another (for example, `~/.codex2/sessions`
symlinked to `~/.codex/sessions`). Search and bare-ID resolution compare
physical file/directory identities so aliases and directory-link cycles do
not create duplicate work or false ambiguity. The resolver applies the same
deduplication to Claude project candidates and OpenCode database aliases,
where duplicate physical candidates would otherwise look ambiguous. A
single-root `extract-sessions` walk does not union the default Codex homes, so
it does not need this particular root-alias check; file aliases inside one
selected tree remain a possible separate cleanup if that layout appears.

The default `best` order uses the field-weighted BM25 and family evidence
described above; matching-record counts are distinct, so repeating a word many
times inside one record does not increase breadth. `date` puts newer recorded
activity first. Results include the exact source path so a same-ID collision
across local clients remains distinguishable. The
[consumer recipe](CONSUMERS.md#search-local-session-history) shows the
copyable command and output fields.

Invoking-session IDs are scoped to their client: `CLAUDE_CODE_SESSION_ID`,
`CODEX_THREAD_ID`, `OPENCODE_SESSION_ID`, and `PI_SESSION_ID`. Codex constructs
`CODEX_THREAD_ID` for shell-tool commands ([source](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/shell_environment.rs));
OpenCode passes `OPENCODE_SESSION_ID` to shell-tool subprocesses
([merged implementation and regression test](https://github.com/anomalyco/opencode/pull/51975));
Pi documents `PI_SESSION_ID` for LLM-callable bash and PowerShell commands
([environment contract](https://github.com/pi-packages/earendil-works-pi/blob/main/packages/coding-agent/docs/environment-variables.md)).
Claude's variable is verified by the repository's controller integration.
OpenCode and Pi do not set these variables for user-entered terminal commands.
If a selected client has no ID, a five-minute recency fallback checks for
a unique recent search command. It uses source-file time for JSONL clients and
the session's last activity for OpenCode. If multiple sources qualify, none
are excluded and the result summary reports the ambiguity. A historical search
command inside that window can still be mistaken for the current session.
Search-call/result pairs are filtered in every session, including historical
calls. `--include-current` keeps current-session hits while retaining the
pair filter.
