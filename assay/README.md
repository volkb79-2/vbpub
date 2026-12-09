<!-- Evidence scrub 2026-11-10: environment-specific host identities, host addresses, controller paths, SSH key material and fingerprints were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
<!-- Evidence scrub 2026-11-10: environment-specific home, checkout, worktree, and per-run temporary paths were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
# assay

**How to judge a change: declared lanes, declared rigor, one machine-readable verdict.**

assay is a standalone testing-rigor library. It answers one question about a
commit — "is this change actually tested?" — at whatever rigor level you
declare, and emits a single JSON verdict a CI system can gate on without
linking against assay itself.

- **License / distribution:** estate-internal; distributed as local wheels
  (see [Installing](#installing)), not published to a public index.
- **Status:** Python is fully supported (R0–R3). SQL/DDL mutation testing is
  supported at **R2 only** (no SQL R1, no SQL R3 — see
  [SQL/DDL mutation testing](#sqlddl-mutation-testing-r2-only) below).
  JavaScript/TypeScript is supported at **R1, R2 by ingestion, and R3** —
  changed-line coverage, externally-generated mutation evidence (no native
  JS mutant generator yet), and R3 canaries, see
  [JavaScript/TypeScript coverage, mutation ingestion and canaries](#javascripttypescript-coverage-mutation-ingestion-and-canaries)
  below. Go is supported at **R1 only** — changed-line coverage for `.go`,
  statement-granular, requiring a real Go toolchain on the judging machine;
  the standard vbpub `tester-unified` image supplies Go, while custom judging
  images must provide it. See the [Go lane consumer guide](docs/CONSUMERS.md#go-lanes-what-exists-today-and-what-a-go-lane-will-require)
  and [DESIGN-GUIDE §10](docs/DESIGN-GUIDE.md#10-fixture-projects-and-the-go-toolchain-constraint).
  Rust is supported at **R1 natively; R2 only by ingestion** — changed-line LCOV judgment for `.rs`
  files; the lane must supply a real Rust toolchain. Stable Rust branch totals
  are reported as unavailable, and R3 remains unregistered. Rust R2 exists only
  by ingesting cargo-mutants' `outcomes.json` (format `cargo-mutants-outcomes`,
  see [Rust R2 lanes](docs/CONSUMERS.md#rust-r2-lanes-cargo-mutants)); hostobs
  has a hand-run consumer lane, but no release gate runs it. Hostobs keeps
  separate 90% line / 85% region crate floors, and has also adopted the
  `assay-r1` consumer lane (33 whole-target `src` files at a 95.0% line floor,
  declared alongside its own `selftest`) as a `kind = "command"` lane that runs
  the judge from the worktree's own `assay/src`, so no install and therefore no
  `pip` is needed in the locked Rust image (the `kind = "assay"` install shape
  is B549).
  See [Rust lanes](docs/CONSUMERS.md#rust-lanes-r1)
  for the consumer contract and [Rust methodology](docs/RUST-METHODOLOGY.md)
  for binding dependency, coverage, mutation, release-policy, and deferred-work decisions.
  See also [the tier design](docs/DESIGN-GUIDE.md#rust-adapter-status-and-tier-design).
  **Full matrix, and what R0–R3 each actually mean:
  [Rigor levels, and what's registered where](#rigor-levels-and-whats-registered-where).**

Retained design records: [load-independent verdict design](docs/ASSAY-DESIGN-OPUS-2026-10-30.md),
[review and package plan](docs/ASSAY-OPUS-REVIEW-AND-PLAN-2026-10-31.md), and
[Rust adapter design](docs/DESIGN-RUST-ADAPTER-2026-11-08.md).

---

## Review evidence analysis

`assay analyze` reduces the scripts needed to create and consume review
evidence. It ships in the same wheel and standalone zipapp as `assay run`
and `assay verify`, and adds no runtime dependencies. The code lives in its own
top-level package, `assay_analysis` (`analysis/src/assay_analysis/`), which the
CLI loads only for `assay analyze` and `assay capabilities`; B105 scores only
`src/assay`. The analysis package has its own
R0+R1 lane and tests (`analysis/tests/`), plus a separate native `analysis-r2`
lane and a registered `analysis-r2-pilot` gate. The pilot targets a sample of up to 40
mutants across candidate-bearing file/operator strata and includes every
`python:falsy-swap` candidate. Its success means that the bounded measurement
completed; it is not a full R2 qualification or a release gate. A full analysis
R2 claim awaits a separate decision based on measured pilot results. See the
[B131 design](docs/DESIGN-GUIDE.md#analysis-package-r2-pilot-b131) and
[pilot procedure](docs/CONSUMERS.md#run-the-analysis-package-r2-pilot-b131).
The gate verifies pilot-summary schema `/2`, binds its recorded R2 command and
both collection baselines to the judged source, and retains the ordered R2
test manifest. Candidate collection evidence and each kill witness must match
that manifest; the checker also binds per-candidate resource measurements in
progress to the resumable state record and rechecks every evidence file before
it emits its attestation marker. The registered host runner checks the
attestation again after the judge container exits, comparing file identity,
content, hard-link count and the exact state inventory. It prints the resolved
commit-specific campaign-deadline path in the gate output; the `.assay`
directory entry alone does not identify that file. Before completion, the host
also rechecks the judged commit/tree and clean worktree, then confirms that the
campaign deadline remains active.
A source checkout needs both `src` and `analysis/src` on the path for `analyze`;
an installed wheel or zipapp needs nothing extra:

- `record` captures an explicit command, before/after Git identities and
  cleanliness, merged job output, and the actual job exit.
- `collect` copies explicitly named files into a fresh archive with SHA256
  and byte counts, or collects a receipt and all its referenced inputs with
  `--receipt`; `check` verifies that archive after relocation.
- `verdict` uses the existing Assay verifier and an explicitly expected commit;
  `--format text` shows the outcome, claims, coverage and mutant buckets,
  plus captured output tails and recorded dropped-byte counts for adverse outcomes.
  Assay's own gate uses this diagnosis when its self-hosted suite fails.
- `progress` separates appended JSONL runs at the expected commit, showing
  resume/candidate facts and terminal events without folding retries together.
- `report` takes one bounded snapshot of explicitly named verdict, progress,
  and log files for live gate triage. It binds verdicts to the agreed commit,
  marks fresh nonterminal progress as `running`, and keeps child logs diagnostic
  only; see the [design and status rules](docs/DESIGN-GUIDE.md#bounded-live-gate-snapshot-b100).
- `receipt` binds selected recorded jobs, `tester-unified/run` evidence,
  verdicts and progress to the current clean worktree's exact HEAD and tree.
- `launcher` inspects an existing `tester-unified/run` evidence directory,
  including historical runs, at its explicitly expected commit.
- `plan-estimate` projects a campaign's hours from an `assay plan --json` file
  and a progress stream that holds a completed baseline (a preflight or an R0/R1
  run at the same commit and lane). Its JSON names that lane, and it refuses a
  plan/progress lane mismatch. It is a measured, advisory projection: it never
  classifies a candidate, and `assay plan` itself keeps its declared-budget
  estimate and prints a stderr line pointing here. Ingested R2 reports such as
  Stryker's cannot be enumerated by `assay plan`; see the [first-run sizing
  procedure](docs/CONSUMERS.md#size-an-ingested-javascript-r2-campaign-b137)
  and [design rule](docs/DESIGN-GUIDE.md#plan-estimates-bind-lane-and-commit).
- `campaign` closes out one declared mutation lane from its committed lane
  file, its progress stream and, when you have it, its verified verdict. It is
  read-only: it never judges, never runs a test and never writes a file. It
  counts every candidate once as its latest bucket, lists survivors and other
  adverse candidates by id, path and operator, names why a campaign is not
  complete, and exits 0 (complete PASS), 1 (complete, not PASS), 2 (evidence
  error) or 3 (incomplete). Timing, ETA and `--project` estimates are
  diagnostic: they never change the status or the exit code. A native R2
  projection accepts an explicit worker count up to `jobs_max` (one when the
  ceiling is omitted) and separates the first candidate's runtime from fixed
  overhead. See the
  [workflow](docs/CONSUMERS.md#close-out-a-mutation-campaign-with-assay-analyze-campaign-b108)
  and [design](docs/DESIGN-GUIDE.md#mutation-campaign-closeout-b108-phase-1).
  A `0/1` shard covers the full inventory and can qualify; one shard of a
  multi-shard campaign cannot. `qualifying: true` means whole requested scope, not
  that the campaign is complete or passed. This scope flag remains true for a
  lane with no R2 declaration and for plan-only ingested analysis without a
  verdict. If a verified native-R2 verdict stops before `judgment.r2`, the
  campaign remains incomplete and `qualifying` is false because no native
  inventory was established. State input is limited to 50,000
  directory entries, 10,000 mutation records and 64 MiB total, and a JSON
  report is limited to 16 MiB. Refusal JSON is limited to 64 KiB and each
  input-derived error detail to 768 characters; long details are truncated
  while preserving the named refusal. Exceeding a limit is a named evidence
  error, never a partial report or an invented zero. A truncated list reports
  its full `matching_total` and a `next_offset`; continue it with
  `--outcome <bucket> --offset <next_offset>` until `next_offset` is `null`.

If an R0 baseline fails before native R2 runs, the verified verdict has no
`judgment.r2` and does not establish mutation inventory. Campaign analysis stays
`incomplete` with `inventory_not_exhausted`, reports `qualifying: false`, and
marks the native plan `not_supported` because native R2 was not judged. A
matching progress terminal and `--command-exit` confirm that the command ended;
they do not establish the missing inventory. Inventory without a native plan
requires an explicit `producer = "ingested"` verdict on a lane configured with
`judge.mutation.format`.

<!-- assay-analysis-example -->
```bash
assay analyze verdict .assay/verdict-r2.json --expected-commit "$REVIEW_HEAD" --format text
assay analyze progress .assay/progress-r2.jsonl --expected-commit "$REVIEW_HEAD"
assay analyze plan-estimate --plan-json plan.json --progress .assay/progress-self-qualification-preflight.jsonl --workers 3
assay analyze report --expected-commit "$REVIEW_HEAD" \
  --verdict r2 .assay/verdict-r2.json \
  --progress r2 .assay/progress-r2.jsonl --log r2 "$GATE_LOG" --format text
assay analyze campaign r2 --file assay.toml --expected-commit "$REVIEW_HEAD" \
  --progress .assay/progress-r2.jsonl --verdict .assay/verdict-r2.json \
  --coverage .assay/coverage-r2.json --command-exit 0
assay analyze export --verdict .assay/verdict-r2.json --progress .assay/progress-r2.jsonl \
  --lane r2 --file assay.toml --expected-commit "$REVIEW_HEAD" --out rigor/r2.assay.json
```

Set `REVIEW_HEAD` to the full Git commit agreed with the controller and
`GATE_LOG` to the retained gate output file. Analysis
success means its stated checks succeeded; a valid FAIL or ERROR verdict
remains FAIL or ERROR. Receipts do not decide ACCEPT or REJECT. See the
[worked review workflow](docs/CONSUMERS.md#review-evidence-analysis) and
[design and limits](docs/DESIGN-GUIDE.md#review-evidence-analysis).

Machine consumers can validate manifests and receipts against the packaged
`schemas/analysis-archive.schema.json`, `schemas/analysis-receipt.schema.json`,
and `schemas/analysis-report.schema.json`.
Receipt verdicts are checked against the current v20 verdict schema; a receipt
with an `--allow-dirty` override is refused by default.

## Why use it

Test suites lie in a specific, boring, recurring way: CI is green, coverage
looks fine in aggregate, and the change that actually mattered was never
exercised. Usually because coverage was measured over the whole project
instead of the diff, or because "100% coverage" meant every line *ran*, not
that any assertion would have caught a wrong version of it.

assay exists to close that gap mechanically, not by policy:

- **You choose which question the judged tiers ask: changed-line, or
  whole-target.** `judge.mode` is a lane-level scope that R1 and R2 read
  together (A-325): under `whole_target`, R1 asserts its floor over the
  declared files and R2 mutates those files whole rather than scoping
  mutation to a diff — which is why `judge.base` is refused on such a lane
  and absent from its verdict. In
  `mode = "changed_lines"` (the default — an existing lane needs no edit), a
  diff that touches 12 lines is judged on those 12 lines; a 0/0 result
  (nothing measurable changed) is reported honestly, with a `considered`
  count, instead of silently reading as 100%. In `mode = "whole_target"` a
  lane instead asserts a coverage floor over one or more explicitly declared
  **files**, independent of any diff — the mode a reconciliation program needs
  when a method can be "fixed" by editing only its docstring, changing zero
  executable lines. One lane declares one mode; a consumer wanting both
  declares two lanes. See
  [§6, two R1 modes, one claim per lane](docs/DESIGN-GUIDE.md#two-r1-modes-one-claim-per-lane-a-260).
- **Branch coverage is judged whenever the artifact reports it — not
  opt-in.** A changed line that is a branch source with an untaken arc lowers
  the reported percentage in *every* lane whose coverage artifact carries
  branch data, including a lane that declared R1 before this shipped. `pct` is
  the combined line+branch percentage the moment branches are present. Declare
  `judge.require_branch = true` to refuse (`NO_MEASUREMENT`/
  `BRANCH_UNAVAILABLE`) rather than silently fall back to line-only judging
  when the artifact's format or argv can't produce branch data — the guard
  against an argv edit quietly downgrading a gate's rigor. See
  [§6, branch coverage is judged whenever reported](docs/DESIGN-GUIDE.md#branch-coverage-is-judged-whenever-the-artifact-reports-it-a-258)
  and
  [§6, `require_branch` governs absence](docs/DESIGN-GUIDE.md#require_branch-governs-absence-never-presence-a-259).
- **Every R1/R2/R3 lane declares its snapshot selection.** `[lanes.X.isolation]`
  is required the moment a lane declares R1, R2 or R3 (and refused on an
  R0-only lane): `snapshot_selection = "repository"` materialises the whole
  commit, or `"repository-minus-unsafe-symlinks"` additionally omits exactly
  the declared, commit-validated unsafe symlink leaves that would otherwise
  refuse the lane. The exact property, stated once and never paraphrased
  stronger: *for each higher-rigor unit using omission mode, assay initially
  hands the command a private worktree in which every declared,
  commit-validated P22-unsafe symlink is absent and every other P22-supported
  tracked path from the resolved commit is materialised.* See
  [§6, snapshot selection](docs/DESIGN-GUIDE.md#snapshot-selection-an-affirmative-materialisation-boundary-not-a-sandbox-b006a).
- **Snapshot history is shallow by default.** A seed carries the judged commit
  and the pre-snapshot resolved base, with exact Git shallow boundaries. A
  lane whose command genuinely walks ancestry opts in with
  `snapshot_history = "full"`; project-level `[isolation.limits]` ceilings
  bound the seed and materialized trees. See [§6, snapshot history and seed
  limits](docs/DESIGN-GUIDE.md#snapshot-history-and-seed-limits-b101).
- **Higher-rigor snapshots can use a CoW workspace automatically.** When
  `MDT_COW_ROOT` names an existing, caller-owned btrfs area and it supports
  cheap tree clones, Assay seals one verified base tree and clones it for each
  execution unit. A changed file is rewritten and verified in that unit's
  clone before it runs. Without that capability, the existing packed-object
  reflink path remains; with no area, the existing copy path remains and emits
  one INFO line. A valid area with a non-btrfs backend keeps the copy path and
  prints one advisory line. A configured but invalid area or failed clone refuses the
  lane with `ERROR/EXEC_FAILED` and a claim detail. Storage changes only;
  snapshot bytes and judgment buckets stay the same.
  See the [CoW workspace design](docs/DESIGN-GUIDE.md#the-optional-cow-workspace-affects-storage-not-snapshot-identity)
  and [consumer setup](docs/CONSUMERS.md#optional-cow-storage-for-p22-snapshots-cw8cw9).
- **Snapshot dirt is explicit and auditable.** Project-level
  `[isolation].dirty_ignore` may cover known ledger/output paths using the
  same repo-top-relative POSIX glob grammar as `identity_exclude`. Other dirty
  paths still refuse; `assay run --allow-dirty` admits them only for R1+
  snapshot lanes and records them in the `worktree_integrity` marker.
  `assay verify` accepts but warns about that marker, while release receipts
  refuse it. See the [design rationale](docs/DESIGN-GUIDE.md#snapshot-dirty-tree-policy-b102).
- **An escalating rigor ladder (R0–R3)**, so "tested" means something
  specific instead of one undifferentiated green checkmark:
  - **R0** — the declared command ran and produced a result.
  - **R1** — every changed, executable line was exercised.
  - **R2** — targeted mutation testing proves those lines are actually
    *asserted on*, not merely executed.
  - **R3** — a canary (a deliberately broken version of the code) proves the
    whole gate — not just one test — rejects a known-bad change for the
    right reason.
- **One evidence model that doesn't let weaker evidence pass as strong.**
  Computed results (R0–R3, deterministic, assay's own), adjudicated results
  (a declared third-party tool's structured output against a declared
  threshold), and attested results (external review, ledgered and checked
  for staleness, never verified) are three distinct, clearly labeled tiers —
  see [§3 of the design guide](docs/DESIGN-GUIDE.md#3-the-three-tiers-of-evidence).
  A stale or missing review can never quietly read as "this was checked."
- **Native R2 can opt out of report-only tree paths when judging resume state.**
  Set `judge.mutation.identity_exclude` to a normalized, case-sensitive list of
  POSIX path globs to remove matching paths from only the tree-content part of
  `judge_sha256`. The key is optional and native-R2-only: omission preserves the
  legacy whole-tree identity exactly, while an explicit empty list is a distinct
  filtered identity domain. `argv`, declared environment names and values,
  infrastructure value fingerprints by default (with a per-fact
  `identity = false` opt-out and required reason), passthrough value
  fingerprints, cwd, links and linked-directory content, project prefix, and
  assay version remain identity inputs. See the
  [B092 design rationale](docs/DESIGN-GUIDE.md#filtered-native-r2-judge-identity-b092).
- **Native pytest R2 can stop each candidate at its first failure.** Set
  `judge.mutation.candidate_fail_fast = true` (opt-in; python lanes whose argv
  invokes pytest) and candidate commands, never the baseline, drop their
  pytest-cov options and gain `-x -p no:pytest_cov`. A preflight runs the exact
  candidate command to a full PASS on the unmutated snapshot and refuses the lane
  otherwise, the transform is part of `judge_sha256` (toggling it invalidates
  resume records), and a test fixture with an early, a late and a surviving
  mutant lands in the same buckets with and without the key. Remove any `-x`
  from the lane argv when adopting it (a declared `-x` disables the witness). See the
  [consumer guide](docs/CONSUMERS.md#candidate-fail-fast-candidate_fail_fast-wp1).
- **Native R2 can warn when its explicit test-file list misses tests of the
  mutated code.** When a native pytest lane names test FILES in its argv
  (`tests/test_a.py`, `tests/test_b.py::test_x`), assay reads the judged commit
  and, before the first mutant runs, names every omitted `test_*.py`/`*_test.py`
  file whose static imports reach a mutated target. Set
  `judge.mutation.strict_test_selection = true` to refuse instead of warn; a
  test left out on purpose is declared with `--ignore=<file>`. A passing run
  warns on the diagnostics stream only; a non-`PASS` R2 claim also carries the
  text in `detail`. Indirect and relative imports, wrapped argv, filters and
  ingested lanes are out of scope. See the
  [consumer guide](docs/CONSUMERS.md#an-explicit-test-file-list-that-omits-tests-of-the-mutated-code-b525)
  and the
  [design rationale](docs/DESIGN-GUIDE.md#the-check-reads-the-commit-never-the-checkout-b525).
- **Native R2 can selectively replay verified kill witnesses after a fresh
  baseline.** `assay plan --reuse-from` previews candidate classifications;
  `assay run --reuse-from` always re-runs R0 first, then replays eligible prior
  kill witnesses against the current sequential pytest suite. Any uncertainty
  runs the candidate's full suite; a nonempty `PYTEST_ADDOPTS` disables witness
  replay because it can override configured addopts. A v12 through v15 verdict
  is a cold start under v20, a v16 through v19 verdict is refused as
  unsupported, and `assay verify` rejects all old versions. The v20
  hard cut is a MAJOR release (B245); Assay 12.0.0 carried the v18 hard cut
  (11.0.0 carried v17). See the
  [B106 design](docs/DESIGN-GUIDE.md#selective-reuse-replays-a-current-failure-witness-b106)
  and [worked consumer example](docs/CONSUMERS.md#reusing-killed-native-mutants-after-the-baseline-b106),
  plus the [v19-to-v20](docs/CONSUMERS.md#migration-notes-v19-to-v20) and
  [v18-to-v19 migration notes](docs/CONSUMERS.md#migration-notes-v18-to-v19).
- **Refusals name the usable cause and keep unrelated failures distinct.** A
  Git dubious-ownership refusal explains why `safe.directory` cannot be set in
  assay's replacement environment and points to the ownership fix. Unknown or
  stale `--rejudge` ids use `ERROR`/`BAD_LANE_CONFIG`; unreadable or corrupt
  state remains `ERROR`/`UNREADABLE_ARTIFACT`. See the
  [refusal design](docs/DESIGN-GUIDE.md#git-dubious-ownership-and-safe-directory-b081)
  and [consumer pitfall](docs/CONSUMERS.md#b081-ownership-remedy).
- **Native R2 records a candidate-local outcome validation error and continues.**
  The candidate is included in the final `crashed` bucket with
  `candidate_error.reason_code = "EXEC_FAILED"` and a bounded diagnostic
  message. This evidence survives `--resume`; judge identity `/15` re-executes
  pre-fix `/14` state. A normally exited leader with surviving descendants
  also stays `crashed`, with the completed command result retained as
  `underlying_outcome`. See the
  [process-tree and candidate-error design](docs/DESIGN-GUIDE.md#candidate-outcome-errors-and-process-tree-leaks-b251)
  and [v18-to-v19 consumer migration](docs/CONSUMERS.md#migration-notes-v18-to-v19).
- **Passthrough environment values stay out of verdict JSON (B142).** A
  resolved verdict retains each present variable's name and a fixed marker,
  with a SHA-256 fingerprint for comparing runs. Exact echoes are masked
  before tail truncation in command output, crash-resume records, failed probe
  diagnostics and Go helper refusals. Changed passthrough fingerprints also
  invalidate mutation resume state. This covers credentials such as a
  database DSN even when its name does not contain `PASSWORD`. See the
  [redaction rule](docs/DESIGN-GUIDE.md#redacting-passthrough-environment-values-b142)
  and [consumer example](docs/CONSUMERS.md#keep-passthrough-secrets-out-of-verdicts-b142).
- **Native R2 cannot count a cgroup-limited candidate as a kill (B145).**
  Assay reads the calling worker thread's `/proc/thread-self/cgroup` identity
  and `/proc/thread-self/status` capabilities, then records cgroup v2 PID and
  memory events at that cgroup and active visible ancestors. It checks the
  selected hierarchy mount ID and each opened control file against
  `/proc/self/mountinfo`, so a parent overmount cannot redirect a sample
  silently. Samples bracket each started full candidate command when both
  observations are available and comparable. If
  an early stop prevents a full command from starting, the candidate stays
  `budget_exceeded` and gets a shared zero-duration sample at sweep close;
  replacement materialization or a saved-witness replay may already have run,
  and that sample does not describe that earlier work. The shared WP1
  termination classifier uses observed candidate events alongside the command
  result: a PASS with an exited leader remains `survived`, while a PASS with a
  signaled leader is `crashed`; a non-PASS result with a failure-relevant event
  is `crashed`, even with a failed-call witness. Assay reads each ancestor's
  `.local` event files: a positive local pids or OOM delta with no candidate
  event counts conservatively as a limit hit for that candidate, including
  when its counter for that metric is unavailable throughout the window. A
  hierarchical-only ancestor delta can come from a sibling and does not count;
  `memory.events:max` remains telemetry at every level.
  A post-preflight sample loss or an unstable window omits that candidate's
  resource evidence, records `resource_observation.status = "unobserved"` with
  its reason in progress and resume state, prints one advisory line, and lets
  the campaign continue. An unobserved window gives no kill credit to a bare
  nonzero exit, including a shell-wrapped signal status such as 137: that
  candidate is `crashed`. A normal exit 1 with a current-run failed-call
  witness may be `killed` only when the resource window is unobserved; a PASS
  with an exited leader remains `survived`. Any observed positive failure
  event blocks `killed` credit. Only a completed replay with a positive delta
  falls back to the full command with a new resource window; replay errors
  propagate. Configured `pids.max` and `memory.max` value changes keep
  the window observed and appear as `resource_limit_changes` in the
  `candidate` progress event.
  Assay requires
  read-only cgroup mounts and verifies that the candidate cannot write
  `cgroup.procs` on its cgroup or ancestors; incomplete or writable cgroup
  controls refuse the run. If a private cgroup namespace hides ancestors,
  Assay may use the explicitly configured
  `ASSAY_RESOURCE_OBSERVER_SOCKET` endpoint, but only for that hidden-
  ancestor condition; all identity, ancestry, and attribution checks remain
  fail-closed. Assay's host launchers read the observer endpoint from
  `CGPROFILE_OBSERVER_SOCKET`, mount its directory read-only at the same path,
  and pass that identity path as `ASSAY_RESOURCE_OBSERVER_SOCKET`. Assay's six
  observer-enabled lanes declare it as required infrastructure, so an unset
  value is a named error. Run-Gate's environment reader and lane passthrough
  are WP-E3; the Netcup runner's export is WP-R1. Those caller integrations are
  separate work and are not added here. Launchers do not carry a socket path
  default. They never mount or stat the separate
  control endpoint; Run-Gate carries the control-GID preflight because it opens
  that endpoint for control requests. The observer directory must be `root:root`,
  and launchers read the observer GID from the socket inode. Use the installed
  host endpoint environment before running these gates. See the
  [endpoint rationale](docs/DESIGN-GUIDE.md#host-cgprofile-socket-endpoints)
  and [consumer setup](docs/CONSUMERS.md#native-r2-resource-limit-observation-b145).
  Assay's tester launchers require the host Docker GID as a numeric value:
  `ASSAY_GATE_HOST_DOCKER_GID` takes precedence over `MDT_HOST_DOCKER_GID`.
  Missing or malformed selected values refuse launch. They do not infer it
  from the Docker API socket, whose GID may belong to a proxy or relay.
  This does not observe per-process limits such as `RLIMIT_NPROC` or
  `RLIMIT_AS`. See the
  [design rationale](docs/DESIGN-GUIDE.md#native-r2-cgroup-resource-limit-events-b145)
  and [consumer requirements](docs/CONSUMERS.md#native-r2-resource-limit-observation-b145).
  These counters are an execution-validity guard, not a CPU or memory usage
  profile: R2 still measures whether tests detect code mutations. Assay checks
  ancestors because their limits can affect a container whose own limits say
  `max`. A positive `memory.events:max` is recorded as telemetry; reclaim can
  succeed without invalidating the result. For a non-clean candidate result,
  `pids.events:max` and OOM-related counters can classify it as infrastructure-
  affected; a clean PASS remains final. For
  each active controller, native R2 requires a local event file or a verified
  mount option that makes the regular event file local. Availability is
  capability-based: Assay probes the files and mount options instead of
  treating a kernel version as proof. If neither local interface is available,
  only R2 is unmeasured; R0/R1 remain and independent R3 can still run. Inspect
  this with `assay plan --json` or `assay lanes --json`. See the
  [consumer requirements](docs/CONSUMERS.md#native-r2-resource-limit-observation-b145).
  For a private cgroup namespace, the observer-only cgprofile socket
  must implement resource-observer contract 2, which reports the regular
  counters' scope and supplies effective local counters. Contract 1 is refused
  because it cannot distinguish sibling events from events enforced at a shared ancestor;
  use cgprofile 1.0.0 or later. See B155 in the
  [Assay backlog](nyxloom-trove/4-backlog.md), the
  [design rationale](docs/DESIGN-GUIDE.md#native-r2-cgroup-resource-limit-events-b145),
  and [consumer setup](docs/CONSUMERS.md#native-r2-resource-limit-observation-b145).
  Native R2 can execute up to the declared `judge.mutation.jobs_max` in
  parallel; `assay run --jobs N` selects a count from 1 through that cap, and
  the default is 1. If `jobs_max` is omitted, it stays absent in the loaded
  declaration and the run remains limited to one worker. Parallel execution
  requires a prepared workspace with `cheap_clone`. The coordinator samples
  every candidate window boundary and
  assigns a limit event to every overlapping window, so a failing candidate
  whose window overlaps a positive event is `crashed`; PASS remains
  `survived`. The bounded queue keeps candidate state and progress in index
  order, resume is independent of the selected worker count, and the WP7 retry
  tail remains serial. With `--jobs` above 1, candidates are dispatched by
  two-ended matching on predicted RSS and wall time (at most one high-RSS
  candidate at a time, longest first), and `--memory-budget-bytes` (or
  `ASSAY_R2_MEMORY_BUDGET_BYTES`) caps the summed predicted RSS of running
  candidates; results never depend on the order, and progress and state drain
  by `dispatch_position`
  ([consumer guide](docs/CONSUMERS.md#candidate-scheduling-and-the-admission-budget-b207)).
  Candidate-file pilots use `--pilot-jobs 1`; `--jobs` is
  refused with `--candidates-file`. The run progress
  header records `jobs` and `attribution` (`serial` or
  `overlap-conservative`), and each candidate event records `worker_index`.
  Verdict schema v20 records the campaign's maximum worker count as
  `judgment.r2.jobs` (and its `serial` or `overlap-conservative`
  attribution), with `judgment.r2.worker_counts` giving the candidates per
  worker count across resumed and executed records (B203). Each candidate also
  carries its cgprofile resource profile; see
  the [parallel-window rationale](docs/DESIGN-GUIDE.md#native-r2-parallel-candidate-windows)
  and [consumer setup](docs/CONSUMERS.md#native-r2-parallel-candidate-windows-pr1b),
  plus the [v19-to-v20](docs/CONSUMERS.md#migration-notes-v19-to-v20) and
  [v18-to-v19 migration notes](docs/CONSUMERS.md#migration-notes-v18-to-v19).
  After R0/R1, Assay checks the complete hierarchy before any native R2
  candidate starts. If its private cgroup view hides ancestors, it may use
  the explicitly configured observer-only socket; without a usable local view
  or observer, only the R2 claim is
  `NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE`. R0/R1 evidence is retained
  and independent R3 can still run. `assay plan --json` and `assay lanes --json`
  report current availability. See the
  [design](docs/DESIGN-GUIDE.md#native-r2-cgroup-observation-b148a-494)
  and [consumer guidance](docs/CONSUMERS.md#native-r2-cgroup-observation-b148a-494).
  If a sample is lost or the cgroup identity changes after the pre-candidate
  check, Assay records that candidate's limits as unobserved and classifies the
  candidate from its termination. Configured limit-value changes preserve the
  window and appear in `resource_limit_changes`. PASS with an exited leader
  remains `survived`; PASS with a signaled leader is `crashed`. An unobserved
  FAIL needs a current-run failed-call witness, while an observed positive
  failure event makes a non-PASS candidate
  `crashed` even with a witness. The v17 verdict omits its optional
  `resource_limit_evidence` when the window is unobserved; progress and resume
  state retain the reason. A positive event during a completed witness replay
  falls back to the full command with a new resource window; replay errors
  propagate.
  Run-Gate reports the pre-candidate
  `CGROUP_OBSERVATION_UNAVAILABLE` refusal as infrastructure `ERROR` when all
  other claims and evidence pass; it preserves any independent budget or
  product failure.
- **Assay's own Git children cannot launch detached automatic maintenance (B147).**
  Assay pins automatic maintenance and both detach settings off, independent
  of system or image configuration. See the
  [design rationale](docs/DESIGN-GUIDE.md#git-auto-maintenance-stays-disabled-at-the-boundary-b147)
  and
  [consumer guidance](docs/CONSUMERS.md#automatic-git-maintenance-in-assays-own-git-commands-b147).
- **Zero runtime dependencies.** assay imports nothing but the Python
  standard library. It consumes the *output* of tools like `coverage.py`; it
  never imports them. Adoption risk is close to zero — there is no
  dependency tree to audit.
- **One schema, not four divergent copies.** assay's whole reason for
  existing is that this changed-line-coverage logic had been independently
  reimplemented, and had independently diverged, in four different places
  across this estate before assay unified it. See
  [§2 of the design guide](docs/DESIGN-GUIDE.md#2-why-it-exists-four-copies-and-each-one-is-the-sole-holder-of-something)
  for the receipts.

**Compatibility, read before upgrading.** The verdict artifact is schema
`VERDICT_SCHEMA_VERSION = 17` and the lane file is `LANE_SCHEMA_VERSION = 2`.
The verdict is a hard cut: `assay verify` refuses every other verdict schema
(no dual-version verifier, no upgrade-in-place). Lane schema stays at v2;
the 8.0.0 release extended it with the explicit project-level
`[defaults].env_passthrough` option. Current v2 semantic constraints still
apply: native R2 lanes may declare `judge.mutation.jobs_max` (or its `jobs`
alias) as a positive ceiling. Omission stays absent in loaded and dumped
configuration and leaves the effective ceiling at the one-worker default.
`assay run --jobs N` defaults to 1 and cannot exceed the declared ceiling. A
lane may omit its own `env_passthrough` only when that project table is
present. A v2 assay
refuses a v1 `assay.toml`'s `[isolation]`-less R1+ lane while a v1-pinned
assay cannot parse a v2 file's `[isolation]` table at all. Repin the release
and bump `schema_version` **in the same commit** — see
[the consumer guide's ordered adoption step](docs/CONSUMERS.md#adopting-a-v2-capable-release)
for why the order matters and what breaks if you split it across two commits.
For the v20 verdict fields and the effect on old verdicts and resume, see
the [v19-to-v20 migration notes](docs/CONSUMERS.md#migration-notes-v19-to-v20),
the [v18-to-v19 migration notes](docs/CONSUMERS.md#migration-notes-v18-to-v19),
the [v17-to-v18 migration notes](docs/CONSUMERS.md#migration-notes-v17-to-v18),
the [v16-to-v17 migration notes](docs/CONSUMERS.md#migration-notes-v16-to-v17),
the [v15-to-v16 migration notes](docs/CONSUMERS.md#migration-notes-v15-to-v16)
and the earlier [v14-to-v15 migration notes](docs/CONSUMERS.md#migration-notes-v14-to-v15).
The previous cut has its own [v12-to-v13 migration notes](docs/CONSUMERS.md#migration-notes-v12-to-v13).
In v15, present `env_passthrough` values appear in `env_effective` as
`"<passthrough>"`; their full SHA-256 fingerprints are in
`env_effective_passthrough_sha256`. Fixed `env` values and infrastructure facts
remain recorded as before. Native-R2 judge identity hashes resolved
infrastructure values by default; per-fact opt-out uses
`{ source = "required-env:NAME", identity = false, reason = "..." }` with a
non-empty one-line reason. Linked-directory content is also hashed: changing
content makes resume miss, symlinks leaving a linked directory are not
followed, and tests writing into a linked directory make the next resume miss.
The content can also change during the digest scan: the resulting digest may
describe a state that never existed, including a prior state, so a stored kill
or survivor can be reused.
The digest is unkeyed and may be guessable for a
low-entropy value; it supports comparison, not secrecy or authentication.

## What assay is, and is not

**assay judges. It does not choose what to run, and it does not choose
where to run it.**

- A project's own `assay.toml` **lane** declares *what* exists: which rigor
  levels it claims, what command to run, what coverage/mutation/canary
  configuration backs that claim.
- A lane may also declare an optional top-level `environment_command`. When
  present, `assay run` executes that zero-exit probe in the *invoking*
  environment before repository or snapshot work and refuses with
  `ERROR`/`BAD_LANE_CONFIG` when it fails; the lane command itself still runs
  in the environment assay is given. This makes a wrong dependency closure
  loud instead of surfacing as an unrelated test import failure.
- An environment tool (in this estate, `ciu` or `run-gate`) decides
  *where* — which container, which host. The probe names a fact about that
  environment; it does not give assay container orchestration.
- assay decides *how to judge* the result of running that one declared
  command, against exactly the rigor the lane declares. It never invents a
  rigor level a lane didn't ask for, and it never silently claims a
  capability the adapter can't back up — see
  [§0, the one invariant](docs/DESIGN-GUIDE.md#0-the-one-invariant).

### Rigor levels, and what's registered where

Declaring `rigor = ["R0","R1"]` on a lane does not mean "R1, but stricter
than R0" — each level asks a **structurally different question** about the
same execution's evidence, and the verdict carries one independent claim per
declared level:

| Rigor | Question it answers | What it needs beyond the level below |
|---|---|---|
| **R0** | Did the declared command succeed? | Nothing — reads the wrapped `argv`'s exit code by default, or (B078) a **verified-complete test report** in a registered format (`vitest-json`, and `cargo-mutants-outcomes` for a Rust R2 lane) when the framework's own machinery can set a misleading exit code. No language adapter is resolved for R0 at all: it is the one fully language-agnostic layer, available for any command in any language, including ones assay has no adapter for. |
| **R1** | Of the code judged, how much did that execution's tests actually exercise? | A coverage profile the same command produced as a side effect (an extra flag, e.g. `-coverprofile=...` or `--cov-report=json`), plus a language-specific reader. Go additionally needs a real Go toolchain on the judging machine (a statement-position oracle — see below). |
| **R2** | If a bug were deliberately introduced into the judged code, would the suite fail? | A language-specific mutant generator (or, for JS, externally-ingested mutation evidence judged rather than produced; for Rust, only the ingested `cargo-mutants-outcomes` report), and re-running the suite once per candidate. |
| **R3** | Does behavior hold across an independently-mutated scratch copy (canary/parity)? | Two independently-owned scratch copies of the repository; the consumer's own worktree is never touched. |

R1 has two independent axes, and support differs per axis:

**Scope — which lines get judged.** The default, `judge.mode =
"changed_lines"`, judges `base..HEAD`'s diff. `judge.mode = "whole_target"`
(B005) instead judges a **declared file list**, independent of any diff — so
a lane can assert "this module stays fully covered regardless of what the
diff touches," which a changed-line floor cannot express (a docstring-only
edit changes zero executable lines). Both modes produce the identical
structured `coverage` claim and both honor `fail_under`; `whole_target` is
registered and generically implemented for every R1 language, though its own
qualification-by-real-consumer to date is Python-specific (`CONSUMERS.md`'s
`redirect_chain` example).

**Line vs. branch coverage.** Branch capability is derived from the coverage
*artifact's format*, never hardcoded per language
(`assay.coverage.derive_branch_capability`) — a format that can express
branch arcs (`coverage-py-json`, Istanbul, Cobertura, LCOV) reports real
`branches_covered`/`branches_total`; `go-cover` cannot, structurally, because
`go test -coverprofile`'s own file format carries no branch information for
any consumer to parse (the parser hardcodes `branches=None` unconditionally).
This is **not an assay gap** — it is upstream, in the Go toolchain itself:
`go tool cover`'s own modes are `set`/`count`/`atomic`, all statement-level;
there is no branch mode to read from in the first place. Where branches
*are* reportable, `fail_under` is not line-only: it is a single **pooled**
percentage over line and branch counts together
(`100 * (covered + branches_covered) / (executable + branches_total)`), with
a distinct `UNCOVERED_BRANCHES` reason code (vs. `UNCOVERED_LINES`) when a
floor is missed purely on branches — so "enforce line *and* branch coverage
on this module" is `mode = "whole_target"` + `require_branch = true` +
`fail_under`, already shipped, not a gap to design around.

#### The matrix

| Language | R0 | R1 — line coverage | R1 — branch coverage | R2 — mutation | R3 — canary/parity |
|---|---|---|---|---|---|
| *(any)* | ✅ language-agnostic | — | — | — | — |
| **Python** | ✅ | ✅ registered, both scope modes | ✅ **available** — real `coverage.py` branch arcs | ✅ registered, native; Assay owns candidate generation, execution, resumable state, survivor rejudge, one serial tail retry for current-run `crashed`, per-candidate `budget_exceeded` and `hung` results, progress and candidate-local resource-event checks | ✅ registered |
| **JavaScript/TypeScript** | ✅ | ✅ registered, both scope modes | ✅ **available** — real Istanbul/nyc branch arcs (declare `producer = "istanbul"`; `@vitest/coverage-v8`/`c8` report ranges, not per-arm arcs, and stay `"unavailable"` without it) | ✅ registered, **ingested path only** — an external producer such as Stryker owns candidate execution/retry; Assay scores the completed report, with no Assay candidate-state resume/rejudge or per-candidate resource-event checks | ✅ **registered and locally exercised** — R3 runs import-break and uncovered-line canaries (B087); import-break requires a matching execution receipt, so lanes that lint or type-check before tests should use uncovered-line; a pre-test static failure is inconclusive. See the [receipt rationale](docs/DESIGN-GUIDE.md#r3-import-break-receipt-attribution) and [host-load verdict rules](docs/DESIGN-GUIDE.md#host-load-and-verdicts). Both dstdns canaries were qualified under Assay 9.0.0/schema v15, with retained verdicts and verifier transcripts for that release |
| **Go** | ✅ | ✅ registered, both scope modes — needs a real `go` toolchain on the judge (`external_tools = ("go",)`); statement positions are re-derived from source, never trusted from the profile alone (A-217) | ❌ **structurally impossible** — `go-cover`'s own format has no branch concept; no engineering investment inside assay changes this without Go's own coverage instrumentation gaining one | ❌ **not implemented** — `generate_mutation_sites` is unconditionally `UNSUPPORTED`; other Go-ecosystem tools (e.g. `go-mutesting`) prove this is possible in principle, assay just hasn't built it | ❌ not registered |
| **SQL/DDL** | ✅ | ❌ **not registered** — SQL's only rigor entry is R2 | — (moot) | ✅ registered, native; uses the same Assay candidate state, resume/rejudge, one serial tail retry for current-run `crashed`, per-candidate `budget_exceeded` results, `progress` records and resource-event path as Python. **`hung` is unreachable here, and `tests_completed` is `null`**: liveness (the idle rule, the CPU-without-progress bound and the per-test bound) is injected only for a Python/pytest lane, so the per-candidate budget always binds — see [what each runtime actually watches](#mutation-runtime-matrix) | ❌ not registered |
| **Rust** | ✅ | ✅ **registered at R1** (R2 only by ingesting a cargo-mutants report, see the R2 column) — changed-line LCOV judgment; the lane must run Cargo in `tester-unified-rust` or an equivalent pinned environment; if it is declared `kind = "assay"`, Run-Gate source-installs assay there and the environment must ALSO carry `pip`, which that image ships none of (B549). Declaring it `kind = "command"` and running the judge from the worktree's own `assay/src` needs no install and no `pip`, which is what hostobs does | ❌ **unavailable on stable Rust** — marker-only `BRF:0` / `BRH:0` records normalize to `branches = None`; `require_branch = true` refuses `NO_MEASUREMENT/BRANCH_UNAVAILABLE` | ✅ **by ingestion only** — format `cargo-mutants-outcomes` (`outcomes.json` plus `diff/*.diff`, cargo-mutants 27.x, run with `--test-tool nextest`; changed-lines through the `{assay.changed_diff}` argv placeholder); no assay-native mutator. Assay's side is implemented (B245 U0-U5c), and the registered `rust-r2-qualification` real-toolchain lane passed 12/12 cases (B245 U7). Hostobs has a hand-run consumer lane, but no consumer release gate has adopted Rust R2, so it remains a known issue, not a per-release waiver; see [CONSUMERS](docs/CONSUMERS.md#rust-r2-lanes-cargo-mutants) | ❌ **not registered** — the design target has one test-break/import-break canary per lane; uncovered-line remains a separate T3 probe |

The closed rigor ladder, per-level configuration, and language reachability are
defined by **SPEC RIG-010**, **SPEC RIG-020** and **SPEC RIG-040**. This table is
a consumer-oriented summary; the generated runtime matrix below remains the
source for language-specific watch behavior, whose normative contracts are in
**SPEC LIV-010**, **SPEC LIV-020**, **SPEC LIV-040**, **SPEC LIV-050**,
**SPEC LIV-070**, **SPEC LIV-100**, **SPEC LIV-130**, **SPEC LIV-145** and
**SPEC LIV-150**.

<!-- assay-mutation-runtime-matrix:begin -->

<a id="mutation-runtime-matrix"></a>

#### What each runtime actually watches (generated, P4)

| Language | R2 path | Progress signal | Idle hang | CPU-without-progress | Per-test CPU bound | Timeout classification | Resume / store / carry-over | Shard | Cancel | Not supported |
|---|---|---|---|---|---|---|---|---|---|---|
| Python (pytest) | native, registered at R1/R2/R3 | pytest plugin events (`session_start`, `test_start`, per-phase `test`/`phase`, `test_finish`, `session_finish`) plus stdout/stderr file growth, only when the lane argv invokes pytest | provided: pressure-adjusted idle window over a complete resource trace | provided: process-tree CPU seconds since the last COMPLETED plugin event, bound max(3x baseline wall seconds, baseline wall seconds + 60s); a parallel suite whose baseline tree CPU exceeds wall can stop a healthy candidate as `hung` | provided: process-tree CPU max(10x that nodeid's baseline setup+call+teardown seconds, 60s); background workers, tests that fan out far beyond 10x, or random-order fixture-cost shifts can stop a healthy candidate as `hung`; skipped under xdist or with more than one test in flight | wall-budget expiry is `budget_exceeded`; any progress bound is `hung`, never `killed`. Armed watch: the wall budget is advisory (one WARN, no stop). Unarmed watch: it binds as declared | provided: candidate state records, `--resume`, `--rejudge`/`--rejudge-outcome`, `--carry-over`/`--carry-forward` and shard stores | provided: `--shard INDEX/COUNT` partitions the candidate set and `judgment.r2.shard_index/count` records it | provided: SIGTERM/SIGINT/SIGHUP stop dispatching, kill the live candidate process group and window hosts, and write an incomplete verdict | a Python lane whose argv does not invoke pytest keeps a binding per-candidate budget and has no hang detection at all |
| JavaScript/TypeScript | ingested only (`format = "mutation-report-json"`) | none from assay: the lane's own command runs the external producer and assay only reads its finished report | not provided | not provided | not provided by assay; the external producer's own per-mutant timeout (`timeoutMS`, or `timeoutFactor` applied to the measured baseline) is the only per-test bound, and assay never sets it | the report's `Timeout` status is `budget_exceeded`, never `killed`; assay applies no bound of its own | not provided: assay keeps no candidate state for an ingested report. The `--carry-over` family is refused by name; `--resume` and `--rejudge` are accepted, take the usual state-directory lock, and read or write no candidate record | accepted but partitions nothing: there is no assay candidate inventory, and no shard index reaches the verdict | lane level only: a signal kills the lane command's process group and writes an incomplete verdict; there is no assay candidate to stop | assay-native mutation, candidate watch, resume/rejudge, per-candidate cgroup evidence |
| SQL/DDL | native, registered at R2 only | none: liveness is injected only for a Python/pytest lane, so no plugin events and no candidate progress | not provided | not provided | not provided, and no external tool setting exists to borrow: the SQL lane's own command applies each mutant, bounded only by the per-candidate budget | wall-budget expiry is `budget_exceeded`. `hung` is unreachable: no bound can produce it, so the per-candidate budget always binds | provided: the same native candidate state, `--resume`, `--rejudge` and carry-over flags as Python | provided: the same `--shard` partition and verdict fields as Python | provided: the same dispatch-loop stop, process-group kill and incomplete verdict as Python | any progress or hang watch, so a CPU-spinning DDL candidate is ended only by its wall budget; also no R1 and no R3 |
| Rust | ingested only (`format = "cargo-mutants-outcomes"`) | none from assay: cargo-mutants runs the campaign and assay reads its report | not provided | not provided | not provided by assay; cargo-mutants' own `--timeout` or `--timeout-multiplier` with `--minimum-test-timeout` is the per-mutant bound (the lane argv sets it), and nextest's `slow-timeout` only warns. Assay sets neither | cargo-mutants' `Timeout` outcome is `budget_exceeded`, never `killed` | not provided: cargo-mutants owns its candidates and retries and assay keeps no candidate state. The `--carry-over` family is refused by name; `--resume` and `--rejudge` are accepted, take the usual state-directory lock, and read or write no candidate record | accepted but partitions nothing: there is no assay candidate inventory | lane level only: a signal kills cargo-mutants' process group and writes an incomplete verdict; there is no assay candidate to stop | assay-native mutation, candidate watch, resume/rejudge, R3 |
| Go | not registered: R1 only, and `generate_mutation_sites` is `UNSUPPORTED` | not applicable: assay runs no Go mutation campaign | not provided | not provided | not provided: `go test -timeout` would be the per-test timeout of a consumer's own Go mutation carrier, and assay does not set it because assay has no Go R2 to apply it to | not applicable: there is no R2 result to classify | not applicable: there is no assay R2 campaign | accepted but partitions nothing: the spec is validated, but this lane has no R2 candidate inventory and no shard reaches the verdict | not applicable to R2; an R0/R1 Go lane's command is stopped by the same signal handler that stops every lane's command | R2 in every form (native and ingested), R3, and every campaign feature in this table |

Only a Python/pytest lane has a progress watch, so `hung` is the only bucket a candidate watch can produce and it is reachable on exactly one row. For an ingested Rust R2 lane, assay's candidate watch, candidate store, resume and shards do not apply: cargo-mutants owns the candidates and their retries, and `--timeout-multiplier`/`--minimum-test-timeout` (with nextest) supply every hang bound in that campaign.

<!-- assay-mutation-runtime-matrix:end -->

#### Cross-cutting capabilities beyond language adapters

| Capability | Current support | Limit |
|---|---|---|
| Native R2 resource-event attribution and serial tail retry | Assay checks candidate counters and each visible ancestor's own local counters. A positive ancestor-local pids or OOM event counts conservatively for the candidate when the corresponding candidate counter is zero or unavailable throughout the stable window; `memory.events:max` remains telemetry. When a private cgroup namespace hides ancestors, Run-Gate can opt an ephemeral native R2 lane into cgprofile's read-only observer contract 2. | If required observation is unavailable before candidate execution, R2 is `NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE`. After preflight, a lost or identity-changed candidate window is recorded as unobserved telemetry and the campaign continues. Configured limit-value changes preserve the window. Each `candidate` progress event includes `resource_limit_changes` (empty when unchanged). PASS with an exited leader remains `survived`; a PASS with a signaled leader is `crashed`. An unobserved FAIL needs a current-run failed-call witness to count as `killed`, while any observed positive failure event makes a non-PASS candidate `crashed`, even with a witness. Only a completed witness replay with a positive event falls back to the full command; a replay error propagates. A new Assay build re-executes resumed campaign state because the Assay version is part of the judge identity. After the sweep, each current-invocation `crashed`, per-candidate `budget_exceeded` or `hung` result gets one serial retry while campaign time remains. A campaign-deadline mask closes the retry phase. Matching cached `crashed` records are reused on `--resume`; pass `--resume --rejudge-outcome crashed` to re-execute them explicitly. See the [retry rationale](docs/DESIGN-GUIDE.md#serial-tail-retries-for-native-r2-b179) and [consumer guidance](docs/CONSUMERS.md#retry-unresolved-native-r2-candidates-at-sweep-end-b179). R0/R1 evidence remains valid. The observer does not expose the daemon control socket. |
| Per-test liveness and process measurements | Native R2 only, when the declared command activates a supported liveness monitor. Pytest test events and `tests_completed` are command-shape-specific; otherwise candidate progress remains available but those fields can be `null`. Candidate progress carries `profile`, the candidate's cgprofile resource profile (a `NO_MEASUREMENT` with a reason code when the observer is unavailable); Assay no longer samples resources itself (assay 12). | These are execution features, not language-wide guarantees; see [resource measurement details](docs/DESIGN-GUIDE.md#per-candidate-resource-phase-and-startup-evidence-b111-ap-6), the [campaign lifecycle comparison](docs/DESIGN-GUIDE.md#native-and-ingested-r2-campaign-features) and [consumer guidance](docs/CONSUMERS.md#r2-for-javascript-by-ingesting-strykers-report-b046). |
| Bounded native R2 pilots | B118 provides a plan-bound candidate selector and report checks. | A bounded pilot measures a selected subset; it does not qualify the full lane. |
| Analysis-package R2 | B131 has a dedicated whole-target lane and bounded pilot path. | The analysis package is not qualified for a full R2 campaign until the full plan is completed and reviewed. |
| Campaign closeout | `assay analyze campaign` implements the phase-1 analysis of plan, progress, verdict, and supplied coverage inputs. | B108 remains open: phase-1 acceptance and documentation have residuals, and phase 2—Run-Gate's automatic post-lane closeout and SPEC wiring—is not implemented. |

For the rationale and pasteable lane configuration, see the
[resource-observation design](docs/DESIGN-GUIDE.md#native-r2-cgroup-resource-limit-events-b145)
and [consumer setup](docs/CONSUMERS.md#native-r2-resource-limit-observation-b145).

The matrix describes language capability, not a qualification claim for every
package. B131 declares a separate whole-target `analysis-r2` lane, but its
registered gate currently runs only the bounded non-qualifying pilot. The
analysis package is not yet qualified over its full R2 plan.

Native campaign lifecycle follows the R2 producer, not the source language:
Python and SQL currently use Assay's native runner and share resume/rejudge,
candidate progress, and cgroup event checks. JavaScript/TypeScript R2 ingests
an external report, so the producer owns its execution and retry state. Assay's
cgroup event checks decide whether native mutation results are valid; they are
not a resource-use profile. `cgprofile` provides the separate lane profile.

Three genuinely different states, worth keeping distinct:

- **Structurally impossible** — the input data does not exist upstream of
  assay (Go branch coverage). No engineering investment inside assay fixes
  this.
- **Not implemented** — nothing prevents it; nobody has built it yet (Go
  mutation testing, SQL line coverage, Go/SQL canary).
  - **Implemented but unregistered** — code may exist without being
  callable through the CLI until it is wired and proven. JavaScript R3
  used to be this state; B087 registers it and adds local real-Vitest
  oracles. Both dstdns canaries were qualified under Assay 9.0.0/schema v15;
  their retained verdicts and verifier transcripts document that release. The
  [report](nyxloom-trove/reports/B087-js-r3-qualification.md) records the
  canary scope and evidence.

Source for every claim above: `src/assay/cli.py`'s `_built_in_registry()`
(the single authority for what's registered — its own docstring notes this
exact table has gone stale in restatement more than once, most recently a
"JavaScript at R1 only" sentence this README itself carried until corrected
here), `src/assay/registry.py`, `src/assay/coverage.py::derive_branch_capability`,
`src/assay/evaluate.py`'s `fail_under` arithmetic, and the five
`coverage_parsers/*.py` modules directly — not restated from an earlier doc
pass.

#### "Why is there always a budget?" — R0/R1's numeric timeout is deliberate, not unfinished

A lane declares `budget` (e.g. `"10m"`); the wrapped command is killed if it
runs longer. Two things are easy to conflate here, and the backlog
(`nyxloom-trove/4-backlog.md` B064/B065/B067) already worked through both in
depth:

**Observability exists.** `--progress`/`--progress-heartbeat SECONDS`
(default 60, B064, shipped) makes an R0/R1 lane write a closed-vocabulary
phase stream — `run` header, `snapshot_materialized`, `command_started`, a
time-based heartbeat tick, `command_finished`, `coverage_parsed`,
`verdict_written` — each event carrying `emitted_at`/`elapsed_s` (B065,
shipped), so a caller with only the progress file can compute rate, ETA and
last-event age without the verdict. A lane that looks hung for nine minutes
is legible with these flags on; it is not legible with them off, which is
the mistake to check for before concluding assay itself is silent.

For R3, the same closed vocabulary includes `canary_attempt` records for the
control and transformed halves. Both are explicitly unwatched; the configured
`budget_per_attempt` and lane budget remain binding. The normal run summary
discloses those bounds even when no progress file is requested. Progress
readers must recognize the producer's vocabulary: an older reader can reject
the entire stream when it encounters a new event.

**The numeric bound stays mandatory for R0/R1 anyway, and that is a ruling
(A-447), not an oversight.** `budget = "unbounded"` is legal — but *only*
when every unit of the lane's work carries its own bound: R2 requires
`budget_per_candidate`, R3 requires `budget_per_attempt`. An R0/R1 lane is
**one command**; its only unit of work *is* the whole command, so there is
no smaller bound to fall back on, and `unbounded` is refused there by name.
Removing the top-level timeout for a single opaque subprocess would mean
launching it with `timeout=None` — genuinely unbounded, no backstop at all
if it hangs forever. The heartbeat is a *liveness signal a caller can act
on*; it is deliberately not treated as license to disable assay's own
last-resort kill switch — "stall detection stays with the caller"
(run-gate's own `stall_timeout`/`LogStreamWatch`, RG-36/RG-41), which can
choose to extend a wait based on the heartbeat still ticking, in front of
assay's unconditional numeric backstop, not instead of it.

**An admitted native R2 lane's unbounded baseline is caller-watched too
(A-457).** Its baseline command receives `timeout=None`; Assay does not
derive a baseline limit from the per-mutant bound: the baseline is first and
can pay cold-cache, fixture-setup, and first-run compilation costs that later
mutant invocations do not. With `--progress`, the
`command_running` heartbeat lets the caller's stall watch observe that
command. See the [design rationale](docs/DESIGN-GUIDE.md#an-unbounded-r2-baseline-remains-caller-watched-a-457)
and [worked consumer guidance](docs/CONSUMERS.md#budget--unbounded-the-recommended-shape-for-a-long-mutation-lane-b067)
for the ruling and invocation.

**What the heartbeat does *not* give you: true percentage/ETA of the
runner's own internal progress.** `command_finished` can legitimately be the
longest phase by a wide margin — a multi-minute test suite is one opaque
subprocess call from assay's point of view — and a time-based heartbeat only
proves elapsed seconds are ticking, not how much of *that* suite is left.
Getting "47 of 213 tests done" requires reading the runner's own live output
stream (`pytest -v`'s per-test lines, `go test -json`'s one-event-per-test
stream) — real, per-language, per-tool parsing, and a different design
surface than the phase heartbeat (declaring a producer format, never
sniffing one, per this project's own A-007 principle). That is filed and
scoped as **B073**, deliberately deferred — no consumer had asked for
per-test granularity when it was filed; use `--progress` for liveness today,
and see B073 if per-test detail becomes worth the design cost.

**B091 has since delivered a SCOPED instance of exactly this**, for one case
only: a native R2 python/pytest mutation lane. When `judge.mutation.liveness`
is active (the default, `"auto"`, whenever the lane's own argv invokes
pytest), assay materializes a small pytest plugin in an ephemeral directory
outside the live checkout that emits one `test`
event per test to a side file; the progress stream forwards the BASELINE's
own per-test events verbatim, and each `candidate` record carries its own
`tests_completed` count. This is the mechanism that also makes a hung mutant
candidate (a leaked non-daemon thread idling at interpreter shutdown)
detectable and killable as its own `hung` outcome bucket, rather than
silently consuming a whole `budget_per_candidate` window — see
`docs/CONSUMERS.md`'s "Liveness for a native R2 python/pytest lane" section.
An early xdist worker finish does not expire a candidate still emitting
events or output: the post-finish grace requires 30 s without either.
See the [design rationale](docs/DESIGN-GUIDE.md#liveness-session-finish-grace)
and the consumer section's xdist identity rules. The candidate process group
is cleaned up even when its leader exits first, and Linux child-subreaper
cleanup catches descendants that call `setsid()` or double-fork. A candidate
that otherwise completes with leftover descendants is recorded as `crashed`
after Assay cleans and reaps them; it cannot count as killed or survived, and
the campaign can continue. The v17 process-tree evidence records the leader's
signal and each outliving descendant's pid, ppid, and comm (or explicitly
omits the latter pair when procfs no longer has that pid). If the suite finished
before cleanup found the leak, `underlying_outcome` retains its return code and
any complete result-report summary while the candidate stays `crashed`.
Timeout and `hung` classifications remain intact when cleanup succeeds. A
baseline leak or any cleanup failure refuses the lane. The host-varying cleanup
duration is not verdict evidence. Native R2 verdicts retain process-tree
evidence for each attempt.
The independent B110 and B131 pilot checkers validate that evidence in every
candidate state record before accepting a completed disposition.
`assay verify` also rejects impossible evidence where more descendants were
signalled than were observed outliving the leader. Every
materialized-plugin record carries its positive producer `pid` and, when
present, the descriptive `PYTEST_XDIST_WORKER` value. Stamped xdist test
records are read
from the process owning the first `session_start`, so controller/worker
duplicates do not inflate `tests_completed`; baseline gaps are computed on
each pid timeline and the largest per-process gap is used. The monitor's own
candidate pid is the only stamped `session_finish` that arms the finish grace.
Old, malformed, or mixed records retain the merged legacy interpretation, and
the worker label is never used as identity.

Native R2 temporarily changes Linux's process-wide child-subreaper state. It
refuses to start when the Assay process already has child processes. An
embedding caller must also prevent unrelated threads from spawning children
during a candidate window; use the normal isolated CLI path when that cannot
be guaranteed. The CLI resets an inherited ignored `SIGCHLD` disposition before
spawning commands; the native window also checks the kernel's `SigIgn` mask and
refuses if child exit statuses cannot be reaped reliably. Linux `execve` resets
caught signal handlers and their flags, so the supported fresh CLI process
cannot inherit `SA_NOCLDWAIT`. In-process embedders must not ignore `SIGCHLD`,
enable `SA_NOCLDWAIT`, or reap children with `waitpid(-1)` during a native R2
window. If cleanup cannot prove the child set empty, Assay keeps subreaper mode
enabled and refuses later native R2 windows in that process. See the
[process-tree boundary](docs/DESIGN-GUIDE.md#native-r2-process-tree-isolation-is-process-wide).

RG-55/B107 also makes the `hung` decision resource-aware: it records
time-aligned process-tree CPU, host/cgroup PSI, and cgroup-throttle evidence.
Because aggregate pressure cannot be converted into this candidate's lost
runtime, any pressure delta or unavailable/reset counter pauses the liveness
clock; an unknown/reset observation also restarts the idle evidence window.
Pressure is never prorated into a verdict. Where the progress watch is not
armed (see the P4 migration note), a configured candidate budget that expires
before a complete clean idle window remains an incomplete
`budget_exceeded` result, not `killed`, `survived`, or `hung`. See the
[design rationale](docs/DESIGN-GUIDE.md#liveness-pressure-and-resource-evidence-b107)
and [consumer guidance](docs/CONSUMERS.md#resource-aware-hung-classification-b107).
Both hang paths require process-tree CPU to stay below the quiet threshold
over a complete trailing window; after `session_finish`, that CPU-quiet window
is required in addition to 30 seconds without event or output growth.
If a busy descendant exits and lowers the live tree's CPU total, the CPU
window restarts; the lower total is not evidence that the tree was quiet.
On resume, cached `hung` evidence must also account for the full idle span
without an intervening event or output increase.
Where the progress watch is not armed (see the P4 migration note), continued
CPU work reaches the configured budget instead of being mislabeled `hung`.
**B073 itself is not resolved**: this is per-test data for one runner
(pytest) on one rigor tier (R2 candidates + the R1/R0 baseline), driven by a
plugin assay itself materializes — not the general, per-language,
per-tool live-output-parsing capability B073 describes for every lane.

### What assay is not (yet)

The verdict schema reserves a `go:*` operator vocabulary and
`external_tools`/`helpers` machinery for a Go adapter. **`judge.language =
"go"` now resolves at R1 — see the Go section below for what that does and
does not get you.** R2 and R3 are still refused
`ERROR`/`BAD_LANE_CONFIG`; the schema surface exists so a later package does
not need a compatibility bump to fill them in. Go support was blocked, for
several packages, on a real and proven design problem: `go test
-coverprofile` cannot express which physical line a statement starts on —
only a block's byte extent plus a bare statement *count* — and two different
gofmt-clean source files can produce byte-identical coverage profiles while
having different statement lines. That's not a rough edge, it's an
unconditional impossibility proof against the naive approach, found and
documented before any Go code shipped. See decisions A-172, A-217, A-218 in
[`nyxloom-trove/decisions.md`](nyxloom-trove/decisions.md) for the full
finding and the ruling (build a real statement-position oracle, not a
line-range heuristic).

**What has landed against that ruling**: the oracle itself ships in the
wheel (`assay/helpers/go/stmtpos/`, adapted from `cmd/cover`'s own
instrumenter and proven against every frozen witness, including the
byte-identical-profile pair); the Go parser keeps each record's whole block
extent instead of expanding it into lines; a new `statement_blocks` adapter
hook supplies source-derived statement positions; and the evaluator now
**refuses** a Go profile that has not been through that correction, rather
than judging block extents as statement truth. The Go adapter accordingly
declares `external_tools = ("go",)`.

If you see `go:` anywhere in the schema or vocabulary and are wondering
whether you can use it today: **at R1, yes — and read the toolchain sentence
before planning around it.** The Go adapter is now in the built-in registry
at `{"R1"}` (decision A-394), which was deliberately the *last* step of the
work above rather than the first: registering it any earlier would have made
a Go lane runnable while the parser still reported block extents as statement
truth, which is the wrong verdict the impossibility proof exists to prevent,
reachable by a consumer who did nothing wrong.

**Qualified on a real project, not only on fixtures.** The Go path was run end
to end against `shared-ramdisk-depot-manager` at a real commit range, through
the shipped zipapp, inside the Go gate image, and compared line by line with
that project's own diff-coverage gate on the byte-identical profile: 418
executable changed lines against its 684, agreeing on all 24 statements that
are genuinely uncovered, with every one of the 266 extra lines it counts shown
to begin no statement. The worked lane is
[CONSUMERS.md point 8](docs/CONSUMERS.md); the qualification also found a real
defect in assay itself (B061), which is what a qualification is for.

**A Go lane requires a real Go toolchain on PATH.** The standard vbpub
`tester-unified` image supplies it; a custom judging image must include one.
The statement-position
oracle is a Go program — A-217 rules that a Python re-implementation of
`cmd/cover`'s segmentation is not an acceptable substitute — so on a machine
without `go`, an R1 Go lane is refused `NO_MEASUREMENT`/`MISSING_EXTERNAL_TOOL`
*before the lane's command runs*, rather than guessing or running a suite it
could not judge. That refusal is what makes the registration safe everywhere
rather than only where a toolchain happens to exist: a Go lane is either
judged against real statement positions or cleanly refused, and there is no
third state in which it is quietly wrong.

**Generated Go sources carrying `//line` directives are not judged, and that
is a per-FILE rule.** A `//line file:line` directive makes the toolchain
report positions as if they came from another file, and `go test
-coverprofile` records those remapped numbers — Go's own `TestLineDup`
fixture is 24 lines long and its profile names lines 100-105. `git diff`
names physical lines, so the two cannot be joined by anyone. Assay reads such
a profile without complaint and simply IGNORES a remapped file that has no
changed line in the judged set; a remapped file that IS judged refuses
`ERROR`/`BAD_LANE_CONFIG`, naming the file and the remedy (keep generated
sources out of `judge.source_roots`). What it will not do is measure the
virtual line numbers, match nothing, and report a clean percentage over
nothing measured. See [CONSUMERS.md point 5](docs/CONSUMERS.md).

**R2 and R3 remain unregistered for Go.** `generate_mutation_sites` is
unconditionally `UNSUPPORTED`, and declaring a rigor level a lane can't
actually back up is exactly the failure this project exists to prevent.

**Getting assay into a Go gate image costs nothing extra**, and this is what
stdlib-only (A-005) buys: any image with `python3` at or above assay's
`>=3.11` floor works; a `golang:1.25` image was measured carrying
`/usr/bin/python3` 3.13.5. It has no pip, so
the shipped **zipapp** is the install path — copy the `.pyz` in, check its
`.sha256`, run it with the interpreter that is there. The Go oracle rides
inside that archive and is staged out to a real directory when it runs, so
there is nothing to unpack.

**Your module path is read from your own `go.mod`, never declared.** A Go
cover profile keys records by import path while `git diff` uses repo-relative
paths; assay bridges them by reading the `module` directive out of the
nearest `go.mod` at or above your project root, because that is where the
fact lives (A-404 — `covergate`'s own `-module srdm` flag is the
anti-pattern this avoids). The practical rule: **one Go module per lane, and
`assay.toml` sits at that module's root.** A project root above several
modules, or in none, refuses and says which — it never picks one silently.
[CONSUMERS.md's Go
section](docs/CONSUMERS.md#go-lanes-what-exists-today-and-what-a-go-lane-will-require)
point 6 has the detail; `go.work` is not supported.

A shallow or grafted **source checkout** is refused as `ERROR`/`GIT_FAILED`;
run `git fetch --unshallow` before judging it. This is independent of the
deliberately shallow private seed described above: use
`snapshot_history = "full"` when the lane's own command walks ancestry.

`isolation.verify_clone = "tiered"` (default) or `"full"` selects how much of
the clone proof runs per candidate on a copy-on-write workspace; the sealed
template's index is always refreshed once so `git status` stops hashing the
whole worktree per candidate. See
[CONSUMERS.md](docs/CONSUMERS.md) (B219/B220/B222) for the semantics.
`isolation.materialize = "tmpfs-worker"` (B223) keeps one restored-in-place
tree per mutation worker on a memory-backed directory (`isolation.tmpfs_root`,
default `/dev/shm`, bounded by `isolation.tmpfs_max_mib`) and falls back to the
clone path when that directory is unavailable; the container must provide the
tmpfs (see CONSUMERS.md).

Why the oracle is a subprocess rather than a Python rule:
[DESIGN-GUIDE §11, "Go statement positions"](docs/DESIGN-GUIDE.md#go-statement-positions-come-from-the-source-never-from-the-profile-a-217a-239a-397).
**`sql:*` is different — see below.**

### JavaScript/TypeScript coverage, mutation ingestion and canaries

`judge.language = "javascript"` resolves at **R1, R2 by ingestion, and R3**.
R1 measures changed-line coverage over `.js`, `.jsx`, `.ts` and `.tsx`; R2
judges a Stryker report produced by the lane's own command (B046); R3
checks import-break and uncovered-line canaries (B087). Import-break expects a
clean `COMMAND_FAILED` plus a matching execution receipt; uncovered-line checks
R1's `UNCOVERED_LINES`. A lane that type-checks or lints before tests should
use `uncovered-line` when it declares R1. See the
[receipt rationale](docs/DESIGN-GUIDE.md#r3-import-break-receipt-attribution).
Assay does not generate native JavaScript mutants. One language name covers all
four:
TypeScript is JavaScript's own superset, JSX/TSX are syntax extensions of the
two, and every coverage tool in the ecosystem measures them into one
undifferentiated artifact, so splitting them would force a lane touching one
`.ts` and one `.tsx` file to declare two languages for one measurement.

Declare `format = "coverage-istanbul-json"`, point `artifact` at istanbul's
own `coverage-final.json`, and declare `producer = "istanbul"` — that third
key is **required** for this format, because several toolchains write it and
they disagree about what parts of it mean, so there is no value assay could
imply that is correct in every context. `producer` is recorded in the verdict
as `judgment.r1.coverage_producer`; declaring `istanbul` is also what makes
`require_branch = true` legal on a JavaScript lane. The vocabulary, the three
producers assay refuses **by name**, and the one-line migration are in
[`docs/CONSUMERS.md`](docs/CONSUMERS.md#declaring-the-coverage-producer-b045).

Defaulted parameters with an arc on their signature line are included: a
statement-less node line is classified from its function's call count, and
its default branch is counted even when the default was never used. If all
arms start on other lines, the node line stays unclassified. See the
[classification rationale](docs/DESIGN-GUIDE.md#default-argument-signature-lines-b080-a-456)
and the [JavaScript consumer examples](docs/CONSUMERS.md#javascripttypescript-lanes-r1-r2-by-ingestion-and-r3-canary).

The `coverage-final.json` document is emitted natively by nyc/istanbul and by
Jest (`--coverageReporters=json`), and by Vitest through either coverage
provider:

```jsonc
// vite.config.ts / vitest.config.ts -- import `defineConfig` from
// 'vitest/config', NOT from 'vite': only vitest/config's defineConfig
// accepts a `test:` block; vite's own rejects it at the type level.
test: {
  coverage: {
    provider: 'istanbul',      // REQUIRED for a judged lane — see below
    reporter: ['json'],        // 'json' IS coverage-final.json
    reportsDirectory: '.assay', // keep it out of the tree, and gitignore it
    clean: false               // RECOMMENDED inside an assay snapshot — see below
  }
}
```

> **`coverage.clean: false` is RECOMMENDED for a lane assay judges; forget
> it and assay tells you so by name.** Vitest's own default (`clean: true`)
> deletes and recreates `reportsDirectory` before writing, and assay reserves
> that directory's file handle *before* your command runs so it can read the
> artifact back afterward without a second, racy directory walk. A tool that
> deletes and recreates the directory rather than writing into the one assay
> already opened leaves that handle pointing at an orphaned, empty directory —
> assay then reads nothing back, even though a fully-populated
> `coverage-final.json` really exists on disk at that path. Up to 4.1.0 that
> was reported as `NO_MEASUREMENT`/`EMPTY_COVERAGE` ("your tests produced no
> coverage"), which is false. **From 5.0.0 it is `ERROR`/`UNREADABLE_ARTIFACT`
> with a message naming the directory, the cause and the remedy**, for every
> reserved artifact — coverage, a SQL R2 equivalence artifact, a mutation
> lane's kill signal. Why the check is an `fstat` on the held descriptor
> rather than a re-open by name: [DESIGN-GUIDE
> §B049](docs/DESIGN-GUIDE.md#a-replaced-output-directory-is-named-not-folded-into-empty_coverage).
> See B049.

> **Use `@vitest/coverage-istanbul`, not `@vitest/coverage-v8`, for any lane
> you gate on.** The v8 provider reports provably-never-executed lines as
> *executed* whenever a conditional (`? :`) expression appears earlier in the
> same block — so an assay R1 lane PASSes on lines that never ran. Measured on
> Vitest **3.2.4 and 4.1.11 alike**, for one-line and multi-line ternaries,
> and not fixed by `coverage.experimentalAstAwareRemapping`. The
> `@vitest/coverage-istanbul` provider is correct on every case measured. Both
> emit the same `coverage-final.json` and assay reads either — assay cannot
> tell them apart, which is exactly why the choice is yours to make correctly.
> The witness fixtures are committed
> (`tests/fixtures/coverage/probe-js-provider-defect/`), the ruling is A-346,
> and the follow-up is B038/B040. `nyc`/`istanbul` and Jest with its default
> `babel` coverage provider share `@vitest/coverage-istanbul`'s own
> instrumenter and are unaffected. Jest's `coverageProvider: "v8"` was not
> independently measured this wave — treat it as unsafe until a committed
> witness says otherwise — but it is not a clean unknown: `@jest/reporters`
> depends on `v8-to-istanbul@^9.0.1`, the identical remapper package `c8`
> uses (`^9.0.0`), and both ranges resolve to the same latest `9.3.0` absent
> a pinning lockfile, so Jest's v8 provider is a strong candidate to share
> `c8`'s own measured defect below, not merely an untested unrelated
> implementation. `c8` **was measured** (B042 item 2) and is **also** unsafe: on
> the identical ground truth, `c8@12.0.0`'s own `v8-to-istanbul` remapping
> reports the same class of false-executed lines, triggered by the same
> conditional expression — a related but not byte-identical defect (see
> [the CONSUMERS guide](docs/CONSUMERS.md#the-v8-provider-is-not-safe-to-gate-on)
> for the exact measured line sets and the committed witnesses).

The artifact keys every record by absolute filesystem path; assay reconciles
that against the diff's own repo-relative spelling itself, so nothing has to
be configured for it. Test files are excluded by Vitest's own default
`include` glob AND, independently, by the adapter (`*.test.*`, `*.spec.*`,
anything under a `__tests__/` segment); `node_modules`, `dist` and `coverage`
are excluded as directories. A `.d.ts` declaration file is recognised as
having no executable code at all rather than being reported as a coverage
gap.

**A JavaScript/TypeScript lane's dependency closure (`node_modules`) is
absent from assay's own snapshot** — Python's venv and Go's module cache are
both out-of-tree, so neither adapter ever met this; JavaScript's is in-tree
and gitignored. See
[CONSUMERS' "JavaScript lanes and the dependency closure"](docs/CONSUMERS.md#javascript-lanes-and-the-dependency-closure)
for the offline-install pattern, the `npx` fetch hazard, and a worked
monorepo lane (B041).

**JavaScript/TypeScript R2 is registered for ingestion.** The lane's command
must run its external mutation producer and write the declared report inside
the Assay snapshot; Assay then verifies and judges that report. Assay does not
generate JavaScript mutants itself. The supported report path and its exact
producer contract are in the
[JavaScript consumer guide](docs/CONSUMERS.md#javascripttypescript-lanes-r1-r2-by-ingestion-and-r3-canary).
R3 canaries are registered for JavaScript through B087.
The two adapter transforms are judged by the existing isolated canary runner;
  local real-Vitest tests exercise the current code, and both dstdns canaries
  were qualified under Assay 9.0.0/schema v15; their retained verdicts and
  verifier transcripts document that release. Those canaries are distinct from
  the integrated Assay release gate. B087 did not add verdict fields; the
  current verdict schema is v20, with the migration described in the
  [v19-to-v20 consumer notes](docs/CONSUMERS.md#migration-notes-v19-to-v20).

**Branch coverage depends on the declared producer.** istanbul's `branchMap`
means different things under different producers (real per-arm arcs under the
`istanbul` instrumenter family, v8's own executed/unexecuted ranges under
`@vitest/coverage-v8` and `c8`), so the format name alone cannot answer it.
Declare `producer = "istanbul"` and the arcs are real, `branch_capability` is
`"reported"`, and `require_branch = true` is legal; without that declaration
`branch_capability` stays `"unavailable"` — a measured refusal rather than a
gap. See [Declaring the coverage producer](docs/CONSUMERS.md#declaring-the-coverage-producer-b045).

### SQL/DDL mutation testing (R2 only)

Unlike Go, SQL has a real, working adapter: `judge.language = "sql"` resolves
at **R2 only**. There is deliberately no SQL R1 (DDL has no coverage tool)
and no SQL R3 (A-192 forbids R3 without R1) — this is a settled design
choice, not a gap waiting on a later package. The adapter is a stdlib-only
byte-span lexer over tracked `.sql` files, never a database connection: it
locates and replaces one span of DDL text outside every comment, string
literal and quoted identifier, and classifies the mutant using only the
project-declared command's exit status and the bytes of two files the lane
itself declares. See
[§11 of the design guide](docs/DESIGN-GUIDE.md#sqlddl-mutation-a-stdlib-lexer-not-a-database-connection)
for why, and [the consumer guide](docs/CONSUMERS.md#sqlddl-lanes-r2-only) for
a worked, pasteable lane.

The adapter is qualified against a **real PostgreSQL 18.6** by assay's own gate
(A-480), with no consumer checkout: after the ordinary registered
`tester-unified` suite passes, a dedicated `tester-unified` qualification
container runs `gate/python/qualify_sql.py` from an exact-OID clone in a private
cgroup namespace. It receives the read-only resource-observer socket for B145
ancestor counters and is the only phase that receives the Docker socket, which
it uses to drive assay's own schema
(`tests/fixtures/mutation/sql/qualification/01-schema.sql`), a 24-row probe
matrix and a witnessed `assay run` against one digest-pinned, never-pulled
PostgreSQL container named `run-gate-assay-sql-<pid>-<epoch>`. A busy host,
name conflict, or absent image is an inconclusive run
(`ASSAY_GATE_INCONCLUSIVE=`, exit 3), never a green one. Failure to remove the PostgreSQL fixture or its qualification
runner also fails the gate before it can issue a registered receipt. The driver
uses Docker IDs for both container lifecycles and fails closed when a daemon-side
repository or socket bind source is missing. See
[§11 of the design guide](docs/DESIGN-GUIDE.md#how-the-sql-adapter-is-qualified-against-a-real-postgresql-a-480-b126).

The qualification also runs separate PostgreSQL hazard cases for constructs
outside the 24-row matrix. Cases with a generated site or a historical
comparison rewrite carry a construct-specific SQL assertion, which runs
against the baseline and the rewrite. A no-site case without a comparison
rewrite asserts that the adapter emitted no focused site. Generated sites are
also run through the same apply/dump/test path. SQL lanes can use changed-lines
or whole-target candidate
scope. Before site discovery, the adapter scans every tracked, recognized,
non-test SQL source under the declared `source_roots`, including unchanged
files, for `UNIQUE USING INDEX` and `PRIMARY KEY USING INDEX` attachments,
column declarations, `ALTER COLUMN ... TYPE` changes, and explicit column
collations. A SQL lane's roots must cover the complete DDL corpus its command
applies; candidate scope decides which files can produce mutants, while the
full root set supplies safety context. A declaration in another included SQL
file can establish a column's type for a schema-qualified `ALTER TABLE`
check. An unqualified `ALTER TABLE` check has no type-based widening site,
because the scan cannot prove which same-named table session `search_path`
selects. Inline checks use only the declaration in their own `CREATE TABLE`.
Type modifiers are retained, so bounded
`varchar(n)` is not mistaken for unbounded `varchar` when deciding whether the
fixed widening sentinel fits. If the scan finds a `DROP TABLE` for a table, it
treats all type facts for that table as unsafe because it does not resolve DDL
order. Unknown or conflicting types remain ineligible for literal widening. `CREATE TABLE AS` query results are not type-inferred; Assay reads type facts only from an explicit parenthesized column list in that statement, so a later table cannot supply its column type.
`CREATE TABLE IF NOT EXISTS` declarations do not establish type facts because
they may be no-ops. An unqualified declaration also cannot establish a type
for a schema-qualified reference: its schema depends on the session's
`search_path`.
An unqualified `CREATE TYPE` or `CREATE DOMAIN` name also keeps possible
temporary-schema provenance across later path changes. A later catalog-first
path alone is not enough: PostgreSQL still searches `pg_temp` first for types
unless the path explicitly places it after `pg_catalog`.
The connection's initial creation schema is unknown to a source scan, so
unqualified tables remain possible temporary row types until source proves a
non-temporary schema is first. The full static `search_path` list is considered:
a missing earlier schema can be skipped, leaving a later `pg_temp` as the
creation schema unless an earlier schema is known to exist and be usable.
Only a plain source `CREATE SCHEMA name` proves that its schema is usable by
the current role. `SET SCHEMA 'name'` does not prove that: PostgreSQL silently
skips missing or inaccessible path entries. `CREATE SCHEMA IF NOT EXISTS` can
also leave a pre-existing schema's access unchanged, so it is not proof.
Revoking `USAGE`, changing a schema owner, or changing the effective role can
invalidate the affected proof. `REVOKE USAGE ... FROM PUBLIC` leaves the
creator's direct privilege intact, and `REVOKE GRANT OPTION FOR USAGE` leaves
ordinary `USAGE` intact. `SET LOCAL ROLE` lasts only through its transaction;
commit restores the session role and rollback restores the prior role and
schema facts. If source cannot establish whether a named grantee is the current
schema owner, Assay treats the revocation as potentially removing access. The
scan follows schema changes within a transaction for later statements; commit
keeps them and rollback restores the prior source-known state.
An unqualified built-in spelling such as `text` or `integer` is refused when
a same-named user type appears in the scanned source or a `SET search_path`
may put a user schema before `pg_catalog`. A prior session-level catalog-first
`SET` in the same source can prove that a same-named type in a later schema
does not shadow the built-in only if it precedes the column's `CREATE TABLE`
declaration. For `ALTER TABLE`, Assay uses the path at that original column
declaration as type evidence, then checks for unsafe path changes before the
candidate. A later setting cannot prove how an earlier declaration resolved,
and a later `RESET` or `set_config` does not retroactively invalidate an
earlier candidate. A static `SET SCHEMA` to a non-temporary schema preserves
PostgreSQL's implicit `pg_catalog`-first type lookup, but does not establish
that the named schema exists or is usable for object creation. `SET SCHEMA 'pg_temp'`
remains unsafe because temporary types can shadow built-ins.
Unresolved schema values,
updates to `pg_settings.search_path`, and unknown or computed `set_config`
setting names are treated as path changes; dynamic `EXECUTE` in dollar-quoted
executable text is treated as an unknown path writer. An ordinary `UPDATE ... SET`
is not path configuration, but a targeted `pg_settings` update is. A path setting inside an explicit transaction,
including `SET LOCAL`, cannot prove resolution because rollback or transaction
end can restore another path. Function, procedure, or routine `SET` clauses,
`ALTER ROUTINE ... RESET`, and `ALTER ROLE`, `ALTER USER`, `ALTER DATABASE`, or
`ALTER SYSTEM` settings do not change the current migration session. A `SET` or `RESET` in executable
dollar-quoted routine text is treated as unsafe because calling that routine
can change the session path. `RESET search_path`, `RESET ALL`, and `DISCARD ALL`
also make path resolution unsafe because the connection-specific default is
unknown. A `set_config` call that changes or may change `search_path` also
makes unqualified lookup unsafe. For type
lookup PostgreSQL searches the temporary schema first unless the path
explicitly lists `pg_temp` after `pg_catalog`. A matching temporary table or
view name is refused unless that ordering is set before the declaration; a
transaction-local or later `SET` does not establish that ordering. Renaming a
temporary table, view or named type carries the same ambiguity, including when
its declaration and rename are in separate SQL files. A plain view that reads
a temporary table is temporary too. Use an explicit `pg_catalog.text` or
`pg_catalog.int4` declaration when that is the intended type. If an unnamed
unique index cannot be matched confidently while index
attachments are present, Assay skips that candidate instead of guessing
PostgreSQL's generated index name.
Array columns are not treated as scalar text or integer columns. An unqualified
reference that may resolve to a temporary table, or an explicit `pg_temp`
reference, gets no widening site. A table drop, rename, or schema move
invalidates its type facts because the scan does not resolve DDL order.
Explicit `NOT NULL` on identity, serial, and inline primary-key columns is
removed as an equivalent mutation when the clause can be removed safely.
Named and table-level `NOT NULL` constraints and `NOT NULL NO INHERIT` forms
have no site; a partial replacement would leave invalid SQL. The harness records
whether apply, dump, or test failed; a current generated site that fails before
tests is a qualification error, never a `crashed` mutation result. Historical
comparison probes may be recorded as crashes only when their apply-stage
SQLSTATE is pinned exactly. A
`UNIQUE USING INDEX` or `PRIMARY KEY USING INDEX` constraint and its attached
unique index are one semantic unit, so neither half is offered as a one-site
mutation. String `NOT IN`
rewrites are refused because PostgreSQL equality can collapse distinct source
strings, such as values compared as `CHAR(n)`. String `IN` widening also
skips fixed-length `CHAR` columns because trailing-space padding can make its
generated member equivalent to an existing value. It refuses explicit
`COLLATE` clauses because the adapter cannot prove that its spelling compares
distinct from every existing member under an arbitrary explicit collation.

The two B015 semantic families, `python:uuid-equality-swap` and
`python:enum-comparison-swap`, are **withdrawn** (A-326). Measured
over assay's own source they produced 87 sites, none of which
`python:compare-swap` did not already produce at the same byte span with the
same replacement bytes — so a lane declaring both families ran every shared
mutation twice for no additional coverage. A lane naming either is refused at
load, by name and with that reason — and at the v7→v8 cut the spellings are
gone too (A-331), so neither name is legal anywhere in a v8 verdict. Verdicts
emitted by 2.3.0/2.4.x are unaffected: they are schema v7 documents, refused
under v8 on `schema_version` alone, and must be verified with a v7 `assay`.

The seven closed `judge.mutation.operators` values a SQL lane may declare:

```
sql:drop-check         sql:drop-unique        sql:drop-not-null
sql:drop-foreign-key    sql:weaken-delete-action    sql:drop-trigger
sql:widen-check-in
```

`sql:widen-check-in` adds a member to `IN` only for homogeneous string
literals on declared `text`, unbounded `varchar`, or `name` columns without an
explicit `COLLATE`, or unsigned integer literals on declared bounded integer
columns.
Fixed-length `CHAR` types have no string widening site because PostgreSQL
ignores trailing-space differences for their comparisons. For an integer `NOT IN` list on a
declared bounded integer column, it removes one uniquely listed excluded
value so the predicate accepts a wider set. It emits no site for string
`NOT IN` lists, unknown or approximate column types, out-of-range integer
members, a singleton, empty, duplicate-only, non-literal, or mixed `NOT IN`
list.
`sql:drop-check`
replaces the predicate with `true` for both a table `CHECK (...)` constraint
and a policy's `WITH CHECK (...)` clause.

Two `judge.mutation` config keys exist only for a SQL lane:
`equivalence_artifact` (a project-relative path the lane's command writes
after applying a mutant; **required** on every SQL lane — without it a
mutant that never actually mutated is recorded `survived`, a false
statement about your tests) and `kill_signal_artifact` (optional; declaring
it turns on kill attribution). Both share `judge.coverage.artifact`'s own
path grammar and must be gitignored, exactly like a coverage artifact.

Every mutation lane may declare optional `budget_per_candidate` with the same
duration grammar as `budget`. A candidate whose command exceeds it enters the
existing `budget_exceeded` bucket while unrelated candidates continue.
The mutation score remains `killed / (killed + survived)`; `crashed`,
`budget_exceeded`, `equivalent`, and `hung` are reported buckets outside that
denominator.
When reusing mutation state, `--rejudge-outcome BUCKET[,BUCKET...]` accepts
those canonical `MUTATION_BUCKETS` names plus the CLI-only convenience alias
`error` for `crashed`; the `assay run --help` list is derived from that shipped
vocabulary, so it stays aligned when a canonical bucket is added. See
[Mutation resume and rejudge help](docs/DESIGN-GUIDE.md#rejudge-help-follows-the-canonical-vocabulary-b096)
for why the alias remains outside the owner tuple and
[the consumer guide](docs/CONSUMERS.md#rejudge-outcome-bucket-spellings-b096)
for the pasteable command.
Progress is opt-in and consumer-directed: `assay run <lane> --progress PATH`
appends a compact NDJSON event to PATH -- a `run` header naming the commit and
start time, then one event after the baseline and one after each completed
candidate, each flushed. Assay never picks this location itself and writes no
progress file when the flag is omitted; point it OUTSIDE the repository (or at
a gitignored path), since a progress file inside the work tree makes the next
run of the same lane refuse `NO_MEASUREMENT`/`DIRTY_TREE`. The verdict does not
record the destination, exactly as it does not record `--verdict-json`'s.

**Non-qualifying pilot runs** can use `assay run LANE --candidates-file PATH`
to execute a bounded selection from a native R2 plan; `--pilot-jobs 1` is
required for native R2 event attribution. A pilot skips R3, writes no verdict, and returns exit
code 6 only when every selected candidate has a completed disposition. Exit 6
means “pilot measurement completed,” never “the lane passed”; use the JSON
summary and its mutation buckets to read the result. Pilot summaries use schema
`assay-pilot-summary/2` and include the recorded R2 command when a cold-witness
baseline ran. An incomplete summary's `claim_diagnostics` preserves bounded
non-pass claim details, including a recognized first failing test;
`detail_dropped_bytes` records any truncation. These diagnostics add context to
the claim outcome without changing the summary's statuses or reason code. Pilot
state is tied to one selection and lane and must stay separate from qualifying
campaign state. See
[why pilots cannot qualify](docs/DESIGN-GUIDE.md#non-qualifying-candidate-pilots-b118)
and the [worked pilot command](docs/CONSUMERS.md#run-a-non-qualifying-native-r2-pilot-b118).

`assay analyze campaign` can summarize a completed B110 or B131 sample when
given the exact JSON output from `assay plan --json` and its selector report. It checks that
the selected IDs and progress digest match those inputs; the result remains
`incomplete` with `qualifying: false` and exit code 3. See the
[pilot-analysis design](docs/DESIGN-GUIDE.md#analyze-a-bounded-pilot) and
[worked commands](docs/CONSUMERS.md#analyze-a-bounded-pilot).

The registered B110 pilot retains a host-verified evidence snapshot at
`.assay/b110-pilot-evidence/`, with a separate receipt at
`.assay/b110-pilot-evidence.receipt.json`. After validating a successful
run-gate transcript, the host also retains
`.assay/b110-pilot-evidence.attestation.json`, binding the snapshot digest to
that transcript. Its snapshot includes
`.assay/r2-manifest-b110-pilot.txt`; the `/2` summary records the declared and
transformed R2 command and its coverage/R2 baselines. The independent report
checker requires each candidate's collection evidence and kill witness to
agree with those facts and checks resource measurements against progress.
The launcher pins the admitted `.assay` directory through an
open directory descriptor while Assay creates campaign, candidate, mutation
state, deadline and progress files beneath it. The next attempt checks and
archives this snapshot before source-cleanliness and later host-admission
checks, while the successful
run-gate record is still available. Earlier host refusals exit 3, which the
registered lane maps to `ERROR` so the pass remains eligible for retry. The
snapshot index digest is
reported with the completion markers, and the host rechecks the snapshot and
both deadlines after writing those provisional markers; a failed final check
makes the gate fail even if completion marker text is present. Before a retry,
the host validates the snapshot, receipt, durable attestation and retained
transcript. An ineligible latest record with an unresolved HEAD does not hide
an earlier eligible pass. The transcript must include the host's digest marker
after the final snapshot check. The verified snapshot, receipt and version-2
attestation are staged with a read-only copy of the verified transcript at
`b110-pilot-run-gate.log` under `.assay/b110-pilot-evidence-incomplete/`. The
attestation names that copy and binds its digest. The complete bundle becomes
visible under `.assay/b110-pilot-evidence-archive/<entry>/` with one atomic
no-replace directory rename, so a later change to the external log path cannot
change the archived transcript. If a failed post-publication check cannot use
the incomplete area, the unverified bundle moves to the private
`.assay/b110-pilot-evidence-unverified/` fallback or a private collision-resistant
sibling. If the history store or transcript is unavailable before a durable attestation is
written, the host leaves the live evidence in place and returns
infrastructure-inconclusive exit 3. A proven digest mismatch or interrupted
publication is preserved under the incomplete path
before a fresh attempt. See the
[registered pilot design](docs/DESIGN-GUIDE.md#registered-b110-pilot-and-survivor-screen-lanes-b118-p7b)
and [retained pilot evidence](docs/CONSUMERS.md#registered-pilot-and-survivor-screen-gates).
An invocation takes a path lock under a private directory in the system
`/tmp` (independent of `TMPDIR`) and locks the admitted state-directory inode
through the run. The path lock survives replacement of the store's parent;
the inode lock makes independent path aliases of the same store coordinate.
A second run refuses promptly and can be retried after the first finishes.
The selector requires a clean Git checkout whose HEAD commit and
tree match the plan, reads source bytes from that immutable tree, and checks
each known-hard byte span on its declared line. It pins output directories,
rechecks repository identity before publishing, and writes the digest-bound
selection report last, so path redirection or a stale checkout cannot produce
a report that describes different candidate bytes. It rechecks the requested
output parents before and after publication. It locks both pinned output
directories through publication; a concurrent selector writing in either
directory refuses promptly, so the two-file result cannot be interleaved. The
locks use the directory descriptors themselves, so symlink aliases and
different `TMPDIR` settings still coordinate on the same directory.
Only exit 0 certifies the pair for use. Exit 2 can leave temporary files or a
complete pair in the pinned directories after an identity or cleanup error;
do not continue with the candidate file after a nonzero selector exit.

Lanes may declare `[lanes.<name>.infrastructure]` facts with `required-env:` or
`derived:` sources. Assay resolves them in the invoking context before any
snapshot work and injects the values into the isolated command.

**Who owns the comparison base is a lane decision (B019).** A changed-line
lane normally declares `judge.base` itself. A lane that must stay portable
across branches and worktrees instead declares `judge.base_source = "request"`
and leaves `judge.base` out entirely: changed-line judging is still required,
but the base's identity comes from the invoking gate request, as `assay run
<lane> --request-base REF` (`assay plan` takes the same flag). A ref or an
already-resolved commit is accepted, and either goes through exactly the
merge-base resolution `judge.base` always did, landing once in
`judgment.resolved.base`. The two owners are mutually exclusive: declaring
both, or passing `--request-base` to a lane that did not delegate, is refused
by name rather than settled by a precedence rule — whichever side lost would
be configuration nothing reads. A delegating lane invoked with no
`--request-base` refuses too; assay never falls back to `HEAD` or a default
branch.

**Pitfall: a `judge.base` literal pointing at a remote-tracking ref rots
silently.** `resolve_base` always computes `merge-base(base, HEAD)`, never a
diff against `base`'s current tip — so `judge.base = "origin/main"` is really
"diff since wherever local history last touched origin/main." That's exactly
right while origin stays in sync with local work, and exactly wrong the
moment it doesn't: a workflow that batches commits locally before pushing
(a deliberate "not pushed yet, flagged separately" policy, a long review
cycle, a slow CI queue) lets `origin/main` drift dozens of commits behind
without anyone changing a single line of config, and every lane judging
against it silently widens from "this change's own diff" to "everything
since the drift began" — including work already gate-verified through its
own lane. Hit independently at least three times across this estate (a
dstdns lane's frozen-SHA base, generalized repo-wide after a second
incident; vbpub nyxloom's and ciu's `tester-unified`/`ciu` lanes, both
still pointing at `origin/main` until 2026-09-11). Two real fixes, pick
based on how the lane is actually invoked:
- **A local branch ref instead of a remote-tracking one** (`base = "main"`)
  when the lane is always run from a worktree that forks from that branch —
  self-updating via the same merge-base resolution, no re-pin ever needed,
  and no per-invocation flag to remember or forget.
- **`judge.base_source = "request"`** (above) when the lane genuinely needs
  a different base per invocation (e.g. `origin/main` for a pre-push
  sanity check, a feature branch's own fork point for local dev) — but only
  once whatever invokes the lane *always* supplies `--request-base`
  itself. Without that, an omitted flag falls back to the invoking tool's
  own default (commonly `merge-base HEAD @{upstream}`), which is the
  identical stale-origin hazard this pitfall describes, just relocated
  from `assay.toml` into the caller. A frozen SHA (the third option,
  pinning `base` to one specific commit) fixes the drift once but rots
  again the same way `origin/main` did, on its own schedule — it is at
  best a stopgap, not a fix.

**Every verdict may name the build that produced it (B018).** Beside
`assay_version` — a string any process can print — an installed assay records
`judge_provenance`: the distribution name, exact version, artifact kind
(`wheel` or `zipapp`), digest algorithm and the lowercase sha256 of the
artifact it was installed from. A wheel install reports the digest the
installer recorded in PEP 610 `direct_url.json`; a zipapp is hashed directly.
An invocation with no identifiable build artifact — a source checkout, an
editable install — records **nothing** rather than a partial identity, and
says so on stderr. A gate that binds its evidence to a judge binary it
verified passes `assay run <lane> --require-judge-provenance`, which turns
that absence into a refusal before any work runs.

`assay plan` accepts `--operators name,name` and `--shard INDEX/COUNT`; `assay
run` accepts `--resume` plus the same filters. Shards use zero-based indexes,
assign candidates by deterministic digest, and require a manifest merge that
proves every shard is present, shares one lane/commit, and contains no repeated
candidate.

During `--resume`, a present state file must decode to a JSON object before
its identity fields are read. A `null`, scalar, array, or malformed record is
reported as structured `ERROR`/`UNREADABLE_ARTIFACT`, never as an uncaught
parser traceback. Decoder resource refusals, such as an integer exceeding
Python's configured conversion limit, use the same structured error. See
[the resume design](docs/DESIGN-GUIDE.md#mutation-resume-and-sharding-b012).

When a lane command fails or times out, its verdict can retain at most the last
64 KiB of each output stream in `result_stdout_tail` and `result_stderr_tail`.
Truncation is head-side and visible through the paired dropped-byte counts, so
the final error survives without turning a verdict artifact into an unbounded
log.

### Codebase-quality metrics beyond coverage

Coverage (line/statement, branch, and mutation-tested "real" coverage) and
canary/parity answer one specific question — "did tests touch this code, and
would they notice if it broke." That is not the only axis of "is this
codebase in good shape," and assay deliberately does not try to be every
tool at once (§0, the one invariant). Two different relationships to
assay's own model are worth telling apart:

**Metrics with no assay involvement at all — a different tool answers them,
and R0 can attest any of them today, language-agnostically.** R0 only needs
"good" to be expressible as a zero exit code; it does not care what the
wrapped command measures. Wrapping any of the tools below as a lane's `argv`
(with a threshold check baked into the command, since most of these tools
don't have their own `--fail-under`) gets a standardized, machine-readable
`PASS`/`FAIL`/`reason_code` in the exact same verdict shape as a coverage
lane — no new assay code needed:

| Metric | What it tells you | Go | Python | JavaScript/TypeScript |
|---|---|---|---|---|
| Static analysis / lint | Style and correctness smells | `go vet` (stdlib), `golangci-lint` (aggregates many linters) | `ruff`, `pylint` | `eslint` |
| Cyclomatic / cognitive complexity | How hard a function is to reason about or fully branch-test | `gocyclo`, `gocognit` | `radon`, `xenon` | `eslint`'s `complexity` rule, `escomplex` |
| Duplication (copy-paste detection) | Maintenance risk, drift between near-identical paths | `dupl` | `pylint`'s duplicate-code check, `jscpd` (multi-language) | `jscpd` |
| Dead code / unused exports | Code nobody calls — a maintenance and audit-surface liability | `deadcode` (`golang.org/x/tools`), `unused` (staticcheck) | `vulture` | `ts-unused-exports`, `knip` |
| Dependency vuln scanning | Supply-chain risk | `govulncheck` | `pip-audit`, `safety` | `npm audit` |
| API/ABI surface stability | Whether a "non-breaking" change actually is | — | — | — |
| Documentation coverage | Undocumented exported symbols — onboarding/audit friction | — | `interrogate` | — |
| Performance/benchmark regression | Whether a change made something slower | `go test -bench` + a comparator (`benchstat`) | `pytest-benchmark` | — |

`jscpd` and `semgrep` (static analysis, not listed per-cell above) are
cross-language and worth knowing about for exactly that reason — one tool,
one R0 wrapper, covers several of a monorepo's languages at once.

**Metrics that *do* touch assay's own model, because coverage's own
structured data already answers part of the question.** A `whole_target`
lane already tells you which declared lines are executed by *any* test in
the whole suite (not just the diff) — a line that's `0` in that mode, on a
target nothing imports, is exactly what a dead-code detector is trying to
find, just from a different direction (execution evidence, not static
reachability analysis). Not a substitute for the tools above — a line can be
imported and executed by one throwaway test and still be dead in every real
sense — but a signal that's already sitting in a verdict you may already be
producing, worth checking before reaching for a new tool.

**What's not on this list on purpose.** API/ABI stability and performance
regression need a *baseline to compare against over time*, not a single run
judged in isolation — a fundamentally different shape than "run this command
once, judge the result," and out of scope for what R0–R3 are built to
answer.

## How it works

1. A project adds an `assay.toml` **lane file** with three axes, matching
   the design guide's WHAT/HOW/WHERE split:
   - `[lanes.<name>]` — WHAT: `scope`, declared `rigor` (a subset of
     `R0`–`R3`), `enforcement` (`gate` or `advisory`), the command `argv`.
   - `[lanes.<name>.judge]` — HOW: coverage format, `source_roots`,
     `fail_under`, mutation operators/budget, canary mechanism — only for
     the rigor levels actually declared.
   - `where` facts (`env`, lane-level `env_passthrough`) — WHERE this specific
     lane legitimately differs from the ambient environment. The optional
     top-level `[defaults].env_passthrough` names project-wide allowed inputs;
     see the [default policy](docs/DESIGN-GUIDE.md#5-defaults-doctrine-dstdns-agents-42a-applied).
     A `source_roots` entry may name a directory or one exact, tracked file
     present at the judged commit, reached without traversing a symlink; an
     ignored or untracked worktree file is not enough. See
     [the design rule](docs/DESIGN-GUIDE.md#file-scoped-source-roots) and
     [worked lane](docs/CONSUMERS.md#scope-a-changed-lines-lane-to-one-file-b141).
2. `assay run <lane>` executes the lane's declared command exactly once,
   measures the result against every declared rigor level, and writes one
   verdict artifact — a JSON document validated against a shipped JSON
   Schema, with a real exit code (`0` PASS, `1` FAIL, `2` ERROR,
   `3` NO_MEASUREMENT, `4` BUDGET_EXCEEDED, `5` INCONCLUSIVE).
3. Your CI gates on the exit code, or a downstream tool consumes the JSON
   directly — the schema is shipped as data specifically so a consumer never
   has to link against assay to read a verdict.

```toml
# assay.toml
schema_version = 2

# Explicit project-wide allowlist defaults. No names are built in.
[defaults]
env_passthrough = ["PATH"]

# Optional project-top-relative paths whose pre-existing dirt is recorded.
[isolation]
dirty_ignore = ["nyxloom-trove/**", ".assay/**"]

# Optional project-wide P22 ceilings. All *_bytes values are uncompressed
# logical bytes; omitted fields use Assay's shipped defaults.
[isolation.limits]
max_total_tree_blob_bytes = 536870912

[lanes.unit]
scope = "S1"
rigor = ["R0", "R1"]
enforcement = "gate"
argv = ["pytest", "--cov=mypkg", "--cov-branch", "--cov-report=json:cov.json"]
env = {}
budget = "20m"
allow_argv_append = false

# Required the moment a lane declares R1, R2 or R3 (refused on an R0-only
# lane); no selection default. History is shallow unless this lane needs
# ancestry, in which case add snapshot_history = "full".
[lanes.unit.isolation]
snapshot_selection = "repository"

[lanes.unit.judge]
language = "python"
source_roots = ["src"]
fail_under = 100.0
allow_excluded = true
base = "origin/main"

[lanes.unit.judge.coverage]
format = "coverage-py-json"
artifact = "cov.json"
```

`dirty_ignore` is policy for pre-existing dirt only; the lane file itself is
always protected because it is loaded from the working tree. An unignored
path requires an explicit `assay run --allow-dirty` (and the same independent
flag is available on `assay plan` for parity). R0 remains strict. The
`run-gate` flag with the same spelling controls run-gate's outer clean-tree
check and is independent; it does not silently change assay's policy.

```bash
pip install ./assay-*.whl   # see Installing
assay run unit --verdict-json verdict.json
echo $?                     # 0 on PASS; gate on this, or read verdict.json
```

Two more CLI verbs round out the surface:

- `assay lanes` lists what a project's `assay.toml` actually declares —
  useful for auditing what a project claims before trusting its gate.
- `assay plan <mutation-lane>` discovers candidates through a private commit
  snapshot, reports total/per-file/per-operator counts and deterministic IDs,
  and estimates runtime without running the lane command or any mutant. Native
  candidate discovery is required. An ingested R2 lane returns an `unsupported`
  result because the foreign report does not expose Assay's candidate
  inventory; it cannot be used with `plan-estimate`. A successful native plan
  carries the lane, `commit` and `tree` it was made at, and its estimate is the
  declared budget (a placeholder when none is numeric), not a measurement. The
  default output is a concise human summary; add `--json` for candidate rows
  consumed by scripts. This follows `assay lanes`' human default and explicit
  JSON mode; see the [output design](docs/DESIGN-GUIDE.md#17-cli-output-is-human-by-default-and-json-is-explicit)
  and [consumer examples](docs/CONSUMERS.md#size-a-native-mutation-lane-before-running-it).
  Save `assay plan --json` output and pass it to `assay analyze plan-estimate`
  for a measured projection. The B105 R2 driver plans first and its checker refuses a report
  whose campaign is not exactly that complete, unsharded plan at the expected
  commit and tree.
- `assay verify <verdict.json>` independently re-checks that a verdict
  artifact is schema-conformant and internally self-consistent. It never
  re-runs a lane and is never the *sole* witness to a producer's
  correctness — see [§9 of the design guide](docs/DESIGN-GUIDE.md) for why
  a second, independent layer exists instead of trusting the producer that
  emitted the artifact.

## Installing

assay is distributed as an estate-local wheel (decision A-001 — not
published to a public package index). Obtain one immutable release wheel, verify its
`release-manifest.json`, then install it with `pip --require-hashes`; the exact workflow is in
[Consuming Assay from another repository](docs/CONSUMERS.md). For local development only:

```bash
pip install ./assay-*.whl
```

Zero runtime dependencies means this is genuinely offline-safe: nothing else
gets pulled in.

## Synergy with other tools

assay is deliberately one piece of a larger, decoupled toolchain, not an
all-in-one platform:

- **Consumes, never wraps:** coverage.py, `go test -cover`, and similar
  tools' *output* — never their APIs. assay has no import-time coupling to
  any of them.
- **`ciu`** owns environment/container orchestration (WHERE). assay owns
  judgment (HOW). They're deliberately not merged — see
  [§4 of the design guide](docs/DESIGN-GUIDE.md#4-the-boundary-with-ciu-and-why-they-are-not-one-tool)
  for why that boundary is topological, not just organizational.
- **`cmru`** owns release transactions and project gates. Internal vbpub
  consumers use run-gate's selected-worktree source mode; an external
  consumer's `cmru.toml` may invoke a pinned Assay wheel or zipapp through
  `tester-gate`. CMRU does not reinterpret the lane or bake an ambient Assay
  version into `tester-unified`. See the
  [consumer guide](docs/CONSUMERS.md#cmru--tester-unified-integration).
- **`nyxloom`** orchestrates the *development* of assay itself (and other
  estate projects) through a handoff/carve/review/gate/merge pipeline — see
  [Contributing / development process](#contributing--development-process).
  It is not a runtime dependency of assay and assay does not depend on it
  to function.
- **Tier 2 (adjudicated) evidence** is how assay integrates with SAST, SBOM,
  DAST, accessibility, or visual-regression tools without becoming one: it
  invokes, or consumes the declared structured output of, a declared
  third-party tool, and applies that tool's own decision — nothing more
  opinionated than that. B004's image-provenance adjudicator is the shipped
  example of the second shape: assay never invokes `ciu` itself (A-030;
  at S3/S4 the docker socket the invocation would need is not even reachable
  from inside the lane's own container), so it reads `ciu provenance --json`'s
  declared output instead. See [CONSUMERS.md's "Adjudicated image
  provenance"](docs/CONSUMERS.md#migration-notes-v9--v10) section.

## Contributing / development process

assay's own development is managed by `nyxloom`, this repository's carve →
review → implement → review → gate → merge pipeline — not ad hoc PRs. If
you're changing assay itself:

- Start at [`nyxloom-trove/STATE.md`](nyxloom-trove/STATE.md) for the current
  state of the project and what's merged so far.
- [`nyxloom-trove/decisions.md`](nyxloom-trove/decisions.md) is the append-only
  record of every product decision and why — check it before assuming
  something is an oversight rather than a deliberate choice.
- [`nyxloom-trove/handoffs/README.md`](nyxloom-trove/handoffs/README.md)
  tracks the current package queue and its dependency order.
- `run-gate tester-unified` is the ordinary R0 release gate. It collects both
  test trees (`tests/` and `gate/tests/`), and after a green run at a commit it writes
  the same-commit receipt `.assay/registered-gate/tester-unified.json`
  (`ASSAY_REGISTERED_GATE_RECEIPT=` names it). The
  host-slice preflight's privilege boundary is described in the
  [design guide](docs/DESIGN-GUIDE.md#unprivileged-host-slice-preflight-for-tester-unified),
  with the operator-facing gate sequence in the
  [consumer guide](docs/CONSUMERS.md#assays-own-full-source-self-qualification-b105).
  For pre-merge tooling-test review, `run-gate tooling-tests` runs the B105
  checker, distribution, release-gate and self-qualification launcher tests plus
  the public-docs waiver-window test in tester-unified, and accepts additional
  pytest selectors after `--`. It is diagnostic only; see the
  [design rationale](docs/DESIGN-GUIDE.md#scoped-tooling-test-lanes) and
  [consumer instructions](docs/CONSUMERS.md#scoped-tooling-test-review).
  `run-gate changed-tests --base origin/main` runs the test files the branch
  added or changed, selected from git rather than from a hand-maintained list:
  its limits are stated plainly in the
  [design rationale](docs/DESIGN-GUIDE.md#the-changed-tests-lane-b573) and the
  [consumer instructions](docs/CONSUMERS.md#changed-test-files-b573).
  `run-gate hang-test-contention` repeats the hung-Docker fixture test 20 times
  alongside a CPU burner in the same tester-unified container.
  The separately invoked `run-gate self-qualification` requires that receipt for
  its own commit and tree (run `run-gate tester-unified` first, in the same worktree and with no commit in between: any later commit, a docs-only or merge commit included, needs a fresh `tester-unified` run; exit 3 means incomplete or infrastructure evidence and must be retried), then runs full-source
  R0-R3 qualification in `tester-unified`. CMRU's Assay `run-tests` step also invokes
  `self-qualification-provisional`, which runs R0, R1 and R3 and records
  the R2 postponement in `.assay/mutation-postponed-assay.json`; its
  `cmru_release_gate_version_bound` field records whether the protected CMRU
  transaction version was received and matched. It never claims an R2 pass.
  Any release is R0/R1 plus R3 and an independent review; R2 runs
  asynchronously on the latest release. There is no per-version waiver window.
  See the [design rationale](docs/DESIGN-GUIDE.md#provisional-release-qualification-b169-b170)
  and [release runbook](docs/CONSUMERS.md#provisional-release-qualification-b169-b170).
  The gate validates the first release heading after `Unreleased` against
  CMRU's protected transaction version. A marker is current evidence only with
  a successful Run-Gate result for the same source tree; a Run-Gate admission
  refusal before the wrapper starts can leave a previous marker in place.
  CMRU delegates only its two Assay gate commands according to the required
  `ASSAY_RELEASE_GATE_HOST` setting (`local`, `<host>`, or `<host>`). The CMRU
  release transaction, build, tag, and publish remain on the controller. A
  delegated result is accepted only when the remote run metadata matches
  `CMRU_RELEASE_GATE_COMMIT` and its verdict is `PASS`. The wrapper resolves its
  remote-gate host table and output directory from `REMOTE_GATE_HOSTS` /
  `REMOTE_GATE_OUT`, then from the controller's own configuration, then from
  `remote-gate.py`'s defaults, and refuses every unusable setting at once before
  it launches anything: the host selector, `ASSAY_RELEASE_GATE_HEARTBEAT_S`, the
  host table, the output directory and `HOME`, each problem naming the setting
  that supplied the unusable value. A `local` host never reads or validates
  them. The CMRU commit binding and a missing `remote-gate.py` stay separate
  refusals with their own exit codes. While a remote lane runs it prints one
  progress line per
  `ASSAY_RELEASE_GATE_HEARTBEAT_S` seconds (30-1500, default 300), so the CMRU
  step's no-progress watchdog does not end a lane that is merely quiet. See the
  [release host instructions](docs/CONSUMERS.md#assay-release-gate-host) and
  [design rationale](docs/DESIGN-GUIDE.md#assay-release-gate-delegation).
  The B105 run-gate lanes use the
  bare-host `tools/self-qualification-container.sh` wrapper because the
  generic run-gate tester container has a private cgroup namespace. The
  wrapper derives the Docker host workspace root with `findmnt`, confirms the
  kernel hostname identifies the inspected cockpit container, and checks its
  mount and PID namespaces through `docker exec` before trusting its `CgroupParent`.
  The MDT host-side initialize command verifies the interactive, background,
  and gates slices before creating the cockpit. A capped bootstrap query runs
  under the verified interactive tier; through the host system bus it verifies
  both units and reads the gates slice's configured limit and current usage.
  It requires 2 GiB of point-in-time RAM headroom. Only the detached
  `tester-unified` runner is placed under the gates slice. The runner
  keeps Docker's private cgroup namespace, uses `--init`, sets explicit
  CPU/memory bounds, and receives only the read-only resource-observer socket
  needed for hidden ancestors. It mounts the whole
  workspace root at both its physical host path and `<checkout>` so
  linked-worktree Git paths resolve inside the runner, disables networking,
  and verifies the returned container ID, ownership, launch settings, and
  `docker wait` status. The five registered Assay qualification lanes share a
  run-gate lock; a Git-common-directory lock also serializes B105 callers
  across container `/tmp` namespaces. Docker names do not decide admission.
  For R0/R1/R3, a direct pids or memory OOM event in the measured cgroup is
  a limit event. PSI and CPU throttling do not change verdicts. A direct event
  never changes a completed PASS. A direct event can make a failed R0 command
  an infrastructure error; R1 inherits an infrastructure termination from
  its R0 baseline. External SIGKILL, SIGTERM, SIGINT or SIGHUP also makes a
  failed R0 command infrastructure, while a self-inflicted fatal signal such
  as SIGSEGV remains a judged failure. An R1 claim also inherits the R0 error
  when the R0 command never started, and its detail names that termination.
  Library callers of `execute_command()` get R0 termination classification by
  default. An unavailable direct-counter
  observation can make a failed command infrastructure when the gate requires
  that evidence. PSI or CPU-stat sample availability alone never changes a
  failed verdict. The design guide records the precedence rules, progress
  fields and advisory diagnostic.
  R2 keeps its per-candidate event windows and pressure-adjusted liveness
  clock.
  Import-break canaries require the transformed command to exit normally with
  a nonzero status, the expected `COMMAND_FAILED` reason, and a receipt written
  by the injected statement. A signal death, report-derived failure with exit
  status zero, or static check that fails before the statement runs is
  `INCONCLUSIVE`; use `uncovered-line` for lanes that lint or type-check before
  tests. Assay does not inspect output for cause attribution. Timeouts,
  execution errors and missing results remain `INCONCLUSIVE`. Observer
  sampling is lane-scoped: Assay uses the socket only when it appears in the lane's
  resolved environment, so a parent gate's ambient socket cannot change a
  nested lane's verdict. See [host load and verdicts](docs/DESIGN-GUIDE.md#host-load-and-verdicts).
  `ASSAY_GATE_ALLOW_SHARED_HOST=1` is a legacy no-op;
  other values are refused. B105 still requires the verified gates cgroup and
  a measured 2 GiB launch reserve, so concurrent work can make admission or a
  run fail when declared capacity is unavailable. Host load can delay a lane;
  it does not make another container name a product verdict. The inner lane
  writes its verdict, progress, and
  raw baseline coverage arcs in
  `.assay/coverage-self-qualification-preflight-snapshots/`, keyed by source
  commit and tree under a separately reserved directory for each attempt, and verifies
  each report against the captured source and lane before success. The full
  mutation lane cannot overwrite the preflight coverage artifact. Before
  starting mutation, it runs
  the same full-source R0/R1 check as
  `run-gate self-qualification-preflight`; that preflight stops on a red
  baseline or coverage floor. Both lanes build the selected commit as a
  wheel, while each qualification snapshot imports its own source tree. B105
  derives the wheel's `SOURCE_DATE_EPOCH` from that commit; on retry it checks
  the existing campaign's wheel digest before installing the run closure or
  starting plan, preflight or R2 work. A mismatch stops before lane work. The
  report checker opens the report, R2 plan, tester-unified receipt, deadline
  and manifest as bounded no-follow regular files. The limits for report,
  plan and receipt are 64 MiB, 16 MiB and 4 KiB. It checks plan-independent
  campaign deadlines before parsing an R2 plan, then binds the selected
  ordered-plan digest. B105 and B110 report checkers run the shipped
  `assay verify` document validation on the same bounded JSON object they
  inspect for source and candidate provenance; a separate `assay verify`
  invocation cannot certify a later independent read. They also require all
  six terminal outcome buckets to contain every planned candidate exactly
  once, so matching counts cannot hide a missing, duplicate or foreign result.
  The full lane judges
  code imported from each isolated snapshot. See the
  [self-qualification design](docs/DESIGN-GUIDE.md#full-source-self-qualification-b105)
  and [worked invocation](docs/CONSUMERS.md#assays-own-full-source-self-qualification-b105).
  A standalone R0/R1 preflight has a 75-minute run-gate budget and a 90-minute
  Nyxloom outer timeout, leaving time for startup and evidence collection.
  The full-source attempt is currently unqualified: the latest run stopped at
  15/3,760 candidates; an earlier attempt stopped after 38 completions. The
  full R0–R3 Assay lane has a 5-hour per-invocation cap; reaching it is
  incomplete. B114 persists one campaign deadline across preflight, resume,
  and retry, so starting a new invocation cannot reset the campaign clock.
  The in-container gate has a 7h30m timeout and Nyxloom has an
  8-hour outer watchdog. Do not treat partial or timed-out state as a pass;
  B114's cold-witness and campaign-deadline support is now available, but the
  B118 bounded pilot and go/no-go decision must happen before another full
  qualification attempt.

  Two registered B110 lanes support non-qualifying R2 measurement:
  `run-gate b110-pilot` selects a bounded campaign sample, while
  `run-gate b110-screen` checks a complete full-plan result and can accept
  survivors as a completed measurement. Pilot invocations cap campaign
  initialization, planning, selection, Assay execution, report checking, final
  source/deadline checks and completion markers at 90 minutes within a persisted
  two-hour campaign. Assay execution and evidence checks use the time remaining
  after setup and selection; a timeout allows at most 30 seconds for process
  termination. The screen
  uses the declared 5-hour Assay lane budget; longer
  wrapper timeouts are failure-only cleanup bounds. Neither lane qualifies
  B105. Pilot exit 6 is accepted only after an independent checker recomputes
  the plan selection and validates the summary, candidate state, progress,
  resumed dispositions, campaign deadline, the 90-minute attempt window,
  wheel identity and resource evidence. Assay captures the current
  `judge_sha256` in memory when the mutation sweep starts and includes it in
  the JSON summary; the checker requires the progress event and each state
  record to match that captured value. The host
  pins and rechecks the digest manifest, publishes a read-only evidence
  snapshot, then rechecks its bytes and both deadlines after writing completion
  markers. Marker text is provisional; the registered command's exit status
  determines success. A retry archives a prior snapshot only when its digest
  matches the successful run-gate transcript. Interrupted or unverified
  publications are preserved under
  `.assay/b110-pilot-evidence-incomplete/` before a fresh attempt. If that path
  is unavailable or unsafe during quarantine or archive withdrawal, the host
  uses the private `.assay/b110-pilot-evidence-unverified/` fallback or a
  private collision-resistant sibling; the quarantine disposition records the
  selected destination.
  Survivors and other pilot outcomes remain measurement results. The screen
  requires R0/R1 PASS, a complete current-plan R2 inventory,
  and an R2 `PASS` or `FAIL` outcome. R2 errors, budget exhaustion and
  inconclusive results cannot complete the screen. See the
  [B110 design](docs/DESIGN-GUIDE.md#registered-b110-pilot-and-survivor-screen-lanes-b118-p7b)
  and [registered commands](docs/CONSUMERS.md#registered-pilot-and-survivor-screen-gates).

  B114 ships the opt-in `--cold-witness` policy for the supported native Python
  pytest shape. Check a lane with `assay plan LANE --cold-witness`, then run it
  with `assay run LANE --resume --progress .assay/progress-LANE.jsonl
  --cold-witness --r2-manifest .assay/r2-manifest-LANE.txt`. A killed candidate
  may stop at its first verified test-call failure; later tests are explicitly
  unrun and could independently fail, hang, or crash. A proven passing cold
  attempt completes the full transformed no-coverage command. An uncertain cold
  attempt gets one full declared-command attempt. Only a proven result from
  that attempt supplies the candidate outcome. A fallback kill needs both
  coverage-baseline evidence and a verified failed-call witness; the witnessed
  test may be followed by other started tests in that full retry. The coverage
  and no-coverage baselines must collect the same ordered node IDs. That
  collection equality crosses command variants; hook and runtime proofs are
  command-local. Cold-witness admission checks pytest configuration in both
  the command directory and directories named by test-path arguments; it
  separates recognized option values such as `-k` expressions from test
  selectors, and refuses unresolved selectors, unknown option arity,
  root-selection overrides, or package-based config selection it cannot
  establish.
  A cold candidate matches the no-coverage R2 baseline, and a declared fallback
  matches the coverage baseline. The two baseline hook fingerprints
  intentionally differ because pytest-cov is loaded only by the declared
  command. Each baseline must finish its complete suite with both the pytest
  session and process exit status equal to zero; a hook cannot mask a baseline
  failure. Hook trust is pinned to
  Hypothesis 6.169.0 and, for the declared
  fallback, pytest-cov 7.1.0 by version, source digest, exact callable identity,
  and hook flags. Their code objects are pinned too. Pytest's built-in
  HookImpl callables and Assay's generated receipt hooks are captured before
  initial conftests load. When liveness is active, its four materialized hooks
  (`pytest_configure`, `pytest_runtest_logreport`, `pytest_sessionfinish`,
  `pytest_unconfigure`) are captured too. Later built-ins must match their
  preloaded class and source functions. A replacement or in-place code change
  makes the attempt unsupported even if its hook fingerprint is unchanged. A compatibility
  exception accepts the root
  `tests/conftest.py::pytest_sessionfinish` hook only when
  `ASSAY_B105_COVERAGE_SOURCE`, `ASSAY_B105_COVERAGE_ARCHIVE_DIR`,
  `ASSAY_B105_SOURCE_COMMIT`, and `ASSAY_B105_SOURCE_TREE` are all absent; that
  hook must preserve the session exit status or its receipt cannot prove a
  result. Unsupported-hook diagnostics use only a validated closed-vocabulary
  name list, even when other receipt facts are incomplete; hook names stay out
  of verdict data. The exact command transform,
  collection and hook checks, and persisted campaign deadline are documented
  in the [design guide](docs/DESIGN-GUIDE.md#cold-witness-r2-b114) and
  [consumer guide](docs/CONSUMERS.md#cold-witness-r2-b114). This feature does
  not complete Assay's separate B105 whole-source qualification; the bounded
  pilot remains a prerequisite to another full campaign. Witness admission
  checks pytest configuration, including pytest 9's `pytest.toml`,
  `.pytest.toml` and native `[tool.pytest]` table. It checks both lexical and
  resolved command directories so symlinks cannot hide active config when the
  command has no test-path selector. Parallel xdist `addopts`
  make cold witness unavailable, so the full-suite path remains authoritative.

## Further reading

- [`docs/DESIGN-GUIDE.md`](docs/DESIGN-GUIDE.md) — the *why* behind every
  decision: the three evidence tiers, the rigor ladder, the adapter
  protocol, the boundary with `ciu`, and more.
- [`nyxloom-trove/decisions.md`](nyxloom-trove/decisions.md) — the *what*,
  one line per decision, in the order they were made.
- [`nyxloom-trove/STATE.md`](nyxloom-trove/STATE.md) — current project
  state: what's merged, what's next, and known gaps recorded honestly
  rather than silently dropped.
- `src/assay/schemas/verdict.schema.json` — the verdict artifact's JSON
  Schema, shipped as data. Read this if you're building a consumer that
  reads assay's output without depending on assay's own code.

## Testing

`run-gate` is the canonical test entrypoint — `run-gate --list`
discovers the declared lanes; definitions live in `run-gate.toml`.
See [`../run-gate-project/CONSUMERS.md`](../run-gate-project/CONSUMERS.md).

There are two test trees. Judge tests (`tests/`, plus `analysis/tests/`) are organized by
component under `tests/core/`, `tests/adapters/<lang>/` and `tests/parsers/`, and
`tests/core/test_import_contracts.py` enforces the import boundaries between components and that
no judge test reaches into the other tree; the rules are in the DESIGN-GUIDE section
"Component boundaries and test layout". Tooling tests (`gate/tests/`: the gate script, the B105
checker, the wheel and zipapp, packaging, lane-config drift) run only in the `tester-unified`
gate; the B105 qualification lanes collect `tests/` alone.

### CLI diagnostics

All parser help, usage, missing-argument, unknown-argument, and configuration
diagnostics begin with `ASSAY <version> — declared-lane judge` as line 1 at
every lane and analysis verb depth, using the existing metadata-backed
`assay.__version__`. The top-level `assay --version` probe prints exactly one
`assay <version>` line to stdout, exits 0, and writes nothing to stderr.
The version probe does not change the output behavior of other commands. See
the [design guide](docs/DESIGN-GUIDE.md#top-level-version-compatibility) for
why it is a separate identity probe from lane execution.

When retained R0 output names a failed test, `assay run` reports the first
recognized failure in its summary and in the R0 claim's unstructured
`detail`. A nonzero effective pytest failure limit (`--maxfail`, `--exitfirst`,
or `-x`) on a coverage lane produces an advisory on stderr because early
stopping can leave the coverage artifact incomplete; `--maxfail=0` clears an
earlier fail-fast setting, and later settings take precedence. The lane remains
valid. Detection is limited to the `pytest` executable or Python's initial
`-m pytest` form; options after `python -c` or a script path are not treated as
pytest flags. See the [R0 failure
diagnostics and coverage warning design](docs/DESIGN-GUIDE.md#r0-failure-diagnostics-and-coverage-fail-fast-warning).
