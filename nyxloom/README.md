# nyxloom — event-sourced control plane for autonomous coding agents

Retained planning record:
[usage-analysis plan](docs/plan-usage-analysis-2026-10-28.md).

Second draft of the handoff control plane. Same goals and invariants as
[`nyxloom` draft 1](../nyxloom/README.md) — token-free process
supervision, cheap implementers behind an independent review gate, durable
provenance, typed stop conditions, a zero-AI dashboard. Why:
[REVIEW-OF-DRAFT1.md](REVIEW-OF-DRAFT1.md).

> **Status: accepted 2026-07-15 · implementation in progress**, amended
> 2026-07-15 same day to **the resident daemon from the start** (see Deciding
> log below) and further evolved since — see "Current state" immediately
> below for what is actually true of the running system today; the table and
> narrative further down are the ORIGINAL draft-2 design rationale and are
> historical in the specific places superseded by that amendment and by
> later cutovers (marked inline).

> **Using or adopting nyxloom?** Start with the practical guide —
> [`docs/USAGE.md`](docs/USAGE.md): concepts, onboarding a project's direction
> spine, the full CLI reference, and free-model discovery.

## Current state (machine-checked)

<!-- product-truth:state_backend=sqlite -->
<!-- product-truth:daemon_mode=resident -->
<!-- product-truth:merge_mode=guarded-automatic -->
<!-- product-truth:containment=per-use-container -->

These four facts are asserted against the real running configuration by
`tests/test_product_truth.py` on every gate run (CR-01, DR-04) — if either
side drifts, that test fails until the docs and the config agree again:

- **State backend: SQLite**, authoritative (`NYXLOOM_STATE_BACKEND=sqlite`,
  `nyxloomd/docker-compose.yml`; live since 2026-07-21). The file-backed
  `events.jsonl`/statefile design in the table below is the ORIGINAL design;
  CR-04 removes the now-unused file backend and its selector entirely.
- **Daemon mode: resident.** nyxloomd is a long-lived container service
  (restart: unless-stopped), not the stateless cron-driven schedule the
  table below describes — the 2026-07-15 amendment below built the daemon
  from the start. The installed nyxloomctl tick remains a one-cycle
  operator/debug command.
- **Merge mode: guarded-automatic.** `nyxloom-trove/nyxloom.toml`
  `[policy].merge_mode` — a real `git merge --no-ff` via a scratch worktree,
  escalating to `NEEDS_OPERATOR` on a genuine conflict, never firing while a
  project is paused (shipped, P48). The "no automated merge" framing under
  Non-goals below is the ORIGINAL pre-implementation stance and no longer
  describes the shipped system.
- **Containment: per-use container.** An agent CLI is no longer a direct
  child of the daemon inheriting its environment, its mounts and its docker
  socket (CR-13a, D-R7). A route declares its posture in `routes.toml`:
  `trust = "operator"` runs uncontained, anything else — including an absent
  declaration, and unconditionally including every free endpoint — runs in a
  per-use container with no docker socket, no operator home, only the
  declared repository mounted, a network that cannot reach the control plane,
  and ONLY the env vars the route's `secrets` names. Containment that cannot
  be established REFUSES THE LAUNCH; there is no uncontained fallback.
  Per-task resource and permission policy (CPU, memory, wall-time, mount and
  network policy as selector constraints) is CR-13b and is NOT shipped.

## Deciding log

- 2026-07-15 · **Accepted by user, with one amendment: the daemon from the
  start.** `nyxloomd` is built in the first implementation wave as a resident
  reconciler: it runs the same idempotent reconcile pass on an internal
  interval, disk stays authoritative (restart = rescan + replay; killing the
  daemon loses nothing), attempt wrappers stay detached processes that survive
  daemon restarts, and leases stay flock-based. What residency buys now rather
  than at graduation: immediate exit collection, in-process scheduling, and a
  read-only HTTP/SSE surface serving the rendered dashboard and live log
  tails. The installed nyxloomctl tick remains a one-cycle operator/debug command.
  ARCHITECTURE §2's cron/timer scheduling and §9's graduation criteria are
  amended accordingly; ROADMAP M2 builds the daemon, M5's daemon item is moot.
