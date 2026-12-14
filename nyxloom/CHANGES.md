# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

### Changed
- Widen managed backlog entry `type` choices to `feature`, `bugfix`, `docs`,
  `cleanup`, `decision`, and `enhancement`. This is backwards compatible:
  every previously valid value remains valid.
- Claude `extract-report` keeps tool names and timestamps on source rows even
  when repeated content-block usage is counted once, including tool names on
  boundary rows such as `AskUserQuestion`. Identical tool-name sequences on
  repeated rows with the same marker, message identity, and sidechain status
  count once, while repeated tool blocks within one row remain separate
  occurrences. Boundary-only message usage has no owning row and is absent
  from block/session aggregates; condensed reports count non-owner and
  unowned rows, and show `—` when an agent row has no counted calls. The
  `extract-usage` family report can include boundary-only usage that
  `extract-report` cannot assign. Claude messages with recorded usage but no
  rendered event also remain outside `extract-report` totals; NL-94 tracks
  this pre-existing gap. The `jsonl-metrics.py` call index now uses a
  later qualified timestamp when the first duplicate copy has an invalid
  timestamp; tool indices stay aligned
  with that message's unique call. In `report-sheet --json`, each first-response
  token field is `null` when there is no counted first response or that token
  dimension is unknown. `first_response_context_size` is `null` when there is no
  first response or the row has no measurable context size;
  `first_response_timestamp` is an empty string when there is no first response.
  The trailing token sums `sum_input_tokens`, `sum_cache_creation_tokens`,
  `sum_cache_read_tokens`, and `sum_output_tokens` are `null` when no counted
  trailing rows exist or any counted trailing row has an unknown dimension.
  `sum_cost_usd` covers only counted rows whose kind is `api_call`,
  `checkpoint`, `assistant_minor`, `thinking_only`, or `qa` across the whole
  block, including a trigger row of one of those kinds; operator and lifecycle
  rows are excluded. It is `null` when those eligible costs are absent or
  unknown and for Pi, whose cost currency is unverified. JSON consumers must
  distinguish `null` from a measured zero. Per-call JSON rows
  expose both `usage_duplicate` and `usage_unowned`; detailed event rows expose
  those values in a `USAGE_STATE` column whose cells are blank, `non-owner`, or
  `unowned`, with a legend that names them as accounting ownership markers rather
  than content repeats. Its CSV appends two fixed columns,
  `usage_duplicate` and `usage_unowned`, after all previously existing columns
  for every source kind, preserving their column positions; CSV cells are
  `True` or `False`. Usage-report `missing_records` coverage text includes
  ambiguous row UUIDs.

- The published `session-family-usage-v1` schema now accepts the emitted
  `path_resolution_failed` issue. The Claude adapter and shared usage projection
  use the same JSONL reader, keeping event and tool attribution indexes aligned
  when malformed JSON or non-object rows are skipped; NL-92's broader malformed
  source-coverage contract remains open.
- The shared JSONL reader replacement-decodes invalid UTF-8 to preserve
  row/index alignment. Rendered extraction text may now contain U+FFFD where
  invalid bytes were previously silently omitted; this presentation effect
  does not change usage totals.

### Added
- `nyxloom-harness extract-usage SESSION_OR_FAMILY` reports per-session,
  subagent, and linked Codex-run token use, context growth, compactions, and
  model/day totals in text or JSON. It reads JSONL incrementally, emits no
  transcript content, shares the normalized usage reader with `extract-report`
  and `jsonl-metrics.py`, and keeps unknown dimensions explicit: text token cells
  show `—` when no usage record was observed, `— (K unknown)` when every observed
  usage record omitted a dimension, and `N (M/K unknown)` when a recorded subtotal
  has omissions; usage-token cells use `—` rather than `?` because they distinguish
  no records, all missing, a partial subtotal, and a complete total. A `?` marks a
  source value that was not reported or cannot be derived from it, including token
  counts such as context-curve and compaction token counts as well as non-token
  values such as cost, model, or duration; a measured duration ends in `s`. Codex
  exec cumulative usage is counted once per run with separate turn totals; thread
  totals show the latest cumulative snapshot and earlier snapshots are superseded,
  so a dimension the latest snapshot omits is unknown, not zero, and renders
  `— (latest snapshot omitted; K snapshot(s) observed)` instead of a zero subtotal;
  the thread-totals header singularizes its turn count the same way
  (`1 observed turn`).
  Pi compactions use their source schema and exclude failed attempts. Controller
  logs use the host-configured `--runs-dir`, and
  repeated sources do not mark an otherwise complete report partial. Claude
  content-block rows collapse by
  safe `message.id`; rows without a safe ID retain call counts but make token
  and cost totals unknown. Claude usage rows are read in one pass and duplicate
  usage is resolved before aggregation while preserving compaction order.
  Skipped malformed JSONL lines and OpenCode message rows are disclosed as
  partial coverage without including row content. Those skips do not change
  numeric token totals or `missing_records`; consumers should check
  `family.status` before treating totals as complete. A live JSONL transcript
  can be partial while its last write is in progress. Conflicting repeats make
  token and cost values unknown, retain the first row's metadata, and mark the
  family indeterminate. In `extract-report`, repeated content-block rows now
  attribute usage once to the first rendered non-boundary row without making
  aggregates unknown; row UUIDs mapping to multiple message IDs are withheld
  and disclosed as indeterminate.
- `extract-report` Pi rows now use the shared usage projection for recorded
  effort, compaction trigger, token counts, and available duration; missing
  source duration stays absent instead of rendering as `0.0s`. Pi's manual
  compaction reason is exposed as `manual`, matching the family report.
- `nyxloom-harness search --view hits` searches normalized source records with
  regex/literal matching, role and record-type filters, normalized context,
  counts, and JSON output across explicit session-family, project, store,
  Codex-run-log, and extra-path scopes. Session and project identity is resolved
  through the shared family resolver; `extract --include-subagents` opts into
  family extraction while the default remains one transcript.
- Search and extraction now share a versioned per-client record projection.
  Metadata-only rows have a closed field vocabulary and do not become
  conversation evidence. Pi `context_edit` exposes only its target and
  remove/replace action, message timestamps take precedence over wrapper
  timestamps, raw `/compact` is a lifecycle record, and stored sessions remain
  distinct from `pi-run-stream` evidence. Claude thinking blocks and tool-call
  IDs are searchable through their declared record and metadata fields;
  extraction preserves valid source prose when the search projection omits it,
  and a lifecycle command in one Claude text block does not absorb later prose.
  The index tracks the projection version separately from its schema version.
- `tools/jsonl-metrics.py orient` measures version-3 `pi --mode json` run
  streams as well as Claude Code transcripts. Auto-detection recognizes Claude
  `assistant`/`user` message envelopes or a Pi run-only record in the first 16
  lines; stored Pi sessions, unsupported Pi schema versions, and unrecognized
  JSONL shapes are refused rather than reported as zero-call Claude transcripts.
  Compaction records alone do not identify a Pi run because stored sessions can
  contain them too. Calls pair by `toolCallId`; each result's text
  length is measured and discarded, while cumulative `tool_execution_update`
  and `message_update` snapshots are excluded (one measured stream had 210
  `tool_execution_update` records against 88 completed calls). Native writes
  and recognized Bash-mediated writes end the measured interval. The Bash
  detector is explicitly heuristic, and the output reports that limitation,
  unknown record types, duplicate starts, unmeasured result shapes, incomplete
  result pairs and unclassified file paths. Duplicate starts do not count as
  orientation calls or charge the same result twice. Record completeness is
  reported separately from path counts; cwd-relative bare filenames are
  classified when the stream gives a cwd, and otherwise remain visible as
  unclassified. Pi path accounting
  handles worktree-relative `cd`, `awk`, `wc`, and sed slices; wildcard patterns
  are not counted as files. Claude Bash rows retain `kind=cmd`, while Pi Bash
  rows report `full` or `slice` from its command-level reader. `--json` and `--handoff`
  remain available, with a pi-only `tool split:` line. The tester-unified lane
  now instruments `tools/` and declares `tools/jsonl-metrics.py` as an
  exact-file Assay source root, so R1 judges the changed implementation.
- The tester-unified lane has no repository-level memory hard cap. The gate
  host owns `dev-gates.slice` capacity, and D-025 keeps pytest-xdist's worker
  cap host-configured rather than deriving it from a serial-run measurement.
- Claude `orient` prints the count of unclassified absolute file paths on
  every report; the line describes measured exceptions without
  claiming every path in every command was discovered.
- The existing Claude `orient` engine now stops on recognized Bash-mediated
  writes and counts every pre-boundary result in the run total, including calls
  without a classified repository path. Shared `awk`/`wc`/glob path accounting
  also changes `readset`, overlap, and pack inputs; historical comparisons can
  therefore shift. Its boundary index is an assistant-message number. When one
  Bash call reads several files, its result length is charged to the first file
  only and later file rows carry zero tokens.
- Bash boundary detection now splits punctuation-aware command chains and
  unwraps loop bodies, common wrappers, nested `bash -c`, and `find -exec`;
  redirect scanning includes nested `-c` script text and unspaced operators.
  Nested scanning stops at 32 levels, and a redirected `{}` inside `find
  -exec` is rendered as `<find target>` consistently with writer-command
  handling. This can change the first recognized write, path counts, gate
  detection, and edit-cluster boundaries. It remains a command-line heuristic.
- `nyxloom-harness extract --format pi` reads both pi session shapes with one
  adapter (`session_extract/adapters/pi.py`): the durable stored session under
  `~/.pi/agent/sessions/<encoded-cwd>/<time>_<uuid>.jsonl` (including a `resume`
  that appends further agent cycles to the same file) and a `pi --mode json`
  run stream (`agent_start`/`turn_start`/`message_start`/`message_update`/
  `message_end`/`tool_execution_*`/`turn_end`/`compaction_*`/`agent_end`/
  `agent_settled`). Operator text, assistant prose, opt-in thinking, tool calls
  with their arguments, truncated failed tool results, compaction boundaries and
  `stopReason: "error"` API errors all normalize to the shared event model;
  `message_start`/`message_update` are skipped because `message_end` carries the
  finished message (one real run stream was 99.2% cumulative partial snapshots).
  Auto-detection recognizes pi by its `session` header record, and a bare pi
  session uuid resolves through `locate.py` (`$PI_CODING_AGENT_SESSION_DIR`,
  `$PI_CODING_AGENT_DIR/sessions`, `~/.pi/agent/sessions`, matched as a
  `<time>_<uuid>.jsonl` filename suffix).
- Every record and message shape pi DECLARES now has a defined disposition,
  and nothing is dropped silently: `custom_message`/`custom` become labelled
  operator-channel context events, `branch_summary`/`branchSummary` and
  `compactionSummary` become lifecycle boundaries carrying their summary
  (under `--show-compaction-content`), `bashExecution` becomes a tool-like
  line carrying the command, its exit code and whether pi excluded it from
  model context, and `context_edit` becomes a marker naming the target it
  masks. A `[pi skipped ...]` footer block (and an `adapter_notes` key in
  `--json`) counts the DELIBERATE skips separately from UNKNOWN ones, plus
  unparseable lines and `parentId` tree breaks, so a reader of a saved
  read-back can see what the adapter left out instead of discovering it by
  accident. The record-type and message-role inventories are read from pi's
  own declarations (`dist/core/session-manager.d.ts`, `dist/core/messages.d.ts`),
  not guessed.
- `--stop-state` supports pi: its own `stopReason` vocabulary becomes a cause
  (`length` = CONTEXT-FULL, `error`/`aborted`/`deferred`/`pending`, an
  assistant message with `stopReason: "stop"` carrying no text and no tool
  call = EMPTY-COMPLETION (thinking-only counts as empty), an end on `toolUse`
  with no later assistant message = TOOL-USE, and an unresolved
  `tool_execution_*`/`toolResult` pair = killed mid-call).
