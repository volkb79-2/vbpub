# session_extract

> North star: a mechanical, cross-CLI, structured-Q&A-preserving,
> content-aware checkpoint extractor.

`nyxloom-harness extract <session-log>` turns a coding-agent CLI's raw session
transcript into a compact, resumable brief — without an LLM round-trip.
It is a `/compact` alternative you can run *outside* the model: point it
at a session log, get back the real operator turns, the structured Q&A,
and the assistant's own checkpoint/summary prose, selected by a named use
case and its stop conditions, as delimited text (paste into a fresh session)
or JSON (feed a second-stage tool).

Every word in the north-star sentence is load-bearing and rules out a
simpler design:

- **mechanical** — no model call. Pure parsing + scoring + windowing, so
  it's fast, free, deterministic, and safe to run on secrets-bearing
  transcripts without sending them anywhere new.
- **cross-CLI** — one core selection/windowing algorithm, one adapter per
  session-log format. Claude Code was the first real consumer; Codex and
  opencode adapters exist so the core's assumptions get pressure-tested
  against genuinely different schemas, not just re-skinned for a second
  Claude-shaped format.
- **structured-Q&A-preserving** — `AskUserQuestion` (and its per-CLI
  equivalents) is the highest-signal content in a session: it's the
  moment an operator's actual decision got recorded verbatim. It is
  never trimmed by length rules and never silently dropped.