- 2026-07-15 · Implementation carved as file-disjoint packages
  (`handoff/P01…P11`) against frontier-written frozen contracts
  (`src/nyxloom/` core + stub docstrings); cheap-tier agents implement,
  frontier reviews. Dogfood rule SPEC §14.6 applies from P01 onward.

## The three inversions

**Storage and Runtime rows below are the ORIGINAL draft-2 design intent, both
since superseded** — see "Current state" above for what actually runs today
(SQLite authoritative; a resident `nyxloomd`, not a stateless tick). Kept for
the design rationale (why draft 2 started by inverting draft 1's choices);
not a current claim.

| | Draft 1 | Draft 2 (original design intent — superseded, see above) | Why |
| --- | --- | --- | --- |
| Storage | SQLite WAL authoritative; md + JSON sidecar handoffs | Markdown handoff with YAML frontmatter is the single source; append-only `events.jsonl` + per-task statefiles; any DB is a rebuildable index | One contract, one file — no drift surface. Humans and AI sessions read state with zero tooling. (Review F1, F4) |
| Runtime | Long-lived `nyxloomd` daemon owning subprocesses and leases | One-pass `nyxloomctl tick` (cron/timer, 2–5 min) + a ~20-line per-attempt wrapper that captures exit/receipt; flock(2) leases released by the kernel on crash | The system's cadence is minutes-to-hours; a dead tick is a missed tick, not an incident. flock beats both marker files and daemon bookkeeping on one host. (F2, F3) |
| Correctness | Generic spec-sufficiency audit prose | **`nyxloom lint`** — the P51–P85 deciding-log lessons as machine-checked carve rules, with the incident corpus as golden tests | The cost model rests on carve quality; make the lessons executable, not archival. (F5) |

## Components

The installed Nyxloom wheel provides separate commands for project authoring,
AI-harness session work, and local host operations. The complete grammar,
effects, and migration map live in the [canonical CLI reference](docs/CLI-REFERENCE.md);
pasteable workflows are in [CONSUMERS.md](docs/CONSUMERS.md).

| Command | Scope |
|---|---|
| `nyxloom` | Project-local authoring: `init`, `onboard`, local `lint`, and managed `backlog` files. It works from an unregistered project checkout and does not need the daemon. |
| `nyxloom-harness` | Session search, discovery, extraction, and [mechanical Codex stop/stall checks](docs/DESIGN-GUIDE.md#mechanical-codex-stall-detection) from supported AI harnesses. It reads harness files/stores and does not initialize Nyxloom host state. |
| `nyxloomctl` | Local host control, administration, and developer diagnostics, including the project registry, workflow state, routes, models, auth, host-wide lint, and `daemon`. These commands operate locally; remote administration is future work. |
| `nyxloomd` | Service-manager entrypoint for the daemon container. Bare `nyxloomd` starts the foreground service; `--help` and `--version` exit without starting it. |

The dashboard remains the daemon's HTTP/SSE client. The wheel does not add a
remote `nyxloomctl` API client. Project-local authoring and harness extraction
remain usable when the daemon is unavailable.

Nyxloom's human CLIs use `cli-extended` as a separate runtime wheel. A one-time
repair is required when upgrading an environment from Nyxloom 0.10.0; follow
the [consumer upgrade steps](docs/CONSUMERS.md#upgrade-from-nyxloom-0100) and
see the [wheel ownership rationale](docs/DESIGN-GUIDE.md#the-cli-extended-wheel-ownership-boundary).

`nyxloom lint` discovers and checks the current project's configured handoffs;
`nyxloomctl lint` retains the all-registered-project scan. Managed backlog
creation remains scriptable and also supports `nyxloom backlog new
--interactive [TITLE]`; `nyxloom backlog edit ENTRY_ID` edits the supported
metadata fields through the optional `nyxloom[interactive]` extra. Both
interactive paths validate the complete frontmatter before writing, and edit
preserves fields outside the form plus the Markdown body.

Closed backlog and finding values are validated when parsing the command, and
numeric event cursors reject non-numeric input before any handler runs. The
[design guide](docs/DESIGN-GUIDE.md#cli-grammar-and-closed-values) explains
how these choices stay in sync with their owning schemas and registries.

| Component | Responsibility | Uses AI? |
| --- | --- | --- |
| `nyxloom lint` | Frontmatter schema + carve-quality rules (SPEC §6); gates the carve commit. Also validates the managed per-entry backlog: entry frontmatter (BLG2) and the generated `backlog/INDEX.md` freshness (BLG3), when a project adopts `[backlog_entries]` | No |
| `nyxloom backlog` | Managed per-entry issue tracker (`nyxloom-trove/backlog/`, one file per entry): `new`/`promote`/`note`/`set-status`/`list`/`show`/`index`; merge auto-ticks linked entries to `merged`. Design authority: [docs/backlog-entries-spec.md](docs/backlog-entries-spec.md); adoption: [docs/CONSUMERS.md](docs/CONSUMERS.md) | No |
| `nyxloom usage` | Metadata-only Claude Code usage tree, chart data, interactive offline single-file HTML, and paginated PDF, plus dated API-equivalent USD estimates, experimental weighted units, observed reset windows, and private operator anchors/calibration. Report JSON preserves `usage-report-v1` with its `usage-charts-v1` extension. Adoption: [docs/CONSUMERS.md#report-claude-code-usage](docs/CONSUMERS.md#report-claude-code-usage); HTML: [interactive report](docs/CONSUMERS.md#interactive-html-report); PDF: [PDF export](docs/CONSUMERS.md#pdf-export); rationale: [design guide](docs/DESIGN-GUIDE.md#pdf-usage-report). | No |
| `nyxloom-harness` session tools | Search session words and return ranked session IDs; mechanically extract from Claude Code, Codex, Pi, OpenCode, and Reasonix logs; discover/report sessions; report family usage with Claude content-block deduplication and linked controller runs; resolve bare IDs; render or highlight Markdown; and follow live streams with optional attention delivery. User guide: [`session_extract/README.md`](src/nyxloom/session_extract/README.md); search rationale: [design guide](docs/DESIGN-GUIDE.md#local-session-search). | No |
| `nyxloomctl tick` | One operator reconcile pass: scan → dispatch/detect/collect → events → render → notify → exit | No |
| Attempt wrapper | Runs one CLI leg detached; tees log; writes typed receipt with exit code; holds/releases flock leases | Only the launched agent |
| Route adapters | Per-CLI dispatch/resume/probe/usage-extraction templates, table-driven from `routes.toml` | No |
| `nyxloomctl render` | Static HTML dashboard from files (tables, DAG, timeline, drill-down, cost) | No |
| `nyxloomctl decide` / `pause` / `doctor` / `status` | Local operator surface; typed events; decision loop; emergency brake; drift audit. Notifications are emitted by reconciliation and optional extraction-follow alerts; there is no standalone notify verb. | No |
| Frontier roles | Carve, review pass #2, merge, decision prep — unchanged from workflow v2 | Yes |

The standing LLM controller session (Sonnet low + heartbeats) is **retired** at
milestone M2: every duty in v2 §10 — header parsing, dependency/slot checks,
preflight, dispatch, stall detection, packet assembly, status reporting — is
deterministic and moves into the tick. Frontier tokens keep flowing to exactly
the two places they buy quality: carve and review.

### Session-log extraction

`extract` and `extract-lossless` read Claude Code, Codex, Pi, Reasonix, and
opencode session logs without an LLM call. `extract` produces a compact
resumable brief; `extract-lossless` preserves source-backed prose, thinking,
and summaries. `extract-sessions` discovers Claude Code, Codex, Pi, and
opencode families; Pi listings are flat because its store has no recorded
parent/child agent lineage. `extract-report` reports cost/timeline data for
Claude Code, Codex, Pi, and OpenCode.
`search` scans locally stored Claude Code, Codex, Pi, and OpenCode sessions for
query words, reports progress, and returns result cards with titles, dates,
record counts, matching snippets, resume commands, and extract commands. The
default search maintains a private incremental SQLite FTS5 cache in
`$XDG_CACHE_HOME/nyxloom/harness-index.db` (or `~/.cache/nyxloom/`); the cache
contains full searchable transcript-record text and should be protected like
the source logs. It is local and never sends session content to a service.

Clients and source roots can be limited. Search defaults to operator messages
and supports any/all query words, exact/prefix matching, phrases, role and date
filters, subagent family cards, JSON output, and `show` drilldown by a quoted
`#N` result handle, session ID, or file-backed source path. `--role` filters
conversation records; title and first-prompt metadata remain searchable for
every role and do not count as conversation turns. Date filters apply to
conversation-record timestamps; title and prompt metadata are excluded from a
date-bounded search. `--active-on` requires
matching operator records and cannot be combined with `--role assistant` or
`--on`/`--from`/`--to`. Best ranking
weights titles and operator evidence above assistant
and tool records, with family evidence included in the card. The first search
indexes each selected source; later searches reuse unchanged sources and
refresh changed ones. Empty Pi roots return no hits, while malformed Pi session
identity remains an unusable-store error. Family cards list matched member
IDs. A synthetic best snippet is labeled in text output and reported as
`snippet_synthetic` in JSON; Nyxloom's own search records remain queryable for
current-session detection but are excluded from session turn and record totals.

Current-session IDs are scoped to their harness. The verified variables are
`CLAUDE_CODE_SESSION_ID` (controller integration), `CODEX_THREAD_ID` (Codex
[shell environment](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/shell_environment.rs)),
`OPENCODE_SESSION_ID` (OpenCode shell tools), and `PI_SESSION_ID` (Pi's
LLM-callable bash and PowerShell tools). OpenCode and Pi do not inject these
values into user-entered terminal commands; see the [OpenCode shell-tool
change](https://github.com/anomalyco/opencode/pull/51975) and [Pi
environment-variable contract](https://github.com/pi-packages/earendil-works-pi/blob/main/packages/coding-agent/docs/environment-variables.md).
Without an ID, search uses a five-minute fallback for one unique recent source
containing the matching search command. JSONL clients use source-file time;
OpenCode uses that session's last activity. If several sources
qualify, none are excluded and the result summary reports the ambiguity.
Historical commands inside that window can still be mistaken for the current
session, so a supported exported ID is the reliable choice. Search-call/result
pairs are filtered in every session. Pass `--include-current` to keep
current-session results while retaining that pair filter.

`--fast` remains an approximate mode for Codex or Claude JSONL stores. It
bypasses the index, requires ripgrep, ASCII query words, and an explicit
Codex/Claude selection; advanced phrase, role, family, and date filters are
unavailable. Since it scans serialized JSON, metadata can match and escaped
text can be missed. If all stores are unavailable search exits 1; if only some
stores are unavailable it reports them and exits 3. Example:
`nyxloom-harness search debian iso cloud qcow --fast --client codex`.
See the
[search design](docs/DESIGN-GUIDE.md#local-session-search) and
[worked examples](docs/CONSUMERS.md#search-local-session-history).
`extract --help` groups its controls by source, selection, content,
output, redaction/task, and live-follow use; see the
[help rationale](docs/DESIGN-GUIDE.md#cli-identity-help-and-bootstrap). The
`SESSION_LOG` argument accepts either a full path or a session ID when nyxloom
can resolve exactly one matching file/store. Codex
rollout lookup follows `CODEX_HOME` (default `~/.codex`) and checks local
`~/.codex*` profiles for duplicate UUIDs; a repeated UUID fails with all
candidate paths so the intended rollout can be selected explicitly.
Codex generates UUIDv7 thread/session identities: the UUID carries timestamp
and randomized material, while the rollout filename and first `session_meta`
record repeat that identity. An existing rollout path is opened for append,
not assigned a replacement ID, so live shared `sessions` symlinks can merge
streams. See the [design rationale](docs/design-context-lifecycle-experiments.md#e-017--2026-09-12--session-log-location-presentation-and-live-following)
for the source-level verification and process-inspection method.

Bare `extract` uses the `operator-review` profile: a concise review of the
newest adapter-reported epoch (Claude Code `/clear` boundaries), anchored by
up to five classifier-detected assistant checkpoints, with a 10,000-word cap.
`--profile all` walks every epoch the
adapter can identify and keeps ordinary session prose without checkpoint,
word, time, or compaction stops. API transport errors, tool calls, thinking,
and compaction internals remain controlled by separate options.
Checkpoints are selection anchors, not semantic boundaries at which it is
safe to compact. Use `--epochs N|A:B|all`, `--max-compactions N`, or
`--max-time-minutes N` to shape a bounded review. See the
[selection and rendering rationale](docs/DESIGN-GUIDE.md#session-extraction-selection-and-boundaries)
and [worked operator examples](docs/CONSUMERS.md#extract-a-session-log).
`--since` accepts either the existing adapter marker, an ISO-8601 timestamp
with an explicit offset (strictly after that instant), or a relative duration
such as `5h` or `90m` (inclusive at invocation time minus the duration). A
time-based bound applies only to timestamped records; the resolved UTC cutoff
is disclosed in text output and in the JSON `resolved_since` field.
`--agent-comms off|summary|full` controls subagent communication. The default
`off` preserves prior output. `summary` emits bounded `AGENT-OUT:` /
`AGENT-IN:` records, while `full` keeps the prompt or sent message and the
task summary/result with a per-item safety cap. Recognized Bash launchers
(`codex-impl.sh` and `opencode-impl.sh` by default) add their brief path and a
referenced run's final message. `successor` and `readback` select `full`; `--prose-only` still excludes
agent events. See the [agent communication and budget rationale](docs/DESIGN-GUIDE.md#agent-communication-and-bounded-readback).
Claude Code `AskUserQuestion` prompts and every Codex interactive question
are rendered with an `INTERVIEW:` marker and their offered choices, including
unanswered prompts and prompts without assistant-prose copies. Claude headers,
option descriptions, and multi-select behavior are preserved. Recognized
structured replies use `OPERATOR:` and retain selected choices and free-text
answers; a rejected Claude question batch also labels explicit
`(No answer provided)` rows.
See the [Claude Code](docs/DESIGN-GUIDE.md#claude-code-question-replies) and
[Codex](docs/DESIGN-GUIDE.md#codex-question-replies) Q&A designs.
Saved extracts carry source cursors for `--since-file`; Codex prompts in
ordinal-less rollouts use a `response_item-<position>` cursor while legacy
event cursors keep their numeric form. See the
[worked resume examples](docs/CONSUMERS.md#extract-a-session-log).
`--preset readback` is the bounded compaction handoff: the most recent
user/assistant prose from before the `--since` cut (`--tail-prose-tokens`,
10,000 by default), then the delta after the previous read-back's marker. Add
`--goal-prompt` (the session's first genuine user prompt; harness framing and
slash-command wrappers excluded) or `--goal-file` to prepend a goal anchor,
which is included once per read-back and never truncated; a spawned or
targeted session needs one, while a controller session's anchor is its
plan file. The tail is the newest user/assistant prose of the session at build time
(the end of the transcript, after the previous marker); the delta excludes what the
tail carries. The delta fills by class: operator turns and answered
interviews, assistant prose, agent communication, intent lines, and external
run results. `--budget-tokens N` (default 50,000) is estimated as rendered
characters divided by four and covers the whole document; the tail prose
shrinks first, then the delta. Complete records are selected newest-first
within each priority class. Operator turns and interview answers are
protected: they are emitted in full even when that class alone exceeds the
requested content budget, while lower-priority classes yield first. The
footer reports the limit, reserve, layout accounting, kept/dropped counts,
estimated dropped cost and dropped time span per class, source time span, any
protected overrun in full, and the `[readback marker: ...]` line the next
read-back must pass as `--since`.

For example, when a session was created in a separate Codex home, pass the
same home while locating it, or pass the full rollout path if the UUID is
present in more than one home:

```bash
CODEX_HOME="$HOME/.codex2" nyxloom-harness extract \
  "$HOME/.codex2/sessions/2026/09/12/rollout-2026-09-12T23-26-32-019f0890-43a2-75c2-9143-3f8d10ad4484.jsonl"
```

For humans, `extract --render-markdown` renders the selected brief. For
copy-pasteable markdown, `--highlight` colors Markdown source while preserving
its characters. Rendering mode and ANSI color are independent: a terminal gets
highlighting by default, `--color` forces it for a pipe, and `--no-color` keeps
the chosen rendering mode without ANSI. Both extraction modes also support
`--follow`/`-f` for incremental live output, with optional
attention reasons `interview_pending`, `checkpoint_detected`, and `long_block`
delivered through a terminal bell, an operator hook, or a registered project’s
notify channel. See the [design rationale](docs/design-context-lifecycle-experiments.md#e-017--2026-09-12--session-log-location-presentation-and-live-following)
and the [session extraction guide](src/nyxloom/session_extract/README.md) for
the complete flag behavior and adoption examples.

`nyxloom usage report --since 24h` summarizes Claude Code API request usage
across local transcripts, including nested subagents. JSON is the frozen
`usage-report-v1` contract with an exact deduplicated call ledger and typed
events; CSV has one report row followed by one row per call. The table shows
raw token classes, experimental weighted units, local observed share, and
API-equivalent USD estimates. Message, thinking, tool content, and filesystem
paths are excluded. CSV text cells beginning with `=`, `+`, `-`, `@`, tab, or
carriage return receive a leading single quote so spreadsheet software treats
them as text. API-equivalent USD is dated list-price arithmetic, not a billed
amount; weighted units do not measure subscription consumption. The
`usage prices`, `usage windows`, `usage anchor`, and `usage calibrate` verbs
expose price diagnostics, observed reset intervals, and explicitly qualified
UI readings. See the [usage report guide](docs/CONSUMERS.md#report-claude-code-usage)
and [design rationale](docs/DESIGN-GUIDE.md#local-usage-report).

`usage windows --since START --until END` uses the half-open UTC interval
`[START, END)` for calls, reset evidence and reset timestamps, threshold events,
and interval metrics. Custom price tables cannot combine fast and
prompt-threshold rates for one model; the loader refuses that ambiguous
combination. See the
[design rationale](docs/DESIGN-GUIDE.md#local-usage-report).

`--no-labels` removes session titles and agent topics before serialization.
`agent_type` remains, and `project_id` is a stable hash of the recorded cwd, so
the same project can be correlated across reports without including its path.
Cross-file conflicts keep a deterministic representative call marked
`conflicted`, with a conflict record that identifies it. JSON and CSV mark the
individual call; table, HTML and PDF show conflicted-call counts on node rows.
Output files use mode `0600`; missing parent directories use mode `0700`.
Reports and chart exports accept `--anchor-file FILE`; absent that option they
read the default XDG anchor store. An invalid anchor store produces a warning
and the command continues without anchor data, with JSON status `unreadable`.
An absent default anchor store is normal; a missing explicitly selected anchor
file produces the same warning and status. Create an alternate store with
`nyxloom usage anchor add` using an observed UI reading before using it in a
report, chart, or windows query.
Report JSON exposes this at `extensions.limit_anchors.status`; windows JSON
uses `anchor_status`. Both include a structured warning.
The table labels the measure
`ACTIVE SPAN SUM` as a sum of node-local bursts; it can exceed wall duration
when nodes overlap.

`nyxloom usage charts --since 24h --out usage-charts.json` writes the same
metadata-only chart section included in `nyxloom usage report --format json`.
Its `usage-charts-v1` datasets contain packed agent context lanes, joined
per-session context lines, weighted self-cost buckets, and top-agent cost
composition. Cost stacks partition deduplicated call self-cost; subtree totals
are never stacked with their children. Context lines are decimated for display
while retaining exact call data in the report ledger. `--depth` and
`--min-share` fold only the displayed tree; chart ownership and totals use the
complete windowed tree. HTML maps hidden chart series to the visible folded
`other` row or nearest displayed parent. Weighted units are an experimental local score, not
subscription usage. Reports with labels are
sensitive local artifacts; use `--no-labels` to remove titles and topics before
writing them. See the [chart guide](docs/CONSUMERS.md#export-usage-chart-data)
and [design rationale](docs/DESIGN-GUIDE.md#usage-chart-data).

`nyxloom usage report --since 24h --format html --out usage.html` writes one
offline interactive report with the full hierarchy, four joined diagrams,
filters, exact live subtotals, hover identity, isolation, and time brushing.
The file contains inline data, CSS, and JavaScript, makes no network requests,
and is written with mode `0600`. Its anonymize control changes display only;
use `--no-labels` to remove topics before serialization. Print CSS includes
all tree rows and diagrams for A4 or Letter landscape. See the
[interactive HTML guide](docs/CONSUMERS.md#interactive-html-report) and
[design rationale](docs/DESIGN-GUIDE.md#offline-html-usage-report).

`nyxloom usage report --since 24h --format pdf --no-labels --out usage.pdf`
uses the optional PWMCP browser client to render the same report as searchable
vector text and SVG. A4 landscape pages flow as needed, repeat the tree-table
header, and keep rows together. Install the optional `nyxloom[report]` extra
with the matching official PWMCP client wheel and use an available managed
PWMCP service. PDF output is written with mode `0600`; see the
[PDF export guide](docs/CONSUMERS.md#pdf-export) and
[design rationale](docs/DESIGN-GUIDE.md#pdf-usage-report).

For file-backed sessions, `--follow` reads the appended payload plus only
bounded prefix/tail fingerprints as needed for rewrite detection; it never
rescans the whole file. Unchanged polls read no content.

At the incremental tailer boundary, a followed file that does not exist before
the first open is a startup wait and a later poll can open it. After the stream
has been opened, disappearance or any metadata (`stat()`) I/O failure is
terminal: the CLI prints an `error:` message and exits nonzero instead of
reporting the condition as an idle poll.

`--strip-stale-wakeups` is a fixed-span trailing-run transform, so the exact
combination `extract --follow --strip-stale-wakeups` is rejected before the
initial phase-one extraction rather than silently diverging as live output
grows. In contrast, `extract --follow` applies `--redact-pattern` to live
phase-two output as well as the initial brief; `extract-lossless` remains
verbatim and rejects `--redact-pattern`.

## Documents

- [Session-family usage report](docs/CONSUMERS.md#extract-a-session-family-usage-report) — use `nyxloom-harness extract-usage` for per-session tokens, context growth, costs, and compactions.
- [Primary CLI reference](docs/CLI-REFERENCE.md) — complete installed-command
  grammar, behavior, side effects, and cli-extended adoption findings.
- [Harness CLI specification](docs/HARNESS-CLI-SPEC.md) — generated grammar and
  option contract for `nyxloom-harness`.
- [Architecture](docs/ARCHITECTURE.md) — file layout, tick engine, wrapper,
  leases, routes, cost capture, dashboard, notifications/decision loop,
  daemon graduation criteria. (§1's storage claim is superseded — see
  "Current state" above.)
- [Specification](docs/SPEC.md) — normative states, tick rules, lint rules
  L1–L13, stop policy and progress ratchet, spec-health triggers, self-tests.
- Self-dev roadmap: [`nyxloom-trove/3-roadmap.md`](nyxloom-trove/3-roadmap.md)
  — the adopted, schema-validated, currently-active milestone list
  (`nyxloom.toml`'s `roadmap` key). The original `docs/ROADMAP.md` (M0–M5) is
  archived at
  [`docs/archive/product-docs/ROADMAP.md`](docs/archive/product-docs/ROADMAP.md)
  (superseded, CR-01/DR-04).
- `docs/EVOLUTION.md` (in-place adoption from the pre-nyxloom md workflow) is
  archived at
  [`docs/archive/product-docs/EVOLUTION.md`](docs/archive/product-docs/EVOLUTION.md)
  — the migration it describes is complete (historical, CR-01/DR-04).
- [`schemas/`](schemas/) — handoff frontmatter, statefile, event; example
  `routes.toml`.

## Non-goals (inherited from draft 1, mostly unchanged)

- No claim of semantic correctness — process guarantees only.
- No product decisions without the designated authority.
- No model in the scheduler, poller, renderer, or notifier — ever.
- Claude Remote Control / Channels are never the bus or scheduler; they are an
  optional, user-initiated discussion surface (ARCHITECTURE §8).

Automated merge (originally deferred here pending exact-commit provenance) is
now live as **guarded-automatic** — see "Current state" above; this bullet
list no longer lists it as a non-goal because it shipped (P48).

## Testing

`run-gate` is the canonical test entrypoint — `run-gate --list`
discovers the declared lanes; definitions live in `run-gate.toml`.
See [`../run-gate-project/CONSUMERS.md`](../run-gate-project/CONSUMERS.md).

The broad `tester-unified` CLI lane measures and enforces 100% whole-source
line and branch coverage through Assay. The focused `session-extract` lane
keeps its own branch, mutation, and canary contract. The rationale is in the
[design guide](docs/DESIGN-GUIDE.md). Run these lanes through `run-gate`;
a cockpit-local pytest run is diagnostic only.

### CLI diagnostics

Parser help, usage, missing-argument, unknown-argument, and configuration
diagnostics begin with `NYXLOOM <version> — operator CLI` as line 1 at every
verb depth. The version is the existing metadata-backed `nyxloom.__version__`.
The top-level `nyxloom --version` probe prints exactly one `nyxloom <version>`
line on stdout, exits 0, and writes nothing to stderr. Normal command output
is unchanged. The rationale is in the
[design guide](docs/DESIGN-GUIDE.md#cli-identity-help-and-bootstrap).