- `nyxloom-harness extract --preset readback --state-file PATH` embeds the
  agent's own living state file VERBATIM as a `STATE (forward-oriented, written
  by the agent)` section placed after the goal anchor and BEFORE the recent
  prose. It is bounded by `--budget-tokens`, truncated only at a paragraph
  boundary (then a line boundary, then a hard character cut -- never to the
  marker alone) with a marker naming the omitted size and the file to read,
  redacted by `--redact-pattern`, and takes priority over the delta while the
  recent-prose tail keeps a reserve. The footer's `state_truncated=`/
  `state_chars=` accounting repeats the fact, so a cut primer is visible to a
  reader who only skims the trailers. Harness-independent: the file belongs to
  the agent, not to a CLI's storage format.

- NL-75 completes Pi's neighboring session-extract surfaces: `extract --follow`
  parses each completed JSONL record incrementally while leaving an incomplete
  final line for the next poll; `extract-lossless` emits only stored text,
  thinking, and summaries; and `extract-report` retains Pi's recorded usage
  dimensions and cost fields, leaving absent values unknown and applying no
  prices. `extract-sessions pi` and `--format pi` list one-file-per-session
  records from configured roots, a session file/store, or a project's recorded
  cwd; the output is flat because Pi stores no parent/child agent lineage.

### Fixed
- Shared record search now retains Codex compaction summaries as synthetic
  evidence, keeps Pi extension messages searchable through the operator role
  without counting them as turns, and indexes OpenCode tool inputs/results.
  Claude extraction preserves source prose when a narrower search projection
  cannot classify it. Readback tail budgeting now reserves space for protected
  operator/interview material before assigning recent prose to the tail.
- Indexed search now closes each SQLite connection after its transaction,
  including error and rollback paths, so repeated searches do not leave cache
  handles open.
- `oci.mdt-base` explicitly records its zero-day age window at target level,
  matching the resolved state and the internal-image policy.
- `nyxloom-harness search` probes stores before transcript scanning and isolates
  unusable clients. Default searches keep hits from usable stores, report each
  skipped store, and return status 3 for a partial search; an explicit
  `--client` selection still fails when its selected store is unusable (NL-79).
  When no store can be searched, it reports that fact and exits 1 instead of
  presenting an empty result as a successful search.
- Harness search now discovers and searches Pi session JSONL files alongside
  Claude Code, Codex, and OpenCode. `extract-debug --format pi` uses Pi's
  lossless source renderer. Current-session IDs are scoped to their harness:
  Claude Code, Codex, OpenCode, and Pi. Codex, OpenCode, and Pi ID variables are
  scoped to documented shell-tool contexts. OpenCode tool-part fixtures cover
  known call/result shapes; verifying the invoking search call in a live store
  remains open under NL-86.
- Search excludes its invocation and paired tool result from record counts,
  excludes the current session by default where its identity is available with
  `--include-current` as an opt-in,
  and prints match/store totals even for zero hits (NL-80). A five-minute
  modified-time fallback applies per client when that client has no ID; it
  excludes only a unique recent source containing the matching search command.
  Multiple candidates remain visible and are reported as ambiguous. A
  historical command inside the window can still be mistaken for the current
  session, so an exported ID is the reliable choice.
- Perl/sed in-place write detection parses option/value boundaries and reports
  only input-file operands, so script text and sed program files are not
  mistaken for modified targets.
- Default search now uses a private incremental SQLite FTS5 index, refreshes
  changed sources, and prunes stale entries under explicit roots or, when none
  are supplied, all cached sources for each selected client (NL-49,
  NL-82). Cards expose titles, prompts, role-labelled snippets, family evidence,
  resume/extract commands, and ranking breakdowns. `show '#N'` opens a bounded
  session sheet from the last indexed search; IDs select every indexed client,
  while source paths select file-backed sessions (NL-48, NL-50, NL-82).
- Indexed ranking weights title, first-prompt, operator, assistant, tool, and
  other evidence; groups subagent hits by parent by default and supports
  `--include-subagents` for separate cards (NL-48, NL-81). Search adds
  record-scoped `--phrase`, role, synthetic-record, date, and active-day
  filters. The 2,000-record per-term contribution cap applies to the
  non-indexed streaming modes (`--fast` and `--no-index`); indexed search does
  not use that approximation.
- Included synthetic records may match a query but do not inflate operator-turn
  counts or the operator-breadth ranking bonus. Pi extension `custom_message`
  and system records, Codex `compacted` records, and Claude records marked
  `isCompactSummary`, `isMeta`, `isVisibleInTranscriptOnly`,
  `interruptedMessageId`, `isApiErrorMessage`, or tag-only slash-command echoes
  use this classification. Pi file-entry and duplicate run-stream records in
  the adapter's deliberate-skip set are excluded from transcript indexing.
  Schema v9 rebuilds older cache rows and clears saved search handles; cards
  label a synthetic best snippet, and JSON exposes that fact.
- Codex prose search uses the adapter's canonical `event_msg` projection for
  old and `item_completed` records. Raw `response_item.message` copies,
  reasoning, runtime instructions, and machine events are excluded. Claude
  `<system-reminder>` blocks are removed from indexed prose. Title and
  session metadata remain searchable without becoming conversation records;
  `show` record totals count transcript evidence only.
- Pi search treats a configured root with no Pi session records as an empty
  store, while a malformed Pi session identity remains an indeterminate store.
  Nyxloom's own search invocation stays indexed for current-session detection
  but no longer inflates the session's turn or record totals. Family cards show
  the matched member IDs, and multi-match `show` diagnostics sanitize paths and
  identifiers before printing.
- Duplicate copies of a client session ID produce one result and do not inflate
  family counts. `--active-on` keeps operator breadth primary and uses
  `--sort-by` to order equal-breadth results. `show` opens the existing index
  read-only and refuses an absent or stale schema with instructions to search
  first. Session titles and search/show diagnostics collapse to one sanitized
  terminal line.
- Search role filters leave title and first-prompt metadata searchable, while
  date filters remain conversation-record scoped; current-session exclusion
  removes descendants without dropping siblings. Saved `#N`
  handles carry query, UTC time, and mode, and search invocations rejected by
  the search guard or handler, plus non-indexed searches, clear stale handles
  when the private index is writable. Terminal output
  replaces bidi-format controls while preserving ordinary Unicode text. Title-
  only cards identify the metadata match, usage errors record their own failed
  mode, and OpenCode current-session fallback uses session activity rather than
  database modification time.
- Pi lossless output now handles string-form message content and includes the
  adapter's deliberate/unknown skip counts. Pi report output keeps only known,
  finite numeric ledger dimensions; it leaves generic `cost_usd` blank because
  the source schema does not establish a currency.
- Claude session lookup skips vanished and dangling transcript aliases rather
  than letting an unrelated stale symlink make a UUID lookup indeterminate.
- The pi adapter's `parentId` "tree break" count no longer compares a
  record's parent with the PREVIOUS record's id. pi's own session files
  interleave `compaction`/`context_edit`/`model_change` entries into that
  chain, so a perfectly LINEAR session printed a "parentId breaks the linear
  chain" line into a successor primer. It now counts only real divergence: a
  fork (one parent with two or more children, counted once) or a `parentId`
  naming an entry the file does not contain (NL-77).
- A pi `custom` message with no renderable text is counted as a deliberate
  skip (`custom (no text)`) instead of vanishing; extension context pi really
  injected must not disappear from both the events and the skip disclosure
  (NL-78).
- `nyxloom/assay.toml`'s `session-extract` lane now runs
  `tests/test_session_extract_pi.py`: the lane enumerates its test files, and
  the pi adapter's tests were not in that list, so the lane judged the adapter
  at ~0% coverage and re-judged its mutants with no test able to see them.
- `--redact-pattern`'s placeholder names the matched rule by its ordinal
  (`#1`, `#2`, ...) instead of echoing the regular expression, which could
  itself be the sensitive string the pattern was written to remove (NL-72);
  an INVALID `--redact-pattern` is reported by the same ordinal, so the error
  message does not leak the pattern either.

<!-- cmru: release history -->

## [0.13.0] - 2026-11-11
<!-- cmru: generated -->
<!-- cmru: source-end=a68637c700fca1bb7c9d52f2561cbd3c9ceedcde -->

### Added
- feat(nyxloom): extract agent communication and bounded readback (7f8dfcd01)
- feat(nyxloom): add mechanical Codex stop-state and stall checks (07b0c48ec)

### Fixed
- fix(nyxloom): classify first-open cleanup handler (a91b38ee6)
- fix(nyxloom): serialize SQLite first-open initialization (2a5baa991)
- fix(nyxloom): preserve agent item structure under the tight cap (20f3ee463)
- fix(nyxloom): protect operator readback and bound agent headers (3f63eaf7c)
- fix(nyxloom): type readback footer without excluded branch (9712b3031)
- fix(nyxloom): reserve readback accounting overhead (18f16f1dd)
- fix(nyxloom): preserve negated noun subject separator (11a2c4cee)
- fix(nyxloom): close round-4 stall review blockers (438ef26a4)
- fix(nyxloom): reject negated wait subjects and completions (dad0384ad)
- fix(nyxloom): scope stall wait negation to its predicate (50beebd48)
- fix(nyxloom): close Codex stall review blockers (41a449176)

### Documentation
- docs(nyxloom): anonymize the real-session provenance note (603a709b0)
- docs(nyxloom): close delivered readback backlog entries (b6e2c5ca1)
- docs(nyxloom): scrub concrete local session path (cfdfa0a35)
- docs(backlog): file search and readback evidence gaps (b4cbf0a7c)
- docs(backlog): fix review findings for backlog filing (54fead686)
- docs(run-gate): make T0-T3 tiers normative (b15962086)
- docs(test-tiers): rev 4 after re-review 3 (N7, N8, S11-S15, nits) (ae5c6691a)
- docs(backlog): file NL-57..59, KI-146..147, RG-256..259, NC-29..30, B523 (ea774a73d)
- docs(test-tiers): rev 3 after re-review 2 (N1-N6, S1-S10, nits) and operator round 3 (99cfc29e2)
- docs(testing): add eatmydata and page-cache sharing to the cheap wins (866b6f376)
- docs(testing): revise tier methodology and lane rework after review (1db3b353b)
- docs(testing): add T0-T3 test tiers and the lane rework design (0a606b192)
- docs(backlog): correct stale line cites, blank line, AW-BL-04 open items (review findings 1-7) (1bf488a12)
- docs(nyxloom): file NL-55 (infra/agent-cli image installs codex/opencode unverified, old pins) and regenerate the backlog index (b2c7b33a5)

### Testing
- test(nyxloom): cover pre-connection initialization failure (6f00c0d18)
- test(nyxloom): kill readback cap and exact-fit survivors (ee4813f74)
- test(nyxloom): cover the capped launcher result header (d705efdb1)
- test(nyxloom): make the full hang oracle load-independent (6e62f597f)
- test(nyxloom): exercise protected readback overrun footer (9633b92c5)
- test(nyxloom): kill exact-fit agent communication bound mutant (9cb4d9bd0)
- test(nyxloom): cover combined readback time and budget controls (76dce06ee)
- test(nyxloom): kill readback mutation survivors (6658febf4)
- test(nyxloom): wait for no-gate probe before asserting completion (8a951e1ec)
- test(nyxloom): assert unreadable last-file fallback (747d19577)
- test(nyxloom): cover readback fallback and drop-span boundaries (4a55501c4)
- test(nyxloom): track successor agent communication expansion (9de436f11)
- test(nyxloom): prove summary agent communication cap (bbc5888b5)
- test(nyxloom): harden readback budget and agent boundaries (dc65ad159)
- test(nyxloom): cover completed wait prose (62ceaed82)
- test(nyxloom): kill final Codex stall survivors (0bf4ba91d)
- test(nyxloom): kill Codex stall mutation survivors (d95146aa7)
- test(nyxloom): cover malformed Codex parser optionals (adfd724aa)
- test(nyxloom): cover Codex parser branches (bf598b66c)
- test(nyxloom): register stall tests in session-extract lane (13b79bf81)
- test(nyxloom): remove trailing whitespace from stall fixture (acb258062)
- test(nyxloom): harden Codex stall boundaries (fb519faba)
- test(nyxloom): cover Codex stall parser and report boundaries (ab466baec)

<!-- cmru: pending release notes begin -->
### Added
- `nyxloom-harness extract --preset readback` produces a bounded controller
  handoff by priority with `--budget-tokens` (default 50,000, estimator
  `rendered characters / 4`) and reports kept/dropped classes, dropped cost
  and time span, source span, and protected operator/interview overrun in its
  footer. Operator turns and interview answers are never budget-dropped.
- `nyxloom-harness extract --agent-comms off|summary|full` includes
  Agent/Task/SendMessage prompts, task-notification summaries/results, and
  recognized Codex/OpenCode launcher run results as `AGENT-OUT` /
  `AGENT-IN`; the complete rendered item, including its header, obeys the
  per-item cap; `successor` and `readback` use `full`.
- `nyxloom-harness extract --since` accepts ISO-8601 timestamps with a timezone
  (strictly after) and relative durations such as `5h` and `90m` (inclusive),
  while preserving existing adapter markers and disclosing the resolved cutoff.
- `nyxloom-harness extract --stop-state` now supports Codex rollout files and `codex exec --json` streams through a dedicated `codex-exec` adapter, with completed/interrupted/killed/empty causes and in-flight call tracking.
- `nyxloom-harness extract --stall-check` adds deterministic Codex stall verdicts (`ok`, `intent-only-ending`, `tool-call-as-text`, `empty-run`, `ended-mid-wait`) plus optional delivery-report checks (`report-missing`, `report-skeleton`) in text and versioned JSON, with non-zero exits for red verdicts.

### Fixed
- Codex stall detection recognizes observed present-continuous ongoing-action endings and classifies terminal failures without an assistant message as `ended-mid-wait`.
- Negated wait predicates such as "no campaign is in progress" and "nothing is
  still running" no longer count as active waits, while a discourse-opening
  "No, the gate is still running" does. Negated completions such as "not yet
  finished" no longer hide an active wait.
<!-- cmru: pending release notes end -->

## [0.12.3] - 2026-11-07
<!-- cmru: generated -->
<!-- cmru: source-end=77da6f33f202df26ab8321b10f1addc8b3ad41b8 -->

### Fixed
- fix(nyxloom): nyxloomd wheel-build stage pulls python:3.14-slim via mirror.gcr.io (6452353cc)

### Changed
- chore: retire modern-debian-tools-python-debug; mdt-cockpit is its successor (2015c4e00)

<!-- cmru: pending release notes begin -->
### Changed
- nyxloomd now uses the mdt-cockpit Python 3.14 / PHP 8.5 devcontainer image as its base; the host image target uses the matching image and tag.
- The nyxloomd wheel-build stage pulls `python:3.14-slim` through `mirror.gcr.io` instead of Docker Hub.
<!-- cmru: pending release notes end -->

## [0.12.2] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=bb1194bbf6bf3ace6fe19132872a2140320e6409 -->

### Added
- feat(assay): R2 lanes declare jobs_max and run-gate jobs=auto (assay-jobs audit) (fe53428a8)

### Changed
- nyxloom: session-extract lane takes its base from the request; cap 1500 (7af420ba8)

### Documentation
- docs: replace stale one-candidate-at-a-time comments (review LOW-1) (a44e2da85)

<!-- cmru: pending release notes begin -->
### Fixed
- `session-extract` R2 lane: the one-time SHA base pin aged into a 1204-candidate plan above the 1203 cap (every attempt exit 4,
  MUTANT_LIMIT_EXCEEDED). The lane now takes `base_source = "request"` (`run-gate --base <previous nyxloom-v* tag> session-extract`;
  `nyxloom-v0.11.1` plans 885 candidates) and the cap is 1500 with a documented rationale in `assay.toml`.