- Every Codex interactive question is rendered as `INTERVIEW:` prose with its
  offered choices, even when no assistant-prose copy exists. Structured
  replies become `OPERATOR:` prose and use the source question ID to restore
  the matching choices; selected options and free-text answers are preserved
  verbatim even after later session activity. See [the design rationale](../../../docs/DESIGN-GUIDE.md#codex-question-replies).
- **content-aware** — "checkpoint" is not "long message." See
  `classifier.py`: a scored set of structural/lexical signals (headers,
  closure language, direct-address openers, a "followed by a pause"
  lookahead), not a length threshold.

## Current operator contract

Bare `nyxloom-harness extract SESSION` uses `operator-review`: the newest `/clear`
epoch, at most five classifier-detected assistant checkpoints, and a 10,000
word cap. The 180-character answer-length threshold applies to non-checkpoint
assistant messages; concrete findings survive at any length. The independent
stop conditions are checkpoint count, words, actual compactions crossed, and
elapsed minutes. Any enabled condition can stop the backward walk first.
Compaction and time stops default to `-1` (disabled).

`--profile all` disables checkpoint, word, compaction, and time stops and
selects every epoch. It keeps ordinary operator, Q&A, and assistant prose
events, including short messages, with minimal gaps. API-transport errors
remain hidden unless `--show-api-errors` is used. It does not dump raw tool
inputs/results, compaction summaries, or compaction prompt payloads. Use
`--tool-calls none|intent|intent-or-call|call` to show tool activity: `intent` is the
tool's own description/intent field only, `intent-or-call` falls back to the call itself
(one line, truncated) when no intent exists, `call` is the call itself; results are never
shown, except that `--tool-errors show` (the default; `hide` to opt out) renders a FAILED
result (non-zero exit, `is_error`, denial) truncated, whatever the call mode.
`--show-tool-calls` / `--show-tool-call-intent` are deprecated aliases (identical output,
stderr note). `--show-compaction-content` separately opts into compaction internals.
`--include-thinking` controls recovered reasoning content.
`--agent-comms off|summary|full` controls communication with other agents.
`off` preserves prior output; `summary` emits bounded `AGENT-OUT:` / `AGENT-IN:`
records; `full` retains prompt/message and task summary/result text within a
per-item cap. Task-notification envelope boilerplate and pure `Monitor expired`
noise are removed. Recognized Bash launchers (default `codex-impl.sh` and
`opencode-impl.sh`, extendable with `--agent-launch-pattern`) contribute the
brief path plus the referenced run's `<run>.last.txt` or last JSONL
`agent_message`. `successor` and `readback` select `full`; `--prose-only` still
excludes agent events.

Profiles are operator use cases, not names for opaque compression strengths.
`operator-review` is a concise review of recent work. `all` is a broad,
near-lossless prose handoff for a fresh agent. Explicit selection and gap
flags override the corresponding profile values. Timestamp and metadata
placement, tool visibility, Markdown rendering, highlighting, and ANSI color
are separately controlled. See the CLI's `extract --help` and
[`docs/CONSUMERS.md`](../../../docs/CONSUMERS.md#extract-a-session-log) for
worked commands.

Checkpoints are not semantic compaction boundaries. The classifier scores
assistant prose using report-like structure and the following event; it does
not use message line count or single-line shape by itself. `/clear` starts a
new epoch because it resets the conversation context. Default operator review
stays within the newest epoch; `--epochs N`, `A:B`, or `all` chooses the span.
Actual compactions may be crossed by default, with `--max-compactions N` as an
optional stop. Explicit `/compact` commands and summary echoes do not count as
automatic compaction boundaries.

`extract-debug` runs the same selection and rendering configuration as
`extract`, then compares the result with the lossless source view. It is the
place to inspect why a raw record became a gap, whether the configured stop
limits were reached, and how visible tool-call labels align with the raw log.
Use `--profile all` to remove ordinary walk stops while inspecting prose.

The default text output places `[HH:mm:ss]` before each event, renders source
metadata and the machine-readable cursor at both ends, uses inline gap markers,
and inserts no blank padding around separators. `--show-timestamps` and
`--timestamp-format` control event times; `--extract-metadata` places the
source name/path/size/creation time and cursor before, after, or at both ends.
Creation time is reported as unavailable if the filesystem supplies no birth
time. `--since-file` reads the cursor from saved text or JSON output; it emits
only the new delta. Raw `--since` accepts the marker value shown in the
`nyxloom-extract` comment, an ISO-8601 timestamp with a timezone (strictly
after), or a relative duration such as `5h` / `90m` (inclusive at invocation
time minus the duration). Inclusive `--until` remains marker-only. A
time-based bound is disclosed in text output and the JSON `resolved_since`
field.

Rendering and color are separate controls. `--render-markdown` consumes
Markdown markers for reading. `--highlight` colors Markdown source while
preserving every character. A TTY defaults to highlight unless `NO_COLOR` is
set; `--color` forces ANSI for a pipe and `--no-color` disables ANSI without
changing the rendering mode. The two render modes cannot be combined, and
JSON output contains no ANSI styling.

`extract-report --type report-sheet` is the compact operator overview;
`report-detailed` is a readable row per rendered event; `csv` is for spreadsheets
and scripts. The old `--detailed` spelling aliases `csv`. `extract-sessions`
accepts `claude`, `codex`, `opencode`, or `pi` to infer environment-aware
roots, or a path. Pi sessions are listed flat because its one-file-per-session
store records no parent/child agent lineage; `--format pi` also accepts a
session file, a Pi store, or a project directory whose recorded cwd selects
the sessions. Directory discovery recurses by default; for example,
`CODEX_HOME="$HOME/.codex2" nyxloom-harness extract-sessions codex` scans
`~/.codex2/sessions` and its dated subdirectories.

Claude `report-detailed`/CSV rows retain their source markers, but usage is
counted once per safe `message.id` and attributed to the first rendered
non-boundary row for that message. Every other rendered row for the same
message has blank usage fields and is marked `usage_duplicate`, including a
boundary row that renders *before* the owner: the marker means "not the usage
owner for accounting", not "a later copy in source order", and not evidence
that the row repeats the same content. Boundary-only messages have no row to
own their usage, so their boundary rows are marked `usage_unowned` and also
have blank usage fields. Both are excluded from block
aggregates, with separate `n_duplicate_rows` and `n_unowned_rows` counters in
report-sheet JSON and `non-owner`/`unowned` columns and footer counts in the
condensed table. When a block has no counted trailing calls, its
`↳agents` call and token sums show `—` instead of a measured zero. Source
`model`, `effort`, tool names, and timestamps remain row facts when the source
marker identifies one record, even if it has no safe `message.id`; they are
withheld when a marker maps to several message IDs. A repeated row with the
same marker,
message identity, sidechain status, and tool-name sequence contributes its
tool names once;
repeated tool blocks within one row remain separate occurrences. An `AskUserQuestion`
tool name stays on that row's Q&A boundary even when the row also has prose.
Conflicting repeats,
row UUIDs mapping to multiple message IDs, and rows without a safe ID also have
blank usage fields
because their token and cost values are unknown.
`jsonl-metrics.py curve` uses the same ID and conflict policy for its call
indices, and tool indices stay aligned with those unique calls. If the first
copy of a safe message ID has an unusable timestamp, a later timestamp-qualified
copy supplies that call's index timestamp.

The CSV columns `usage_duplicate` and `usage_unowned` retain their legacy
duplicate terminology for tooling compatibility, but they are accounting
ownership markers, not content comparisons. `usage_duplicate` marks a row whose
message usage another rendered row owns for accounting, whatever its source
position; a boundary row that renders before its owner is therefore marked even
though it contains no repeated content, and the report-sheet JSON
`n_duplicate_rows` count is the number of such rows. `usage_unowned` means the
message has usage but no rendered non-boundary owner. `report-detailed` shows a
`USAGE_STATE` column whose cells are blank, `non-owner`, or `unowned`, with an
explanatory legend under the table; the condensed table labels its aggregate
column and footer count `non-owner` and keeps `unowned` separate. Per-call JSON
uses the same boolean field names.
Every CSV report appends these two fixed columns after all previously existing
columns, including Pi usage/cost and profile columns, so existing column
positions stay stable. Their cells are `True` or `False`. Consumers that
require an exact column count must accept the two trailing booleans.
`extract-usage` counts
boundary-only source usage that `extract-report` cannot assign to a rendered
row; family totals can therefore be higher than extract-report's block totals.
Claude messages with
recorded usage but no rendered event (for example, a tool-only assistant
message while tool-call rows are disabled) are also absent from
`extract-report`; `extract-usage` counts them. NL-94 tracks this gap.

## Session-family usage report

`extract-usage SESSION_OR_FAMILY` resolves a session family and prints one
content-free row per parent/session, subagent, and linked controller run
(including Codex runs). Launch records identify controller run names, but the
controller run directory is host-configured; pass `--runs-dir "$CONTROLLER_RUNS_DIR"`
to supply that configured directory. For every family-linked run reference, an
explicitly supplied directory is the configured source for a matching resolved
basename: the configured file is read even when the originally derived sibling
path still exists, so the same run is counted once. A candidate that resolves to
the same physical path adds no issue; a different candidate is a filename-only
relocation, so the source identity is unverified and coverage is partial. With no
matching candidate the original reference keeps its missing or unreadable
behavior. Only run names linked from family metadata are read; unrelated files
in a shared run directory are ignored.
Linked files may be Claude transcripts, Pi run streams, Codex rollouts, or
`codex exec --json` logs. OpenCode's
`opencode run --format json` stream has no usage adapter yet; it appears as an
unsupported partial-coverage issue rather than a zero-usage run. `--json`
emits the same data as structured JSON; `--every N` controls parent
context-curve sampling (default 25 calls, or every call with `--every 1`);
`N` must be positive and is rejected before session lookup. A missing,
unreadable, or non-directory `--runs-dir` adds an indeterminate
`runs_dir_unavailable` issue while readable family sessions are still shown.

One invocation answers the common operator questions together:

```bash
nyxloom-harness extract-usage SESSION_ID \
  --runs-dir "$CONTROLLER_RUNS_DIR"
```

The text report starts with a family header and session table, then shows the
latest family compaction, its trigger and token change. The header gives the
subagent, linked-run, and Codex-run counts. The session table gives each
transcript's model, effort, source path, thread ID, timestamps, assistant-call
and completed-turn counts, input/output/cache token totals, peak context and last
observed context. A text token cell shows `—` when no usage record was
observed, the recorded subtotal with `(M/K unknown)` when some accounted
calls/turns omit that dimension or report no recognized token usage, and
`— (K unknown)` when every accounted call/turn omits it. Every assistant call
and completed turn is accounted for: a call with no recognized token usage
contributes no token observation but increments the gap count, so a mixed
source keeps its recorded subtotal visible. Usage-token cells use `—` rather
than `?` because they distinguish no
records observed, every record missing, a partial subtotal, and a complete total.
A legend line under the table repeats these forms and explains that `?` marks a
source value that was not reported or cannot be derived from it, which can be a
token count (for example a context-curve, peak-context, or compaction token count)
or a non-token value such as cost, model, or duration; a measured duration ends in
`s`. JSON keeps the three-field `total`/`recorded_total`/`missing_records` shape. A
configured `--runs-dir` relocation is shown separately from duplicate-source notes. Every
source-derived text value in the text report (root and session IDs, model, effort,
thread, and compaction labels, source paths and timestamps, and issue paths and
details) is escaped at the rendering boundary: `|`, CR, and LF become `\|`,
`\r`, and `\n`; TAB becomes `\t`; every other Unicode `Cc` control becomes
lowercase `\xNN`; and Unicode `Zl`/`Zp` separators become lowercase `\uNNNN`.
Unicode `Cs` surrogate characters also become lowercase `\uNNNN`.
This prevents source values from forging rows, table cells, sections, or lines.
Ordinary printable values are unchanged, and JSON keeps the original source
values. The parent curve includes each sampling interval, each
compaction boundary and the final observed call; child rows retain their peak
and last context values.
In JSON, the known common compaction `trigger` values are `auto` and `manual`;
Pi's `reason: "threshold"` and `reason: "manual"` normalize to those values.
Claude's other valid source trigger strings are preserved. Pi maps only
`threshold` and `manual`; other Pi reasons and invalid/missing source values
produce `null`.
Model and UTC-day totals follow, with source-reported costs when available.
Codex exec usage is cumulative per thread: `thread_totals` exposes only the
latest cumulative snapshot, and earlier snapshots are superseded, while each
run-file session row and model/day totals show successive deltas across linked
files. A dimension the latest snapshot omits is unknown, not zero; the text
renders it as `— (latest snapshot omitted; K snapshot(s) observed)` instead of the
accumulator's zero subtotal, and JSON keeps `total` as `null`. The thread-totals
header singularizes its turn count the same way (`1 observed turn`). It has no
per-call context observation, so its context fields remain unknown. Real `codex exec
--json` streams commonly omit model, effort, and timestamp on `turn.completed`;
those values group under `unknown`, and First/Last/Wall remain `?`. A source
with no recognized token usage at all has unknown token totals and an
informational `no_usage_recorded` note; a mixed source with some recognized
usage does not get that note even when individual calls or turns omit usage.
Every completed `codex exec --json` turn is counted, including one whose
`usage` is absent, null, or empty: it has unknown token dimensions, no observed
usage record, and still counts toward its thread's turn count; the thread total
follows the latest snapshot as above. Compaction-only sources can still have
compaction rows. An explicit zero snapshot remains a measured zero. The first observed snapshot
is attributed to its known model and day, or to `unknown`; if a stream starts
mid-thread, those group totals may include earlier usage. Cross-file snapshot
deduplication requires a thread ID; unscoped snapshots are compared only within
their file and can overcount if the same thread resumes in another file.

A configured `--runs-dir` match is by resolved basename only. The configured
file is read even when the derived sibling path still exists, so the same run
is counted once; because that identity is unverified, the relocation is
partial coverage. A configured file may belong to another run with the same
basename. If two distinct missing family references share a basename, both
resolve to that one file and duplicate detection may count it only once. A
family-supplied issue keeps its declared disposition: duplicate identity is
informational only when it names the same physical file, while an incoming
`duplicate_member` or `duplicate_run` marked partial stays partial and makes
family coverage partial. Duplicate identities found by the report are compared
by resolved source path: repeated references to the same physical file are
informational and counted once, while the same family member or run ID at a
distinct file path (including a linked run that collides with a family member)
is deduplicated from displayed rows and adds a partial `duplicate_member` or
`duplicate_run` issue naming the conflict. Omit `--runs-dir` when no alternate
directory is configured; an explicitly empty path is rejected.

With `--json`, the frozen `session-family-usage-v1` object is defined by
[`schemas/session-family-usage-v1.schema.json`](../schemas/session-family-usage-v1.schema.json)
and has `schema_version`, `family`,
`sessions`, `parent_context_growth`, `compactions`, `last_compaction`,
`last_compaction_status`, `compactions_with_naive_timestamps`, `thread_totals`,
`totals`, and `estimates`. Session rows include source identity and traceability
(`client`, `source_format`, `source_path`, `thread_ids`), model/effort and time
fields, assistant/turn counts, context values, and token/cost dimensions. Each
token dimension has `total`, `recorded_total`, and `missing_records`; `total`
is `null` when no usage was observed or any accounted call/turn omitted that
dimension, including a call or turn with no recognized token usage at all.
Rows withheld because their Claude ID is unidentified, conflicted, or mapped
from an ambiguous row UUID also increment `missing_records`; `family.issues`
gives the reason.
Skipped malformed source rows do not increment `missing_records` or null
numeric dimension totals. Check `family.status` and `family.issues` before
treating a numeric total as a complete family total.
`usage_observed` and `usage_records_observed` distinguish absent usage from
explicit zeroes; they can be true while one or more dimensions remain unknown.
`recorded_cost_usd.total` sums only costs reported by sources, and
`calls_reporting_usd` counts those calls; the total is not an estimate when
some calls report no cost. Withheld conflicts do not increment this count,
just as source omissions do not; `family.issues` distinguishes known conflicts.
`family.issues` entries have `code`, `disposition`,
`path`, and `detail`; dispositions are `informational`, `partial`, and `indeterminate`.
`family.status` is `complete` when no coverage issue exists, `partial` when a
partial issue exists, or `indeterminate` when any indeterminate issue exists.
Claude assistant rows that share a safe `message.id` count as one API usage
observation even when Claude writes one row per content block. Claude usage
rows are read in one pass. The report buffers content-free usage records and
ordered event references, then resolves duplicate IDs before aggregation so
context and compaction order stay intact. Memory grows with unique safe IDs and
retained non-ID events; in the worst case that is O(normalized source rows).
Transcript text is never retained. Duplicate IDs use the first row as their
representative, except that when it has no usage observation and a later copy
does, the first usage-bearing copy is promoted and supplies the reported
metadata. Identical usage copies collapse informationally. If copies with
usage have different signatures, the representative's token and cost
dimensions are unknown and the conflict makes family coverage indeterminate.
Timestamp, model, effort, and context metadata come from that representative.
This reader uses safe `message.id` and preserves source order for the selected
representative.
That differs from the historical requestId/last-line rule in the
[2026-10-28 usage analysis](../../../docs/plan-usage-analysis-2026-10-28.md#streaming-duplicates):
the shared reader has no requestId projection, and a message ID is the stable
identity available across content-block copies. `extract-report` now applies
the same deduplication to usage columns while retaining its source rows;
`jsonl-metrics.py` counts one call per ID and retains tool blocks from every
copy. Conflicts, row UUIDs whose usage-bearing assistant rows map to multiple
message IDs, and missing IDs remain unknown on all three surfaces.
Rows without a safe ID remain separate calls, but their token and cost values
are unknown and the family is indeterminate because they cannot be reliably
deduplicated. A row UUID is ambiguous only when its usage-bearing assistant
rows resolve to more than one message identity, including a safe ID alongside
a missing ID. Assistant rows without usage do not contribute to this ambiguity.
An ambiguous row UUID, conflict, or missing ID withholds its cost as unknown:
it is excluded from the reported-cost subtotal, not counted as an observed
zero.
Record selection precedes usage ID and conflict handling. Session extraction
excludes Claude sidechain conversation rows when the transcript contains
primary-thread records, while `jsonl-metrics.py` indexes conversation records
including sidechain rows. Totals can therefore differ for a mixed transcript;
this record-universe difference is separate from the ID and conflict policy
applied to the selected rows.
Informational codes include `duplicate_member` and `duplicate_run` when the
duplicate identity is the same physical file, `duplicate_claude_usage`
(repeated Claude usage rows collapsed by message ID after comparing
signatures; conflicts have a separate issue), and `no_usage_recorded` (a
readable source with no recognized token usage).
Partial codes include `duplicate_member` and `duplicate_run` when the same
identity appears at a distinct file path, `run_source_relocated` (a
filename-only match whose source identity is unverified),
`duplicate_file_alias`, `duplicate_sidecar_id`,
`duplicate_subagent_id`, `invalid_subagent_transcript`, `malformed_sidecar`,
`malformed_source_record`, `missing_family_entry`, `missing_member_cwd`, `missing_parent`,
`missing_pi_session`, `missing_primary`, `missing_primary_id`,
`missing_project_metadata`, `missing_run_log`, `missing_session_id`,
`missing_sidecar`, `missing_subagent_transcript`, `orphan_sidecar`,
`primary_identity_mismatch`, `unresolved_run_path`, `unsupported_run_log`, and
`unsupported_session_source`. Indeterminate codes include
`incomplete_claude_family`, `parent_cycle`, `unlisted_requested_subagent`, and
`unreadable_claude_project_store`, `unreadable_claude_store`,
`unreadable_claude_store_entry`, `unreadable_claude_transcript`,
`unreadable_codex_transcript`, `unreadable_family_entry`,
`unreadable_launch_transcript`, `unreadable_opencode_store`,
`unreadable_pi_session`, `unreadable_pi_store`, `unreadable_primary`,
`unreadable_run_log`, `unreadable_session`, `unreadable_sidecar`,
`unreadable_subagent_directory`, and `unreadable_subagent_transcript`,
`unidentified_claude_usage`, `ambiguous_claude_usage`,
`conflicting_claude_usage`, and
`runs_dir_unavailable`, and `path_resolution_failed`.
`unidentified_claude_usage` marks rows whose missing safe ID makes token and
cost totals indeterminate. `conflicting_claude_usage` marks repeated IDs with
different usage signatures; their token and cost values are unknown under an
indeterminate family status. `ambiguous_claude_usage` marks row UUIDs whose
assistant usage rows map to multiple message identities; usage for those rows
is unknown because the events cannot be associated with one message ID.
`unsupported_session_source` and
`unsupported_run_log` remain partial when a source reader raises a parse or
format error; any normalized records read before the error are preserved and
counted in the issue detail. `malformed_source_record` marks skipped nonblank
JSONL lines that were invalid JSON or non-object JSON, and OpenCode message rows
whose `data` was invalid JSON or non-object JSON. Its issue detail gives their
count and first one-based physical line or per-session query row, without row
content. A live JSONL transcript can end while its final write is in progress,
so `partial` during an active session is expected; the report still discloses
the skipped line and does not count it as usage.

This package README is the complete inventory of the schema's string-valued
enums. Adopter docs point here for completeness; `docs/CONSUMERS.md` also
summarizes common codes by disposition. The generator accepts string-valued
enums only and fails closed if an enum is mixed or contains a non-string value,
so it never silently omits a schema choice. From the nyxloom project root, run
`PYTHONPATH=src python -m nyxloom.session_extract.usage.enum_docs --check` to
verify the block without writing (exit 0 when current, exit 1 when stale, and
exit 2 for invalid or unreadable inputs or malformed markers), or append
`--write` to regenerate it after schema changes.

String-enum inventory from `../schemas/session-family-usage-v1.schema.json`
(JSON Pointer locations, values in schema order):

<!-- BEGIN GENERATED SESSION-FAMILY-USAGE-V1 ENUMS -->
- `/$defs/compaction/properties/role/enum`
  - `controller`
  - `controller-run`
  - `codex-run`
  - `session`
  - `subagent`
- `/$defs/contextPoint/properties/kind/enum`
  - `sample`
  - `compaction`
  - `final`
- `/$defs/family/properties/client/enum`
  - `claude`
  - `codex`
  - `codex-exec`
  - `opencode`
  - `pi`
  - `reasonix`
- `/$defs/family/properties/status/enum`
  - `complete`
  - `partial`
  - `indeterminate`
- `/$defs/issue/properties/code/enum`
  - `ambiguous_claude_usage`
  - `conflicting_claude_usage`
  - `duplicate_claude_usage`
  - `duplicate_file_alias`
  - `duplicate_member`
  - `duplicate_run`
  - `duplicate_sidecar_id`
  - `duplicate_subagent_id`
  - `incomplete_claude_family`
  - `invalid_subagent_transcript`
  - `malformed_sidecar`
  - `malformed_source_record`
  - `missing_family_entry`
  - `missing_member_cwd`
  - `missing_parent`
  - `missing_pi_session`
  - `missing_primary`
  - `missing_primary_id`
  - `missing_project_metadata`
  - `missing_run_log`
  - `missing_session_id`
  - `missing_sidecar`
  - `missing_subagent_transcript`
  - `no_usage_recorded`
  - `orphan_sidecar`
  - `parent_cycle`
  - `path_resolution_failed`
  - `primary_identity_mismatch`
  - `run_source_relocated`
  - `runs_dir_unavailable`
  - `unlisted_requested_subagent`
  - `unidentified_claude_usage`
  - `unreadable_claude_project_store`
  - `unreadable_claude_store`
  - `unreadable_claude_store_entry`
  - `unreadable_claude_transcript`
  - `unreadable_codex_transcript`
  - `unreadable_family_entry`
  - `unreadable_launch_transcript`
  - `unreadable_opencode_store`
  - `unreadable_pi_session`
  - `unreadable_pi_store`
  - `unreadable_primary`
  - `unreadable_run_log`
  - `unreadable_session`
  - `unreadable_sidecar`
  - `unreadable_subagent_directory`
  - `unreadable_subagent_transcript`
  - `unresolved_run_path`
  - `unsupported_run_log`
  - `unsupported_session_source`
- `/$defs/issue/properties/disposition/enum`
  - `informational`
  - `partial`
  - `indeterminate`
- `/$defs/session/properties/client/enum`
  - `claude`
  - `codex`
  - `codex-exec`
  - `opencode`
  - `pi`
  - `reasonix`
- `/$defs/session/properties/role/enum`
  - `controller`
  - `controller-run`
  - `codex-run`
  - `session`
  - `subagent`
- `/$defs/session/properties/source_format/enum`
  - `claude-code`
  - `codex`
  - `codex-exec`
  - `opencode`
  - `pi`
  - `reasonix`
- `/properties/last_compaction_status/enum`
  - `none`
  - `available`
  - `timezone-unqualified`
  - `missing-or-invalid-timestamp`
<!-- END GENERATED SESSION-FAMILY-USAGE-V1 ENUMS -->
Missing codes identify absent family, member, or run metadata; duplicate and
alias codes identify repeated references. Unsupported codes mean a source
reader could not parse or recognize the source fully. Unreadable codes mean
the source could not be inspected reliably.

Transcripts are read line by line, and only usage metadata is retained. Message
text, tool arguments, results, and compaction summaries are never included in
this report. Missing token dimensions remain unknown instead of being treated
as zero. Context tokens are derived from input + cache-creation + cache-read
usage, not from a model's internal context counter. Codex fresh input subtracts
each cache subset present on that record; an absent subset is treated as zero
for this derived value, which can overstate fresh input, while the corresponding
cache dimension remains unknown. When the reported raw input is smaller than
the sum of its reported cache subsets, fresh input and the derived context size
are unknown rather than clamped to zero. Pi cost dimensions retain their recorded
values, but the source does not establish their currency; no dollar price is
estimated. Pi run compactions use `reason`, `tokensBefore`, and
`estimatedTokensAfter`; failed and aborted attempts are skipped, and the
post-compaction estimate is labeled. OpenCode assistant messages are counted directly from
SQLite, including calls with partial token metadata and no rendered prose. A
compaction curve point without a source pre-token count carries the last
observed context and is marked estimated. The parent curve keeps source order
when timestamps are missing, have no timezone, or move backward.
The report names the latest compaction only when every family compaction has a
timezone-qualified timestamp; otherwise its order is unknown and the report
says so. The `compactions` array lists timezone-qualified entries
chronologically, followed by entries with unusable timestamps in source order.
Each entry has `session_id` and `role` for the owning session, the source
`timestamp` and `timestamp_timezone_known`, the normalized `trigger`,
`before_tokens` and `after_tokens` (with `after_estimated` marking a source
post-compaction estimate), `duration_ms`, `summary_usage` and `summary_cost`,
plus the ordered `since_previous_seconds` and `previous_session_id` links.
`context_estimated` is true when the source recorded no pre-compaction token
count and the curve uses the last observed context instead.
`since_previous_seconds` and `previous_session_id` are set only when every
family compaction has a timezone-qualified timestamp. For Pi, `summary_usage`
and `summary_cost` carry the summarizer call's usage and cost; that usage is
excluded from the session `tokens` and `recorded_cost_usd` totals, so consumers
that need summarizer usage must read these compaction fields.
`extract-report`'s `↳agents` rows remain block aggregates; use `extract-usage`
when you need the individual session rows.

## Mechanical stall detection (Codex)

`nyxloom-harness extract --stop-state` reads both durable Codex rollout
files (`$CODEX_HOME/sessions/YYYY/MM/DD/rollout-*.jsonl`) and controller
`codex exec --json` streams. The latter has its own `codex-exec` adapter and
is auto-detected from `thread.started` / `item.*` records. Stop state reports
one of four causes: a completed assistant message, a terminal interruption,
an unresolved in-flight call (`killed mid-call`), or an empty run. The last
assistant text is bounded, and call IDs are followed through completion even
when the item is a file change rather than a command.

`--stall-check` is the controller-facing verdict path. It is read-only,
Codex-only, and accepts either rollout input or a `codex exec --json` stream.
Text output starts with `[stall check]`; `--json` emits versioned structured
output (`v: 1`). The run verdict is one of:

| Verdict | Mechanical meaning |
|---|---|
| `ok` | The run ends with a completed assistant message. |
| `intent-only-ending` | The bounded final prose announces a next action or ongoing present-continuous work ending in "now" without an outcome after it. |
| `tool-call-as-text` | The final prose contains a serialized tool call, patch block, or shell command rather than actually executing it. |
| `empty-run` | No assistant prose and no completed or in-flight call was recorded. |
| `ended-mid-wait` | A terminal error/abort (including one with no assistant message), non-negated explicit wait prose, or an unresolved in-flight call ends the run. |

Negation is scoped to the wait predicate itself, so “No, the gate is still
running” remains an active wait even though it begins with the discourse
opener “No,”.

`--expect-file PATH` adds a delivery-report check. A missing path produces
`report-missing`; a non-file or a file below the size floor or above the
pending-marker ceiling produces `report-skeleton`. The defaults are 1,500
bytes and three pending markers, exposed as `--report-min-bytes` and
`--report-max-pending-markers`. The report verdict is primary in JSON and
text, while `run_verdict` remains separately visible.

Exit 0 means `ok`; any red run or report verdict exits 1. Invalid option
combinations exit 2 through the normal CLI parser. Heuristics are lexical and
record-based, with no wall-clock timeout or model call. They inspect bounded
tails, so an old announced intention followed by a later report is correctly
`ok`, while prose that narrates work without a concrete outcome can still be
classified as intent-only. See
[`docs/CONSUMERS.md`](../../../docs/CONSUMERS.md#check-a-codex-run-for-a-mechanical-stall)
for pasteable examples and
[`docs/DESIGN-GUIDE.md`](../../../docs/DESIGN-GUIDE.md#mechanical-codex-stall-detection)
for the heuristic boundary.

## Why this exists (design history)

This package grew out of watching an operator hand-build a resume
excerpt for a fresh session: manually re-reading a long Claude Code
transcript, cherry-picking their own prompts, the assistant's summaries,
and Q&A answers, and hand-inserting delimiters between them. That excerpt
worked well as a fresh-session seed. The question was whether the same
selection could be done mechanically, and the answer — validated against
that exact hand-built excerpt and its source session (see "Why not just
use length?" below) — is yes, with caveats that shaped the design below.

### Why not just use each CLI's own `/compact`?

`/compact` (and Codex's `thread/compact/start`, and reasonix's
`compact_ratio` auto-compaction) is an LLM-driven summarization: it costs
a model call, its output is non-deterministic, and it discards the
original text — you get *a* summary, not a curated slice of the *actual*
transcript. Prior research on this exact boundary lives in
`nyxloom/docs/research-external-compaction.md` (per-tool compaction RPCs
as of 2026-07-24); this tool is deliberately the complementary mechanical
half — it never asks a model to compact anything, it decides what to
*keep* from what's already there.

### Why not just use length?

The operator's own instinct (episode 2 of the design conversation) was
"last 5 checkpoints, full comments in recent history, only long comments
further back." That is close, but real gaps only showed up once the
tool's actual output was diffed against the operator's real hand-curated
excerpt, run against its own source session — twice, at two levels of
rigor:

1. **A short, concrete finding survives; a short procedural aside
   doesn't** — the operator kept "Found it — a `pgrep` pattern bug" but
   dropped "Now let's fix that," despite near-identical length. This is
   `classifier.has_finding_signal()`: a finding-opener regex, a
   code-reference-in-backticks pattern, and a filename-mention pattern,
   checked independently of the length bar and _OR_'d into the keep
   decision at any distance from the newest checkpoint.
2. **"Recent history: keep everything" is too permissive, and so is
   "recent history: a lower bar."** A first pass compared `--checkpoints 5`
   vs `--checkpoints 10` output and, seeing them nearly identical, tried a
   second, lower length bar for content near the newest checkpoints instead
   of no bar at all. That was still wrong: a full, line-by-line replay of
   **every** ASSISTANT_TEXT event in the real excerpt's span against the
   excerpt (not a sampled before/after diff) found roughly 40 short
   (40-150 char), no-finding-signal procedural lines ("Now the
   `log-opts` cleanup gap...", "Real bug confirmed and it's a quick fix.
   Let me apply it...") that the operator dropped even in the very LAST
   turns of the span, immediately next to the newest checkpoint — no case
   anywhere of recency alone rescuing a short procedural line. The
   recency-based leniency was removed rather than re-tuned a second time:
   `long_comment_chars` (180) now applies uniformly across the whole
   walked span, with `has_finding_signal()` as the only length-independent
   escape hatch, at any distance from the newest checkpoint.

Both fixes are real bugs a naive length-only reading of the original
spec would have shipped with. A labeled corpus of more than one
hand-curated excerpt would let the threshold be tuned properly instead
of eyeballed against a single data point — noted as a real limitation,
not hidden.

### Why default toward dropping marginal content? (append-only / cache-stable extraction)

A rendered extraction's whole reason to exist is to become the start of a
fresh session's prompt, which the inference provider then prefix-caches.
Once a later `--since`/`--since-file` run has extended that session
further and the cache has built up on top of it, retroactively deciding
"actually, drop that one-liner from three checkpoints back" would edit the
middle of an already-cached prefix and tear the cache for everything built
on top of it — an expensive, one-way mistake, not a free do-over. Two
consequences follow, and both are enforced in `select.py`/`config.py`:

1. Selection for a span must never depend on anything that happens in a
   LATER span. A tempting-looking idea — "drop this because a later
   checkpoint restates the same numbers" (real example: an intermediate
   "299 passed, 93% coverage" line the operator dropped because the next
   checkpoint restated the final numbers) — was considered and rejected for
   exactly this reason: it would require re-visiting an earlier span's
   decision once something later makes it redundant, which is precisely
   the kind of retroactive edit this section rules out.
2. When a threshold is ambiguous, default toward DROPPING marginal content
   rather than keeping it. Dropping loses nothing permanently (the raw
   session log is always still there to re-read — see "Lossless dump"
   below); keeping something marginal bakes it into a prefix that becomes
   expensive to ever revise. This is the operator's own stated reasoning
   for removing the recency leniency above, independent of the excerpt
   evidence: even if a human curator's *own* in-the-moment judgment about
   what to keep is admittedly "a very fast intuitive decision," not a
   precisely-reproducible policy, the asymmetric cost of being wrong in
   each direction still favors the strict default.

### Why a backward (newest-first) walk, not forward-scan-then-trim?

Per operator direction: walking from the newest event backward makes
"stop once the checkpoint target or word budget is satisfied" a natural
early exit, and guarantees the *oldest* material is what gets trimmed
first when the budget is tight — nothing already accepted is ever
un-accepted. See `select.py`'s module docstring for the full windowing
contract.

### Why ignore branching / sidechains?

Claude Code session logs are a tree (`parentUuid` links), and a node can
have more than one child. Before assuming a chronological linear walk was
safe, this was checked against real session data rather than assumed:
every branch point found in the sessions inspected was a **parallel
tool-call fan-out** (several `tool_use` blocks under one assistant turn,
each answered by its own `tool_result`), never a genuine
retry/edit-and-resubmit branch. A plain chronological (timestamp/seq)
walk is therefore sufficient — no parent-chain tracking needed. If a real
edit-retry branch ever surfaces in the wild, this assumption should be
revisited; the adapter deliberately keeps `NormalizedEvent.seq` as a
plain integer index rather than a graph position so that a future
tree-aware walk wouldn't require reshaping the core data model.

**Correction, 2026-09-11 (operator-discovered against a real dispatched
Agent-tool subagent's own transcript, then redesigned same day):** the
above holds for a normal *interactive* session file, but a subagent's own
dedicated transcript (`~/.claude/projects/<proj>/<session>/subagents/
agent-<id>.jsonl`) carries `isSidechain: true` on **every** record —
sharing the parent session's own `sessionId`, flagged relative to it —
even though it IS that file's main thread. Unconditionally dropping
`isSidechain` records (as this adapter always did before this fix)
silently returned zero events for such a file: `extract` exited 0 with
empty output, no warning; `extract-lossless` was unaffected since
`lossless.py` never filtered on `isSidechain` at all.

The first fix added an `--include-sidechain` flag. That was itself wrong
— an operator design critique caught it same day: `nyxloom-harness extract` is a
shared, adapter-agnostic surface, and "sidechain" is Claude-Code-only
vocabulary that has no meaning for Codex or opencode; "adapters solve the
CLI specifics," not the shared command. The flag was removed entirely.
`claude_code.py`'s `parse()` now **auto-detects** whether the file has any
non-sidechain "primary" record at all — verified exhaustively against
every real session file on the development machine (59/59 top-level
interactive files: 100% non-sidechain; 358/358 dedicated subagent files:
100% sidechain; zero files mixed the two). A file with no primary thread
present has nothing to distinguish sidechain content *from*, so its
content is kept; a file that does have a primary thread keeps the original
noise-dropping behavior. **Targeting a specific agent's own conversation
needs no flag at all** — it's just `nyxloom-harness extract <that agent's own
file>`, the same shape as targeting any other adapter's session. See
`adapters/claude_code.py`'s module docstring for the nested-subagent case
(a subagent that itself dispatches another subagent) and
`adapters/codex.py` / `adapters/opencode.py` for how (or whether) the
same kind of targeting exists for those CLIs today.

### Compaction and clear are different boundaries

An automatic compaction does not establish a safe semantic boundary for
mechanical extraction. The default backward walk may cross it; operators can
limit the number crossed with `--max-compactions N`. That counter ignores an
explicit `/compact` command and compaction-summary echoes. Compaction text and
prompt payloads are hidden by default and can be requested with
`--show-compaction-content`.

`/clear` starts an empty conversation context, so it defines a separate epoch.
The default `operator-review` profile selects only the newest epoch rather
than joining pre-clear history to the fresh context. `--epochs N`, `A:B`, or
`all` selects other epoch spans. `--profile all` relaxes walk stops and
selects all epochs for a broad prose extraction. A classifier checkpoint is
not a lifecycle boundary: it is an assistant message selected as a useful
review anchor, based on content shape and the following event.

### On "thinking" blocks

Left off by default (`include_thinking=False`). Whether extended
thinking content is worth surfacing is genuinely unclear — it can carry
reasoning not restated in the final answer, but it's also often noisy
scratch work. `--include-thinking` exists as a config knob precisely so
this can be A/B'd against real sessions rather than decided from
first principles.

## Cross-CLI adapter findings

Skimmed real session logs from Claude Code, Codex, Reasonix, opencode and pi before
finalizing the `SessionAdapter` protocol (`adapters/base.py`), to avoid
designing an interface that only fits Claude Code's shape. All four
adapters have since been run end-to-end against real local session data
(hundreds of Codex rollout files spanning cli_version 0.142.2-0.151.0, a
real Reasonix primary and event-snapshot pair, a 72-session opencode.db, and
multiple real Claude Code project logs), not
just synthetic fixtures — one of those real runs is what found the
schema-migration bug below. Findings, in descending order of how much they
constrained the interface or turned up a real bug:

- **Codex** (`adapters/codex.py`) — **real, load-bearing finding: Codex's
  `event_msg` schema was restructured entirely around cli_version 0.147.0
  (2026-08-09).** The adapter's first version read only the OLD flat shape
  (`payload.type` directly naming `user_message`/`agent_message`/
  `context_compacted`) — verified correct against files up to 0.145.0, but
  every real local file from 0.147.0 onward (i.e. the last month of local
  Codex history at the time this was found) uses a completely different
  NEW shape: every event arrives as `payload.type == "item_completed"`
  wrapping a typed `payload.item` (`"UserMessage"`, `"AgentMessage"`,
  `"Reasoning"`, tool/machine item types to skip), and the compaction
  boundary moved to a top-level `type: "compacted"` record carrying
  Codex's own real compaction-summary text. Running the adapter against a
  real recent file silently produced **zero events** before this was
  caught — a stark demonstration of why "verified against real session
  logs" has to mean *many* real logs spanning time, not a handful from one
  period, especially against a fast-moving external CLI this tool doesn't
  control the versioning of. Both generations are now handled; see the
  adapter's own module docstring for the full shape of each.
  **A second, related correction from the same wider sampling:** the
  earlier documented finding that Codex's chain-of-thought is opaque
  (`encrypted_content` in the old `response_item.reasoning` layer) turned
  out to be generation-specific, not universal — the NEW schema's
  `"Reasoning"` item carries a `raw_content` list of **plain-text**
  reasoning strings, not encrypted at all. THINKING is now emitted from
  real Codex sessions (new generation, `--include-thinking`) where it
  previously never could be. **RESOLVED 2026-09-11** (see "Known
  limitations" below for the full writeup): the OLD layer's
  `encrypted_content` is genuinely, permanently unrecoverable by design —
  OpenAI's Responses API "encrypted reasoning items" (stateless/ZDR mode),
  server-sealed and server-decrypt-only — not a code-path variance from
  the plain-text `raw_content` channel.
  Codex user-input prompts are present in `response_item.function_call`
  records named `request_user_input_async`; the adapter renders each question
  and its choices as marked `QA_PAIR` prose. Submitted replies are present in
  `event_msg.UserMessage` records as `send_user_message_question_reply`
  envelopes and become readable question/answer pairs. This is distinct from
  `CollabAgentToolCall`, which is a sub-agent spawn, not a question/answer
  mechanism. Exact assistant-prose copies of UI prompts are deduplicated.
- **Claude Code** (`adapters/claude_code.py`) — flat JSONL, one record
  per line, `type` discriminates `user`/`assistant`/`system`/housekeeping.
  `AskUserQuestion` tool calls render each question at its source position,
  including the displayed header, option labels and descriptions, and
  multi-select behavior. This preserves unanswered questions and prompts with
  no assistant prose copy. A recognized result repeats the question with an
  `OPERATOR:` answer so a saved extract remains readable when it starts after
  the prompt. The usual flattened `"The user answered: \"Q1\"=\"A1\", ..."`
  result is matched against `tool_use.input.questions`; rejected batches with
  a `Questions asked:` section are also parsed, including explicit
  `(No answer provided)` rows. Answers can be selected choices or free text.
  An unrecognized result stays as raw source text rather than being partially
  decoded or attached to the wrong prompt.
  Real schema quirks found only by running against live files, not
  documentation, several caught only by a later adversarial review's own
  reproductions rather than the initial design pass: the first line of a
  real file is often a housekeeping `"mode"` record with no
  `sessionId`/`parentUuid` (sniff must scan several lines, not just line
  1); background Task-tool completions arrive as `<task-notification>`
  blocks that can appear ANYWHERE in an otherwise operator-turn-shaped
  record, not only as the whole message, and must be stripped wherever
  they occur rather than only when the whole message starts with one (the
  provenance-smuggling risk: controller-injected content rendered as
  trustworthy operator intent); `<command-args>`'s inner content is the
  operator's own typed argument text and must be unwrapped, never
  discarded along with the surrounding tag noise; `<command-name>`
  detection must be anchored to the start of the message, since an
  unanchored search matches this tool's own docs/tests merely *mentioning*
  the literal tag string mid-sentence; and a `--since`/`--until` marker
  generated from a uuid-less record must be resolved via the exact same
  `f"line{i}"` fallback used to generate it, or it can never be resolved
  again.
- **Reasonix** (`adapters/reasonix.py`) — flat JSONL chat records stored
  under `~/.reasonix/projects/<escaped-cwd>/sessions/`; normal session files
  use timestamp/model-name stems and subagents live in `sessions/subagents/`.
  User string content becomes `OPERATOR_TEXT`, assistant string content
  becomes `ASSISTANT_TEXT`, and assistant `reasoning_content` becomes
  `THINKING` only with `--include-thinking`. System prompts, tool output,
  structured tool calls, empty/malformed records, and the companion
  `*.events.jsonl` replace-snapshot logs are excluded. Reasonix chat records
  carry no timestamp, so the adapter preserves the normalized empty
  timestamp representation rather than manufacturing one. Markers are
  stable `line<N>` positions in the valid chat-record stream.
- **pi** (`adapters/pi.py`, `@earendil-works/pi-coding-agent`) — one adapter
  reads BOTH of pi's shapes, because they carry the same conversation model:
  the durable **stored session** (`~/.pi/agent/sessions/<encoded-cwd>/
  <ISO-time>_<uuid>.jsonl`, one file per session, `message` records nesting the
  message object, a `compaction` record with a `summary`, and a `resume`
  appending further agent cycles to the SAME file) and the **run stream** a
  controller gets from `pi --mode json` (`agent_start`, `turn_start`,
  `message_start`/`message_update`/`message_end`, `tool_execution_start`/
  `..._update`/`..._end`, `turn_end`, `compaction_start`/`compaction_end`,
  `agent_end`, `agent_settled`). `user` text is `OPERATOR_TEXT`; pi's
  `system` message (preamble/tools/rules/docs sections) is harness framing and
  is never an operator turn; assistant `text`/`thinking`/`toolCall` blocks emit
  `ASSISTANT_TEXT`/`THINKING` (`--include-thinking`)/`TOOL_CALL`
  (`--tool-calls`); a FAILED `toolResult` (`isError`) renders as
  `[tool error: <tool>] <call> => <result>` under `--tool-errors show`; a
  `compaction`/`compaction_end` is a `LIFECYCLE_MARKER` whose summary needs
  `--show-compaction-content`; a `stopReason: "error"` message also yields the
  `[API ERROR: ...]` channel `--show-api-errors` governs; and a Bash call
  naming an `--agent-launch-pattern` launcher contributes `AGENT-OUT`/`AGENT-IN`
  (pi has no Agent/Task/SendMessage tool, so a controller launcher run inside
  pi is the only agent-communication shape). `message_start`/`message_update`
  are deliberately NOT read: `message_end` carries the finished message and
  the earlier records are cumulative partial snapshots (one real 292k-line run
  stream was 99.2% `message_update` records). `tool_execution_*` is not read
  either -- the call is in the assistant message and its outcome in the
  `toolResult` message -- except by `stopstate.py`, where that pair IS the
  in-flight evidence. pi's lowercase tool names are mapped onto the shared
  capitalized vocabulary so `--edit-calls`/`--read-calls` compression and the
  ledger typology keep working. Markers are absolute `line<N>` positions.
  Verified against real stored sessions and real controller run streams on
  this machine; the committed fixtures are synthetic (`tests/
  test_session_extract_pi.py`) because real ones carry private prompts.

  **Nothing the file contains is dropped silently.** Every record type and
  message role pi's own declarations define (`dist/core/session-manager.d.ts`,
  `dist/core/messages.d.ts`) has a deliberate disposition, and the adapter
  reports both kinds of skip in a `[pi skipped ...]` footer block (and as
  `adapter_notes` in `--json`): DELIBERATE (a lifecycle record that adds no
  content, an `image` block a text extract cannot carry) and UNKNOWN (a record
  type, role or block the declarations do not explain -- a shape this adapter
  does not yet know, which must be VISIBLE rather than swallowed). The
  content-bearing shapes are MAPPED, not skipped: `custom_message`/`custom`
  become labelled extension-context events carrying a `pi_context_source`
  marker, `branch_summary`/`branchSummary` and `compactionSummary` become
  lifecycle boundaries carrying their summary, `bashExecution` (pi's `!` and
  `!!` prefixes) becomes a tool-like line naming the command, its exit code and
  whether pi excluded it from model context, and `context_edit` becomes a
  marker naming the target it masks. Unparseable lines (a run killed
  mid-write) are counted too.

  Two flattenings are a deliberate simplification, and both are counted in the
  footer rather than implied: pi sessions are TREES (`parentId`), and this
  adapter follows FILE ORDER, so a file that really diverges from one line is
  reported (a fork -- one parent with two children, counted once -- or a
  `parentId` naming an entry the file does not contain); a file that merely
  interleaves non-message entries (`compaction`, `context_edit`,
  `model_change`) into a straight `parentId` chain is LINEAR and is not
  reported, because it is one line, not a tree; and a `context_edit` with
  `replacement: null` REMOVES its target from model context while the extract
  still shows the original content, which the footer states.
  `tests/fixtures/pi_stop_parity.json` pins the same
  synthetic records through both this stop-state classifier and the documented
  predicate of `scripts/controller/pi-impl.sh`, so the two consumers of "how
  did this run end" cannot drift apart silently.
- **opencode** (`adapters/opencode.py`) — the odd one out: a relational
  SQLite store (`session`/`message`/`part` tables), not flat JSONL. This
  is why `SessionAdapter.parse()` takes a path and a `config`, not a
  file handle — an adapter needs the freedom to open its source however
  its format requires. `session.parent_id` gives opencode *native*
  session forking (unlike Claude Code's flat/branching-by-tool-call
  model), and `session_context_epoch` /`session_input.delivery` look
  like they might map to this tool's compaction-boundary and
  operator-vs-injected distinctions respectively — but neither was
  confirmed against real compacted/injected data, so the adapter does
  not claim to detect lifecycle markers or operator/injected provenance
  for opencode yet. Documented as an open gap, not guessed at. A real
  72-session local opencode.db run produced a coherent, substantive
  brief with no crashes or garbage output, giving reasonable confidence
  in what IS implemented even though these gaps remain.

## Architecture

```
events.py       NormalizedEvent / EventKind — the shared data model every
                adapter must produce.
adapters/       One module per source CLI. Each exposes sniff(path),
                list_sessions(path), parse(path, session_id, config).
                adapters/__init__.py holds the registry + detect().
classifier.py   score_events(): checkpoint-likelihood scoring for
                ASSISTANT_TEXT events. has_finding_signal(): a separate,
                lighter heuristic for short-comment survival.
select.py       select(): the backward windowing walk (see its own
                module docstring for the full contract).
render.py       render_text()/render_json(): output formatting, plus the
                embedded end-of-session marker used for delta extraction.
config.py       ExtractConfig — every tunable knob, centralized.
__init__.py     extract() — orchestrates adapter → parse → score →
                select → render. read_since_marker() — delta-extraction
                support (see below).
lossless.py     dump_claude_code(): the independent ground-truth dumper --
                see "Lossless dump" below.
ledger.py       build_ledger(): E-012's mechanical files-touched/commits/
                branches/test-results ledger, aggregated per prompt
                boundary. Opt-in via `extract --ledger` (Claude Code only,
                text mode only today). `session_ledger()` is the
                whole-session form with an external-effects bucket
                (Bash commands matching `DEFAULT_EFFECT_PATTERNS` /
                `--effect-pattern`).
toolresult.py   result_text/is_failed/is_denial/tool_intent/summarize_call:
                the shared tool-call/result helpers behind `--tool-calls`
                and `--tool-errors`.
stopstate.py    build_stop_state(): cause (from the sidecar `.meta.json`
                `stoppedByUser`), in-flight call, last intent.
successor.py    assemble(): the `--successor-brief` document.
debug_diff.py   render_debug(): `nyxloom-harness extract-debug`'s colored diff
                between lossless.py's own dump and a given extract() run --
                see its own module docstring for the full color-scheme
                rationale (white/grey/cyan/green).
sessions.py     list_agents()/render_tree(): `nyxloom-harness extract-sessions`'s
                discovery layer -- "what sessions/sub-agents exist and how
                do they relate," answered by each adapter's OWN
                list_agents(path) (real per-CLI schema, not this module's
                business -- see each adapter's own docstring), rendered
                here as a generic indented tree. A different question from
                everything else above: not "what's in this session" but
                "what's out there to point extract/extract-lossless/
                extract-report AT." See E-015 in
                nyxloom/docs/design-context-lifecycle-experiments.md for
                why this was needed and how each adapter's answer was
                verified against real local data.
locate.py       resolve_session_ref(): a bare session id (Claude Code/Codex/pi
                uuid, Claude Code sub-agent id, Reasonix stem, opencode
                `ses_...`) -> the file or store holding it, so no extract-* verb
                needs a hand-constructed path -- see "Pointing at a session
                by id alone" below.
render_markdown.py / highlight.py
                The two per-block render modes (`rich` and `pygments`
                respectively), each isolated so render.py imports neither --
                see "Render modes" below for why both exist.
follow.py       JsonlTailer/JsonlSource/OpencodeSource/FollowSelector/
                Follower: `--follow`'s incremental tailing, the
                checkpoint-scoring lookahead buffer, attention detection and
                delivery -- see "Follow mode" below.
```

The shared JSONL reader decodes malformed UTF-8 with replacement, so extraction
and usage projections keep their source-record indexes aligned. Extracted text
can now contain U+FFFD where earlier decoding dropped invalid bytes. This text
compatibility change does not change usage totals.

## Pointing at a session by id alone

Every `extract-*` verb's `SESSION_LOG` positional accepts **either** a path
**or** just the session's own id, resolved by `locate.py`. The motivating
case: a terminal restart (or a session id pasted into a chat message) leaves
you holding the id and nothing else, and every harness buries the actual file
somewhere unmemorable — under an escaped-cwd project directory, under a
`YYYY/MM/DD` tree with a timestamp in the filename, or inside a single
machine-wide SQLite store.

Four id shapes are recognized, **each pinned to real local data rather than
to what the adapters' docstrings appear to show** — two of the three
originally-designed patterns were wrong, and both were caught only by
checking the real corpus:

| Shape | Pattern | Where it's searched |
| --- | --- | --- |
| Claude Code / Codex session uuid | `8-4-4-4-12` hex, case-insensitive | `~/.claude/projects/*/` (as `<uuid>.jsonl`) and Codex homes' `sessions/**/rollout-*.jsonl` (as a filename **suffix**, which covers Codex sub-agent rollouts for free; the active home is `$CODEX_HOME`, default `~/.codex`, and local `~/.codex*` profiles are checked for duplicate IDs) |
| Claude Code sub-agent `agentId` | **17 hex chars, not a uuid** | `~/.claude/projects/*/*/subagents/agent-<id>.jsonl` |
| pi session uuid | `8-4-4-4-12` hex, case-insensitive | pi's session store as pi itself resolves it: `$PI_CODING_AGENT_SESSION_DIR`, else `$PI_CODING_AGENT_DIR/sessions`, else `~/.pi/agent/sessions`; a session file is `<ISO-time>_<uuid>.jsonl`, so the uuid is matched as a filename **suffix** under any project directory (recursively) |
| opencode session id | `ses_` + **mixed-case alphanumerics** | `$XDG_DATA_HOME/opencode/opencode.db` (when set) and `~/.local/share/opencode/opencode.db` |

- The sub-agent shape was designed as a uuid. All **1117** real
  `subagents/agent-*.jsonl` files on this machine carry a **17-hex-char** id
  (`a36c6ff1d3cc69767`), zero exceptions — a uuid-only trigger would have
  rejected every pasted sub-agent id outright.
- The opencode shape was designed as `ses_<hex>`, read off
  `adapters/opencode.py`'s own **truncated** example (`ses_0a6bb813bffe...`).
  All **72** real sessions in the real local store are `ses_` + 26
  **mixed-case** alphanumerics (`ses_04bd4e9b4ffeBJm48T6v130DS6`); **none**
  is pure hex, so the hex-only pattern would have matched nothing at all.
  The id is therefore matched case-**sensitively** and passed to the DB
  lookup verbatim.

Resolution is deliberately strict: exactly one match resolves silently; zero
matches error; more than one match errors **listing every candidate** so you
can re-run with the path (or `--opencode-session`) you meant. Silently
picking "the newest" or "the first found" is precisely how a resume lands in
the wrong session.

Codex keeps sessions below its home directory. The CLI's `CODEX_HOME` value
selects the active home; when it is absent, the default is `~/.codex`. Bare
ID lookup checks that active/default home, the default home, and sibling
`~/.codex*` profiles. If the same UUID exists in more than one home, lookup
fails with every path so the operator can pass the intended rollout file.

Codex rollout identity is UUIDv7: the timestamp and randomized material make
independent collisions extremely unlikely, but the homes are not a shared
reservation namespace. The ID is repeated in the rollout filename and first
`session_meta` record (`payload.id` and `payload.session_id`). Codex opens an
existing new-rollout path with append/create semantics rather than retrying
with another ID, so a live shared `sessions` symlink can merge streams. This
adapter therefore treats duplicate paths as ambiguity and never guesses.

Claude Code project directories are keyed by an escaped cwd
(`/workspaces/vbpub` → `-workspaces-vbpub`, `.` and `/` both becoming `-`),
so the directory matching the **current** cwd is searched first. That priority
only controls candidate ordering: the global scan still runs after a hit, and
only its final count decides whether the ref is unique or ambiguous. Scanning
all candidates is also what covers any cwd whose escaping this module gets
wrong. The escaping rule is
the harness's, not ours; it was checked against all 26 real project dirs
here, and it is free to change.

Verified end to end against this machine's own history: a real top-level
Claude Code uuid, a real sub-agent `agentId`, a real Codex rollout uuid, and
a real `ses_...` id against the real 935 MB opencode store all resolve;
a nonexistent uuid errors.

## Render modes

The default output is a delimited paste-into-a-fresh-agent brief. Each kept
event has a `[HH:mm:ss]` timestamp before its prose; source metadata and the
machine-readable cursor are placed at both ends. `--show-timestamps` changes
event timestamp placement, while `--timestamp-format` changes its strftime
format. `--extract-metadata pre|post|both` moves the source name/path/size,
filesystem creation time, and cursor marker. Creation time is `unavailable`
where the filesystem does not expose a birth time. These output controls do
not change the selected content. A live `--follow` stream appends an updated
post cursor after each emitted event; pre-only metadata is refused because
the cursor would go stale as the file grows.

`extract --render-markdown` is the *reading* mode: each kept block's prose goes
through `rich`'s markdown renderer, so headers, bold, tables and fenced code
render the way the CLI that wrote them showed you live (verified by eye
against a real session: real tables, real code-block backgrounds).

Scope is deliberately narrow — kept blocks' **own prose only**. The `---`
separators, the bracketed gap/stop-reason notes this package authors itself,
the E-012 ledger line and the positioned
`<!-- nyxloom-extract: format=... marker=... -->` cursor comments never pass through a
renderer. Piping the whole output through one would mangle exactly that
scaffolding (a `---` line *is* a horizontal rule; an HTML comment disappears),
and the cursor is machine-read back by `--since-file`, so it has to stay
byte-exact. `render.py` therefore takes an opaque per-block `block_render`
callable and imports neither rendering library itself.

`--highlight` is a source-preserving mode, available for `extract` and
`extract-lossless`, and the reason there are two rendering dependencies rather
than one:
`pygments` colors markdown **source**, leaving every `#`, `**`, backtick and
dash in place, the way an editor colors a markdown file. That matters because
a running agent CLI only ever *renders* its own markdown — what you select in
that pane has already lost the markup — so highlighting is what makes
`--follow`'s stream something you can copy real markdown out of.
`--render-markdown` and `--highlight` are mutually exclusive render modes.
ANSI color is a separate control: on a TTY, source highlighting is the default
unless `NO_COLOR` is set; `--color` forces ANSI even for piped output, and
`--no-color` disables ANSI while keeping the selected rendering mode. Thus
`--color` alone selects source highlighting, while
`--render-markdown --color` renders Markdown with color. Stripping every ANSI
sequence from `--highlight` output returns the source characters unchanged.
Text rendering flags error with `--json`, whose output contains no ANSI.

## Fixed-span handoff transforms and follow

`--strip-stale-wakeups` collapses a trailing run only after a complete,
fixed-span extraction has selected its final event list. It cannot be applied
incrementally without revising output that was already emitted, so the exact
combination `extract --follow --strip-stale-wakeups` is rejected before phase
one. This is a deliberate refusal rather than a silent approximation.

Redaction is per-event and does not have that fixed-span dependency:
`extract --follow` applies `--redact-pattern` to live phase-two output, just as
it does to the initial brief. `extract-lossless` remains a verbatim dump and
rejects `--redact-pattern`; use `extract` for a redacted stream.

## Follow mode (`--follow`/`-f`)

`extract --follow` and `extract-lossless --follow` keep printing new content
as the session grows. Claude Code, Codex, Pi, and Reasonix use the same
byte-offset JSONL source path; opencode retains its indexed SQLite source.
It is a flag on **both** verbs rather than a fourth
verb, so each keeps its own selection semantics live: `extract --follow`
surfaces only what its backward walk would have kept, `extract-lossless
--follow` keeps everything, in the same block format its own dump uses.

Two phases:

1. **Phase 1** is exactly today's one-shot run, printed unchanged.
2. **Phase 2** tails forward from where phase 1 started.

### It is genuinely incremental (this was a real bug)

The first design would have called `lossless.dump_claude_code` once per poll
tick. That function opens the file and iterates **from byte 0 every call**,
using `since_marker` only to decide when to start *emitting* — so against a
growing 50MB+ log it would rescan the whole file every second. `JsonlTailer`
does what `tail -f` actually does: keep the handle and the byte offset,
`stat()` for a size change (**no content read at all** when unchanged), then
read the appended payload plus only bounded prefix/tail fingerprint samples as
needed to detect a same-inode rewrite; these bounded fingerprints are the only
additional content reads, and it never rescans the whole file. The offset is
committed only past complete lines,
leaving a partial line (a writer caught mid-flush) for the next tick.

The tailer distinguishes startup absence from an active-stream failure. A
missing path before the first successful open is an allowed startup state and
is polled again. After an open handle exists, `stat()` failure is indeterminate:
file disappearance raises `FollowSourceError` with `followed session file
disappeared while following: PATH`, while permission and other metadata I/O
failures raise the corresponding `cannot stat followed session file while
following PATH: ...` diagnostic. The CLI surfaces these as `error:` and exits
1; it never turns an active source failure into “no new content”.

Confirmed in a real process, not just asserted in a unit test: `strace` of a
live `extract-lossless --follow` against a 314KB session file being appended
to showed payload reads starting at the saved anchors (`314354 → 314641 →
314990`) and no whole-file reread; the additional rewrite checks were bounded
fingerprint samples, not a scan from byte 0. `JsonlTailer.bytes_read` counts
the appended payload reads as the permanent regression witness, and a test
pins it to the appended size.

Committing the offset only past complete lines also buys a checkable
invariant — our own offset always follows a newline — which is the only way to
catch a file truncated *and* regrown past our offset between two ticks, a
case no size comparison can see. The CLI's *starting* anchor is backed up to
the beginning of its current line before phase 1, so a record caught mid-write
is replayed from a parseable boundary rather than losing its completed suffix.
The duplicate is intentional: a visible duplicate beats silent loss.

The phase-1 anchor is captured **before** phase 1 parses, so a record
appended during that parse appears twice (once in the brief, once live)
rather than being skipped by both and lost. A visible duplicate beats silent
loss; the window is one parse long either way.

### The lookahead problem, and what actually waits

`select()`'s checkpoint rule needs `classifier.score_events`'s "followed by a
pause" bonus (+2.0 when the next real event is an operator prompt or Q&A) —
unknowable for the newest arrival, because the pause hasn't happened yet.
`FollowSelector` holds an `ASSISTANT_TEXT` back until a decisive next event
arrives, but **only when the verdict actually depends on it**:

| case | waits? | why |
| --- | --- | --- |
| shape score already ≥ threshold | no | the bonus only ever *adds* — already a checkpoint |
| long enough, or a concrete-finding signal | no | kept regardless of score |
| short, no finding signal, sub-threshold shape | **yes** | keep-vs-drop hinges entirely on the bonus |

This refines the design's "hold exactly one pending event": identical
keep/drop outcomes to `select()` in every case, but a checkpoint at the end of
a turn appears **now** instead of whenever the session next moves — which
matters, since "it just hit a checkpoint" is half of what this feature is
for. For an immediately-printed long block whose score only crosses the
threshold once the bonus lands, the checkpoint *attention* fires at that
later moment; a notification arriving a beat late costs nothing, a delayed
line on screen does. A `THINKING` event arriving behind a still-pending one is
held in order behind it (`score_events`' own pause scan skips THINKING, so it
isn't decisive either) — the one-event framing didn't cover that, and
emitting it immediately would reorder the stream. On exit a still-waiting
case-3 event is dropped, not flushed: its verdict depended on an event we
never saw.

### Attention detection — three signals

| reason | basis | adapters |
| --- | --- | --- |
| `interview_pending` | an `AskUserQuestion` `tool_use` with no matching `tool_result` yet — genuinely structural, reusing the adapter's own pairing | **Claude Code only** |
| `checkpoint_detected` | under `extract`, the real scored decision above; under `extract-lossless`, `classifier.shape_score` alone | all |
| `long_block` | any new block over `--attention-min-chars N` (off by default) | all |

**Honest gaps, not guessed at:** Codex questions and replies are now preserved
as marked `QA_PAIR` prose, but its pending-question state is not wired into
attention detection; signal 1 remains Claude-Code-only. No structured Q&A
equivalent has been identified in Reasonix's or opencode's schema. Signal 2's
`extract-lossless` form is weaker than its `extract` form — no pause bonus,
and it also scores operator/thinking text, which the scored path never does.
"Turn end" is not a distinct marker in any adapter's schema, so it is not a
fourth signal; the practical proxy ("the file stopped growing") is just the
loop's idle state.

### Delivery

`--bell` writes `\a` to **stderr**, not into the content stream — a bell is
a notification, and `nyxloom-harness extract --follow | claude` should not carry stray
bell bytes into another agent's prompt. `--on-attention '<cmd>'` runs your command with
`NYXLOOM_ATTENTION_REASON` / `_HARNESS` / `_SESSION_PATH` / `_EXCERPT` (first
~100 chars) in its environment — your script decides whether that reaches
Telegram, Mattermost or nothing; nyxloom holds no credentials for it.
`--notify-project NAME` additionally pushes through that registered project's
existing `[notify]` channel.

That last one is a **deliberate, scoped exception** to `notify.py`'s SPEC §13
rule that a notification body is built only from fixed templates over typed
fields: this body carries the flagged text's excerpt, per explicit operator
direction on what the payload may say. Recorded here as a departure rather
than quietly done.

Every follow-only flag errors if passed without `--follow`, and `--follow`
errors with `--json`, `--until` and `--task`/`--task-file` (a JSON document, a
pinned far end, and a trailing banner all presume an output that ends).

### opencode follows differently

No byte offsets: "what's new" is an indexed query on `(time_created, id)`.
It has its own hazard instead — a `message` row is created when a turn starts
and its `part` rows stream in afterwards, so a row read the instant it
appears can have no text yet. A cursor advanced past it would lose that prose
permanently, so `OpencodeSource` holds back the **newest** row each tick and
re-reads it next time, committing the cursor only to rows a newer sibling
proves are finished. The phase-1 boundary also records the row's part
fingerprint, so parts added to that same row during the one-shot pass are
noticed. If no newer sibling ever arrives, two unchanged observations emit a
stable final row rather than holding it forever. Same shape of trade as the
lookahead delay, for the same reason.

## Successor brief (`--successor-brief`, E-020)

`nyxloom extract --successor-brief [--order TEXT|@FILE] [--brief-max-chars N] ID` emits ONE
markdown document for priming a FRESH agent from a stopped subagent's transcript (Claude Code
adapter only; it cannot be combined with `--json`, `--follow`, `--task`/`--task-file`
(use `--order`) or `--stop-state` (always included)). Sections, in order: a header (agent id, description,
model, agent type, `stoppedByUser`, cwd, branch, first/last timestamps, record count, cursor
marker), the original brief (the FIRST user record, verbatim and fenced; longer than
`--brief-max-chars` it becomes a pointer to line 1 of the file plus a sha256), later
operator/controller turns, the timeline (the `--profile all` prose with
`--tool-calls intent-or-call --tool-errors show`), the whole-session ledger incl. external
effects, the stop state, and the order. `--stop-state` alone appends just the stop-state
block to a normal extract.

What it is not: there is no redaction (the extract summarizes what the transcript already
contains; keep the file in a scratch directory), tool RESULTS are not shown except errors,
and every claim in it is the predecessor's own, not verified. External-effect detection is
heuristic: it splits a Bash command into segments, drops heredoc bodies and wrapper words,
then matches each segment against the patterns, so a missed effect is possible. Workflow and
the live-state checks the CLI does not do: `.claude/skills/nyxloom-successor/SKILL.md`.
Follow-ups: NL-31 (other adapters), NL-33 (wrapper, JSON form).

## Presets, watch and `--jsonl` (SUCCESSOR-2)

`--preset watch|successor|review|ledger|readback` bundle options from the five `--help` groups
(`presets.py`; the exact expansions are printed by `--help`, listed in `docs/CLI-REFERENCE.md`
and pinned by `tests/test_session_extract_presets.py`). An explicit option always wins.
`successor` includes `--stop-state`; `--successor-brief` implies it.

`watch` (= `--profile all --timestamps all --prose-only`) is the live view: operator messages and
assistant prose only. An AskUserQuestion interview is operator content and stays, compactly: each
question is one assistant line, the selected answer plus free-text notes an OPERATOR line
(`watch.items`). `--jsonl` emits `{"v": 1, "ts", "role", "text", "agent"?}`, a stable versioned
contract for the VS Code extension: keys are pinned by tests, and a change needs a new `v`.

`readback` is the bounded controller handoff. It groups operator turns and
answered interviews first, then assistant prose, agent communication, intent
lines, and external run results. `--budget-tokens N` (default 50,000) estimates
rendered characters divided by four and reserves footer space. Operator turns
and answered interviews are protected: they are never dropped, lower-priority
classes yield first, and an overrun is reported plainly when the protected
class alone exceeds the requested budget. Records are complete and newest-first
within each class; the footer reports kept/dropped counts and estimated dropped
cost and timestamp span per class. It emits one fixed-span document, so it is
incompatible with `--json` and `--follow`. It runs on Claude Code and pi
(`presets.py`'s per-preset `formats` tuple is the capability fact) because
both adapters provide tool-call rendering and agent-communication records; the
`successor`/`review`/`ledger` presets stay Claude Code-only because their
whole-session ledger is still Claude-specific.

`readback`'s LAYOUT (`layout.py`) is goal anchor + STATE + recent prose +
delta, and the last three parts are each opt-in:
`--goal-prompt`/`--goal-file` (the original goal, for a spawned or targeted
session), `--state-file PATH` (the agent's own LIVING state file, rendered
verbatim as the `STATE (forward-oriented, written by the agent)` section
between the anchor and the pros, bounded by the budget, truncated only at a
paragraph boundary with a marker naming the omitted size and the file to read,
and redacted by `--redact-pattern`), `--tail-prose-tokens` (the newest prose),
and the delta after the previous marker. The STATE section has priority over
the delta -- a successor acts on it -- while the tail keeps a reserve so the
session's own last words cannot be pushed out entirely. The same option serves
every harness: the file belongs to the agent, not to a CLI's format.

Modules added: `shellcmd` (Bash segmenting, effect patterns), `compress` (collapsing repeated
Edit/Read calls), `harness` (verified Claude Code versions), `presets`, `watch`. Residuals:
NL-35 (a `$VAR` command head is not resolved but is listed as "possible effect, head unresolved"), NL-36 (Edit/Write intent is only a
best-effort `Intent:` line pairing). Re-verify the interrupt/denial/error classification for each
new Claude Code version per the steps in `harness.py`.

## Delta extraction

Two ways to resume from a known point instead of re-walking a whole
session:

- `--since <marker>` — an opaque `event.marker` value (adapter-specific:
  a Claude Code `uuid`, a Codex ordinal or `response_item-<position>` fallback,
  a Reasonix `line<N>` marker, or an opencode message id) from a prior run.
  Only events strictly after it are considered.
- `--since <timestamp-or-duration>` — an ISO-8601 timestamp with an explicit
  offset is strictly after that instant; a positive compact duration such as
  `5h`, `90m`, or `2d` includes records at or after the invocation-time
  subtraction. The resolved UTC cutoff appears in text output and in JSON
  `resolved_since`. Undated records do not enter a time-bounded window.
- `--since-file <path>` — point at a **prior run's saved output** (text
  or JSON) instead of hunting down or hand-copying a raw marker. Every
  render embeds the true end-of-session marker from the *full* parse
  (not just what survived selection) — a JSON `last_marker` field, or a
  text cursor comment `<!-- nyxloom-extract: format=... marker=... -->`.
  `read_since_marker()` reads either back. This is also how the tool
  finds its own resume border for the "snapshot chain" pattern discussed
  in `nyxloom/docs/design-context-lifecycle.md` — an agent iteration
  writes a summary and exits, the *previous* iteration's saved extract
  output is passed as `--since-file` to the next `nyxloom-harness extract` run,
  and only the new delta prose comes back, ready to hand to a freshly
  forked session alongside the prior snapshot.

`--since-file`'s embedded format is cross-checked against `--format` (or the
auto-detected adapter) before running — a marker from one adapter is
meaningless fed to another, and this fails loudly instead of silently
returning nothing or garbage. Auto-detection is resolved before this check,
so a Codex marker against a detected Claude Code log is refused even when
`--format` was omitted.

`--until <marker>` is the symmetric bound: stop at a given marker
(inclusive) instead of walking to the end of the log. Its main use isn't
everyday resumption but pinning a run to a fixed historical span — e.g.
reproducing a run against a fixed hand-curated reference, which is exactly
what made the exhaustive real-excerpt replay above reproducible.

**Fixed bug, load-bearing for the whole chained-snapshot pattern above**: a
record without a real id (a uuid-less Claude Code record or an ordinal-less
Codex record) falls back to a positional marker. Claude Code uses its
absolute `lineN` position. Codex preserves historical numeric markers for
`event_msg`/`compacted` records and gives newly surfaced `response_item`
records a namespaced `response_item-<position>` marker, so adding prompt
records cannot shift an older cursor. Fallbacks are computed in the full
pre-slice record stream, never by re-`enumerate()`-ing after `--since`; a
marker minted by one delta therefore resolves against the same source record
on the next hop. Regression tests
(`test_chained_since_on_uuid_less_records_never_reindexes_from_zero`,
`test_chained_since_on_ordinal_less_rollout_never_reindexes_from_zero`)
chain two real hops and assert the second returns nothing, not a replay.

## Lossless dump

`nyxloom-harness extract-lossless` (Claude Code, Codex, Pi, Reasonix, and opencode today,
`lossless.py`; a separate verb from `extract` since 2026-09-11 -- see `cli.py`'s
`cmd_extract_lossless` docstring for why) bypasses classification/windowing
entirely: it keeps every text/thinking
content block verbatim and drops only `tool_use`/`tool_result` blocks and
non-conversational bookkeeping records, with no `isMeta`/task-notification/
AskUserQuestion-pairing logic at all. It's deliberately NOT the smart
adapter's code path — a "dumb," independent implementation, so it forms a
trustworthy superset rather than inheriting the real extractor's own blind
spots. Two things it's for:

Text dumps append the same `format`/`marker` footer as `extract`, so a saved
`extract-lossless` result can be supplied to `--since-file`. Claude Code uses
the adapter-compatible `uuid` marker, or the stable `lineN` position among
valid conversation records when a record has no uuid; this includes the
rare UUID-less system record and keeps chained resumes consistent.
Reasonix uses the same stable `lineN` convention over its valid chat-record
stream, including ignored system/tool records, and leaves its timestamp field
empty because the source records do not contain timestamps.

1. **A ground-truth baseline for judging and tuning the real classifier.**
   `select()`'s job is to pick a small, curated subset of a session's
   prose; judging whether it picked well requires reading everything it
   *could* have picked from. Comparing the real extraction against this
   dump (not the raw JSONL, which is mostly machine noise) rather than
   against memory or a sample is what surfaced the two-tier-window bug and
   several of the adversarial-review findings above — it made a full,
   line-by-line replay of a real span actually tractable to read end to
   end, rather than eyeballing a diff.
2. **Raw material for a future hybrid** (see "Future" below): an
   agent-authored condensation of segments the mechanical path structurally
   can't recover.

## Local Claude Code usage report

`nyxloom usage report --since 24h` is the cross-session metadata query built
alongside this extraction package. It reads Claude Code session JSONL,
subagent JSONL, and agent metadata to report requests in a session → subagent →
nested-subagent tree. File-local request IDs merge stream blocks only after
their usage/model/effort metadata agrees. A copied prefix across files merges
only when session ID, message ID, UTC timestamp, model and full usage tuple
match; conflicts are excluded and disclosed. Parent resolution is shared with
`list_agents`: consistent `parentAgentId`, then one unique `toolUseId` owner;
missing or ambiguous edges remain visible instead of being inferred from
`spawnDepth`.

The frozen `usage-report-v1` JSON has an exact deduplicated call ledger,
typed compaction/rejection/unexplained-drop events, lineage edges, provenance,
coverage warnings and nodes with self/subtree totals. CSV has one report
metadata row followed by one row per call; the table presents the hierarchy.
Successful stream and copied-prefix merges remain visible diagnostics but do
not make coverage partial by themselves; excluded, unreadable or unattributed
records do.
The loader reads each file once through its initial-size snapshot and uses
record timestamps, never file modification time, for the UTC half-open
`[since, until)` window. The report has no message, thinking, tool-input or
tool-result fields, and source/project paths are opaque. The command spelling
is the deliberate D-022 choice; it calls this pure query service without
project registration or daemon state.

The report now keeps raw token units, experimental weighted units and
API-equivalent USD estimates separate. The default exact-model price table is
dated 2026-10-28 and cites Anthropic's pricing documentation; API USD is list-
price arithmetic, not a bill or subscription usage. Unknown models, modifiers
and unclassified cache writes stay unpriced. `usage prices --fit` treats
`cost-state` as a guarded diagnostic and reports no coefficients when family
scope, monotonicity, cache TTL split, rank or residual checks fail.

`usage windows` separates consecutive observed five-hour resets and account
weekly reset times from a rolling five-hour analysis window. Anthropic's
documented reset semantics here are for Max plans; other plan semantics remain
unverified. Rejections are
threshold events, not 100% anchors. `usage anchor add` stores an explicit UI
reading with its limit kind, timestamp, reset time, source and coverage
assumption in a private versioned local file. Calibration reports only a
capacity lower bound when web, other devices or other shared account surfaces
may contribute; an estimated limit percentage remains unknown unless the
coverage fit is identifiable. `usage-report-v1` remains the shared report
contract. The C1 chart-data extension and offline interactive HTML renderer
are available. The HTML report uses exact ledger calls for table totals and
filters, while visual context decimation remains display-only. Its in-page
anonymize control is presentation-only; `--no-labels` removes topics before
serialization. `--format pdf --out FILE` renders this same HTML and report
contract through the optional PWMCP `BrowserLease` client. Print pages repeat
the table header, keep rows together where they fit, and flow every row across
as many A4 landscape pages as needed. PDF files are private mode `0600`; the
managed browser receives generated HTML in memory, so use `--no-labels` to
remove sensitive free-text labels before serialization. The optional Textual
TUI remains deferred for re-evaluation after H2.
The consumer-facing examples live in
[CONSUMERS.md](../../../docs/CONSUMERS.md#report-claude-code-usage), and design
choices in [DESIGN-GUIDE.md](../../../docs/DESIGN-GUIDE.md#local-usage-report).

### Chart data and `usage-charts-v1`

`nyxloom usage report --format json` fills the reserved
`extensions.chart_data` field with the same `usage-charts-v1` object written by
`nyxloom usage charts --since 24h --out FILE.json`. The chart builder uses the
windowed full node tree before presentation folding. It never modifies the
exact `calls` ledger or uses subtree totals as stacked values.

The four datasets are `swim_lanes`, `context_over_time`,
`weighted_cost_buckets`, and `cost_composition`. Context points reference
stable `call_id` and `node_id` values and include model, effort, timestamp,
context size, token classes, weighted units, and API-equivalent USD. Context
time decimation uses per-bucket minima and maxima and retains endpoints, each
node's global peak, calls adjacent to structural compactions or inferred drops,
and switch ticks. The target of 500 points per line may be exceeded to keep
those points.

Weighted-cost buckets begin at `window.since`, use five-minute intervals for
short spans and grow in deterministic five-minute steps to fifteen minutes.
Each deduplicated call belongs to one self-cost group. Top N is ranked by
self weighted units and stable IDs break ties; one exact `other` bucket holds
the remaining groups. A bucket point keeps its source call IDs. Model colors
derive deterministically from exact model IDs; effort uses fixed dash and
lightness keys.

Reset markers use observed rejection or operator anchor timestamps. Matched
reset pairs are shown only at the documented five-hour or weekly spacing. A
percentage line requires a complete, identifiable calibration; the output
distinguishes an all-account estimate from a local contribution lower bound.
Without that evidence, percentage status is `unknown`. Chart outputs contain
metadata and numbers only. Labels are sensitive local metadata, and
`--no-labels` removes them before serialization.

## Relationship to `jsonl-metrics.py` and the context-lifecycle experiments

`dstdns/nyxloom-trove/orientation/jsonl-metrics.py` and the E-001..E-008
experiment log in `nyxloom/docs/design-context-lifecycle-experiments.md`
are a **different deliverable**: content-based "coherent boundary"
detection (`gate_green`/`gate_red`/`gate_unknown`, commit,
`edit_cluster_end`, `log_report_write`) for *pipeline-agent* transcripts,
producing aggregate statistics — never raw prose. The extraction workflow
described here does not produce stats; it produces prose (or a structured
event list that renders to prose). The two are complementary: `jsonl-metrics.py`-style
boundary detection could plausibly inform a *future* checkpoint signal
here, but no code is shared today.

`nyxloom/docs/design-context-lifecycle.md` documents two related
patterns this tool is meant to serve as connective tissue for: (a)
checkpoint → designed-compact → resume, and (b) the snapshot chain
(fork → work → iteration-summary → re-fork) described above under
"Delta extraction."

## Multi-tier strategy at scale (not yet built)

For very long-running agents, mechanical extraction of the *whole*
history stops being the right move well before it stops being possible.
The intended (not yet implemented) shape, per operator direction:

1. **Normal operation**: the agent still does its own task-aware
   anticipatory pruning ("what future work does NOT need") as it works —
   this tool doesn't replace that judgment, it operates on top of
   whatever the agent already chose to say.
2. **Semantic-boundary checkpoints**: the agent is instructed to write a
   summary and exit at a semantic boundary once context crosses a
   threshold (see `vbpub/CLAUDE.md`'s "~120k context or ~60 tool calls"
   rule as the existing estate-wide version of this trigger). This
   tool's checkpoint scoring is designed to recognize exactly that kind
   of self-authored summary.
3. **Hard reset past ~10 boundaries**: at some point a fresh session
   without a prefix-cache hit is the right call, and boundaries older
   than roughly the last 10 are deliberately discarded rather than
   endlessly re-extracted. The agent can still be instructed to emit
   forward-oriented hints in its final checkpoint before a hard reset,
   which then survive into the next fork's seed even though the detailed
   history behind them doesn't.

`max_checkpoints` and the hard word budget are today's version of (3) at
single-run scale; a real multi-tier implementation (deciding *when* to
fall back to hard-reset-plus-hints vs. a normal `--since-file` delta) is
future work, not yet built.

## Future: hybrid agent-authored condensation for tool-only history

This tool's whole mechanism assumes a checkpoint already exists as prose
the assistant wrote in-line, and just needs to be located and filtered —
which is exactly why it can be free, instant, and deterministic. That's
also its hard limit: it structurally cannot recover information that only
ever existed in raw tool output the assistant never restated in its own
words.

Direct inspection of what Claude Code's own built-in auto-compaction does
(reading the raw session log across its own `compact_boundary`, not just
the resulting summary) makes the shape of the gap concrete. Its
`compactMetadata` shows a hybrid: a short verbatim tail of the most recent
messages survives completely unsummarized — **including raw tool_result
content**, e.g. a 43,250-character file dump kept byte-for-byte in one real
case — while everything older than that tail is sent to the model and
compressed into prose. That older-segment summarization is a genuine
generative act (the model reads arbitrary command output, diffs, and
review reports, and synthesizes a narrative connecting them), not an
extraction — which is precisely why it costs a real API round-trip
(measured directly: ~240 seconds of model latency for one compaction in
this tool's own development session) instead of being free like this tool.

A future design point, not yet implemented: on a genuine cold restart with
no prefix-cache reuse worth preserving, hand an agent the `extract-lossless`
dump for the segment being retired and ask it to describe, in its own
words, what should be remembered from it — especially anything that exists
ONLY in tool output — then prepend that agent-authored condensation before
this tool's own mechanically-extracted, unsummarized prose for whatever
span IS still worth keeping verbatim. This is a targeted, operator/tool-
triggered version of what Claude Code's built-in compaction does
automatically and opaquely: pay the model-call cost only for the segment
that genuinely needs synthesis, and get the mechanical, free, deterministic
treatment for everything else. See "Multi-tier strategy at scale" above
for how this could fit the hard-reset-past-N-boundaries case specifically.

## Known limitations / open work

- `long_comment_chars=180` and `checkpoint_score_threshold=3.0` are tuned
  against one real hand-curated excerpt, now via a full replay rather than
  a sampled diff (see "Why not just use length?" above), but still one
  data point. A small labeled corpus would let this be done properly.
- opencode: no lifecycle-marker detection, no QA_PAIR equivalent, no
  operator-vs-injected distinction — `session_context_epoch` and
  `session_input.delivery` are plausible hooks for these but unverified
  against real compacted/injected data. Also unaddressed (adversarial
  review, low priority): the SQLite connection URI is built by naive
  string interpolation (a store path containing `?`/`#`/`%` would break
  it), and part-fetching is one query per message (N+1; fine at real-world
  session scale seen so far, won't scale indefinitely).
- Codex: structured interactive replies use the
  `send_user_message_question_reply` envelope, not Claude Code's
  `AskUserQuestion` tool-result shape (see "Cross-CLI adapter findings"
  above). **RESOLVED 2026-09-11**: the
  OLD generation's `response_item.reasoning.encrypted_content` is
  confirmed genuinely, permanently unrecoverable — OpenAI's Responses API
  "encrypted reasoning items" (stateless/`store: false`/ZDR mode):
  server-sealed, round-tripped opaquely by the client, decrypted
  server-side in memory only and immediately discarded, no client-side
  key ever issued. Real-world confirmation, not just docs: openai/codex
  issue #25290 — Codex's own later runs failing to replay its own
  locally-persisted `encrypted_content` after a backend key/format
  change ("could not be decrypted or parsed"). The NEW generation's
  `raw_content` is a separate, deliberately plaintext display channel,
  not a decrypted view of the OLD blob. Full writeup in
  `adapters/codex.py`'s module docstring. `--since` chaining across the
  0.145.0→0.147.0 schema boundary, or across the ordinal-present/absent
  boundary, is not guaranteed to resolve (the marker scheme is
  generation-internal, not a stable cross-version id) — narrower than it
  sounds: chaining *within* one generation, including across records that
  individually lack `ordinal`, is fixed and covered by regression tests
  (see "Delta extraction" above); only a hop that crosses the schema-version
  boundary mid-chain is the still-open gap.
- Reasonix: no structured Q&A or lifecycle semantics are claimed; system and
  tool records are ignored, and the `*.events.jsonl` replace-snapshot
  companions are not session inputs. Reasonix chat records have no timestamp,
  so normalized events intentionally carry the empty timestamp representation.
  `extract-report` and `extract-sessions` remain unsupported for Reasonix:
  the chat records do not establish a usage/timeline ledger or parent/child
  lineage, and inventing either would make those commands report false facts.
- `extract-lossless` supports Claude Code, Codex, Pi, Reasonix, and opencode;
  Pi keeps only source-backed text/thinking blocks and stored summaries; tool
  calls/results and bookkeeping never become prose. `extract-report` supports
  Claude Code, Codex, Pi, and opencode (2026-09-10) -- see
  `stats.py`/`lossless.py`'s own module
  docstrings for the real per-format usage-ledger shape and gaps each
  found (incl. a correction to `adapters/codex.py`'s own claim about
  `compacted.payload.message` always carrying real compaction summary
  text -- it's empty for ~91% of real compactions). Unlike
  `dump_claude_code`, neither `dump_codex` nor `dump_opencode` has been
  checked against a real hand-curated reference yet -- validated against
  real local session files at the shape/field level, not against a
  human's own "what should have survived" judgment.
- No config-file loading yet — `ExtractConfig` is centralized (single
  source of truth for every knob) but only constructible from Python or
  the CLI flags in `cli.py`'s `extract` subparser today.
- No operator-visible signal when an adapter silently yields zero (or
  suspiciously few) events for a file it claims to recognize — exactly the
  failure mode the Codex schema migration produced, caught only by manually
  diffing extraction output against a real file rather than any automated
  check. `codex.py`'s `_SKIPPED_ITEM_TYPES` is documentation of what's
  known-noise, not an enforced allowlist the parser checks against — an
  unrecognized future `item.type` falls through the same silent `elif`
  chain as a deliberately-skipped one, with no distinction visible from the
  output. Worth a "did this file produce a plausible amount of content"
  sanity check someday; not built.
- `read_since_marker()`'s "last footer match wins" fix (for a file whose
  kept text happens to quote an earlier footer verbatim) is a heuristic,
  not a structural guarantee — it has no way to distinguish a genuine
  trailing footer from prose that coincidentally follows it and looks like
  one. Narrow enough not to have a known real trigger.
- `lossless.py`'s Claude Code `--since`/`--until` use the adapter-compatible
  `uuid` marker or `lineN` fallback for UUID-less conversation records, and
  text dumps append a resumable `format`/`marker` footer consumable by
  `--since-file`. The positional fallback remains stable only while the
  source file's valid-conversation ordering is unchanged; inserting or
  reordering earlier records can invalidate it.

## Design decisions and open questions

Surfaced while building a cost/timeline analysis tool (V9 in
`nyxloom/docs/design-context-lifecycle-experiments.md`) on top of this package,
validated against a real dstdns session (`8ebff140-...`, E-009 in that file).
The lifecycle and profile questions have since been resolved as follows; the
remaining bullets are still open:

- **Lifecycle stops and epochs — RESOLVED:** automatic compactions are the
  only boundaries counted by `max_compactions` / `--max-compactions`; the
  default is `-1` (ignore this stop). Explicit `/compact` commands and
  compaction-summary echoes are not counted. `/clear` starts a new epoch and
  is selected separately through `--epochs`, so the default review never
  concatenates history across a cleared context. The *annotation* half is
  shipped in a different shape than first proposed: rather than a literal
  `---restarted-after-lossy-compaction---` string, `select.py` attaches
  `walk_stopped_because` and `gap_after` in `NormalizedEvent.meta`; the
  renderer surfaces them as text notes and typed JSON fields. See
  `design-context-lifecycle-experiments.md` E-011 for the design and its
  real-data refinements.
- **Named use-case profiles — RESOLVED:** `operator-review` is the concise
  default for the newest epoch; `all` relaxes stop limits and selects every
  epoch for broad prose extraction. Explicit selection and gap flags override
  matching profile values. `extract-report --type csv` includes per-profile
  running-word columns; `report-detailed` remains oriented to rendered-event
  review.
- **CLI-version-aware schema-drift detection** — every adapter's docstring
  already states its verified `cli_version`/`version` range (see
  `adapters/codex.py`'s 0.147.0 schema-break finding). Nothing today checks
  that range against a given session file's own reported version at parse
  time; an unverified newer version is silently parsed with whatever the
  adapter currently assumes, the same way the 0.147.0 break went unnoticed
  until manually caught against real files.
- **Prompting extension for the agents being extracted from** (not a code
  change here) — steer checkpoint-writing to front-load anything
  "memorable" from tool output into the prose, since mechanical extraction
  structurally cannot recover raw tool output that was never restated in
  words. Extends `design-context-lifecycle.md` §3's existing "summaries are
  indexes, not archives" mitigation to the no-agent-authored-summary case.

See `design-context-lifecycle-experiments.md`'s `E-009` for the full
discussion and the real per-CLI usage-field inventory (`usage`/
`token_count`/`tokens` — every adapter's source format already carries a
complete per-call token/cost ledger, unused by this package today), and
`E-011` for a 2026-09-10 follow-up: a qualitative read of real v1/v5/v6a
extractions against the "seed a fresh session" use case, the annotation/
omission-marker proposal above, and a proposed north-star refinement —
`select.py`'s core walk stays strictly mechanical/deterministic always
(this package's zero-model-calls guarantee is not just a cost property, it
is what keeps the append-only/cache-stability principle above true at
all), with an explicit opt-in "compression-assist" tier layered on top
that may only touch content the mechanical walk already decided was
marginal, and may only *add* a clearly-tagged synthesized sentence, never
edit or replace verbatim kept text.

`E-012`/`E-013`/`E-014` (same file, all 2026-09-10) cover three more SHIPPED
pieces: the real-data inventory of what's mechanically recoverable from
tool_use/tool_result records nyxloom otherwise drops (`E-012`, feeding
`ledger.py`'s `--ledger` flag), a second round of real-data-driven fixes to
`extract-report`' condensed view (`E-013` addendum — a real compaction is
now its own `kind="compaction"` row with visible post-compaction recovery
work, not a suppressed block hidden behind a divider; the elapsed-time
column now measures each row's own call latency, not a gap to the previous
row), and `extract-debug`'s colored lossless-vs-kept diff (`E-014`,
`debug_diff.py` — including a real design correction: it diffs
`lossless.py`'s own dump against `extract()`'s own render as TEXT, not by
marker. The two outputs share the same opaque marker convention for
resumption and exact source-record lookup, while the diff remains text-based
because its visible comparison is still about prose, not event identity.)