<!-- cmru: pending release notes end -->

## [0.12.1] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=90626896146b57db4be70616999efddb5a57665d -->

### Fixed
- fix(nyxloom): publish the typed result before the receipt so no reader sees a receipt without it (NL-12) (4c7ba6d65)
- fix(nyxloom): NL-9 L7 sibling paths, NL-28 L4 precision, NL-25 coverage-floor assert (4b4be42ba)
- fix(nyxloom): stale src/nyxloom.egg-info no longer shadows the installed version (NL-24) (684b785c6)
- fix(nyxloom): terminate child when child.pid publish fails (NL-53); drop retired gate-verify text and knob (NL-13, NL-14) (55792dfe6)
- fix(nyxloom): session-extract effect detector misses and false positives (NL-35) (5351e28bb)
- fix(nyxloom): publish child.pid atomically; order in-process SIGTERM tests on child output (0ec64508b)

### Changed
- Merge branch 'feat-ciu-clix-20261104' (f8c2cb6a3)
- Merge branch 'fix-nyx-3-20261104' (3c0f08c89)
- Merge branch 'fix-nyx-2-20261104' (60b45c0b4)
- Merge branch 'vss-20261103_175855-voice-screen-share' (f80080ed5)
- nyxloom backlog: nyxloomd derives the docker gid by stat (NL-54) (afa9b7d39)
- refactor: move mattermost-server/ to voice-screen-share/mattermost-server/ and update references (24c216156)
- Fix capped root growth and wizard manifest naming (86b466e51)
- chore(debian-install-v2): name wizard requirements by use case (fb071df80)

### Documentation
- docs(nyxloom): close NL-12, NL-24, NL-35 and note the NL-38 docs part in the backlog (1575d3aff)
- docs(ciu): sweep callers of the adoption's forced spellings across the monorepo (bfb2a0b07)
- docs(nyxloom): replace hard-coded instance ids with placeholders and ciu resolve (NL-38 docs part) (7f42cac7b)
- docs(nyxloom): mark NL-9, NL-28, NL-25 fixed (4b4be42ba) (b80308c12)
- docs(nyxloom): close NL-53, NL-13, NL-14 and add CHANGES lines (vbpub@55792dfe6) (13637b2dd)
- docs(nyxloom): file NL-53 (unsupervised child when child.pid publication fails) (0dbd0af48)
- docs(nyxloom): re-measure test_wrapper.py size in ownership inventory (2b760a2fb)

### Testing
- test(nyxloom): NL-14 warning spy replaces the module log entry (lazy-proxy guard) (906268961)
- test(nyxloom): ownership inventory records the new wrapper.py size (d047302d8)
- test(nyxloom): reap stray sleep children of the interrupt and SIGKILL-drill tests on failure paths (122865e80)
- test(nyxloom): neutralise late SIGTERM and stop signalling thread in wrapper SIGTERM tests (330f0d34f)

<!-- cmru: pending release notes begin -->
- fix(nyxloom): wrapper terminates the child and records a `child-pid-publish-failed` refusal when `child.pid` cannot be published (NL-53, 55792dfe6)
- fix(nyxloom): scaffolded gate Dockerfile no longer points at the retired `nyxloom gate verify` (NL-13, 55792dfe6)
- fix(nyxloom): remove dead `Policy.gate_verify_interval_days` and `ReconcileInput.days_since_gate_verify`; a toml still carrying the key loads and warns (NL-14, 55792dfe6)
- fix(nyxloom): NL-9 lint L7 validates a bare scope.touch path into a sibling monorepo project against the real file instead of accepting it unchecked
- fix(nyxloom): NL-28 lint L4 (P78) ignores path/command-shaped tokens and code fences and reports once per handoff naming every oracle
- feat(nyxloom): NL-25 add `coverage-floor` to the gate asserts vocabulary (schema, config docs, STANDARD.md), distinct from `changed-line-coverage`
### Fixed
- fix(nyxloom): session-extract effect detector (NL-35): `sudo -u`/`timeout -s` wrappers, bare `git tag` and `curl -H "a -d b"` false positives, more than 12 leading assignments, `$(...)` inside double quotes, and `$VAR` command heads listed as "possible effect, head unresolved"
- fix(nyxloom): a leftover `src/nyxloom.egg-info` no longer shadows the installed distribution's version when `exec-nyxloom.py` runs from a checkout (NL-24)
- docs(nyxloom): operational READMEs, ntfy/pwmcp-instance/nyxloomd files and the process-model doc use `<instance_id>` placeholders and `ciu resolve` instead of a hard-coded instance id; the plain-compose fallback derives its container and network names from `NYXLOOM_CONTAINER_PREFIX` (NL-38, docs part)
- fix(nyxloom): the wrapper publishes the typed result before the receipt, so a reader that sees the receipt never reads a missing result for a leg that answered (NL-12)
- test(nyxloom): stray `sleep` children of the interrupt and SIGKILL-drill tests are reaped on failure paths
<!-- cmru: pending release notes end -->

## [0.12.0] - 2026-10-30
<!-- cmru: generated -->
<!-- cmru: source-end=f6dc2b9508a0ebc330a9561a6ddb3dbb80e8bc10 -->

### Added
- feat(nyxloom): add managed-browser usage PDF export (31885246e)
- feat(nyxloom): add offline HTML usage report (fbe6c27c0)
- feat(nyxloom): add usage chart data layer (2e451afb0)
- feat(nyxloom): add usage pricing and calibration (2fee84a8e)
- feat(nyxloom): add metadata-only Claude usage report (3af0bfdb3)

### Fixed
- fix(nyxloom): harden usage CSV and source-version floors (2760e2723)
- fix(nyxloom): secure anchor parent before reading (98dd2bbde)
- fix(nyxloom): warn for missing selected usage anchors (770a30fd5)
- fix(nyxloom): close usage branch findings (10c5f3bfb)
- fix(nyxloom): reconcile usage report with plan review (5dffd449f)

### Changed
- Remove unreachable usage provenance fallback (cc1ce5555)
- Fix usage windows CLI coverage path (bd02247b2)
- chore(nyxloom): size session-extract campaign for full run (c2448ef59)
- Close session extract coverage branches (abd554f7d)
- Widen mutation cap for candidate planning (f650feb26)
- Keep unpriced call in rolling window fixture (db23fe7fa)
- Align usage window fixtures with reset bounds (8e0df267d)
- Bound usage reset boundaries to query window (630c04333)
- Include strict CLI cases in usage coverage gate (345f277d8)
- Run usage coverage gate serially (48e5d01f7)
- Fix nyxloom usage round-two findings (a5e09046d)

### Documentation
- docs: record nyx-b3fix continuation results (a872aa7cd)
- docs(nyxloom): record nyx-b3fix gate outcome (2feec39d9)
- docs(nyxloom): record usage fix round two evidence (ce435465f)
- docs(nyxloom): record usage review reconciliation (04a16e345)

### Testing
- test(nyxloom): close whole-source usage coverage gaps (19a353a31)
- test: cover anchor read I/O errors (a43c0fcf9)
- test(nyxloom): cover empty usage titles (1e9cf22d1)

<!-- cmru: pending release notes begin -->
### Added
- Add `nyxloom usage report` for metadata-only Claude Code usage across sessions and nested subagents. Freeze `usage-report-v1` with a deduplicated call ledger, provenance, lineage edges, typed lifecycle/rejection events, self/subtree totals, coverage warnings, UTC half-open windows, and table/JSON/call-ledger CSV renderers.
- Add dated exact-model Anthropic API-equivalent USD estimates, configurable experimental weights, guarded `cost-state` fit diagnostics, observed-reset windows, and private versioned operator usage anchors with bounded calibration.
- Add the `usage-charts-v1` chart-data extension and `nyxloom usage charts`: self-cost-partitioned time buckets, top-N plus exact `other`, joined context data, packed swim lanes, deterministic IDs/colors, and peak/event-preserving context decimation.
- Add `nyxloom usage report --format html --out FILE` as a private offline single-file report with a hierarchical table, joined SVG diagrams, exact live filtering, synchronized isolation, keyboard controls, safe embedded JSON, and A4 landscape print CSS.
- Add `nyxloom usage report --format pdf --out FILE` through the optional PWMCP `BrowserLease` client, with repeated table headers, unbounded page flow, row-preserving breaks, and private PDF output.

### Changed
- Reconcile usage reporting with the plan review: file-local stream deduplication and exact copied-prefix identity, explicit conflict handling, structural compaction events, shared lineage resolution, deterministic IDs/order, and timestamp-based clipping.
- Keep successful deduplication counts visible without mislabeling a complete merged ledger as partial coverage.
- Keep raw tokens, local weighted shares, API-equivalent USD and subscription-limit percentages distinct; unknown prices and unidentified account coverage remain unknown.
- Build chart extensions from the complete windowed tree before display folding; `--depth` and `--min-share` now affect only the rendered hierarchy.
- Let report, chart and windows commands select the private anchor store with `--anchor-file`; invalid optional anchor state warns, reports `unreadable` with a structured warning, and leaves the query available without anchors.
- Apply `usage windows` `--since/--until` consistently to calls, reset evidence and reset timestamps, threshold events, and interval metrics using the half-open UTC range; clip the rolling view to the same range.
- Expose conflicted representatives in CSV, table, HTML and PDF outputs, and retain folded-node series in the HTML joined charts under their visible parent or `other` row.
- Reject custom price tables that combine `fast` and `over_threshold` rates for one model, since the modifier precedence is undefined.
- Preserve a deterministic cross-file conflict representative with a `conflicted` flag and conflict-record link; clarify that `project_id` is stable across reports and active span is a sum across nodes.
- Raise the `cli-extended` runtime floor to 0.4.0 for Nyxloom's generated semantic CLI review workflow.

### Fixed
- Resolve child rows to the shared tree nodes before sorting the HTML hierarchy, so reports with multiple sibling agents render and print completely.
- Deduplicate mixed stream rows through both request and message identities, retain cross-file conflict representatives, and sort node events after inferred drop events are appended.
- Create private mode-0700 usage-output parent directories, retain mode-0600 files, and translate preparation/write failures into clean CLI errors.

### Testing
- The registered `session-extract` selection includes all usage test files; R0 and R1 passed with 100% changed-line coverage (7,295/7,295 statements; 1,580/1,580 branches). The detached tester-unified BrowserLease acceptance passed for full/folded ledger totals and joined chart points with zero network requests. The overall registered lane remains incomplete: R2 hit its lane time limit with 1,199/1,201 candidates complete, two per-candidate timeouts, and R3 unstarted. See the [iteration 4 report](nyxloom-trove/reports/nyxloom-usage-iteration-4-REPORT.md) for the exact evidence and limits.
<!-- cmru: pending release notes end -->

## [0.11.1] - 2026-10-28
<!-- cmru: generated -->
<!-- cmru: source-end=4305298770107130718c89a5dc35aaea45f8bda9 -->

### Fixed
- fix(cmru): orphan-sidecar abandon withholds on publication evidence; build-push callers report an unsynced package; cleanup --policy precondition documented (review round 1) (336938cab)
- fix(nyxloom): lint L7 accepts an absent scope.forbid path (NL-26) (2b83e5921)

### Changed
- Merge nyxloom 0.11.1 wave: deterministic capture/SIGKILL drill tests, L7 lint, NL-26 — vbpub@0204aa8a3 (430529877)

### Testing
- test(nyxloom): make the stream-json capture and SIGKILL drill tests ordering-deterministic; L7 SPEC row + archived-forbid test (NL-26 review) (0204aa8a3)

## [0.11.0] - 2026-10-21
<!-- cmru: generated -->
<!-- cmru: source-end=b44ee3604f3460d74c7d82d6e78f92cbfb7dfbc1 -->

### Added
- feat(assay,ciu,cmru,cgroup-profiler,nyxloom,run-gate): complete integrated release wave (1fa737782)
- feat(run-gate): make wheel SemVer the only supported interface (9a0e192ab)
- feat: add contract-2 resource event attribution (90dc9078d)

### Fixed
- fix: close remaining release wave review findings (edac3e69c)
- fix: close release-wave followup findings (08632f747)
- fix: close release-wave review findings (49e4be092)
- fix: bind image builds to exact source identity (a0ad6f40d)
- fix(nyxloom): clarify cli-extended upgrade ownership (b89ad60bc)

### Changed
- Merge main into CGProfile release candidate (f4933a2d5)
- backlog: file NL-46..50 for nyxloom-harness search gaps (cc9cdadc8)
- nyxloom: NL-23 note, second batch of stale canonical skill evidence (dstdns W05) (7b033ff49)
- nyxloom: NL-23 note, canonical skills carry retired consumer mechanics (dstdns W04 evidence) (b261b03a2)
- Merge branch 'cmru-release-readiness-20261015' into run-gate-rg93-git-metadata-20261013 (a23adb85a)
- Merge branch 'tool-release-wave-20261014' into run-gate-rg93-git-metadata-20261013 (9df3aba6a)
- merge main into run-gate-rg93-git-metadata-20261013 (1ba70a8ea)
- Merge branch 'main' into cmru-release-readiness-20261015 (b5bf27485)
- merge: sync release wave with main (a49c7ad9e)
- merge latest main into Run-Gate SemVer candidate (7af06b66c)
- chore(gates): declare mutation resource ceilings (da06e52de)
- chore: integrate contract-2 release wave (336336d81)

### Documentation
- docs(nyxloom): add operator backlog follow-ups (673d0a709)
- docs(nyxloom): file unique short session ID lookup (f3db44ce9)
- docs: preserve final release-wave reviews (d6cf64998)
- docs(nyxloom): add compact assignment audit feedback (d9ac353fd)
- docs(nyxloom): file successor brief scope preservation (0e9d6219e)

### Testing
- test(run-gate): repair five selftest cases; complete the observer wrapper example (a1638d1d1)

<!-- cmru: pending release notes begin -->
### Changed
- Declare released `cli-extended>=0.3.0` as a runtime dependency instead of vendoring it; install the released cli-extended wheel first (GitHub Releases only, never PyPI). Details: `nyxloom/nyxloom-trove/reports/MM-MOVE-REPORT.md`.
- The remote mutation-audit host launcher requires a loaded systemd cgroup parent before cloning or starting Docker containers, and applies that parent to builder, staging, worker, and report-relay containers.
<!-- cmru: pending release notes end -->

## [0.10.1] - 2026-10-09
<!-- cmru: generated -->
<!-- cmru: source-end=5bf6db82bdd61a5b9a46b6035ee4c76de944e87d -->

### Fixed
- fix(mm-move): cmru dependency declaration, --root-folder docs, path guard test, NL-39 (e4b2aee46)

### Changed
- Cover fast harness search branches (ccd28b49f)
- Add approximate fast harness search mode (034df83f2)
- Assert worker batch byte bounds (4bf58026c)
- Keep worker batches within byte limit (6c6cc2f23)
- Cover remaining harness search branches (e401c317e)
- Cover bounded harness search edge cases (f96cfa465)
- Record guarded entrypoint worker policy (899a171aa)
- Verify guarded harness wrapper before spawning (459b7e9cb)
- Identify safe harness worker entrypoints (285478670)
- Harden bounded search workers (82db773dd)
- Speed up harness session searches (ebb40c676)
- Close harness search coverage paths (f3e7e84c5)
- Merge Claude aliases across selected roots (571dd43cf)
- Use source IDs for hard-linked Claude sessions (0b63fa406)
- Fix harness search alias and scan edge cases (9a2526a31)
- Fix reviewed harness search edge cases (f893ba3b1)
- Cover harness search cleanup and edge paths (fa26f72bf)
- Optimize local harness session search (601fc686e)
- refactor(mattermost): rename project folder mattermost/ to mattermost-server/ and update references (3ef40d9ff)
- build(nyxloom): depend on the cli-extended wheel instead of vendoring it (NYX-CLIX, CX-D1) (c6557bb79)
- refactor(mattermost): update references after the move; mattermost becomes its own ciu root (95f97f4b6)
- refactor(mattermost): move nyxloom/mattermost to mattermost/ at the vbpub root (4fa965773)

### Documentation
- docs(nyxloom): MM-MOVE + NYX-CLIX report (3d25cfee2)
- docs(cli-extended,nyxloom): record nyxloom's vendoring removal (NL-30 packaging items, program row 3); NL-38 note on the stack move (a6500c523)
- docs(nyxloom): cite the CIU-132 backlog record by heading, not a drifting line range (9a68b54ee)
- docs(nyxloom,ciu): NL-38/CIU-118 review fixes (hard/warn split, oracles match design, port source, sibling prod names) (a7720a53e)
- docs(nyxloom,ciu): NL-38 design ruling (runtime discovery of mattermost target) and CIU-118 service-discovery follow-up (fd2063c6d)
- docs(nyxloom): curate the released 0.10.0 changelog (highlights), demote the stale 0.6 draft heading, drop the moved draft (1264d9401)

## [0.10.0] - 2026-10-07
<!-- cmru: generated -->
<!-- cmru: source-end=9444bd1d87f08ce0e51c71bb8cc69c4b90b2504a -->

### Highlights (hand-written, curated after release)
- **`nyxloom-harness extract` presets and option groups.** `--help` groups every option (Source & range, Content selection, Rendering & compression, Derived sections, Output). Four presets bundle them: `--preset watch|successor|review|ledger`, and an explicit option always overrides the preset. `watch` is a prose-only follower (operator plus assistant prose, timestamped, interviews compact, `--jsonl` a stable versioned line format `{"v":1,"ts","role","text","agent"?}` for the VS Code extension).
- **`--successor-brief [--order TEXT|@FILE]`** primes a FRESH agent from a stopped subagent's transcript: the original brief, later turns, timeline, whole-session ledger with detected external effects, and stop state. The `nyxloom-successor` skill wraps it. Claude Code adapter only (NL-31).
- **`Intent:` pairing.** An `Intent:` line is shown on its Edit/Write call and kept in the prose everywhere else. Failed tool results are shown by default. A harness interrupt is a STOP marker, not an operator message.
- **Mattermost:** `mattermost/tools/mm_reachability.py`, a read-only, config-driven reachability check (pings from every vantage, webhooks with a stale-host check, PATs, accounts; secrets redacted; `--post` opt-in). `[intake_bridge]` now targets the current instance (`nyxloom-3oqua1`); NL-38 tracks deriving it.
- Docs: E-020, the subagent resume matrix (who stopped an agent decides resumability).

### Added
- feat(nyxloom/mattermost): mm_reachability.py dynamic reachability diagnostic (92dca9078)
- feat(nyxloom): SUCCESSOR-2 round 3 - watch keeps interviews compactly, versioned --jsonl, real-corpus fixture, gap-closure tests, docs/skills/E-020 (a04cb6167)
- feat(nyxloom): four extract presets (watch, successor, review, ledger), --prose-only/--jsonl watch rendering, --no-prose/--no-ledger/--no-stop-state (3b5b361aa)
- feat(nyxloom): SUCCESSOR-2 checkpoint 2 - extract option groups, --preset successor, VERIFIED_HARNESS_VERSIONS warning, agent-control ledger rule (0cc56c7e3)
- feat(nyxloom): SUCCESSOR-2 checkpoint 1 - exact interrupt match, header cwd/branch/line, mutating-only effect detection (shellcmd), compression options, Edit/Write intent pairing, R2 survivor tests (a8f05bc50)
- feat(nyxloom): extract --tool-calls/--tool-errors, whole-session ledger with external effects, stop state, --successor-brief (WIP checkpoint 1: CLI + tests; skill/docs/gate pending) (3e9bdf146)
- feat(nyxloom): add local harness session search (14dcfa734)
- feat(nyxloom): adopt cli-extended command surfaces (f73af03b1)

### Fixed
- fix(nyxloom/mattermost): mm_reachability review follow-ups (18b25ba7e)
- fix(nyxloom): intake_bridge targets the current mattermost container (3oqua1); file NL-38 (76445de8d)
- fix(nyxloom): SUCCESSOR round 3 (unpaired Intent kept, stop-state tail, watch declined interviews, R2 cap 200, docs) (c4812cbc8)
- fix(cmru): W0-GATE review fixes - deterministic gate-report tests, sample/template handler argv, git probe env, mutant-killing tests, CIU-129/NL-31 filed (35b7f2968)
- fix(nyxloom): close search database connections directly (c1d0fbe2d)
- fix(nyxloom): make daemon help side-effect free (7da07e106)
- fix(nyxloom): address CLI adoption review findings (e3e5d5a98)
- fix(nyxloom): handle incomplete wrapper pid publication (d08451bf0)
- fix(nyxloom): preserve frozen planner baseline (3029fca10)
- fix(nyxloom): complete cli adoption gate corrections (72d60c87e)
- fix(nyxloom): make cli adoption gate executable (01e50efac)

### Changed
- Merge nyxloom-successor-2026-10: extract presets (watch/successor/review/ledger), option groups, intent pairing, stop state, effects (9d162f711)
- chore(nyxloom): session-extract R2 cap 350 / budget 6h (measured 336 candidates; 151 and 201 were cap+1 sentinels) (bc9633eb7)
- chore(nyxloom): session-extract mutant cap 60 -> 66 (plan: 61 candidates) (1109d6de0)
- chore(nyxloom): session-extract mutant cap 52 -> 60 (53 candidates) (9b6f28d34)
- chore(nyxloom): session-extract lane runs the successor tests; mutant cap 45 -> 52 (f055bf355)
- backlog(nyxloom): NL-29 manual-controller agent-concurrency cap has no config SSOT (2acf9b701)
- Assert malformed Claude question row decoding (8df26ed14)
- Correct Nyxloom final R2 plan count (6617c44e1)
- Record Nyxloom R2 scope correction (5e8b7f813)
- Fix malformed Claude question input handling (cc818af1d)
- gate(nyxloom): align R2 base with current main (263a34bbd)
- gate(nyxloom): bound session-extract R2 to current main (0fa58a9f7)
- Merge branch 'nyxloom-session-cli-acceptance' into integration/nyxloom-finalize-20261001 (0cf4637c8)
- backlog: file B141, NL-26..28, RG-69..71 from dstdns pipeline 2026-09-30 (8730098d0)
- backlog: file dstdns 2026-09-30 tool findings (assay B136-B140, run-gate RG-66..68, nyxloom NL-23/24) (27d688219)
- merge: nyxloom testability doctrine + cmru KI-35 (docs/testability-cleanup-20260928) (5248b345d)
- merge: integrate origin main with local main (9f3158f02)
- Isolate daemon entrypoint test argv (5d5224af4)
- Document session acceptance fixture coverage (7ecebf2ea)
- Record P113 review and gate status (8a533a5f2)
- Preserve multiline Claude question answers (d965ad222)
- Add real-shape CLI acceptance corpus for session extraction (5a52170a8)

### Documentation
- docs(nyxloom): move the 0.10.0 hand draft out of [Unreleased] for the cmru-generated release section (KI-30) (9444bd1d8)
- docs(nyxloom): SUCCESSOR report, Round 3 section (b3d071553)
- docs(nyxloom): SUCCESSOR-2 report, Round 2 section (2b9bd2960)
- docs(nyxloom): file NL-35 (shell-variable indirection residual) and NL-36 (MCP edit/write tool with required intent) (7b0ffdf51)
- docs(nyxloom): SUCCESSOR REPORT final tester-unified row (b9bbc2a8c)
- docs(nyxloom): SUCCESSOR REPORT; session-extract lane cap 150 / budget 3h (plan: 144 candidates) (ef538200b)
- docs(nyxloom): nyxloom-successor skill, E-020, E-015 correction, backlog NL-31..NL-34, README/CHANGES (WIP checkpoint 2) (e3c3d7a1c)
- docs(cli-extended): file planned adoptions in each tool's backlog (W10) (c8a56ad8f)
- docs(nyxloom): close integration evidence (ab62f101f)
- docs(nyxloom): file truthful coverage-floor assert vocabulary gap (5e040b43e)
- docs(nyxloom): record final CLI gate status (8843db2d4)
- docs(nyxloom): drop a merge-order note from the testability section (7dfa1056c)
- docs: apply fresh review to the testability doctrine and cmru KI-35 (851d1648e)
- docs: add mutation-testability design guidance; file cmru KI-35 (703505aa5)
- docs(nyxloom): record CLI review gate evidence (8df791c1b)
- docs(nyxloom): record cli adoption completion (3e62b4082)
- docs(nyxloom): record rebuilt cli adoption wheel (d0f3d771a)
- docs(nyxloom): record final wheel evidence (e1094a6eb)
- docs(nyxloom): refreeze CLI grammar decision (8c17cda29)
- docs(nyxloom): decide source-derived CLI value constraints (c4ba7d921)
- docs(nyxloom): refreeze scope rule amendment (3a38879a4)
- docs(nyxloom): remove blanket task-scope edit ban (03e7942e8)
- docs(nyxloom): refreeze P112 standing-rule amendment (e00423ee3)
- docs(nyxloom): relax P112 scope inventory restriction (918d2c6d8)
- docs(nyxloom): refreeze P112 session docs scope (fdad147d1)
- docs(nyxloom): expand P112 session CLI docs scope (b29ffc5ff)
- docs(nyxloom): refreeze P112 local lint scope (2afa64b17)
- docs(nyxloom): include local lint CLI tests in P112 (6721b4262)
- docs(nyxloom): refreeze P112 command test scope (4cde9d14b)
- docs(nyxloom): expand P112 command test scope (269c2ad7d)
- docs(nyxloom): refreeze P112 amended scope (ae8a8a2c8)
- docs(nyxloom): amend P112 image build scope (82e812bc0)
- docs(nyxloom): record P112 build scope blocker (6203cac3d)
- docs(nyxloom): repin adoption handoff (8d77f2216)
- docs(nyxloom): clarify harness skill boundary (ee2d37979)
- docs(nyxloom): pin cli-extended adoption handoff (9fa7caee8)
- docs(nyxloom): add cli-extended adoption handoff (52791c6f0)
- docs(nyxloom): record final CLI audit gate (a98fb370b)
- docs(nyxloom): lock backlog wizard fields (1fcf5335d)
- docs(nyxloom): record CLI adoption audit decisions (ca0fe0751)
- docs(nyxloom): refreeze cli audit input revision (d3cca99df)
- docs(nyxloom): scope docs and packaging ownership per handoff (253125a69)
- docs(nyxloom): refreeze cli audit handoff (240ad9dde)
- docs(nyxloom): record cli packaging ownership (29c58fe36)
- docs(nyxloom): freeze cli audit handoff revision (d76418c0d)
- docs(nyxloom): add cli-extended audit handoff (dfee5e587)

### Testing
- test(nyxloom): close branch gaps in extract guards (jsonl+json, strip-cd on non-claude format); drop dead duplicate guard (a1bd314d0)
- test(nyxloom): cover explicit --profile/legacy flag under --successor-brief and negative --brief-max-chars (76cdf93fa)
- test(nyxloom): branch coverage for stopstate/successor/toolresult/ledger edges; ledger tolerates non-string Bash command (9251423a9)
- test(nyxloom): close remaining session search coverage paths (5738cf21b)
- test(nyxloom): cover session search failure boundaries (f6b7a1ab9)
- test(nyxloom): cover local harness session search (adc61be10)
- test(nyxloom): cover malformed interview envelopes (29d5cf6ee)
- test(nyxloom): set exact session extract mutation ceiling (780550979)
- test(nyxloom): include CLI goldens in extract campaign (dbc635535)
- test(nyxloom): record session-extract R2 triage (1a65e71b3)
- test(nyxloom): complete extraction lane scope (d3d5a5d02)
- test(nyxloom): correct session extraction R2 scope (025b6366a)
- test(nyxloom): cover discuss traceback path (751575054)

## [0.9.0] - 2026-09-26
<!-- cmru: generated -->
<!-- cmru: source-end=cd9f35482becb1c18a514fde3322b941e50ff6c1 -->

### Added
- feat(tools): relocate jsonl-metrics.py from dstdns, resolve pack.py score xfails (5600a1b4)
- feat(tools): relocate pack.py orientation-pack builder from dstdns (7e2aedff)

### Changed
- Make lifecycle rejection tests deterministic (c9d38a12)
- Cover empty question prose separators (e82cf460)
- Cover remaining question correlation branches (97907871)
- Cover remaining extraction adapter branches (c44f8aec)
- Close extraction review coverage gaps (bb473c75)
- Improve session extraction and preserve Codex Q&A (ce292bc8)
- doc(nyxloom): add session-extract.md (22850997)
- E-019/NL-22: correct overclaimed Bash description fill-rate (100% -> 70.6%) (f10a9ada)
- E-018/E-019: recon-agent orientation packs + tool-intent visibility (NL-21, NL-22) (c32c3c6f)
- pack.py: document score's methodology limitations; note worktree-local out-dir direction; jsonl-metrics curve --raw (67aa8794)

### Documentation
- docs(backlog): NL-19/NL-20 -- pack.py CLI integration decision, session-introspection design doc tracking (d7795dba)

## [0.8.0] - 2026-09-19
<!-- cmru: generated -->
<!-- cmru: source-end=cd8cbe873dab9b71dd950bf46348cccb13e662fa -->

### Added
- feat: add estate cli version compatibility (05f373a4)

### Fixed
- fix: preserve nested gate stack governance (eb9a0a59)

### Changed
- cli: universalize vbpub parser diagnostics (aa0e69fa)
- chore: land run-gate root and dev-gates migration (41c1cafb)

### Documentation
- docs(nyxloom): clarify whole-source gate judge (d4e0b44d)
- docs(nyxloom): align gate comments with coverage contract (d2ae6d7e)
- docs(nyxloom): codex session id creation and log storage (fb9995a2)
- docs: add nyxloom CLI diagnostic guidance (23a0f925)
- docs: document universal nyxloom CLI diagnostics (881a8ebe)

### Testing
- test(nyxloom): enforce branch coverage for CLI lane (5174cf36)

## [0.7.1] - 2026-09-18
<!-- cmru: generated -->
<!-- cmru: source-end=6f680f185d3091989077b616b53ad5426eae8208 -->

### Documentation
- docs(nyxloom): design doc for session self-introspection + a process/resource registry (fd67aece)

## [0.7.0] - 2026-09-17
<!-- cmru: generated -->
<!-- cmru: source-end=9ac429ec6f92d366949943af4672a5d280206177 -->

### Added
- feat(skills): add canonical estate skills; promote D-496 measurement rule to AUTHORING.md (99edfbe6)

### Fixed
- fix(nyxloom): refuse duplicate Codex home session IDs (79ff1a23)
- fix(docs): stop citing a consumer's private decision ledger ID from canonical doctrine (8cb213bd)
- fix(skills): repair defects found by independent review of new canonical skills (abcb6e27)

### Changed
- chore(nyxloom): archive historical handoffs and reports (28801a95)
- backlog(NL-18): status/resync/digest have no on-ramp for manual-controller tasks (521c1139)

### Documentation
- docs(nyxloom): keep Codex session example generic (642d9e83)
- docs(authoring): document input_revision's two-step freeze explicitly (23164f07)
- docs(testing-methodology): promote coverage-exclusion/prefer-deletion principle from dstdns delta (b40900b1)

## [0.6.0] - 2026-09-17
<!-- cmru: generated -->
<!-- cmru: source-end=5b693da907f37018a813e2d7993950036b26c71b -->

### Added
- feat(nyxloom): add Reasonix session extraction (cf4e819e)
- feat(nyxloom-P123): --follow/-f on extract and extract-lossless (c7b87f91)
- feat(nyxloom-P121): extract --render-markdown, for reading a brief (a6a07347)
- feat(nyxloom-P120): resolve a bare session id to its own log file (dd2ad4d8)

### Fixed
- fix(nyxloom): clarify Reasonix command boundaries (a018d448)
- fix(nyxloom): close session-extract review gaps (2da010e0)
- fix(nyxloom): set exact session-extract mutation cap (745c46c5)
- fix(nyxloom): close tick and follow attention gaps (8addf5f0)
- fix(nyxloom): retain bounded opencode follow anchors (bde8c92a)
- fix(nyxloom): make session scans fail-closed (bcd9c95d)
- fix(nyxloom): align session-extract mutation cap (ff8ccae0)
- fix(nyxloom): close live session extract review gaps (eb894e0f)
- fix(nyxloom): reject strip-stale-wakeups in follow mode (449865d9)
- fix(nyxloom): close follow redaction and attention gaps (76ebd1f4)
- fix(nyxloom): review session-location resolution (226229ed)
- fix(nyxloom): keep empty highlighted input empty (70f671f1)
- fix(nyxloom): register follow and locate tests in gate (9cb26cda)
- fix(nyxloom): scope session-extract gate to feature base (c8203298)
- fix(nyxloom): close session follow review findings (cd9a1e71)
- fix(nyxloom-P123): --bell rings on stderr, not into the content stream (914760d4)
- fix(nyxloom-P123): classify follow.py's notify-delivery handler (CR-02b census) (056e0c0b)
- fix(nyxloom): lossless dropped every Claude Code thinking block (f6ad2dfa)
- fix(nyxloom): finish CLI-wide project-id/session-log clarity pass + fix 2 stale tests (3d27c67e)

### Changed
- Merge survivor coverage into source-backed Nyxloom branch (24ac95df)
- refactor(gates): consume assay from selected worktree source (cd4d19b0)
- tidy mutation cap rationale (1fdf3c3d)
- recount session mutation candidates after safety fixes (ac4dd4f6)
- keep session mutation cap complete after fixes (db5e182e)
- fix session follow and resume marker safety (8581d6b8)
- ci(nyxloom): align mutation cap with candidate inventory (29724093)
- Set session-extract mutation cap to native count (223296b4)
- Update session-extract mutant budget (6348ab8c)
- Cover lossless explicit opencode follow (e73864a6)
- Observe explicit opencode resolution boundary (2f04ed62)
- Cover explicit opencode session wiring (2b52f695)
- Cover non-Claude follow state (7279beb2)
- Cover CLI and Claude follow wiring (27890b29)
- Cover zero-offset follow anchors (272a4175)
- Assert session resolution failure contract (662ec847)
- Update session-extract mutation cap (cd851d53)
- Cover follow edge branches (1a3c87ec)
- Fix follow boundary and highlighting edge cases (4ccd32d7)
- chore(nyxloom): set measured session-extract mutation cap (95d3830f)
- refactor(nyxloom-P122): factor out the per-event and per-record seams --follow needs (ff79daa6)

### Documentation
- docs(nyxloom): clarify mutation cap provenance (37d7adcc)
- docs(gates): describe source-backed assay image (82bd569a)
- docs(nyxloom): update lossless resume limitation (a61d872f)
- docs(nyxloom): renumber the session_extract wave P120-P123 -> P112-P115 (25ab9deb)
- docs(nyxloom): re-measure cli.py's inventory row after the P120-P123 wave (2334b698)

### Testing
- test(nyxloom): close follow mutation boundary gaps (34f63c60)
- test(nyxloom): cover remaining session follow boundaries (56086482)
- test(nyxloom): integrate remaining mutation regressions (764cb368)
- test(nyxloom): match nonregular claude session filename (fef7a72b)
- test(nyxloom): cover incomplete opencode anchor state (e4a2864a)
- test(nyxloom): exercise explicit format follow detection guard (6e7c14fd)
- test(nyxloom): allow complete session extraction campaign (42b2c22a)
- test(nyxloom): cover explicit format extraction path (236b91cb)
- test(nyxloom): set complete session extraction mutant cap (526f31a8)
- test(nyxloom): record complete session extraction mutant set (6ce283ba)
- test(nyxloom): raise session extraction mutant cap (9029ae02)
- test(nyxloom): close session extraction gate gaps (fb3f878e)
- test(nyxloom): kill Claude pending interview mutant (ec1d7028)
- test(nyxloom): close locate branch coverage (a4e7a54d)
- test(nyxloom): cover session extract R1 edge lines (3cee4f14)
- test(nyxloom): kill session follow interview survivors (daad6846)
- test(nyxloom): close final session-extract branch arcs (7070f395)
- test(nyxloom): close follow lane branch gaps (2ab4f1d3)
- test(nyxloom): cover registered follow lane edges (50b19842)
- test(nyxloom-P123): pin --highlight's scope at the render layer too (5a70b25a)
- test(nyxloom-P123): cover --notify-project's unknown-project error path (d6888ec9)

### Highlights (hand-written notes for the session_extract wave, shipped in 0.6.0)

Formerly a stale `## [Unreleased] - UNRELEASED` draft heading; demoted into the
0.6.0 section on 2026-10-07 during the 0.10.0 changelog curation.

### Added
- feat(nyxloom): Reasonix session extraction -- content-based primary JSONL
  detection, stable line markers, lossless dumps, and incremental follow
- feat(nyxloom-P112): `extract`/`extract-lossless`/`extract-debug`/`extract-report`/`extract-sessions` accept a bare session ID in place of a path (`session_extract/locate.py`) -- a Claude Code/Codex uuid, a 17-hex-char Claude Code sub-agent agentId, or an opencode `ses_...` id, resolved to the file/store holding it; errors rather than guessing on 0 or >1 matches
- feat(nyxloom-P113): `extract --render-markdown` renders each kept block's markdown for reading (via `rich`), leaving separators/notes/marker footer untouched; `--color`/`--no-color` mirror extract-debug's pair
- feat(nyxloom-P115): `--follow`/`-f` on `extract` and `extract-lossless` -- genuine incremental tailing (byte-offset seek, never a re-scan), each verb keeping its own selection semantics live, plus `--highlight` (markdown syntax coloring via `pygments` that preserves every markup character, for copy-paste), attention detection (`interview_pending`/`checkpoint_detected`/`long_block`) and delivery via `--bell`/`--on-attention`/`--notify-project`
- deps: `rich>=15.0.0`, `pygments>=2.21.0` (floors = latest release as of 2026-09-12, both well past the estate's 14-day freshness rule; real PyPI publish dates recorded in pyproject.toml)

### Fixed
- fix(nyxloom): `lossless`'s Claude Code dumper read `block["text"]` for `thinking` blocks, whose prose actually lives under `block["thinking"]` -- every thinking block dumped empty and was discarded, contradicting the module's own "lossless means lossless" promise (verified across 5469 real thinking blocks)

### Changed
- refactor(nyxloom-P114): factored `select.decide()`, `adapters/{claude_code,codex}.parse_record()`, `opencode.event_for_row()` and `lossless.*_blocks()` out of the loops that contained them, so live-follow and one-shot paths cannot drift on what counts as content -- verified byte-identical on 53 real-session runs across all three adapters

## [0.5.1] - 2026-09-13
<!-- cmru: generated -->
<!-- cmru: source-end=ceb742d4b7df37a13dbfe8a312736479f8971a5d -->

### Fixed
- fix(nyxloom): content-based format auto-detect + --include-sidechain for subagent transcripts (cf59594b)
- fix(nyxloom): group extract --help into content selection / stop conditions / rendering sections (184e670e)
- fix(nyxloom): extract CLI clarity pass -- stop-condition docs, -1 sentinels, extract-lossless split, gap-marker rendering (10e49bbc)

### Changed
- design(nyxloom): E-016 -- dstdns live evidence for a WEDGED (not dead) Agent-tool child, and extract-after-autocompact null result (feeds B46/checkpoint-reset) (8c746cf4)

## [0.5.0] - 2026-09-11
<!-- cmru: generated -->
<!-- cmru: source-end=f7abb474e43254907f4c0df52f1ab8ee09fc803e -->

### Added
- feat(nyxloom): P110 -- harden Mattermost for public exposure; fix fresh-create provisioning (9dc61cad)
- feat(nyxloom): B9 -- feature-intake chat bridge over Mattermost (P109) (16c3e361)
- feat(nyxloom): B29 -- review-leg progress watchdog (PL11) (276832fe)
- feat(nyxloom-P107): mattermost bind-mount hostdirs, idempotent provisioning, cutover (83d311cc)
- feat(nyxloom-P106): NL-17 NotifyBackend seam + a real Mattermost backend (6aedc910)
- feat(nyxloom-P106): Mattermost + dedicated Postgres as a ciu-managed stack (0c1ad4bb)

### Fixed
- fix(cmru,ciu,nyxloom): re-pin assay gate zipapps 6.1.0 -> 6.1.1 (assay-v6.1.1) (dd8b07f1)
- fix(nyxloom): P110 review round -- F1/F2a/F2b, plus a fail-CLOSED privilege guard (6b8b0acd)
- fix(nyxloom): P109 review round 1 -- unrunnable recipe step, inverted comment (d55d789d)
- fix(nyxloom): P108 review round -- N1 ntfy-rollback mis-route, plus N2-N5 (06fbcb12)
- fix(nyxloom): P108 -- decision-chat pushes were silently dropped after the Mattermost cutover (cd79c7d6)
- fix(cmru,ciu,nyxloom): re-pin assay gate zipapps 6.0.0 -> 6.1.0 (assay-v6.1.0) (ec868f14)
- fix(nyxloom): B29 round-1 review nits -- truncated under-report, fail-silent getattr (35de3f72)
- fix(nyxloom): B29 -- keep the dashboard policy form in step with _POLICY_BOUNDS (3232a0ff)
- fix(nyxloom-P107): review F1-F6 -- real drift guard, private/archived channels (e5d954f0)
- fix(cmru,ciu,nyxloom): re-pin assay gate zipapps 5.2.0 -> 6.0.0 (assay-v6.0.0) (ec0bc47f)
- fix(nyxloom-P106): review round 1 -- C1/C2/C3/C4/C5/C6, S3 webhook rotated (2a98da5c)
- fix(nyxloom): B13 review round -- F1 suppression starvation, strict streak (c90faf82)
- fix(nyxloom): B13 -- watchdog streak baselines to the operator's resume (2beeca4d)
- fix(cmru,ciu,nyxloom): re-pin stale assay gate zipapps to 5.2.0, file KI-27 (583faad7)

### Changed
- Merge compaction-real-trigger: attribute post-compaction response to real trigger (01f0324f)
- session-extract: attribute post-compaction response to its real trigger (89e1a6a1)
- assay.toml: tester-unified R1 base = origin/main -> main (a3658c32)
- backlog(nyxloom): tester-unified R1 base=origin/main rotted -- 85 commits behind local main (2e5af069)
- nyxloom/mattermost: merge stale provision-hook test fix (2cbd6747)
- nyxloom/mattermost: fix stale provision-hook tests asserting a superseded baseline (9d4443b0)
- nyxloom/session_extract: suppress API-error noise by default, annotate compaction-swallowed operator turns (8c63db9b)
- nyxloom/session_extract: fix double OPERATOR: prefix on QA_PAIR events (f206b647)
- nyxloom/session_extract: sync README's Q&A section with the real reformatting behavior (f9d16c0c)
- nyxloom: add R3 gate-integrity canary to the session-extract lane (125a9bac)
- nyxloom/session_extract: close the second gate round's real R1/R2 gaps (fea04740)
- nyxloom/session_extract: close remaining branch-coverage gaps in _split_qa_pairs/_format_qa_pairs (f46e4475)
- nyxloom/session_extract: tag real API errors (429/overloaded) instead of misreading them as model prose (8b5963f9)
- nyxloom: add test_cli_help.py to the session-extract gate lane's argv (1c528f8a)
- nyxloom/session_extract: fix 4 real UX gaps + close all 12 R2 mutation survivors (2aed4c68)
- nyxloom: session-extract R2 mutation lane -- jobs=1, not 4 (shared-host load safety) (57c2f9d7)
- nyxloom: add R2 (native python mutation) to the session-extract gate lane (feb93fee)
- nyxloom/session_extract: close R1 branch-coverage gaps found by the new session-extract gate lane (d7623511)
- nyxloom: fix stray schema_version key leaking into tester-unified.judge.coverage (1513997f)
- nyxloom/session_extract: E-012 ledger uses relative paths; add session-extract R0+R1 gate lane (cb9db7ec)
- nyxloom: compaction-as-a-row fix + E-012 ledger + extract-debug verb (de61854f)
- nyxloom: session-stats condensed-view rework + OPERATOR: rename + design docs (43f8da48)
- nyxloom cli: grouped, versioned top-level help; help= on every verb (edc55648)
- nyxloom/session_extract: E-012 -- is prose enough? a real-data inventory of mechanically-extractable info currently stranded in dropped tool calls (e5a9369e)
- nyxloom/session_extract: mark E-011 (compaction-provenance + gap annotations) SHIPPED in the design docs, cross-reference the commit (18159182)
- nyxloom extract: compaction-provenance + omission-gap annotations (E-011) (7c152e13)
- nyxloom/session_extract: Codex + opencode support for session-stats and --lossless (c7d3f032)
- nyxloom/session_extract: persist v1/v5/v6a qualitative read, omission-marker proposal, and a mechanical-core-plus-opt-in-LLM-assist north-star reframe (E-011) (7535917e)
- nyxloom extract: decouple target length from --profile; fix inventory drift (1939f38e)
- nyxloom: add session-stats (V9 cost/timeline analysis on session_extract) (3881d9a1)
- nyxloom extract: add --max-lifecycle-markers to walk past compaction boundaries (25df4807)
- nyxloom extract: fix marker fallback reindexing across chained --since hops (9d2f06ae)
- nyxloom extract: fix Codex schema-migration blind spot + adversarial review batch (48aca4f3)
- nyxloom extract: collapse two-tier length bar, add until_marker + lossless dump (82f71cfa)
- nyxloom extract: real-data fixes, delta extraction, README, full test coverage (efe6dea3)
- nyxloom: add `nyxloom extract` -- mechanical, cross-CLI session-log extraction (WIP) (18e98056)
- nyxloom: migrate environment_tag to $INSTANCE_ID; live mattermost cutover (CIU-104) (4037e4e0)
- nyxloom/mattermost: document the live file-attachments cutover (nyxloom-P111) (ccfd59d0)
- nyxloom/mattermost: flip MM_FILESETTINGS_ENABLEFILEATTACHMENTS on (nyxloom-P111) (8496062d)
- nyxloom/mattermost: add CONSUMER.md for producer/consumer integrators (d61b5835)
- nyxloom/mattermost: mint nyxloom-installer PAT (nyxloom-P111 follow-up) (a83a14d4)
- backlog(ciu): file CIU-103 -- `ciu up --dry-run` runs the real post_compose hook against the live stack; only `docker compose up` itself is skipped (f3c44b30)
- nyxloom/mattermost: go public -- expose_public = true (P110 step 3) (5b4d0457)
- nyxloom/mattermost: enable personal access tokens; mint the intake PAT (P109) (d3188908)
- nyxloom/mattermost: make `alerts` private (P110 step 2b, Option A) (22a2c120)
- Merge main (nyxloom-P109) into nyxloom-P110 (0d668921)
- chore(nyxloom): P108 self-census bookkeeping + package report (f4985220)
- Merge nyxloom-P107 -- Mattermost bind mounts, multi-user provisioning, cutover (facaca96)
- Merge nyxloom-P106 -- Mattermost ciu stack + NL-17 NotifyBackend seam, ntfy retired (ff2b33c3)
- Merge nyxloom-P104 -- B13 watchdog resume-repause fix + B25 capture-delay skip (7c87f890)
- chore(nyxloom-P106): pay the seam's census + inventory debt, refresh ARCHITECTURE §8 (2388a74b)
- perf(nyxloom): B25 -- skip SESSION_CAPTURE_DELAY when capture can never succeed (4c0c3f73)

### Documentation
- docs(nyxloom): TESTING-METHODOLOGY -- gate/nightly finding-power tradeoff, schemathesis note (b85a308c)
- docs(nyxloom): TESTING-METHODOLOGY -- Hypothesis case study + per-change checklist (823d99b3)
- docs(nyxloom): correct E-010's "race V6" framing; sharper 4-way taxonomy (a419fd31)
- docs(nyxloom): mitmproxy compaction-trace HOWTO + pre-registered E-010 (425bb349)
- docs(nyxloom): persist today's timeline/micro-reset design discussion (E-009) (42bc6592)
- docs(nyxloom): record P110's round-2 gate verdict at the merged tip (6cb8450c)
- docs(nyxloom): record the tip's gate PASS; add run-5 evidence to RG-48 (45cb78fc)
- docs(nyxloom): record P110's gate verdict and full-suite result (734ce71b)
- docs(nyxloom): scope P109's recorded gate PASS to the tree it actually covers (943a6da3)
- docs(nyxloom): record P109's gate verdict; file run-gate RG-48 (74cd60b2)
- docs(nyxloom): B29 -- record the post-nit-fix tester-unified verdict (69eea57c)
- docs(nyxloom): B29 -- record the tester-unified verdict in the P105 report (e5c02bf4)
- docs(nyxloom): drop B26 from the backlog inbox -- already shipped, hardened by CR-14a (996048ac)
- docs(nyxloom-P107): record the review round -- F1's two failed cuts, F2 live proof (7fca7ec8)
- docs(nyxloom-P107): REPORT -- UID measurements, hook-vs-sidecar, open items (69f0589d)
- docs(nyxloom-P106): record the S1 post-merge secret migration + verification (3d299917)
- docs(nyxloom): move nyxloom-P106 REPORT.md into nyxloom-trove/reports/ (f6f7560f)
- docs(nyxloom): P104 -- round 2 fix-verification (ACCEPT), N1 fixed, move REPORT into nyxloom-trove/reports/ (8bf41f16)
- docs(nyxloom): re-measure watchdog.py's ownership-inventory row for P104 (0364a980)
- docs(nyxloom): drop B12 from the backlog inbox -- already shipped by CR-11b (33c9fc59)
- docs(nyxloom): NL-17 -- scope to Mattermost-now, ntfy stopped, P106 tracked (847a1f57)
- docs(nyxloom): file NL-17 -- notify.py webhook fallback needs a real per-backend adapter (ac329929)
- docs(nyxloom): file NL-16 -- long-term split into a lean CLI wheel + full-product daemon release (c7a7032e)

### Testing
- test(nyxloom): B29 -- cover the tool-use walk's depth and volume guard (b0f39ec5)
- test(nyxloom-P107): pin the two provisioning-hook parser bugs found live (702f16a8)
- test(nyxloom): P104 fix-verification N1 -- seed real REVIEW_RECORDED events (e94d3f09)
- test(nyxloom-P106): cover the seam's remaining changed lines (assay R1) (df385725)

## [0.4.0] - 2026-09-08
<!-- cmru: generated -->
<!-- cmru: source-end=135857f9d2a8a8b9bf2b4b7eeb7b1c71aaee1be5 -->

### Added
- feat(run-gate): adopt in nyxloom — first consumer (controller amendment A1) (09cd343d)
- feat(nyxloom): managed per-entry backlog — backlog_entries module, CLI verbs, BLG2/BLG3 lint, spine inbox rename (bf508c2b)
- feat(cmru)!: adopt strict portable project contracts (6abbc2e8)
- feat(reconcile): CR-11b -- park a premise-drifted QUEUED task, don't dispatch it (d887cfa3)
- feat(nyxloom-CR14a): redact trace-view free text, surface attempt cost (a2bd2b1a)
- feat(nyxloom-CR12a): per-criterion evidence existence-check for the product spine (f2e4fbd2)
- feat(nyxloom-CR11a): revalidate route health at the effect-boundary admission gate (cec3adbb)
- feat(nyxloom-CR09a): mechanical incapable-decline tier bump + route exclusion (c87bc2fd)
- feat(nyxloom-CR08 Slice 3a): a typed explanation wrapper for route selection (7f64d13c)
- feat(nyxloom-CR08 Slice 4a): stamp pause duration into the event (3a4f2e30)
- feat(nyxloom-CR08 Slice 2a): one pure predicate for route health (a7fc1bc1)
- feat(nyxloom-CR07f): route self_review and review_independent verdicts through stages.py (7615f524)
- feat(nyxloom-CR07e): the versioned-event upcaster skeleton (27a690bc)
- feat(nyxloom-CR07d): remove DRAFT as a constructible TaskState (41dc3e4b)
- feat(nyxloom-CR07c): repair stages.py's implement.done exit at the source (7b60f254)
- feat(nyxloom-CR07b): pull decision-open and attempts-used inside the property (ab0bb3b9)
- feat(nyxloom-CR07b): derive GuardFacts from the authoritative snapshot (fdbbe878)

### Fixed
- fix(nyxloom): cmru adoption -- pin structlog<27 in mdt toolkit, note GHCR image drift in NL-15 (834d1803)
- fix(nyxloom): cmru adoption -- scope first release to wheel only, defer OCI publishing (NL-15) (a85a29bd)
- fix(nyxloom+pwmcp): nyxloom-P103 -- declare [governance] on both ciu roots, retire fictional nyxloom.slice (c703cd04)
- fix(nyxloom): nyxloom-P101 -- retire _TIER_BAND, scope.touch size is the sole band signal (978f7a5c)
- fix(nyxloom): P100 -- Work item 4 tests for L14 + AUTHORING.md tier prose (e8f480ef)
- fix(nyxloom): P100 -- tag L14's broad except with its census classification (52dad492)
- fix(nyxloom): P100 -- add L14 lint rule (fm.tier must resolve vs live routes.toml) (abd9954a)
- fix(nyxloom): P99 -- reorder [lint.l10] validation checks for full branch coverage (9657bc7a)
- fix(nyxloom): P99 -- TestL10Size O1/O3/O4/O5 oracles + stale-comment fix (6739f8c1)
- fix(nyxloom): P99 -- schema shape for [lint.l10] (Work item 6) (e7e3c888)
- fix(nyxloom): P99 -- thread cfg into _check_l10, drop hardcoded L10 thresholds (d6cf8334)
- fix(nyxloom): P99 -- add L10Config + parse/validate/assign [lint.l10] at load time (e3428c11)
- fix(nyxloom): P98 -- close a real changed-line-coverage gap in mutants.py (918c3a03)
- fix(nyxloom): P98 -- fix two gate failures found only by actually running the gate (1c455ca7)
- fix(nyxloom): P98 -- NL-4, add assay-verdict to the asserts enum (479d7e71)
- fix(nyxloom): P98 -- fix stale onboarding/scaffold references and consumers (17d21b2e)
- fix(nyxloom): P98 -- update tests for the removed GA1/GA4 surface (9b85f970)
- fix(nyxloom): P98 -- remove the GA4 daemon cadence end to end (c105767a)
- fix(nyxloom): P98 -- remove the GA1 gate-verify CLI surface (74a3664f)
- fix(nyxloom): P98 -- extract mutants.py, delete coverage/mutation/canary toolkit (18389a73)
- fix(nyxloom): P49 -- resize L10 test fixtures for the raised 10k/18k thresholds (62e08ffb)
- fix(nyxloom): P48 -- drop unsupported "assay-verdict" from gate asserts (da9ce890)
- fix(nyxloom): raise L10 handoff-size thresholds 6k/12k -> 10k/18k, file NL-3 for a config override (f3b89f46)
- fix(nyxloom): restore TOML key order the backlog-entries MERGE silently broke (37a3b91b)
- fix(LESSONS L24): headline contradicted its own body — fork with the flag is pure cache reuse, the 1.25x figure was the confounded run (re-validated 2026-08-20) (345f289e)
- fix(reconcile,doctor): address independent review of CR-11b (3a1341d2)
- fix(doctor): flag NEEDS_DECISION parks with no declared D-dep (f3b1ad97)
- fix(nyxloom): decision_hold silently reversed reject_triage's human-judgment escalations (280178cd)
- fix(nyxloom-CR08-Slice5): select_route was stale relative to CR-09a's undeclined_routes fix (aaa1c296)
- fix(nyxloom-CR08 review): the log call broke plan_project's purity (905181ae)
- fix(nyxloom-CR08): Routes.for_tier/for_role never raise on a dangling id (e83795a6)
- fix(nyxloom-CR07e review): a legacy state row would re-upcast forever (6cebe623)
- fix(nyxloom-CR07d review): the _missing_ docstring overclaimed (9b3e6648)
- fix(nyxloom-CR07c): the non-IMPLEMENTER DONE branch was dead code (d2ce90ab)

### Changed
- chore(nyxloom): nyxloom-P103 post-merge housekeeping -- archive package files (5f5cbddf)
- carve(nyxloom-P103): final freeze after review ACCEPT (6322251b)
- carve(nyxloom-P103): correct network teardown guidance (review ACCEPT items) (adf34f3d)
- carve(nyxloom-P103): re-freeze input_revision after round-3 repairs (4b18e324)
- carve(nyxloom-P103): repair round-3 blockers S1-S2 + restore L10 margin (24084a5f)
- carve(nyxloom-P103): re-freeze input_revision after round-2 repairs (c175aa4d)
- carve(nyxloom-P103): repair round-2 blockers R1-R4 + nits N1-N7 (b40edff3)
- carve(nyxloom-P103): re-freeze input_revision after review repairs (e7544c72)
- carve(nyxloom-P103): repair all 6 carve-review blockers (91a24997)
- carve(nyxloom-P103): freeze input_revision at the carve commit (aa583ed8)
- carve(nyxloom-P103): declare [governance] on nyxloom + pwmcp ciu roots (NL-6) (c526e735)
- merge(nyxloom): make the AGENTS.md pointer block a REQUIRED adoption step (950046d9)
- chore(nyxloom): nyxloom-P101 post-merge housekeeping -- archive package files (8a79efe6)
- merge(nyxloom): nyxloom-P101 -- retire adapters.py's _TIER_BAND, scope.touch size is the sole band signal (be381148)
- carve(nyxloom): nyxloom-P101 -- re-freeze input_revision at a32c4bb6 after repair round 2 (ac61f7d9)
- carve(nyxloom): nyxloom-P101 repair round 2 -- close R2-1, the BLOCKED trap my own B4 repair introduced (a32c4bb6)
- carve(nyxloom): nyxloom-P101 -- re-freeze input_revision at 49b98bf7 after repair round 1 (9f514289)
- carve(nyxloom): nyxloom-P101 -- state the L10 size as a bound, not a drifting exact count (49b98bf7)
- carve(nyxloom): nyxloom-P101 repair round 1 -- close all 7 carve-review blockers (cb65d56c)
- carve(nyxloom): nyxloom-P101 -- freeze input_revision at d50684d9 (a80264fb)
- carve(nyxloom): nyxloom-P101 -- retire adapters.py's _TIER_BAND one-way suppressor (NL-7) (d50684d9)
- chore(nyxloom): nyxloom-P100 post-merge housekeeping -- archive package files, mark NL-2 fixed (b7b5f38d)
- merge(nyxloom): sync P100 worktree with main (P98/P99 archival, NL-6/NL-7) (f94d4988)
- backlog(nyxloom): file NL-7 -- adapters.py's _TIER_BAND, dead since D-BATCHC (ed816b37)
- backlog(nyxloom): file NL-7 -- adapters.py's _TIER_BAND, dead since D-BATCHC (00a43ba0)
- backlog(nyxloom): close NL-3, NL-4, NL-5 -- fixed by nyxloom-P98/P99 (7ada6cf9)
- merge(nyxloom): P99 -- L10 per-project [lint.l10] threshold override (NL-3) (49525ef9)
- merge(nyxloom): main -- pull in NL-4/NL-5 backlog filings + LESSONS L26 before final merge (5265a9d7)
- backlog(nyxloom): file NL-4/NL-5 -- P48 review follow-ups; LESSONS L26 (e89852a0)
- merge(nyxloom): main -- pull in P49 (L10 fixture resize) for a real O2 re-run (4297be03)
- implement(nyxloom): P48 -- assay-backed R0/R1 gate for tester-unified (NL-1) (345944cb)
- carve(nyxloom): P48 -- assay-backed R0/R1 gate for tester-unified (NL-1) (f1bbead1)
- backlog(nyxloom): file NL-2 — AUTHORING.md tier example unroutable against routes.toml (f9ca6151)
- Merge feat/nyxloom-backlog-entries: managed per-entry backlog system (BLG lint, CLI verbs, merge auto-tick, spine inbox rename) + NL-1 dogfood (6e966fa9)
- backlog(nyxloom): adopt managed entries (NL prefix) — file NL-1: assay-backed implementation gate (e54b71d0)
- record(nyxloom): backlog-entries wave test evidence — gate PASS 465/465 diff-cov, mutation 86/86, assay assessment (4cbe9a1d)
- design(B47): controller checkpoint-reset — three architectures, V5.x experiments, first probe data (e6f0fe67)
- experiments(V1 addendum 3): first live compact+resume datum on a CLI-child implementer (dstdns P116): headless /compact works, 234.6k → ~60k (~4×), protocol + open questions (10ffb367)
- experiments(V1 addendum 2): headless resume of Agent-tool subagents is NOT reachable by JSONL transformation; pattern (a) requires CLI-child workers (2698b58d)
- doc(E-002/E-006/V1): P113 telemetry addendum — implementer/reviewer pack coverage, first live V1 checkpoint, two record corrections (3268f120)
- measure(V3/V4): snapshot-chain pattern (b) end-to-end on a synthetic haiku scenario (e54e86ff)
- E-008: conclusions section + the tool commit hash (dstdns@cde23ad5) (f43e339e)
- E-008: coherent checkpoint boundaries + the first-checkpoint threshold — ~300k is measured wrong, ~120k is right (860985fe)
- lessons(L25): mutation-review defect patterns + git-guard fail-open + gate-base trap — upstreamed from ciu-P02/P03 memory per doc-ownership model (d60fdc7c)
- experiments(E-006): controller correction — P111 code reviewer's small read-set is pack absorption, not a fork artifact (reviewers are fresh by rule) (41b6cb20)
- experiments(E-006): measured context curves + checkpoint simulation + reviewer pack overlap (ed6fd7fa)
- experiments(E-002): P111 implementer telemetry — the content-right-bytes-wrong gap class; slices of edit targets are comprehension-only (edb9129c)
- experiments(E-002): P111 carve-round data — accuracy holds 4th consumer; sweep-tabulation doctrine; gate-adjacent pack rule; frontmatter-body agreement (86233fc9)
- experiments(E-002): P110 implementer telemetry — pack positive for both roles; two mechanical curation rules (reverse-dep sweep, full-files-for-edit-set) (cf261acb)
- E-002: the consumer dimension — read-lists need a reverse-dependency sweep (P110 datum) (c1b33aac)
- E-002 first live run metrics (P110 carve): 42k pack, 2-call load, 1 residual call (c5ff2fd2)
- E-005 delta-extension + breadth sizing rule (operator refinements 2026-08-20) (3d80bd92)
- E-001 addendum 3 + E-002/E-003/E-004 redesign: orientation = read content, not summary (2f5a65db)
- design doc §3: measured caveat banner on tiered orientation (E-001 result) (4c6a66c5)
- E-001 conclusion: brief saved ~0 premium reads at this quality; design-doc §3 claim to soften pending E-002 (fc8e209d)
- E-001: premium-side telemetry — briefs save reviewers nothing (R6 role-targeting); layered-defense datum (5d0ead0e)
- E-001 measurements: haiku brief usable after lint; 5 prompt-template refinements (cbb420d2)
- design(context-lifecycle): tiered orientation — cheap model authors the brief, snapshot minted per target tier (cache is model-specific), premium pays one 20-30k creation + V2c (49912561)
- design(context-lifecycle): snapshot 0 = distilled 20-30k orientation brief, never the raw ~150k orientation session (operator refinement) + V2b validation (623b0d15)
- design(nyxloom): agent context lifecycle — checkpoint-compact-resume + snapshot-chain patterns, V1-V9 validation plan, adoption phases (B46 linked) (214d5ee0)
- backlog(B46): mechanism validated — headless /compact works, JSONL forging rejected, prior art listed; fork cost model corrected (6f901fbe)
- backlog(nyxloom B46): session-compaction + checkpoint service for long-running agents (1c408a6f)
- lessons(nyxloom): L24 corrected at scale — fork cache reuse is opportunistic (2/15), value is context inheritance (187dddae)
- nyxloom(reference): L24 — same-orientation fan-out is cheap via --fork-session (7df5b981)
- lessons(L22/L23): cross-agent prefix-sharing economics (measured) + the successor-brief (41e031fa)
- nyxloom: B44 — split by lane, doesn't block real-lane work generally (dcb0a8c3)
- nyxloom: annotate B44 — ciu's worktree verb has shipped, its named wait condition fired (e55961c3)
- backlog(B44): gate identity belongs upstream, not in each project (e8b9812c)
- backlog(B42,B43): two carve-lint defects found by a consumer project (39052976)
- carve(assay): close P20 routed boundary gaps (7beb56ab)
- handoff(nyxloom): P90 -- extract the testing mechanics into a standalone library (b22fe999)
- backlog(nyxloom): post-merge gate is conflated with merge-verification gate (a0d661d9)
- nyxloom: claude caching compaction doc (653d5d19)
- nyxloom: add backlog entry (14f9059a)
- ledger: 2026-08-04 forcing-function re-check (session handoff, no code) (55d0f017)
- ledger: mark CR-11b done, merge c050d63f (35b9533a)
- ledger: CR-11b's blocking bug is closed (decision_hold fix + doctor check 12); CR-11b unblocked (8d906084)
- ledger: mark decision-hold-unresolved doctor check done, merge c7ceec81 (4d3f6aab)
- ledger: mark decision_hold fix done, merge e970bb26; name push/doctor visibility follow-up (147bfffc)
- decision_hold fix: declare the planner differential divergence (a9905152)
- ledger: record decision_hold release-blindness bug found scoping CR-11b (real, unfixed, open owner) (3b054e74)
- ledger: mark CR-08 Slice 5 done, merge 2bfb9df6 (389e7c1a)
- ledger: record CR-08 Slice 5 split decision (fix select_route's undeclined_routes staleness) (bf61d7ca)
- ledger: record 2026-08-04 comprehensive status -- every CR-00..CR-16 package now scoped (120d754d)
- ledger: mark CR-14a done, merge 85552b89 (08e31dbe)
- CR-14a: classify the new config-load handler for the exception census (384bbdba)
- CR-14a: restore fault isolation around the hoisted ProjectConfig.load (b720c9c8)
- ledger: narrow CR-14a to redaction+cost only; decision leg kind deferred (needs real task correlation) (56d0bb6b)
- ledger: record CR-14 split decision (CR-14a: harden the already-shipped trace view) (901d5738)
- ledger: mark CR-12a done, merge 710c638f (11fb3989)
- CR-12a: schema-enforce status=proven requires non-empty evidence (be58a56c)
- CR-12a: cover the non-dict features[] entry defensive branch (f9d6066d)
- ledger: record CR-12 split decision (CR-12a: per-criterion evidence existence-check) (079bcb3d)
- ledger: mark CR-11a done, merge 3246ef83 (30a03909)
- ledger: narrow CR-11a to route-health only; premise-drift deferred as CR-11b (livelock risk) (63446c9c)
- ledger: record CR-11 split decision (CR-11a: route-health + premise-drift revalidation at admissible()) (c040b870)
- ledger: refine CR-10 finding -- no code ships, packet-typing would be unconsumed machinery, two acceptance criteria already met by existing mechanisms (0a06299a)
- ledger: record CR-10 split decision (CR-10a: execution-packet typing, wrapper-ownership migration deferred) (322bd9a7)
- ledger: mark CR-09a done, merge c3f9b9af (3373c129)
- ledger: record CR-09 split decision (CR-09a: mechanical incapable-decline promotion) (39932505)
- ledger: mark CR-08 Slice 3a done, merge 71d60ce7 (ed53ad46)
- CR-08 Slice 3a: fix overclaiming docstring in differential test (54d87961)

### Documentation
- docs(nyxloom): re-review at tip a85a29bd -- verdict ACCEPT (e538a107)
- docs(nyxloom): adversarial code review of 8277ebbd -- verdict ACCEPT-conditional (20c0c1de)
- docs(nyxloom): NL-13 -- fix wrong path segment (archive/ -> reports/) (9947e6a7)
- docs(nyxloom): nyxloom-P102 follow-up -- adversarial code review, verdict ACCEPT-conditional (87b80416)
- docs(nyxloom): nyxloom-P102 follow-up -- fix retroactive review findings F1-F5, F7 (302d551c)
- docs(nyxloom): nyxloom-P102 -- retroactive adversarial code review, verdict ACCEPT-conditional (e2be652b)
- docs(nyxloom): file NL-12 -- test_scope_amendment_files_reach_review_independent_dispatch is timing-sensitive under host load (1a698f2a)
- docs(nyxloom): nyxloom-P103 -- adversarial code review, verdict ACCEPT (60727159)
- docs(nyxloom): nyxloom-P103 -- record tester-unified regression-gate PASS verdict (a9226fdf)
- docs(nyxloom): nyxloom-P103 -- LOG + REPORT (O1-O5 hand-run evidence) (3a94ca9f)
- docs(nyxloom): nyxloom-P103 -- file NL-8..NL-11 (Work items 6-9), regenerate INDEX.md (955291c7)
- docs(nyxloom): nyxloom-P103 -- close NL-6 with corrected mechanism/oracles, regenerate INDEX.md (f3f85a80)
- docs(nyxloom): nyxloom-P102 -- sync USAGE.md's CLI table + flag stale roadmap claims (a530c75c)
- docs(nyxloom): nyxloom-P101 -- adversarial code review, ACCEPT (7d70fada)
- docs(nyxloom): nyxloom-P101 -- fill in the LOG/REPORT's own commit hash (f2eb9eb1)
- docs(nyxloom): nyxloom-P101 -- Work item 10, real gate PASS verdict recorded (ba2e09c2)
- docs(nyxloom): nyxloom-P101 -- LOG + REPORT through Work item 8, gate pending (4241922e)
- docs(nyxloom): nyxloom-P101 -- close NL-7 with the corrected mechanism, regenerate INDEX.md (0b5eb9d4)
- docs(nyxloom): nyxloom-P101 carve review -- ACCEPT after 3 rounds (a60f0ab3)
- docs(nyxloom): P100 code review -- ACCEPT (030febaa)
- docs(nyxloom): P100 -- fill in the final LOG+REPORT commit's own hash (2f38a5f5)
- docs(nyxloom): P100 -- final LOG/REPORT update, real gate PASS (O1-O7 all green) (6e27a6f5)
- docs(nyxloom): P100 -- Work item 5, re-measure lint.py's ownership-inventory row (a65d4ed2)
- docs(nyxloom): P100 fix-verification round 4 -- inventory reverse dependency, READY (6fe540d7)
- docs(nyxloom): P100 -- freeze input_revision to the round-5 repair commit's own hash (45732f58)
- docs(nyxloom): P100 repair round 5 -- fix the ownership-inventory reverse dependency the implementer hit (3519a73f)
- docs(nyxloom): P100 -- fill in the LOG+REPORT commit's own hash (00a2482a)
- docs(nyxloom): P100 -- LOG + REPORT, BLOCKED on inventory-tolerance reverse dependency (4f64571b)
- docs(nyxloom): P100 -- fix AUTHORING.md's stale tier example + false claim (453950d8)
- docs(nyxloom): P100 fix-verification round 3 -- clause restored correctly, READY (898ee8a2)
- docs(nyxloom): P100 -- freeze input_revision to the round-3 repair commit's own hash (95472822)
- docs(nyxloom): P100 repair round 3 -- restore the dropped frontier-capable-route clause (1183d702)
- docs(nyxloom): P100 fix-verification round 2 -- pinned text drops a real clause, NOT READY (b27168e0)
- docs(nyxloom): P100 -- freeze input_revision to the round-2 repair commit's own hash (10944a67)
- docs(nyxloom): P100 repair round 2 -- pin exact AUTHORING.md replacement text, fix O6's execution environment (8fcc207c)
- docs(nyxloom): P100 fix-verification -- O1 regex still evadable, NOT READY (d12a2a82)
- docs(nyxloom): P100 -- freeze input_revision to the repair commit's own hash (bef27117)
- docs(nyxloom): P100 repair -- fix own invalid tier, sibling-handoff sweep, tighten O1/O3/O4, add O6 (3fd4445b)
- docs(ciu): v8 design set rev 3.2 / SPEC-V8 draft.5 -- round-2 delta audit folded (T2-01..T2-10 + every incomplete/broke audit row), canonical lock keys + ciu lease, [ciu] inherit, ciu8 decision recorded; demo ciu.toml files re-included in git (v7 **/ciu.toml rule hid them); RG-39 annotated as buildable; nyxloom NL-6 filed (ccbc02bf)
- docs(nyxloom): archive nyxloom-P98/P99's handoff+LOG+REPORT+reviews (4e577e35)
- docs(nyxloom): P100 carve review -- NOT READY, self-inflicted lint landmine (b28d996b)
- docs(nyxloom): P100 -- freeze input_revision to the carve commit's own hash (725a772a)
- docs(nyxloom): carve P100 -- fix AUTHORING.md's stale tier example + add L14 (NL-2) (a10c7978)
- docs(nyxloom): routing-model-redesign -- DRY becomes a named review criterion (e8edd5ea)
- docs(nyxloom): P99 adversarial code review vs. frozen handoff -- ACCEPT (c7f173c1)
- docs(nyxloom): P99 -- freeze LOG.md's final entry to its own prior commit hash (276ab254)
- docs(nyxloom): P99 -- REPORT.md with full oracle evidence + gate verdict (fb5e79dc)
- docs(nyxloom): P99 -- LOG.md through the gate-1-fail / reorder-fix / gate-2 cycle (79725379)
- docs(nyxloom): P99 fix-verification pass -- READY (b42bd8a3)
- docs(nyxloom): P99 -- freeze input_revision to the repair commit's own hash (9ceb6eb9)
- docs(nyxloom): P99 repair -- fix carve-review findings (real .load() oracles, boundary semantics, lowering case, schema shape) (e3baff00)
- docs(nyxloom): P98 code review -- ACCEPT (3b47f527)
- docs(nyxloom): P99 pre-dispatch adversarial carve review -- NOT READY (5200be23)
- docs(nyxloom): P99 -- freeze input_revision to the carve commit's own hash (9e59704d)
- docs(nyxloom): carve P99 -- L10 per-project [lint.l10] threshold override (NL-3) (f84953a7)
- docs(nyxloom): P98 -- LOG + REPORT, all 10 Work items done, gate green (b7daa66f)
- docs(nyxloom): P98 -- Work item 10, fix all three stale ownership-inventory rows (1b76dfa9)
- docs(nyxloom): P98 fix-verification round 4 -- confirmed three rows, one note, READY (bb46cbbb)
- docs(nyxloom): P98 -- freeze input_revision to the fifth repair commit's own hash (580ab61c)
- docs(nyxloom): P98 repair round 5 -- add cli.py + rules_attention.py to the inventory fix (fca2d122)
- docs(nyxloom): P98 fix-verification round 3 -- cli.py's inventory row also stale, NOT READY (04826e24)
- docs(nyxloom): P98 -- freeze input_revision to the fourth repair commit's own hash (b7467142)
- docs(nyxloom): P98 repair round 4 -- fix the ownership-inventory doc a real gate run caught (5473063c)
- docs(nyxloom): P98 -- LOG + REPORT, BLOCKED on an out-of-scope inventory file (52bf54ea)
- docs(nyxloom): P98 -- archive the superseded P90 extract-testing-library proposal (699e6a68)
- docs(nyxloom): P98 -- decisions.md, record the toolkit + GA1/GA4 retirement (dd3c8c5c)
- docs(nyxloom): P98 -- assay.toml header, correct the mutation_gate.py claim (e3535082)
- docs(nyxloom): P98 -- STANDARD.md, retire the three nyxloom-gate-verify mentions (05133b46)
- docs(nyxloom): P98 fix-verification round 2 -- legacy_planner.py bind, READY (ec02107f)
- docs(nyxloom): P98 -- freeze input_revision to the third repair commit's own hash (6dffb2ed)
- docs(nyxloom): P98 repair round 3 -- keep gate_verify_interval_days/days_since_gate_verify declared, forbid legacy_planner.py (7aeb39ff)
- docs(nyxloom): P98 -- freeze input_revision to the second repair commit's own hash (d5971a79)
- docs(nyxloom): P98 -- fix O8's ReconcileInput/Policy field-owner mixup + stale config.py docstring (046970a3)
- docs(nyxloom): P98 fix-verification pass -- one residual O8 gap, NOT READY (c144b36f)
- docs(nyxloom): P98 -- freeze input_revision to the repair commit's own hash (6dae0bb3)
- docs(nyxloom): P98 repair -- fix carve-review findings (scope gaps, Policy/GateDef, STANDARD.md split, GA4 symbol-absence oracle) (122175bd)
- docs(nyxloom): P98 carve review -- NOT READY, sweep is incomplete (dd486cf6)
- docs(nyxloom): P98 -- freeze input_revision to the carve commit's own hash (acc0d86e)
- docs(nyxloom): carve P98 -- retire coverage/mutation/canary toolkit + GA1/GA4 gate-verify (73887702)
- docs(nyxloom): P48 -- remove old handoff/report paths (archived in db12efeb) (1c94aba0)
- docs(nyxloom): P48 -- archive handoff+reports, NL-1 -> fixed, post-merge gate verified (db12efeb)
- docs(nyxloom): P48 -- round 3 real green, complete LOG/REPORT history (c484c55a)
- docs(nyxloom): P48 -- fix-cycle evidence: CFG1 resolved, blocked on pre-existing NL-3 gap (0836760d)
- docs(nyxloom): P48 -- LOG/REPORT, BLOCKED on nyxloom's own asserts-schema gap (2c00fe7d)
- docs(run-gate): RG-13 adoption hygiene + estate budget↔timeout sweep (df5c9c10)
- docs(experiments): V6 proposal — fork-from-orientation-checkpoint as a third lever (e41adac0)
- docs(V1 addendum 5): compact-call cost tracks checkpoint->resume gap vs the 1h cache TTL, not the mechanism (dstdns P118 + P119 A/B pair) (7be5d68d)
- docs(V5.1): ScheduleWakeup prompt is NOT slash-expanded — measured live on the dstdns controller; architecture A eliminated, A2→B (73056dfc)
- docs(V1): addendum 4 — three chained headless compactions on the P116 CLI-child implementer (dstdns@ff73f6ea) (cd476ee8)
- docs(E-007): multi-checkpoint schedules — uniform vs DP-optimal placement, refreshed final numbers on a fresh frozen snapshot (2026-08-20T20:20:16Z) (a97e7438)
- docs(nyxloom): context-lifecycle experiments log (sibling of the design doc) + E-001 pre-registration (7a7f1aef)
- docs(nyxloom): correct §6.1a — the carve commits what it probed (5be658d5)
- docs(nyxloom): §6.1a — the contract package splits along its own A axis (78c48664)
- docs(nyxloom): contract-ladder v2 proposal — four axes, wave carving, cost model (93363831)
- docs(nyxloom): make frozen wave pilot executable (8aad3dc3)
- docs(nyxloom): define frozen fork workflow and contract ladder (2f2167f5)
- docs(nyxloom): make complex handoffs solution-bearing (f521bfaa)
- docs(nyxloom,assay): handoff review belongs to the reviewer, not the implementer (bf604d8d)
- docs(assay,nyxloom): measurement protocol; reconcile P01a's brief instead of annotating it (902ea7d7)
- docs(assay,nyxloom): ratify P01a's rulings, pay forward its debts, backlog the brief (659e02d6)
- docs: defaults-and-fallbacks doctrine (AGENTS.md estate-wide + LESSONS L21) (e989bd32)
- docs(nyxloom): add scope/rigor/lane model to TESTING-METHODOLOGY (1c314183)
- docs(nyxloom): PL12 - coverage_gate.py's changed/executable intersection is blind to multi-line-literal interior lines (850bdaf9)
- docs(doctor): document check 12 in the frozen interface contract (457e34a8)
- docs(nyxloom): scope CR-08 Slice 3, narrow to a pure explanation wrapper (1e7ac336)
- docs(nyxloom): record CR-08 Slice 4a done, merged as ee9dcb40 (fac364ac)
- docs(nyxloom): split CR-08 Slice 4, ship the payload prerequisite (2cd7ba9e)
- docs(nyxloom): record CR-08 Slice 2a done, merged as 16058cf8 (fb059379)
- docs(nyxloom): scope CR-08 Slice 2, narrow to the pure health predicate (92863f5a)
- docs(nyxloom): record the route-resolution fix merged as bea76645 (cb566eeb)
- docs(nyxloom): split CR-08, ship the route-resolution fix first (a3811424)
- docs(nyxloom): record the transient-class test fix merged as 3b511e09 (af65bb58)
- docs(nyxloom): defer CR-07g, same forcing functions as CR-07f (7a5d666c)
- docs(nyxloom): record CR-07f done, merged as fa443af8 (754acc57)
- docs(nyxloom): split CR-07f after scoping it has no forcing function (c9bb6e7a)
- docs(nyxloom): record CR-07e done, merged as 00e6f082 (bb596407)
- docs(nyxloom): split CR-07e four ways after scoping it (bfbb3949)
- docs(nyxloom): record CR-07d done, merged as ab576caf (01667608)
- docs(nyxloom): record CR-07c done, merged as a3ea1241 (f514cf33)
- docs(nyxloom): split CR-07c three ways after scoping it (be920a98)
- docs(nyxloom): record CR-07b's independent review and merge (528075c9)
- docs(nyxloom-CR07b): the closed reducer vocabulary has four members, not three (00ae2990)
- docs(nyxloom): make the AGENTS.md pointer block a REQUIRED adoption step (97324f46)

### Testing
- test(doctor): cover check 12's branch/exception paths (d355a533)
- test(nyxloom-CR08 Slice 4a): re-record the effect differential fixture (028bbab7)
- test(nyxloom): cover reject_triage's untested transient class (e0a0927e)
- test(nyxloom-CR07e): cover the event path's no-upcaster raise (249ec38c)
- test(nyxloom-CR07c review): scope the AST pin to emit_attempt_exit (b3b0b187)
