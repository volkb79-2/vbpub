# Consuming Assay from another repository

**Inside vbpub?** This doc is for a genuinely separate repository. A project
living in this same monorepo (cmru, ciu, anything under `scripts/`) should
read [`INTERNAL-CONSUMERS.md`](INTERNAL-CONSUMERS.md) instead — it installs
from the bind-mounted worktree with no pin, for reasons that doc states
plainly. The rest of this file assumes you are outside that boundary.

Assay is a release artifact, not an estate-only source import. A consumer can use either
the wheel or the matching zipapp from one immutable `assay-v*` GitHub Release. The wheel is
the normal integration; the zipapp is the zero-install option for a gate image that already
has Python.

## Capability document

`assay capabilities --json` prints the closed capability document without reading a
project file; `--json` is accepted for explicitness and the same document is the
default output. It requires the `assay_analysis` package in the complete wheel or
zipapp. The capability and lane-inventory contracts are **SPEC CON-030** and
**SPEC CON-040**. Consumers must recognize the schema they accept and refuse an
unknown schema.

For verdict outcomes and their exit codes, use **SPEC VER-010**, **SPEC VER-020**
and **SPEC VER-030**. `assay verify` has a separate validity exit contract; consumers
must still read the verdict outcome. See **SPEC CLI-050**.

## What `assay.toml` is, and what it is not (B009)

**`assay.toml` is an adapter and judgment-policy file for a project that has
adopted assay** — its coverage floors, which rigor levels it declares, its
isolation policy, and where its own entrypoints are. It belongs in the
project it judges, beside that project's source.

**It is not an estate-wide lane registry.** A project that cannot adopt assay
— host or shell tooling, anything whose "tests" are not a command assay can
judge inside a snapshot — declares its gates in its own project-root gate
script and simply does not have an `assay.toml`. Assay is invoked FROM such
scripts, at the points where it judges something, not made a precondition for
having a gate at all. "This repository must be assay-judged before release"
is a release policy, decided per project; it is not a reason to put an
`assay.toml` everywhere.

The division of labour with an orchestrator is the same one, one level up:
**`assay.toml` owns judgment; the orchestrator's own config owns
orchestration** — which lanes exist, what environment each runs in, what
artifacts are collected. In this estate that orchestrator is `run-gate`, and
its `run-gate.toml` references an assay-judged lane by name (`assay_lane`)
rather than restating the judgment.

### How consumers actually get the judge, as of 2026-09-16

Stated as MEASURED rather than as intended, because the two have differed:

| consumer | how it gets assay |
|---|---|
| `ciu` | internal source mode: its `run-gate.toml` omits `assay_command`/`pins`; run-gate installs the selected worktree's `assay/` and the verdict records the runtime version |
| `cmru` | internal source mode: its run-gate lanes install the selected worktree's `assay/`; the mutation evidence records version and source commit |
| `nyxloom` | internal source mode: its run-gate lanes install the selected worktree's `assay/` and record runtime provenance |
| `dstdns` | vendored pinned zipapp, `tools/assay/assay-6.4.0.pyz`, with a `[lanes.*.pins.assay]` sha256 block per lane |
| `assay` itself | the ordinary release gate builds its own wheel in-repo and installs it into a clean venv; B105 builds a wheel from a private exact-OID clone with the committed hash-locked offline build closure, then runs the CLI from that wheel while R0-R3 pytest snapshots import their own `src/` trees |

Thus internal consumers resolve assay from the selected worktree, while
external consumers still vendor a pinned, sha256-verified `.pyz`. Nothing is
baked into the shared image. Source mode is fresh-clone safe and needs no
network at gate time; the verdict's runtime version and source commit make the
judge attributable without duplicating an artifact pin.

A later estate direction — bake the judge into the shared gate image and keep
only a version pin per repository — is recorded in the backlog (B009 item 2)
and is **not** the shipped state. Do not write a gate that assumes it.

## Assay's own full-source self-qualification (B105)

Inside vbpub, the ordinary `tester-unified` gate stays R0-only. Maintainers
invoke the separate, more expensive full-source R0-R3 campaign when that
qualification is required. It runs in the dedicated `tester-unified`
environment, uses the exact selected worktree source, resumes native R2 from
gitignored state, and verifies its verdict before it can report success.
Use the registered commands from the same clean worktree:
`run-gate tester-unified`, followed by
`run-gate self-qualification-preflight` or
`run-gate self-qualification`. The B105 lanes execute a bare-host Assay
wrapper that launches the inner lane in a detached `tester-unified` container
with the host gates cgroup namespace visible, explicit CPU/memory bounds,
network disabled, and the whole workspace root mounted at both its physical
host path and `/workspaces/vbpub`. This keeps a linked worktree's nested path
and shared Git directory available to the container. The wrapper derives that
root from `findmnt`, checks both the explicitly configured interactive probe
parent and the gates slice through a read-only system-bus query before using
the gates slice, and verifies at least 2 GiB of point-in-time RAM headroom. It
first reads the kernel hostname, confirms Docker reports the cockpit's full
container ID, hostname, running state and actual `CgroupParent`, then compares
mount and PID namespace identities through `docker exec` so another container
with a matching hostname cannot stand in for the cockpit. The MDT template's
`initializeCommand` verifies the interactive, background, and gates units from
the host before Docker creates the cockpit. Since the cockpit has no host bus,
the later host-manager query is a tightly capped bootstrap container under that
already-verified parent. The gates slice is not used until both units are
confirmed installed. It also verifies the container
configuration; the inner gate checks that its commit and tree equal the
wrapper's recorded source. Do not run `self-qualification-gate.sh` directly or
substitute a generic private-cgroup tester container. The invoking environment
must expose Docker, `$CGROUP_PARENT_DEV_GATES`, and the trusted
`$CGROUP_PARENT_DEV_INTERACTIVE` probe tier. The wrapper does not inspect
other Docker names for admission. Gates may run concurrently; each gate's own
cgroup events, bounded operations and verdict decide whether its evidence is
usable.
The pytest command resolves `src/` inside each isolated snapshot (through
pyproject's `pythonpath = ["src", "analysis/src"]`, with no `--override-ini`) so R1
coverage and R2 mutations apply to the snapshot being judged. It collects the judge
tests in `tests/` only; the tooling tests in `gate/tests/` run in `tester-unified`
(B123). **The full lane needs a same-commit `tester-unified` pass:** run
`run-gate tester-unified` first. After a green run at a commit and tree it
writes `.assay/registered-gate/tester-unified.json` and prints
`ASSAY_REGISTERED_GATE_RECEIPT=`; the full lane's driver and the B105 checker refuse
to proceed without a receipt for the commit and tree being judged (the preflight
does not need one). The receipt lives in that worktree's ignored `.assay/` and names
its HEAD, so run both lanes in the same worktree with no commit in between: any
later commit, a docs-only or merge commit included, needs a fresh `tester-unified`
run. Docker container names do not block this lane. Run-Gate maps exit 3 to
infrastructure `ERROR`; the wrapper uses it for launch failures, timeouts and
incomplete resource evidence. For R0/R1/R3, a direct pids or memory OOM event
in the measured cgroup is a limit event. PSI and CPU throttling do not change
verdicts. A direct event never changes a completed PASS. It can turn a failed
R0 command or R1 coverage claim into an infrastructure error; an unavailable
direct-counter observation can do the same when the gate requires it. PSI or
CPU-stat sample availability alone never changes a failed verdict. If R0 never
starts, R1 also returns `ERROR/EXEC_FAILED`; its claim detail identifies the
inherited R0 termination. Correct the R0 refusal and rerun the lane. R1 coverage
arithmetic is unchanged for the same complete report, and its claim uses the
R0 command's resource window. Library callers of `execute_command()` receive
the R0 termination mapping by default. R2 keeps per-candidate resource events
and its pressure-adjusted liveness clock.
Import-break canaries require the transformed command to exit normally with a
nonzero status, the expected `COMMAND_FAILED` reason, and a matching receipt
written by the injected statement. Signal deaths, report-derived failures with
exit status zero, and failures before the statement executes are
`INCONCLUSIVE`. A lane that lints or type-checks before tests should use
`uncovered-line` when R1 is declared. Assay does not inspect output for cause
attribution. Timeouts, execution errors and missing R3 results remain
`INCONCLUSIVE`. See the
[receipt rationale](DESIGN-GUIDE.md#r3-import-break-receipt-attribution).
Observer sampling follows the lane's resolved environment, so the tester
gate's ambient socket cannot change a nested lane's result. The five
registered lanes share a Run-Gate lock and a Git-common-directory lock; no
host-wide quiet window is required. See
[host load and verdicts](DESIGN-GUIDE.md#host-load-and-verdicts).

`ASSAY_GATE_ALLOW_SHARED_HOST=1` is a compatibility no-op across the
registered gate and B105 wrappers; other values are refused. The SQL phase
starts a separate `tester-unified` container with a private
cgroup namespace and the read-only resource-observer socket, and mounts the
Docker socket only there. The observer supplies only the runner's own cgroup
ancestors required by B145. Its legacy `--allow-shared-host` flag is a no-op.
No collected judge test
reads history or tags (A-475), so both lanes use the shallow snapshot default
(`snapshot_history = "shallow"`, B128; the lanes declare no `judge.base`, so
the seed holds only the judged commit), and snapshot refs/tags are not copied.
Before these probes, the host-side driver verifies the configured gates slice
with a short, private-namespace `tester-unified` container in the trusted
interactive slice. It reads the host cgroup tree through a read-only mount and
queries systemd over the mounted system bus as UID 1003 using only `GetUnit`
and `GetProperty`; it does not mount `/run/systemd/private`, the Docker socket,
or cgprofile's control socket.
The registered gate issues its receipt only after both qualification containers
are removed; a failed removal is a failed gate, not a successful qualification.
Both container lifecycles use their recorded Docker IDs for operations and
cleanup. If Docker reports that a fixture or runner name is already in use, the
gate leaves that container untouched because it has no cidfile proving it
created the object, and reports the run as inconclusive. A confirmed refusal
before PostgreSQL launch discards the clone; an ambiguous result after a launch
attempt preserves it for recovery. The runner uses Docker `--mount` for repository and socket
binds, so a missing daemon-side source fails at launch rather than creating a
phantom directory.
The full R0–R3 Assay invocation has a 5-hour failure-only budget, following
the separate 60-minute R0/R1 preflight. The per-invocation cap can apply again
on retry, but B114 persists one campaign deadline across preflight, resume and
retry, so a new invocation cannot reset the campaign clock. The 7h30m
timeout starts only after run-gate/container startup and covers the in-container
B105 driver command; it stops before outer evidence collection. Nyxloom's
8-hour watchdog is a separate outer failsafe, not the campaign-wide deadline.
Reaching any limit is incomplete, never a candidate outcome or qualification
pass. The latest full-source attempt stopped after 15 of 3,760 candidates; an
earlier attempt stopped after 38 completions. B105 currently has no
qualification result. B114 ships the cold-witness execution and campaign
deadline support, but B118's bounded pilot and go/no-go decision must happen
before another full attempt; the target is 6 hours and the hard ceiling is 8
hours, with no increase to the approved RAM envelope. Until that work and a
verifier-accepted full report exists, do not interpret an invocation or a
resumed partial report as qualification.

When preparing coverage outside the full campaign, the registered standalone
`self-qualification-preflight` lane has a 75-minute run-gate budget and a
90-minute Nyxloom timeout. The Assay lane itself remains capped at 60 minutes;
the extra time covers admission, startup, and evidence collection.

### Scoped tooling-test review

For a targeted review of the tooling-test harness, run the supported
tester-unified lane:

```sh
run-gate tooling-tests
run-gate tooling-tests -- -k test_cancel
```

This lane runs the B105 checker, distribution, release-gate and
self-qualification launcher tests plus
`tests/core/test_docs_examples_and_vocabulary.py`. Selectors after `--` are
passed to pytest. It is the path-triggered pre-merge set for
`assay/tools/**`, `assay/gate/**`, `assay/assay.toml`, and the public documents
carrying the provisional R2 policy. A focused pass is diagnostic only; it does not
replace `run-gate tester-unified` or produce a qualification receipt. To check the
contention independence of the hung-Docker fixture, use:

```sh
nice -n 10 run-gate hang-test-contention
```

That lane runs the hung-client test 20 times with a parallel CPU burner inside
the same tester-unified container. It does not qualify Assay or create a
release receipt.

### Changed test files B573

A test file the branch adds is in no `tooling-tests` selection at all: that lane
runs a fixed list, and the lanes that run whole suites are the release-sized
`tester-unified` (`assay/assay.toml` runs `pytest tests gate/tests`) and the host
qualification lanes. So a new file was already exercised somewhere, but not by
any short pre-merge lane. Run the selected files instead of guessing at a list:

```sh
run-gate changed-tests --base origin/main
run-gate changed-tests --base origin/main -- -k test_cancel
```

The lane asks git for every file added or changed between the merge base of
`--base` and `HEAD` (`<base>...HEAD`) whose name matches `test_*.py` under
`assay/tests/`, `assay/gate/tests/` or `assay/analysis/tests/`, excluding
`assay/tests/fixtures/`, and runs those files in `tester-unified`. Deletions are
never selected and a rename is selected under its new path. The current head is
what gets tested, so commit first; the lane keeps run-gate's default clean-tree
check. Selectors after `--` are passed to pytest as well.

An empty selection is a pass that ran nothing, and the lane says so
(`changed-tests: no test file added or changed since <base>; nothing was run`).
A git failure — an unknown `--base`, an unrelated history, a tree that is not a
repository — fails the lane with no selection rather than reporting an empty one.
Like `tooling-tests`, this is diagnostic pre-merge evidence: it creates no Assay
verdict, coverage claim, or registered-gate receipt.

Its limits are worth knowing before you rely on it:

- It selects test FILES by name, so a change to a `conftest.py`, a helper module,
a fixture, or any `src/assay` file selects nothing. Those stay with
`tooling-tests` and the registered release lanes.
- An empty selection passes having run nothing: a green `changed-tests` run on a
branch that added no test file proves nothing about that branch.
- It runs in `tester-unified`. A test that needs the host qualification
environment (the real host filesystem, its slices, or its Docker socket) can
behave differently there; the host qualification lanes remain the authority.
- It does not replace `tooling-tests`: a branch that only edits a fixed-list test
still needs that lane, and a branch edit can break a contract test in another
file.

### Provisional release qualification B169 B170

For any release, CMRU's isolated `run-tests` step runs `tester-unified` first and then
`self-qualification-provisional` before it creates the release tag. Both
commands run through `tools/release-gate.sh`.
The lane runs R0, R1 over all of `src/assay` with 100% whole-target line and
branch coverage, and the R3 canary. It omits R2 and, only after the lane is
verified, records `.assay/mutation-postponed-assay.json` with
`"result": "provisional"` and tracking id B169. Its
`cmru_release_gate_version_bound` boolean is true when the protected CMRU
transaction version was received and matched, and false when no transaction
binding was applied. That marker says R2 is owed; it is not an R2 pass. Use
`run-gate self-qualification` when full R0-R3 evidence is required.
Any release is R0/R1 plus R3 and an independent review; R2 runs asynchronously
on the latest release. There is no per-version waiver window.

The gate reads the first H2 release heading after `## [Unreleased]` in
`CHANGES.md`, because CMRU runs the release gate before the tag exists. It
refuses that heading if it is malformed or unsupported, even when an older
heading is valid. CMRU passes the transaction's planned version as a protected
gate input; the heading must match it. Release tags are not consulted; R2
postponement is available for every supported stable release.

#### T3 changed-line R2 campaign (B535)

The `assay-v12.2.0` tag did not reach its R2 baseline. Its full-lane tests
leaked `git` and `sleep` descendants; the test-only repair is on main at
`367bc2abd` and must be included in the next assay release. Under the latest-
release-only campaign policy, do not retro-run 12.2.0 after it is superseded.
Run the next latest release through the native `assay-r2` lane, whose R0/R1/R2
suite keeps the existing 100% whole-target line and branch coverage floor over
`src/assay`. It reuses the full lane's isolated snapshot selection. Run-Gate
installs the selected worktree's `assay/` source as the judge (not the wheel the
B105 wrapper builds), so the judge imports the unmutated release tree; baseline
and mutants run in separate snapshots, whose `pythonpath = ["src", ...]` puts the
snapshot's `src/assay` first. Baseline and mutants use the same release tree and
tester image. The lane omits R3, has no persisted B117 campaign deadline, and
does not replace `self-qualification` or `self-qualification-provisional`.

For the first post-12.2.0 campaign, keep the changed-source candidates from
`assay-v12.1.1` through the latest release tag in one ordered ID file (placed
under the checkout's git-ignored `.run-gate/`, which the lane container can
see). The 12.1.1-to-12.2.0 plan had 362 changed-line candidates out of 8447
whole-target candidates. Candidate ids fold in the exact file bytes, so those
362 are the scope only for files the next release leaves unchanged: later
`src/assay` changes (for example `coverage_parsers/rust_lcov.py`) add
candidates, and the ID file must be regenerated against the release tag. Split
the same ID file across the two host shards, then strictly merge both stores:

```sh
run-gate assay-r2 --jobs 3 --only-candidates .run-gate/changed-source-candidates.txt --shard 0/2
run-gate assay-r2 --jobs 3 --only-candidates .run-gate/changed-source-candidates.txt --shard 1/2
run-gate assay-r2 --only-candidates .run-gate/changed-source-candidates.txt --merge-shards 2
```

The measured full-suite baseline is 595 seconds on one host flavor, not a
per-candidate measurement. If every one of 181 candidates ran the whole
baseline, three workers would need about ten hours per shard; this is an
estimate, and the other host flavor has no Assay measurement yet. Candidate
fail-fast stops after the first failing assertion once the unmutated baseline
has passed. Run-Gate adds resume and progress reporting to the native lane.
`assay-r2` declares no `candidate_ram`, so the memory guard falls back to
`memory / jobs_max` (1 GiB per worker); that is an estimate until measured.
This path does not call the B105 wrapper, so it avoids that wrapper's current
`/workspaces/vbpub` restriction without changing the command-backed full lanes.

Once the bare-host wrapper starts for the full or provisional lane, it removes
an old postponement marker before its dirty-tree and cgroup-capacity checks. A
Run-Gate admission refusal can happen before the wrapper starts, so that
refusal retains the previous marker. Do not use marker presence alone as a
current result: require a successful Run-Gate result bound to the same source
tree. A refused or failed current attempt does not make an older marker current.

**Host and time precondition:** reserve the provisional lane's 210-minute
Run-Gate budget after the ordinary self-hosted release gate, plus startup and
evidence-collection time. Other gates may run concurrently. The 2 GiB B105
launch reserve and configured gates cgroup must still be available; CPU or
storage contention may delay the work until a bounded operation reports an
incomplete result. Incomplete R0/R1/R3 work is Run-Gate `ERROR` and can be
retried. Run-Gate holds the configured Assay shared resource lock while this
lane runs; that lock serializes Assay lanes only.
`ASSAY_GATE_ALLOW_SHARED_HOST=1` is a compatibility no-op. CMRU's
`--dry-run` previews a transaction without executing `run-tests`, so it cannot
prove cgroup capacity or lane admission.

### Judgment-fact fragment for the rigor-evidence record: `assay analyze export` (B227)

```bash
assay analyze export --verdict .assay/verdict-r2.json [--progress .assay/progress-r2.jsonl] \
  --lane r2 --file assay.toml --expected-commit "$REVIEW_HEAD" [--project NAME] --out rigor/r2.assay.json
```

The command first runs the same verification as `assay analyze verdict` (schema, internal consistency, expected
commit, no `--allow-dirty` override) and then writes one `urn:vbpub:rigor-fragment:1` document of kind `assay-lane`.
It reads the verdict and, optionally, the lane file and progress file. It never runs a lane and never imports the
library that owns the fragment schema; the schema is a published contract (vbpub `libraries/rigor-record`).

| Fragment field | Source |
|---|---|
| `project`, `project_tree` | `--project` (default: lower-cased name of the lane file's directory); `git rev-parse <commit>:<project dir>` (the root tree when the lane file is at the repository root) |
| `lane`, `judged_commit`, `verdict_sha256` | the verdict's lane and commit; sha256 of the verdict file bytes |
| `outcome`, `reason` | the lane outcome mapped to `PASS`, `FAIL` or `ERROR` (`NO_MEASUREMENT`, `INCONCLUSIVE` and `BUDGET_EXCEEDED` are `ERROR`); the verdict `reason_code`, `null` exactly when the outcome is `PASS` |
| `config_sha256` | sha256 of the canonical JSON of the lane file's `schema_version` and the `[lanes.<lane>]` table |
| `judge` | `judge_provenance` (version and wheel or zipapp digest), `assay-judge-identity/N`, `urn:assay:schema:verdict:N`. A verdict without `judge_provenance` (a source checkout or an editable install) is refused |
| `coverage` | the R1 claim: line percentage, branch percentage, floors, excluded line count. Branch percentage is 0 with a floor of 0 when the coverage format cannot report branches. `null` when R1 was not judged |
| `canary` | the R3 claim: mechanism, targets, mapped outcome; `null` without R3 |
| `r2` | the R2 claim: candidate counts, the six bucket counts, `score = killed / (killed + survived)` (`null` when nothing was decided), `worker_counts`, `profile.status_counts`, survivors; `null` without R2 |

Since B228 (rigor-evidence A-1a) the fragment also carries three additive keys. They are optional in the schema (a
fragment without them reads as "no level above R0 is judged, no declared paths"), and assay always writes them:

| Fragment field | Source |
|---|---|
| `claims` | the verified claim set: `[{rigor, outcome}]`, one per computed claim of the verdict that `verified_by_assay` marks, ordered R0..R3, `outcome` mapped as above. **The only source of R1, R2 and R3 for a consumer:** a section (`coverage`, `canary`, `r2`) is never evidence of a level on its own, and a claim whose level was not measured is listed with outcome `ERROR` while its section is `null`. An unverified claim is absent. R4 is outside this vocabulary and not carried. A consumer reads "the verdict proves level L" as: `L` is in `claims` with outcome `PASS` |
| `inputs` | the lane's declared out-of-project inputs: `isolation.link_paths`, repository-top-relative, sorted (`[]` when none). Their directory contents are included in native-R2 judge identity. Symlinks that leave a linked directory are not followed. A linked directory the tests write into changes identity and makes the next resume miss. Content can change during the digest scan, producing a digest of a state that never existed (possibly a prior state), so a stored kill or survivor can be reused. |
| `judged_paths` | the project-relative paths the lane judges: `judge.source_roots`, sorted (`[]` for a lane without a judge) |

This section and `analysis/tests/fixtures/rigor/schemas/rigor-fragment-1.json` are the normative text and the canonical
copy of the `assay-lane` fragment; consumers vendor the schema from here.

Rules a consumer can rely on:

- **No resource numbers.** Memory, CPU, IO and time distributions belong to the lane runner; the fragment carries only
  `profile_status_counts` from the verdict.
- **Survivors** are sorted by file, line and candidate id. Each carries the `first_failing_test` of the closest killed
  mutant in the same file (smaller line wins a tie), or `null` when that mutant has none or its test id cannot be
  represented. Up to 500 are listed; with more, `listed` holds the first 500 and the full list is written next to the
  fragment as `<out>.survivors.json` (canonical JSON, its sha256 in `survivors.sidecar_sha256`).
- **`--progress`** is read only for the newest run at the judged commit: `campaign.started_at` is the run header's
  start, `campaign.completed_at` the last event's `emitted_at`, and `candidates.resumed` the sum of `resume` events
  (capped at `executed`). Without it, `campaign` is `null` and `resumed` is 0.
- **Archived verdicts are refused.** A verdict older than the current schema fails with `VERDICT_SCHEMA_ARCHIVED`
  (exit 1, no file); the record assembler reports the lane as an error with that reason.
- **Output** is canonical JSON (sorted keys, 2-space indent, final newline), at most 256 KiB, and never overwrites an
  existing file. Every string in it matches the schema's closed patterns; a value that does not (for example a judge
  version with a local build suffix) is refused rather than emitted.
- The command prints a JSON summary (`fragment`, `fragment_sha256`, `outcome`, `reason`, and the sidecar path and
  digest when one was written) and exits 1 on any refusal.

Assay's tests carry the schemas and two golden fragments under `analysis/tests/fixtures/rigor/`. The `assay-lane` part
of `rigor-fragment-1.json` is assay's to change (additively); the shared `rigor-common-1.json` and the `run-gate-lane`
part are copies of their owners' files. Rerun `analysis/tests/test_analysis_rigor_export.py` after any change.

### Cold-witness R2 (B114)

Cold-witness mode is an explicit opt-in for the supported native Python pytest
command shape. `assay plan` checks whether a lane can use it. Assay derives the
mutation command by removing only its recognized coverage options and adding
`-p no:pytest_cov`; it preserves the declared test selection and order. The
coverage and no-coverage baselines must collect the same ordered node IDs. That
collection equality crosses command variants; hook and runtime proofs are
command-local. A cold candidate matches the no-coverage R2 baseline, and a
declared fallback matches the coverage baseline. The two baseline hook
fingerprints intentionally differ because pytest-cov is loaded only by the
declared command. Each baseline must finish its complete suite with both the
pytest session and process exit status equal to zero; a hook cannot mask a
baseline failure. Cold proof accepts
pytest's built-in hooks and the reviewed
Hypothesis 6.169.0 hooks only when their module source digest, distribution
ownership, plugin identity, function and wrapper flags match. The declared
fallback may also use the exact reviewed pytest-cov 7.1.0 hooks. These versions
and module digests are the current reviewed implementations; another version
or changed source cannot establish a cold kill or survivor.
Other Hypothesis versions or module digests are refused for cold-witness
evidence until reviewed. If a baseline refuses for an unsupported hook,
stderr reports its name only when the closed hook-name field is valid; malformed
or missing name evidence is reported as unavailable, and hook names stay out of
verdict JSON.
Pytest's built-in HookImpl callables are captured before initial conftests
load; built-ins created later are accepted only when their class and source
callable match that early snapshot. A callable replacement is unsupported even
if it preserves the prior hook fingerprint.
Assay's own generated receipt hooks and their code objects are captured before
candidate conftests load as well. The reviewed Hypothesis and pytest-cov code
objects are pinned too; replacing one in place makes the attempt unsupported,
even when its visible fingerprint stays the same.
When liveness is active, six pinned hooks from the materialized liveness
plugin are tied to the selected plugin path: `pytest_configure`,
`pytest_runtest_logstart`, `pytest_runtest_logreport`,
`pytest_runtest_logfinish`, `pytest_sessionfinish` and `pytest_unconfigure`.
Their HookImpls, functions, code objects and globals are checked. A candidate
that replaces one while preserving its visible fingerprint cannot certify a
cold kill or survivor.

There is one compatibility exception for
`tests/conftest.py::pytest_sessionfinish`: Assay accepts that hook only when
the path is the root `tests/conftest.py` and
`ASSAY_B105_COVERAGE_SOURCE`, `ASSAY_B105_COVERAGE_ARCHIVE_DIR`,
`ASSAY_B105_SOURCE_COMMIT`, and `ASSAY_B105_SOURCE_TREE` are all absent. This
exception also applies to consumer projects. The hook must preserve pytest's
session exit status; if it changes that status, the receipt cannot prove a kill
or survivor. Any other unreviewed hook makes the proof unavailable.

Before injecting the witness plugin, Assay checks `addopts` in recognized
pytest config files from both the lexical and resolved command directories and
their ancestors, plus directories named by test-path arguments and their
resolved paths. This includes pytest 9's
higher-precedence `pytest.toml` and `.pytest.toml`, `[tool.pytest]` in
`pyproject.toml`, and the earlier INI formats. An xdist setting such as
`-n auto`, malformed config, an unresolved path selector, or `--pyargs`
disables cold witness for that lane. Assay separates recognized option values
such as `-k` expressions and `-p` plugin names from test paths. Unknown option
arity, `--rootdir`, `--confcutdir`, or an unresolved bare selector also disable
cold witness; the declared full-suite path remains available. Plan the lane
after changing pytest config so the capability result reflects the current tree.

A `witness-cold` kill means one test-call failure was verified and the ordered
manifest confirms the failing node was reached. Tests after that call are
explicitly unrun; they could independently fail, hang, or crash. A passing cold
run that completes with matching proof is a survivor after the full transformed
no-coverage command. An uncertain cold attempt gets one fresh full declared
command; only its proven result supplies the outcome. If pytest-cov is present
on that declared command, its reviewed hooks must be the only unsupported hooks
and must match the coverage baseline. This is an existential kill witness, not
a claim that the whole suite ran. A fallback kill requires both a failed-call
witness and declared-command evidence matching the coverage baseline. The
witness may occur before the end of the started prefix when pytest continues
running later tests. The default R2 behavior is unchanged when the flag is
absent.

For a native Python pytest lane, inspect the plan, persist a deadline for the
campaign, then pass both the resume/progress paths and the deadline into the
run. The example uses a one-hour budget; choose a deadline that matches the
lane's approved campaign budget:

```sh
lane="worker_lane"
campaign="worker-r2"
deadline=".assay/campaign-deadline-${campaign}.json"
manifest=".assay/r2-manifest-${lane}.txt"

assay plan "$lane" --cold-witness
assay campaign init --campaign "$campaign" --lane "$lane" --hours 1
assay run "$lane" --resume \
  --progress ".assay/progress-${lane}.jsonl" \
  --campaign-deadline "$deadline" \
  --cold-witness --r2-manifest "$manifest"
```

The example omits optional `--wheel-sha256`, so its deadline does not bind a
wheel digest. Supply that flag when the campaign requires an artifact binding;
B105 supplies it. The deadline binds the exact commit, tree, tool version, lane
and ordered candidate plan, plus the wheel digest when supplied. Keep it with
the resume state for every retry; a retry does not receive a new clock. Assay
writes the ordered manifest under the requested path. The independent verifier
checks the receipt fields, and B105's report checker additionally binds the
transform, committed lane/config and manifest to the exact source revision. See the
[cold-witness design](DESIGN-GUIDE.md#cold-witness-r2-b114).
For B105, the wheel uses the captured commit timestamp as
`SOURCE_DATE_EPOCH`. Before retry work begins, its driver compares the
persisted wheel digest and refuses a mismatch before installing the run
closure, planning, preflight or R2. After campaign initialization or reuse, it
checks the persisted digest again. The checker reads the report, plan,
tester-unified receipt, deadline and manifest through bounded no-follow
regular-file descriptors. Report, plan and receipt limits are 64 MiB, 16 MiB
and 4 KiB; final-component symlinks and special files are refused. It validates
D1-D4 before parsing the R2 plan, then checks the selected ordered-plan digest.
The checker validates the shipped report schema on the same parsed JSON object
it uses for source and plan checks; a separate `assay verify` run cannot certify
a later read of the report. For a complete R2 result, all six terminal outcome
buckets must contain every candidate in the ordered plan exactly once. Missing,
duplicate or foreign outcomes are refused even when their aggregate counts match.

Before starting R2, the full gate runs the registered R0/R1 coverage
preflight against the same commit. To run that check by itself while preparing
the 100% whole-source coverage floor:

```bash
cd assay
run-gate self-qualification-preflight
```

A red preflight is a verified failure report and stops the full gate before
mutation begins.

### Native R2 resource-limit observation (B145)

For the shared R0/R1/R2/R3 credit and blocking rules, see the
[Host load and verdicts design](DESIGN-GUIDE.md#host-load-and-verdicts). This
section gives the native R2 observation contract and consumer setup.

Native R2 requires visible cgroup v2 event counters and limit configuration
through the hierarchy. These checks are separate from the mutation score:
R2 measures whether tests detect changed code, while B145 guards against
mistaking a resource-limited test failure for a kill. B145 is not a CPU or
memory usage profile. Serial runs sample these counters at the candidate and
visible active ancestors around each started full candidate command. Parallel
runs use a coordinator-owned ledger of every candidate-window boundary, and
include each positive delta in every window that overlaps it. The [parallel
candidate guide](#native-r2-parallel-candidate-windows-pr1b) shows how to
enable that mode. Bounded native pilots continue to require `--pilot-jobs 1`.
`assay analyze plan-estimate --workers N` only projects runtime; it does not
run candidates and may use a larger worker count:

| Counter | What it detects |
|---|---|
| `pids.events:max` | A process or thread creation was refused at a `pids.max` boundary. |
| `memory.events:max` | Memory use approached `memory.max`; reclaim may succeed. Assay records it as telemetry, and it does not invalidate a candidate by itself. |
| `memory.events:oom` | A memory allocation reached the cgroup OOM condition. |
| `memory.events:oom_kill` | An OOM killer killed a process belonging to the cgroup, including a global OOM kill. |
| `memory.events:oom_group_kill` | A cgroup group-OOM kill occurred. |

Assay also reads `pids.max` and `memory.max` along the visible path, checks
that required counters exist for finite limits, and compares the cgroup path,
controller availability, mount identity, and localevents mode across the
candidate window. A change to this identity makes the window unobserved.
Configured `pids.max` and `memory.max` values are tracked separately: changing
a value leaves the window observed and preserves its monotonic event evidence.
Candidate progress reports changed values in `resource_limit_changes`, with
one advisory line. Every `candidate` progress event includes
`resource_limit_changes`, an empty list when no configured values changed. The
full hierarchy preflight still refuses before any candidate when required
counters are unavailable.
Assay requires read-only cgroup mounts and checks that the candidate cannot
write `cgroup.procs` on itself or an ancestor. These checks are needed because
an ancestor may impose a stricter effective limit than the container's own
cgroup reports. A leaf showing `pids.max = max`, for example, can still have
a fork refused by a finite parent `pids.max`.

These are event checks, not measurements of current or peak usage. A
`memory.events:max` increment is retained as telemetry when reclaim lets the
command continue; it does not invalidate the mutation result without an OOM
event. Observed `pids.events:max` or OOM-related events are inputs to the shared
termination classifier: a clean PASS remains `survived`, while a non-clean
test failure accompanied by a failure-relevant event becomes `crashed`, even
when a current-run failed-call report is present. A PASS with a signaled
leader is `crashed`; only a PASS with an exited leader is `survived`.
Timeout, hang, process-tree, and external-signal precedence follow the same
classifier. The bounded pilots record `memory.events:max` under their
configured envelope. B145 does not use `pids.current`, `memory.current`,
`memory.peak`, CPU usage, or `memory.events:high` to decide whether a mutant
was killed. Those measurements can help explain runtime or pressure, but they
do not by themselves establish that a test failure came from resource
enforcement.

Assay reads the candidate's regular `pids.events` and `memory.events` files
and its local event files, then reads each visible ancestor's
`pids.events.local` and `memory.events.local`. The local sample catches an
increment between the sequential reads. A sibling's event can change a shared
ancestor's hierarchical count without changing its local count, so a
hierarchical-only ancestor delta does not invalidate an unaffected candidate.
A positive local failure-relevant event in an ancestor's own counter, with no
positive candidate delta, counts conservatively as a limit hit for that
candidate. This includes a candidate counter that is unavailable throughout
the stable window. The event may be shared with other work at the ancestor,
but the candidate window overlapped a real limit event, so kill credit is
withheld. A hierarchical-only ancestor delta does not count because it can
originate in a sibling subtree. A changed path, mount identity, controller
file, missing endpoint, or uncomparable window is recorded as unobserved telemetry; a
configured limit-value change preserves observation. A PASS with a signaled
leader is `crashed`, including when its command reports PASS.
On mounts using `pids_localevents` or `memory_localevents`, the
candidate's ordinary file for that active controller is local; Assay then
requires the candidate cgroup to have no child cgroups. It binds the mount
mode and event-file availability across the candidate window. The
hidden-ancestor observer must implement
resource-observer contract 2 and return both scopes. Assay refuses contract 1
rather than treating hierarchical counters as local. The minimum supported
daemon release is cgprofile 1.0.0. See B155 in the
[Assay backlog](../nyxloom-trove/4-backlog.md) and the
[Linux cgroup v2 documentation](https://docs.kernel.org/admin-guide/cgroup-v2.html)
for the hierarchy and event-counter semantics.

Native R2 does not infer support from a numeric kernel-version floor. It probes
the active cgroup mount and requires `pids.events.local` and
`memory.events.local`, or a verified `pids_localevents` or
`memory_localevents` mount option that makes the corresponding regular event
file local. This capability check accounts for distribution backports and
mount configuration. If the required local evidence is absent, preflight marks
only R2 `NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE`; completed R0/R1 claims
remain, and independent R3 can still run. `assay plan` and
`assay lanes --json` report the observed availability.

Do not move a tester container outside `$CGROUP_PARENT_DEV_GATES` to avoid
ancestor checks. A higher placement does not remove all host limits, can put
the gate outside its governed resource tier, and violates the host's gate
placement policy. Assay should support containers within a slice hierarchy;
the event attribution, not host placement, needs refinement.

Assay resolves the cgroup of the thread running the
candidate sampler from `/proc/thread-self/cgroup`, so threaded cgroup v2
placements do not inherit the process leader's identity. It checks the mount ID
of the opened hierarchy and every opened counter/limit file against the
selected cgroup2 mount in `/proc/self/mountinfo`; it reads each file through
the descriptor whose mount ID it checked. An ancestor overmount that redirects
those paths therefore refuses the lane. It also checks capabilities from
`/proc/thread-self/status`, since a worker's capabilities can differ from the
process leader's. The counter inventory and shared-ancestor behavior are
described above. Keep Docker lanes in a private cgroup namespace; do not use
`--cgroupns=host` as a workaround. Assay first reads
its local cgroup view. If that view specifically proves ancestors are hidden,
a caller may explicitly provide `ASSAY_RESOURCE_OBSERVER_SOCKET` for a
trusted observer-only Unix socket. The endpoint must bind the request to the
caller's peer credentials and native thread ID, derive the cgroup itself,
return a complete verified ancestry, and expose no control verbs. Assay's
registered launchers read the host endpoint from `CGPROFILE_OBSERVER_SOCKET`,
mount its parent directory read-only at the identical path, and pass the same
endpoint as `ASSAY_RESOURCE_OBSERVER_SOCKET`. Run-Gate's environment reader and
lane passthrough are WP-E3; the Netcup runner's export is WP-R1. Those caller
integrations are separate work and are not added here. The host directory must
be `root:root 0755`;
the socket inode's GID is the observer access group. A missing endpoint fails
with its variable name and the remedy. There is no translated path, allowlist,
or old-layout fallback. Never mount the separate control endpoint: a read-only
bind does not make its protocol read-only. Assay's launchers never mount or
stat that endpoint; Run-Gate carries its control-GID preflight because it opens
the endpoint for control requests. The observer supplies verified ancestry and
event-counter evidence; it is not a performance-profile stream.

Assay's tester launchers read the host Docker GID from
`ASSAY_GATE_HOST_DOCKER_GID` first, then `MDT_HOST_DOCKER_GID` from host-setup.
Set the latter in the host environment before running a plain-host gate, for
example `export MDT_HOST_DOCKER_GID=999` (replace this example with the host's
numeric Docker group GID). The optional explicit override takes precedence;
both values must be positive decimal GIDs, and a malformed override refuses
instead of falling through. If neither is present, launch refuses and names
both variables. The Docker API socket's GID is not a fallback because a proxy
or relay may own it with an unrelated access group. The endpoint directory is
not a GID source. The observer socket GID must be
nonzero and different from Docker; Run-Gate also requires it to differ from
the control socket GID.

### Assay release-gate host

Choose where Assay's two CMRU release gates run by setting
`ASSAY_RELEASE_GATE_HOST` to `local`, `v1001`, or `r1002` before starting the
release transaction. The variable is required; there is no default. For
example, to delegate the gate commands to `v1001` while keeping the complete
CMRU release transaction on the controller:

```bash
export ASSAY_RELEASE_GATE_HOST=v1001
cmru release assay
```

The two gate commands are `tester-unified` and
`self-qualification-provisional`. With `local`, the wrapper runs the existing
local commands. With a remote host, it invokes the repository's `remote-gate.py`
in attached mode and the runner transfers a Git bundle of the candidate HEAD.
The controller keeps its SSH credentials and verifies the collected
`meta.json` SHA against `CMRU_RELEASE_GATE_COMMIT`, then requires a `PASS`
verdict from `result.json`. A failed lane returns its lane exit code. The
remote run ID includes the candidate commit, lane and compact UTC timestamp.

**Release gate environment.** Besides the required host selector, the wrapper
needs a remote-gate host table and an output directory. It resolves each from
the first source that supplies it:

1. `REMOTE_GATE_HOSTS` and `REMOTE_GATE_OUT` when you export them;
2. the controller's own configuration, read read-only through
   `scripts/controller/lib.sh`: `CONTROLLER_REMOTE_HOSTS_FILE`, else
   `CONTROLLER_HOSTS_FILE` (made absolute against `CONTROLLER_HOME`), and
   `CONTROLLER_REMOTE_OUT`, else `$CONTROLLER_HOME/remote-gates`;
3. `remote-gate.py`'s own defaults, unchanged from before.

A value you set is never silently replaced when it is unusable: the wrapper
refuses. One exception: a `CONTROLLER_HOSTS_FILE` that resolves to
`$CONTROLLER_HOME/hosts.local.json` (the controller's default, also when written
relative) and does not exist means the controller configures no host table, even
when you stated it. `remote-gate.py`'s default then applies. A `controller.local.env` it cannot read is likewise a refusal, not a
fall-through, and the refusal quotes that file's own last error line. The
controller configuration is read only while one of `REMOTE_GATE_HOSTS` and
`REMOTE_GATE_OUT` is unset, so an explicit pair still runs on a machine whose
controller file is broken.

Before any remote work the wrapper checks every setting and, if anything is
missing or unusable, refuses once (exit 2) with one `  - <problem>` line per
finding, so a single run names everything that has to be fixed. Every problem
names its source -- `REMOTE_GATE_HOSTS`, `CONTROLLER_REMOTE_HOSTS_FILE`,
`CONTROLLER_HOSTS_FILE`, `CONTROLLER_REMOTE_OUT`, `CONTROLLER_HOME/remote-gates`,
`remote-gate.py DEFAULT_HOSTS`, `remote-gate.py DEFAULT_OUT` -- as in
`host table from remote-gate.py DEFAULT_HOSTS is missing: <path>`. `HOME` must
be set because `remote-gate.py` reads `~/.ssh` and its own default host table.
`ASSAY_RELEASE_GATE_HOST` keeps no default at all: which host takes the load is
a decision, not a fallback.

The combined refusal covers the remote host's settings only: the host selector,
`ASSAY_RELEASE_GATE_HEARTBEAT_S`, the host table, the output directory and
`HOME`. A local host (`ASSAY_RELEASE_GATE_HOST=local`) execs the ordinary local
lane and never reads or validates any of them. Two checks stay separate refusals
with their own exit codes, and they are judged at different points: a missing
`remote-gate.py` is checked BEFORE the settings (exit 3 -- the wrapper cannot
locate the module whose defaults it would import), while the CMRU binding
(`CMRU_RELEASE_GATE_COMMIT` unset or malformed, and a commit that does not
match the worktree `HEAD`) is judged AFTER them, so a run outside CMRU hears
what is wrong with its settings first.

One cause reaches two exit codes, and deliberately so: if `mktemp` cannot create
its temporary file, the controller-configuration reader deliberately stops at
once with exit 3 (`cannot create a temporary file to read the controller
configuration`), because it cannot resolve a source the run may depend on; the
`remote-gate.py` defaults loader instead adds
`cannot create a temporary file for the remote-gate.py defaults import` to the
combined refusal (exit 2), because it supplies only a fallback and the run can
still report every other unusable setting in the same attempt. Read the message,
not only the number: both name the temporary file, and neither reports a path
nothing supplied. A broken `TMPDIR` therefore costs one exit 3 attempt when the
controller configuration is needed and one exit 2 attempt when only the module
defaults are left, and an operator who fixes `TMPDIR` fixes both.

While a remote lane runs, the wrapper prints one progress line per interval to
stderr,
`assay release-gate: waiting for remote run <run> on <host> (<elapsed>s)`.
`ASSAY_RELEASE_GATE_HEARTBEAT_S` sets the interval (an integer from 30 to 1500,
unset meaning 300); anything else is refused with exit 2, and the interval is
refused in the same combined message as the other settings. The lines keep the
CMRU step's own no-progress watchdog (1800 s by default) from ending a lane that
is merely quiet, without changing the lane's exit status: the wrapper still
returns the remote lane's code and still cancels the remote run on `INT`/`TERM`.

After R0/R1, B148/A-494 applies the same local-first observation rule before
any selected native candidate starts: a configured observer can satisfy it
only when the local reader specifically proves ancestors hidden. Without a
usable local view or explicit observer, Assay records
`NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE` for R2 and keeps the R0/R1
claims. Independent R3 can still run. This is the fail-closed capability
preflight. After it succeeds, a later observer loss or unstable before/after
window is candidate telemetry: Assay emits one advisory line, records
`resource_observation.status = "unobserved"` and the reason in progress and
resume state, omits that candidate's optional `resource_limit_evidence` from
  the v20 verdict, and continues the campaign. A PASS with an exited leader
remains `survived`; a PASS with a signaled leader is `crashed`. A FAIL
without resource evidence counts as `killed` only when a current-run pytest
failed-call witness records a normal exit status of 1 and process-tree evidence
proves a clean leader exit; otherwise it is `crashed`, including a bare
nonzero exit or a shell-wrapped signal status such as 137. A positive
failure-relevant resource delta always makes a non-PASS candidate `crashed`,
even when a failed-call report is present. A positive resource event during a
clean PASS with an exited leader remains `survived`; `memory.events:max` alone
is telemetry. A positive delta during a completed saved-witness replay
discards that optimization and falls back to the full command with a new
resource window; a replay execution error propagates. Every visible
cgroup2 mount exposing the hierarchy must also be read-only. Assay checks the
underlying `cgroup.procs` inode permissions on the candidate cgroup and all
ancestors, since a read-only mount alone does not block
`CLONE_INTO_CGROUP` into an existing child. The candidate must not have the
permissions or capabilities to write those files. An overmount that shadows a
sampled cgroup path also refuses native R2. There is no Assay config switch for
this. This protection observes cgroup v2 events; it does not observe
per-process limits such as `RLIMIT_NPROC` or `RLIMIT_AS`, so consumers must not
rely on it to distinguish failures caused by those limits. A candidate window
whose cgroup identity changes is marked unobserved, with its reason in
progress and state. Configured limit-value changes preserve the window and
appear in `resource_limit_changes`.
`memory.events:max` remains telemetry at ancestors too and does not block the
candidate by itself. A hierarchical-only ancestor change does not block the
candidate. To inspect unobserved candidate windows after a run:

```bash
jq -c 'select(.event == "candidate" and .resource_observation.status == "unobserved") | {candidate_id, resource_observation}' .assay/progress-r2.jsonl
```

To inspect configured limit values that changed while the window remained
observed:

```bash
jq -c 'select(.event == "candidate" and (.resource_limit_changes | length > 0)) | {candidate_id, resource_limit_changes}' .assay/progress-r2.jsonl
```

If the full preflight refuses, fix the runner's cgroup visibility or
process/memory limit pressure, then rerun. If the lane budget expires before a candidate's full command
starts, it stays `budget_exceeded`. Replacement
materialization or a saved-witness replay may already have run. The zero-duration
sample shared by `budget_exceeded` entries is taken after already-submitted work
finishes; it does not bracket or describe that earlier work and does not prove
that no earlier work ran. Resume records created before B155's `/10` judge
identity are automatically cold starts because the scope-attribution rule
changed. Ingested third-party R2 reports have no local candidate process and
do not carry these counters. See the
[design rationale](DESIGN-GUIDE.md#native-r2-cgroup-resource-limit-events-b145).

### Native R2 cgroup observation (B148/A-494)

Native R2 needs the complete cgroup v2 ancestor hierarchy B145 uses to
separate a test failure from a process or memory limit event. After the R0/R1
measurements and before any selected native candidate starts, Assay checks the
same local-first reader. If a private cgroup namespace hides ancestors, a
caller may explicitly configure a trusted observer-only socket with
`ASSAY_RESOURCE_OBSERVER_SOCKET`. Run-Gate does not supply this variable or
mount the observer directory; the caller must pass the variable and provide any
required read-only mount at the identical path. Assay consults the socket only
after the local reader specifically proves that ancestors are hidden. Do not
use `--cgroupns=host` or mount cgprofile's control socket as a workaround. If neither the local view
nor the explicit observer can provide the required hierarchy, Assay writes
`NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE` on the R2 claim. Completed
R0/R1 claims are retained, and independent R3 may continue.

That no-measurement result applies only before the first candidate starts. If
the observer disappears, the hierarchy changes, or a shared-parent
failure-relevant event becomes ambiguous during a candidate window, Assay
marks that window unobserved, records the reason in candidate progress and
state, prints one advisory line, and continues. For R2, PASS stays `survived`;
a FAIL without a complete current-run failed-call witness is `crashed`, not kill
credit. A process-tree cleanup failure still takes precedence over a later
counter-read failure. Run-Gate maps the pre-candidate
`CGROUP_OBSERVATION_UNAVAILABLE` refusal to gate `ERROR` only
when every other claim and external evidence entry passes. An independent
budget stop remains `BUDGET_EXCEEDED`; an independent product failure,
inconclusive result, or other `NO_MEASUREMENT` remains `FAIL`. Malformed claim
or evidence records become `ERROR`.

Check the candidate selection without running R0:

```bash
mkdir -p .assay
assay plan unit --json --file assay.toml > .assay/plan-unit.json
```

The plan's `resource_observation` object reports `applies_to =
"selected_candidates"` when the bounded selected native candidate set needs
the counters, plus `available` and `reason` from the full probe. An empty
selection, ingested R2, unsupported discovery, or candidate-limit refusal
does not require local candidate counters. `assay lanes --json` reports the
ambient probe as `applies_to = "conditional_native_r2_candidates"`; this is
conditional because inventory does not discover a plan. For lanes that do not
use native R2, `applies_to` is `"none"` and availability is `null`.

If discovery fails while cgroup observation is unavailable, R0 remains
unstarted. Assay keeps lane-wide discovery errors under their own reason; an
R2-only `MUTATION_DISCOVERY_FAILED` is included in the cgroup refusal detail
because the verdict schema does not permit that code on the R0 claim.

Do not retry an unchanged hidden-ancestor run without changing its observation
path: configure the trusted observer fallback or provide a complete local
view while retaining the test container's private namespace. Assay does not
silently select a namespace setting or add a lane option that substitutes for
kernel visibility. This advice is for the pre-candidate preflight refusal.
Candidate-time observation loss is recorded as unobserved telemetry and does
not stop the campaign. See
the [design rationale](DESIGN-GUIDE.md#native-r2-cgroup-observation-b148a-494).

From a clean Assay worktree, capture the gate output under `.assay/` so it does
not dirty the judged tree:

```bash
cd assay
mkdir -p .assay
if run-gate self-qualification >.assay/self-qualification-gate.log 2>&1; then
  cat .assay/self-qualification-gate.log
else
  status=$?
  cat .assay/self-qualification-gate.log
  exit "$status"
fi
```

The gate writes `.assay/verdict-self-qualification.json` and
`.assay/progress-self-qualification.jsonl`, plus
`.assay/coverage-self-qualification-preflight-snapshots/` with one reserved
`attempt.<id>/` directory per preflight attempt. Its raw coverage.py JSON
filename includes the captured source commit and tree, so a corrected commit
gets a separate archive and cannot reuse an earlier baseline's evidence. The
attempt directory remains in place to prevent a retry from reusing its name.
The full mutation lane does not write candidate coverage into this archive
directory.
The gate itself runs the selected worktree's installed CLI against each report
and independently checks its expected commit, lane, rigor, PASS outcome,
producer exit, and wheel provenance before printing
`ASSAY_SELF_QUALIFICATION_VERIFIED=1`. To inspect the artifact again from the
Assay checkout, run:

```bash
PYTHONPATH=src python -m assay.cli verify .assay/verdict-self-qualification.json
```

The recheck validates artifact consistency; the registered gate result and its
exact commit/tree markers remain the qualification evidence. Preserve the
report and captured log with those markers after the gate completes. For why
this work is separate from the ordinary release lane, see the
[B105 design](DESIGN-GUIDE.md#full-source-self-qualification-b105).

**Forward note.** Long asynchronous lanes (mutation campaigns, fuzzing) are
planned as ordinary assay lanes with large budgets, triggered remotely and
invoked through the same project gate script; the bounded-long-judgment
shape is the multi-target canary, which ships — see
[Declare more than one canary probe](#declare-more-than-one-canary-probe-targets-and-aggregation-b007).

## Leftover judge temporary directories (B571)

A judge creates temporary directories under the system temporary root (`TMPDIR`,
which run-gate usually points into the repository's `.run-gate/`) with these
prefixes: `assay-ff-preflight-`, `assay-liveness-`, `assay-mutation-witness-`,
`assay-p23-`, `assay-plan-seed-`, `assay-stmtpos-` and `assay-witness-`. Assay
writes `.assay-owner.json` into each and keeps a lock on that file; if it cannot,
or the judge is killed before the file is in place, the directory is never
removed. A
judge that ends normally removes its directories; a killed one leaves them
behind. At the start of a later run or plan with the same temporary root, assay
removes a directory directly under that root only when it has one of these
prefixes and a readable marker, no process holds the lock, and it is older than
the lane budget its owner recorded. Everything else stays: directories without a
marker (including those left by earlier releases), directories of lanes without a
budget, symbolic links, and directories of other users. A line on stderr reports
any removals or failures. One sweep starts no new removal after 30 seconds; a
later run continues. A failed removal does not change a verdict.

## Automatic Git maintenance in Assay's own Git commands (B147)

No lane or tester-image configuration change is needed. Run the lane as usual:

```bash
assay run unit
```

Assay replaces the environment of its own Git child processes, so image-level
Git settings do not reach them. It pins `maintenance.auto=false`,
`maintenance.autoDetach=false`, and `gc.autoDetach=false` directly on those
commands. This does not change the consumer repository's `.git/config` or the
Git configuration used by a separate process launched by the lane command.

## Obtain and verify an immutable release

Download one named release's wheel and `release-manifest.json`, then verify them before
installation. Obtain `gate/distribution/release_wheel.py` from that same immutable tag's source
archive; it is stdlib-only and deliberately runs before Assay is installed:

```bash
python3 release_wheel.py verify \
  --wheel assay-<version>-py3-none-any.whl \
  --manifest release-manifest.json \
  > requirements.assay.txt
python3 -m pip install --require-hashes -r requirements.assay.txt
```

Use a concrete tag/version in automation. A floating release lookup is a policy decision for
your updater, not something Assay guesses. The manifest binds the wheel name, PEP 440 version,
and SHA-256; `pip --require-hashes` then checks the same bytes it opens.

If installing into a gate image is undesirable, download the release's matching `assay-*.pyz`
and its `.sha256` sidecar, verify the sidecar, and invoke it directly:

```bash
sha256sum -c assay-<version>.pyz.sha256
/opt/tester-venv/bin/python tools/assay/assay-<version>.pyz lanes --file assay.toml
```

The zipapp is useful for hermetic CI because it has no runtime dependencies. Its test command
still needs the project's test tools in the gate environment.
Check the installed judge before invoking a lane:

    assay --version

The command prints `assay <version>` on stdout and exits 0 without running or
loading a lane.

## Add a lane, then gate it

Copy [`../templates/consumer-assay.toml`](../templates/consumer-assay.toml) to the consumer
repository as `assay.toml`. Start with the exact existing test argv as an R0 lane. That gives
one schema-validated, machine-readable result without claiming coverage or mutation evidence.

```bash
assay lanes --file assay.toml
assay run unit --file assay.toml --verdict-json .assay/verdict-unit.json
assay verify .assay/verdict-unit.json
```

Treat the `assay run` exit code as the gate decision and retain the JSON verdict as CI evidence.
`assay verify` validates an existing verdict; it is not a substitute for running the lane.

Adopt R1 only after the existing command can produce a real coverage artifact for the selected
source roots **and** the lane declares `[lanes.<name>.isolation]` (below — required the moment a
lane claims R1, R2 or R3; a lane that omits it refuses to load with `BAD_LANE_CONFIG` and no
further explanation, so declare it in the same edit that adds `rigor = [..., "R1"]`, not after).
Adopt R2 and R3 deliberately: mutation and canary runs execute isolated snapshots and are most
valuable on changed high-risk code, but cost materially more time and scratch disk. Set a small
`max_mutants` and a lane budget first; expand only after observing real runs.

When lanes share allowed environment names, declare an explicit project table
`[defaults].env_passthrough` and omit the lane-level key where it adds nothing.
The list is policy you write down: Assay has no built-in passthrough names, and
fixed `env` values may not overlap the effective allowlist. See the
[design rule](DESIGN-GUIDE.md#5-defaults-doctrine-dstdns-agents-42a-applied).

## Declare your snapshot selection

Every lane that claims R1, R2 or R3 must add an `[isolation]` table — there is no default and no
inference from where `assay.toml` sits, and an R0-only lane must *not* declare one (it never
snapshots, so a declared policy there is inert config and refused). Two closed values:

<!-- assay-doc-example:skip reason="fragment -- shows only the [isolation] table shape, not a complete lane; the whole-target and monorepo examples below are the complete, load-bearing lanes" -->
```toml
[lanes.unit.isolation]
snapshot_selection = "repository"
```

`"repository"` materialises the whole resolved commit and is the right choice for almost every
project: nothing to declare beyond the one line above, and it is what every R1+ lane has always
run against.

Choose `"repository-minus-unsafe-symlinks"` only when `"repository"` refuses your lane with
`ERROR`/`GIT_FAILED` naming a tracked symlink whose target is absolute or escapes the repository
— typically a monorepo neighbour's deliberate fixture or a vendored container artifact with no
relationship to your own source. See
[the worked monorepo example](#a-monorepo-lane-omitting-declared-unsafe-symlinks) below for the
full shape, what the refusal looks like, and the maintenance obligation it creates.

Both values are recorded verbatim in the verdict's `snapshot_policy` object, so a reviewer can
tell a full-repository verdict from an omission-mode one without re-running anything.

### Optional CoW storage for P22 snapshots (CW8/CW9)

No `assay.toml` setting is needed. A host or lane wrapper may set
`MDT_COW_ROOT` to an existing canonical directory on a btrfs mount owned by
the non-root user running Assay. Assay validates that mount and uses cowtree's
cheap-clone operations when available: it verifies and seals one base tree,
then creates an independent clone for each execution unit. Replacement files
are unlinked and rewritten inside that unit, then the clone is verified before
declared links are planted. The sealed template is never passed to the lane
command. If cheap tree cloning is unavailable, Assay keeps the packed-object
reflink path. A valid area whose backend is not btrfs keeps the existing
file-copy path with one advisory line. If the variable is absent, Assay uses its existing file-copy
path and cowtree emits one INFO line. An invalid configured area, insufficient
admitted space or a failed required clone refuses the lane; Assay does not
silently change to a weaker storage path.

For a host that already provides such an area, keep the fact in the wrapper
environment rather than adding it to lane policy:

```sh
# Replace this value with the existing user-owned btrfs area on this host.
export MDT_COW_ROOT=/path/to/your/btrfs-area

# Run the same R2 lane and commit with separate resume stores and progress files.
lane='your-native-r2-lane'  # Replace with a native R2 lane from assay.toml.
COWTREE_MODE=off assay run "$lane" --file assay.toml --resume \
  --state-dir .assay/state-copy --progress .assay/progress-copy.jsonl
COWTREE_MODE=auto MDT_COW_ROOT="$MDT_COW_ROOT" assay run "$lane" \
  --file assay.toml --resume --state-dir .assay/state-cow \
  --progress .assay/progress-cow.jsonl
```

The CoW and copy commands judge the same committed manifest and should produce
the same candidate buckets. Use separate state and progress locations so one
run cannot reuse another run's pilot records. CoW does not change snapshot
selection or history. See the [design rationale](DESIGN-GUIDE.md#the-optional-cow-workspace-affects-storage-not-snapshot-identity).

### Shallow seeds, full-history opt-in, and project limits (B101)

The private seed is **shallow by default**: it contains the judged commit and,
when a comparison base was resolved before snapshot preparation, that base as
well. Assay writes those exact commit OIDs to `.git/shallow` in the seed and
in every materialized baseline or replacement. This is different from the
source checkout: a shallow, grafted, promisor or alternates-backed source is
still refused as `ERROR`/`GIT_FAILED` (see the Go gotchas below), because assay
cannot inventory a source whose object identity is incomplete.

Use the lane-level `snapshot_history = "full"` only when the command itself
walks ancestry or names an older commit. Tags and refs are not preserved in a
snapshot, and assay resolves changed-line bases before snapshot creation, so
ordinary R1/R2/R3 lanes should keep the shallow default.

**Candidate materialization cost on a copy-on-write workspace (B219/B220/B222).**
The sealed template's Git index is refreshed once before it is sealed, so a
clone that keeps inode numbers and timestamps (a btrfs snapshot) lets every
`git status` validate by `lstat` instead of hashing the whole worktree; a clone
that does not keep them still hashes and stays correct. The lane key
`isolation.verify_clone` chooses how much of the clone proof runs per candidate:
`"tiered"` (default) proves the template completely once, repeats the complete
clone proof for the first and every 25th clone, and otherwise checks only the
replacement's identity (HEAD, index tree, the blob at the replaced path, the
replaced file's bytes and mode) and bounds the child closure from the seed's
recorded totals plus the objects the replacement adds. `"full"` keeps the
complete per-clone proof and the complete closure walk. The post-command dirt
check (`status`, untracked scan, HEAD) runs for every candidate in both modes,
and the limits fire at the same thresholds in both. The measured cost on a
7.6k-file repository was 173.6 MB read and 2.31 s per candidate before the
change (`materialize-experiment-REPORT.md`, variants a and a2).

**Per-worker tmpfs trees (B223).** `isolation.materialize = "tmpfs-worker"`
(default `"cow"`) removes the cold-cache read of every fresh clone: each mutation
worker thread owns one tree under `isolation.tmpfs_root` (default `/dev/shm`),
copied once from the sealed template and proved in full on its first candidate.
Per candidate only the mutated file is written; afterwards that file, the index,
`HEAD`, any planted `link_paths` and the loose objects the replacement commit
added are restored, and the whole tree is scanned against its pristine map
(type, mode, size, mtime, link target). What a candidate ADDED is removed; what
it changed or deleted makes Assay discard the tree and rebuild it for the next
candidate, so residue never reaches a later candidate and no verdict changes.
The post-command dirt check still judges every candidate first. Measured on a
7.6k-file repository (variants d and d2 of `materialize-experiment-REPORT.md`):
0 bytes read and about 0.16 s materialize per candidate against 173.6 MB and
2.3 s. Memory: one tree is the template's size (about 175 MB for that
repository), charged to the container's `--memory` as shmem and swappable when
zswap is on; `jobs` workers hold `jobs` trees. A directory that is not a tmpfs
or ramfs, a template above `tmpfs_max_mib`, too little free space for one more
tree, or a write error is not a failure: that candidate and the rest use the
clone path and one advisory is written to stderr. The baseline, nested
materializations and a non-copy-on-write workspace always use the clone path.
Residue that appears after the scan (a process that outlives its command)
cannot be seen; the command runner owns process cleanup, and a tree that ever
scans unclean is dropped.
Run-gate side: Docker's `/dev/shm` is 64 MiB, so a lane that selects this mode
needs a larger memory-backed mount in the container: `--shm-size=<N>` (or
`--tmpfs /dev/shm:rw,exec,size=<N>`, or `tmpfs_root` pointing at another tmpfs
mount) with N at least `jobs` times the tree size plus headroom, and still under
the lane's `--memory`. Run-gate has no lane key for this yet (filed in its
backlog as RG-163).

The history policy and the project-level object ceilings are adopted together
in the same `assay.toml` commit. This is a complete lane file shape you can
copy and adapt:

```toml
schema_version = 2

[defaults]
env_passthrough = ["PATH"]

[isolation]
dirty_ignore = ["nyxloom-trove/**", ".assay/**"]

[isolation.limits]
max_total_tree_blob_bytes = 536870912

[lanes.unit]
scope = "S1"
rigor = ["R0", "R1"]
enforcement = "gate"
argv = ["pytest", "-q", "--cov=src", "--cov-report=json:cov.json"]
env = {}
budget = "5m"
allow_argv_append = false

[lanes.unit.isolation]
snapshot_selection = "repository"
snapshot_history = "full"

[lanes.unit.judge]
language = "python"
source_roots = ["src"]
fail_under = 100.0
allow_excluded = false
base = "HEAD~1"

[lanes.unit.judge.coverage]
format = "coverage-py-json"
artifact = "cov.json"
```

Omit `[isolation.limits]` to use the shipped defaults. Every limit is a
positive integer; `*_bytes` values are uncompressed logical bytes,
`max_total_tree_blob_bytes` counts unique blobs in the judged tree, and it
cannot exceed `max_total_object_bytes`. Limits are project-wide so `assay
plan` and `assay run` cannot silently choose different transfer policy. The
lane schema remains `2`, but an older assay rejects these new keys, including
`[defaults]`: repin the consumer before committing them. Project defaults are
the first entries in the effective list; lane entries follow, with duplicates
removed in first-occurrence order. The verdict's `env_passthrough` records that
effective list, even when an allowed name was absent at runtime.

`dirty_ignore` uses repo-top-relative POSIX globs, shared with native R2's
`identity_exclude`. It records matching pre-existing dirt on the verdict; it
does not admit changes to the loaded `assay.toml`. An unignored path still
refuses a snapshot lane unless the operator supplies `--allow-dirty`:

```bash
assay run unit --allow-dirty --verdict-json .assay/verdict.json
assay plan unit --allow-dirty
```

The flag applies only to R1+ snapshot lanes; R0 remains strict. The verdict's
`worktree_integrity.overridden_dirty_paths` is accepted, with an explicit
warning, by `assay verify` but is refused by `assay analyze receipt` by
default. `run-gate --allow-dirty` is a separate outer clean-tree policy;
run-gate does not forward or reinterpret it as assay's flag.

## Scope a changed-lines lane to one file (B141)

In a monorepo, a lane can own a single file when a neighboring package's
changed lines need different tests. `source_roots` is relative to the
directory containing `assay.toml`; an existing regular file selects only that
exact declared path, and the path must reach it without traversing a symlink.
If the file is aliased, declare its resolved in-project path directly. Sibling
files and sibling symlinks pointing to it stay out of R1 and native R2
changed-line selection. An ingested R2 report must name that same lexical file
path too; resolving a sibling symlink onto the file does not make the sibling
part of the lane's evidence. Directory roots can still use an in-project
directory symlink because their containment is checked after resolution.

```toml
schema_version = 2

[lanes.dns_zone]
scope = "S1"
rigor = ["R0", "R1"]
enforcement = "gate"
argv = [
  "pytest", "tests/dns/test_zone.py", "-q",
  "--cov=packages/dns/src", "--cov-report=json:coverage.json",
]
env = {}
env_passthrough = ["PATH"]
budget = "5m"
allow_argv_append = false

[lanes.dns_zone.isolation]
snapshot_selection = "repository"

[lanes.dns_zone.judge]
language = "python"
source_roots = ["packages/dns/src/zone.py"]
fail_under = 100.0
allow_excluded = false
base = "origin/main"

[lanes.dns_zone.judge.coverage]
format = "coverage-py-json"
artifact = "coverage.json"
```

The gate refuses a missing file, an absolute path, a file path traversing a
symlink, a file absent from the judged commit, or a path resolving outside the
project root. An ignored or untracked local file does not count: commit it
before running the lane, or point `source_roots` at a tracked source file. A
directory continues to select its descendants as before.
See the [design rule](DESIGN-GUIDE.md#file-scoped-source-roots) for exact
membership and containment behavior.

If a disposable or vendored Go module root is where `assay.toml` must live,
the lane file itself must be tracked in that checkout, or matched by a
**committed** `.gitignore` rule. `.git/info/exclude` cannot hide it from the
whole-repository dirty check (A-177/A-290). A generated checkout therefore
needs the file copied in, `git add assay.toml`, and committed before invoking
the lane; removing it afterward is cleanup, not a way to make an uncommitted
run pass.

## Run the lane somewhere other than the project root: `cwd` (B043)

A monorepo app's own tooling — `npm run`, `go test ./...` inside a module,
`cargo` — resolves its configuration from the directory it is invoked in, not
from the repository top. Before schema v9 the only way to say that was a shell
wrapper:

<!-- assay-doc-example:skip reason="a one-line ANTI-pattern being argued against, not a lane; the loadable monorepo lane using cwd is in the dependency-closure section" -->
```toml
argv = ["bash", "-c", "cd applications/webapp-ui-react && npm test"]   # don't
```

That wrapper costs three real things. `argv[0]` becomes `bash`, so assay's
`MISSING_EXTERNAL_TOOL` preflight checks for `bash` and never for `npm`.
`allow_argv_append` becomes meaningless — an appended argument lands after the
closing quote, not on the inner command. And shell quoting sits between the
lane file and what actually ran, which `argv_effective` then records opaquely.

Declare the directory instead:

<!-- assay-doc-example:skip reason="the two keys under discussion, quoted on their own; the whole loadable lane using cwd is in the dependency-closure section" -->
```toml
[lanes.ui_unit]
cwd = "applications/webapp-ui-react"
argv = ["npm", "test"]
```

**The grammar.** Repository-top-relative, forward slashes, no leading `/`, no
`..`, no `.` or `.git` component — and it must name a real directory. Anything
else is `ERROR`/`BAD_LANE_CONFIG` at load, naming the key and the path.

**The commit-bound refusal.** One further refusal happens later, at run time,
and names the commit: `cwd` must be a directory **the resolved commit's own
tree contains**. Assay decides that from the commit's tree, not by looking at
the snapshot directory — so it is a statement about what you committed, and
nothing standing in the snapshot for another reason can satisfy it. A `build/`
or `dist/` directory your `.gitignore` covers is the usual way to hit this.

Be precise about what that does and does not promise. A snapshot's *committed*
content is exactly the commit's, but a snapshot is not only committed content:
`link_paths` (§ "Linking a dependency closure into the snapshot", below) is a
declared, recorded way to put working-checkout content into it as symlinks. So
"absent from your commit" does **not** by itself mean "absent from the
snapshot" — an untracked `deps/` that the same lane also links is present
there, as a link into your checkout. What assay guarantees is the thing that
actually matters for `cwd`: your command runs in a directory the commit
contains, never in one reached through such a link, and therefore never in
your own working tree. `cwd` and `link_paths` naming the same path is refused
outright, at load, naming both keys — a linked path is by rule untracked and a
`cwd` is by rule tracked, so no commit can satisfy both. A link *beneath* the
`cwd` (`cwd = "app"` with `link_paths = ["app/node_modules"]`) is the ordinary,
supported shape and is unaffected.

**Where it applies.** The lane command, every R2 candidate re-execution and
every R3 canary run — all of them, always the same resolved directory. There
is no way to have one of them disagree with the others.

**What it does NOT re-root.** Everything else in a lane file stays
project-root-relative, whatever `cwd` says — one path grammar, one meaning
per path (A-271):

| stays project-root-relative | why it matters |
|---|---|
| `judge.coverage.artifact` | the reservation is armed before the command runs, from the project root |
| `judge.mutation.artifact` / `equivalence_artifact` / `kill_signal_artifact` | same reservation discipline |
| `judge.source_roots`, `judge.targets`, `judge.canary.target`/`judge.canary.targets` | these name repository content, not a working directory |
| `infrastructure` facts | resolved in the invoking context, before any snapshot exists |

So a lane with `cwd = "applications/webapp-ui-react"` writing coverage into
that app still declares
`artifact = "applications/webapp-ui-react/.assay/coverage-final.json"`, with
the prefix, even though its command writes `.assay/coverage-final.json`
without one. That is deliberate: the two paths are read by different parties
at different times, and giving them one grammar is what keeps a path in a
verdict meaning the same thing wherever it appears.

`environment_command` is likewise unaffected. It probes the INVOKING
environment before any snapshot work (see [Add a lane, then gate
it](#add-a-lane-then-gate-it)); it is not the lane command and keeps the
invoking working directory.

**In the verdict.** A lane that declares `cwd` records `cwd_declared` at the
verdict's top level, beside `argv_declared`. A lane that declares none records
*no key at all* — never `"."`. `assay lanes --json` exposes the same value as
`"cwd"` (`null` when undeclared), so a gate tool can preflight the directory
without parsing `argv`.

## Stop a flaky exit code from failing a green suite: `result_report` (B078)

By default assay judges your lane's command by its **exit code**: 0 is a
pass, anything else is `FAIL`/`COMMAND_FAILED`. That is the right default and
it is not changing.

It has one measured blind spot, and you will know if you have hit it: **every
test green, and a non-zero exit anyway.** run-gate RG-45 reproduced this 5/5
against vitest 3.2.7, whose internal worker↔orchestrator RPC heartbeat
(hardcoded at 60s, with no config knob) trips under host-wide CPU contention,
throws as an unhandled error, and sets `process.exitCode = 1` *after* the
reporter has already written a complete, all-green report.

If that is your lane, tell assay where your runner's own structured report
lands and it will judge **that** instead:

```toml
schema_version = 2

[lanes.ui_unit]
scope = "S1"
rigor = ["R0"]
enforcement = "gate"
argv = [
  "npx", "vitest", "run",
  "--reporter=json",
  "--outputFile=vitest-report.json",
]
env = { CI = "true" }
env_passthrough = ["PATH", "HOME"]
budget = "20m"
allow_argv_append = false

[lanes.ui_unit.result_report]
format = "vitest-json"
path = "vitest-report.json"
```

Two things have to line up, and nothing else: your argv writes the report
(`--reporter=json --outputFile=...` — native vitest, no plugin), and
`result_report.path` names the same file.

**`path` is relative to the directory your command runs in** — the lane's
`cwd` when it declares one, the project root otherwise — because that is what
`--outputFile` itself resolves against. Git-ignore it: it is this run's own
output, exactly like a coverage artifact.

**On an R0-only lane, declare a path whose directory already exists.** Assay
reserves the file before your command starts. Inside a snapshot — which every
lane declaring R1, R2 or R3 runs in — assay owns the checkout and creates the
report's parent directory for you, so any path works. On an **R0-only** lane
the command runs in your own working tree, which assay will not create
directories in, so a path like `.assay/vitest-report.json` works only once
something else has created `.assay/`; until then the lane behaves exactly as
if it had no declaration at all. A path at the project root, as above, always
works on both. Assay also **removes any pre-existing file at that path**
before the run — so name a file your test runner owns, never a source file.

### What assay does with it

A report only counts if it is **verified complete**: it parses, it carries
vitest's own top-level `success` field (its presence is the "this run
finished" marker — the *value* is not trusted, since it comes from the same
orchestrator whose internal error is the problem), and it reports more than
zero tests. Then its own failure count decides, in both directions:

| Report | Exit code | Verdict |
|---|---|---|
| complete, 0 failures | non-zero | **`PASS`** — the case this exists for |
| complete, 0 failures | 0 | `PASS` |
| complete, ≥1 failure | 0 | **`FAIL`** / `COMMAND_FAILED` |
| complete, ≥1 failure | non-zero | `FAIL` / `COMMAND_FAILED` |
| absent, truncated, wrong shape, or 0 tests | any | the exit code alone, unchanged |

The last row is the important one. A missing or half-written report is
exactly what a genuine crash leaves behind — a hard kill, an OOM-kill, a
segfault — so it can never be read as evidence *for* a pass. This can only
ever cost you a pass you would otherwise have been given; it can never grant
you one you had not earned.

### How to tell, from a verdict, that a report overrode an exit code

The verdict schema does not change, `assay`'s own exit codes do not change,
and no new `reason_code` exists — this changes *when* `COMMAND_FAILED` fires,
never what it means. **The wrapped process's exit code is not a verdict
field** and never has been; it appears only in the progress stream's
`command_finished` event, which exists when you pass `--progress`.

What the verdict does carry is the command's **output tails**, and that is
enough to detect the override:

> **A `PASS` carrying `result_stdout_tail`/`result_stderr_tail` is a `PASS`
> that overrode a non-zero exit code.** An ordinary green run omits both
> fields entirely — a `PASS` has no failure output to keep — so their presence
> on a `PASS` means the command exited non-zero and a verified-complete report
> overruled it. The tails are the failing run's own output, which is what you
> want to read when auditing one of these.

If you want the exit code itself, run the lane with `--progress PATH` and read
`command_finished`.

**`format = "vitest-json"` is the only format today.** `pytest-json-report`
and `go test -json` readers are planned as separate checkpoints; declaring
either now is refused at load, on purpose, rather than silently ignored.

## A whole-target floor: a coverage gate that survives a docstring-only change

Ordinary R1 judges the `base..HEAD` diff, so "fixing" a method by editing only its docstring
changes zero executable lines and a changed-line floor demands nothing of the method body. If your
gate needs to prove a specific, owned module stays fully covered *regardless of what the diff
touches* — the case a method-reconciliation program runs into first — declare `judge.mode =
"whole_target"` instead. It takes no base, so it runs from any commit including `main`
post-merge, and it judges exactly the files you name, never a directory expansion.

```toml
schema_version = 2

[lanes.redirect_chain]
scope = "S1"
rigor = ["R0", "R1"]
enforcement = "gate"
argv = ["python", "-m", "pytest", "tests/unit/test_redirect_logic.py", "-q", "--cov=common.redirect_chain", "--cov-branch", "--cov-report=json:.assay/coverage.json"]
env = {}
env_passthrough = ["PATH"]
budget = "10m"
allow_argv_append = false

[lanes.redirect_chain.isolation]
snapshot_selection = "repository"

[lanes.redirect_chain.judge]
language = "python"
source_roots = ["libs/common/src"]
fail_under = 100.0
allow_excluded = false
require_branch = true
mode = "whole_target"
targets = ["libs/common/src/common/redirect_chain.py"]
# judge.base is FORBIDDEN here -- a whole-target lane resolves no diff at ANY
# tier, so recording one would imply a comparison that never ran. This holds
# for every language and every rigor, R2 included (A-325): `mode` selects the
# SCOPE both R1 and R2 judge under, so a whole-target R2 mutates the declared
# files whole and never reads a comparison commit either.

[lanes.redirect_chain.judge.coverage]
format = "coverage-py-json"
artifact = ".assay/coverage.json"
```

Run it exactly like any other lane — `assay run redirect_chain --verdict-json .assay/verdict.json`
— from a clean tree on any commit, `main` included. The resulting verdict's `judgment.r1` records
`mode: "whole_target"`, `targets: ["libs/common/src/common/redirect_chain.py"]`, and
`require_branch: true`: the effective policy that actually judged, not merely what the lane file
declared. The coverage payload's `covered`/`executable`/`branches_covered`/`branches_total` cover
every line and arc of `redirect_chain.py` as reported by the artifact — not the diff — so a
docstring-only commit still measures the whole module, and a method whose body regresses below
`fail_under` fails the gate even though nothing about it "changed" in `base..HEAD`. If the target
is absent from the coverage artifact, or present with zero executable lines (the `--cov=` typo /
never-imported-module failure mode), the lane refuses `NO_MEASUREMENT`/`TARGET_NOT_MEASURED`
naming the target, rather than silently passing 0/0.

**Before running it, gitignore what your test tooling writes, not only the declared artifact.**
`coverage.py` writes its own `.coverage` data file into the working directory even when
`--cov-report` sends the rendered report elsewhere — inside the snapshot that file is untracked
and unignored, so assay's post-command dirt check correctly refuses the lane. The refusal reads
as `NO_MEASUREMENT`/`DIRTY_TREE`, which looks exactly like "you have uncommitted work", not "your
coverage tool left a data file behind" — the same class of opaque diagnostic B006(b) exists to fix
for `UNREADABLE_ARTIFACT`, one layer over, and it costs a debugging round the first time it bites.
At minimum, for a Python lane:

```text
.coverage
.coverage.*
.assay/
__pycache__/
.pytest_cache/
```

Commit that `.gitignore` in the same change that adds the lane, before the first `assay run`.

Assay honors a **committed, per-directory** `.gitignore` for untracked output,
so the blanket `.assay/` entry above is sufficient — you do not need one
narrow pattern per artifact type. It deliberately does not honor
`.git/info/exclude` or any global/system/configured exclude source: those
live outside the committed tree, so a personal ignore rule there could hide
real untracked source with nothing else reporting it. Modified and staged
tracked files remain dirty regardless of any exclude source.

### When your deployed library code lives under `tests/`: `judge.allow_test_path_targets`

Assay refuses to whole-target-judge a file its language adapter calls a test
path — for Python that is anything under a `tests/` segment, plus any
`test_*.py` or `conftest.py`. Grading the tests is exactly the vacuity
`whole_target` exists to close, so that veto is right for a path swept out of
a diff, where nobody has vouched for it.

A `judge.targets` entry is not a swept path. If your repository keeps
**deployed library code** under a `tests/` tree — harness modules that are
`COPY`-ed into a container image and run as a real service, a fixture-contract
library other services import — that code is production-shaped, has no test
runner of its own, and is therefore the code most likely to accumulate
unexercised branches. Declaring `judge.allow_test_path_targets = true` asserts
"the paths I named are library code despite their location":

```toml
schema_version = 2

[lanes.harness_lib]
scope = "S1"
rigor = ["R0", "R1"]
enforcement = "gate"
argv = ["python", "-m", "pytest", "tests/unit/test_harness_lib.py", "-q", "--cov=tests._harness.seeded_targets.variety", "--cov-branch", "--cov-report=json:.assay/coverage.json"]
env = {}
env_passthrough = ["PATH"]
budget = "10m"
allow_argv_append = false

[lanes.harness_lib.isolation]
snapshot_selection = "repository"

[lanes.harness_lib.judge]
language = "python"
source_roots = ["tests"]
fail_under = 100.0
allow_excluded = false
require_branch = true
mode = "whole_target"
targets = ["tests/_harness/seeded_targets/variety.py"]
# Without this line the lane refuses ERROR/BAD_LANE_CONFIG naming the target
# and the test-path gate -- `variety.py` matches on the `tests/` SEGMENT, not
# on any test-filename convention.
allow_test_path_targets = true

[lanes.harness_lib.judge.coverage]
format = "coverage-py-json"
artifact = ".assay/coverage.json"
```

The resulting verdict's `judgment.r1` carries `allow_test_path_targets: true`
beside `mode` and `targets`, so a reviewer reading the artifact alone can see
that a graded target was one assay would otherwise have refused. Like
`allow_excluded` and `require_branch` beside it, that field records the
**declared policy**, not whether the relaxation was exercised: a lane that sets
the flag and happens to name no test path still records `true`. A lane that
does not set the flag writes no such key at all — `false` is spelled as
absence, and every verdict written before this flag existed stays valid
unchanged.

Four things the flag deliberately does **not** do:

| | |
|---|---|
| It does not relax the **changed-line sweep**. | A `changed_lines` lane over a diff touching the same file still skips it. Those paths come from a diff and nobody vouched for them; there is no argument you can pass to change that. |
| It does not admit a file whose own **filename** is a test filename. | `tests/_harness/test_lib.py` and `tests/_harness/conftest.py` are still refused *with* the flag set, and the refusal says so. The flag is a claim about a directory's contents, never about a file that names itself a test. Same split in every adapter: `__tests__/helper.ts` yes, `helper.test.ts` no. |
| It does not relax the **other five** target gates. | Symlink, source-root containment, regular-file, excluded-directory and adapter-recognised-source all still apply, with or without it. |
| It does not relax **anything at R2 that R1 keeps strict**. | Whole-target mutation (`rigor = ["R0","R1","R2"]` under `mode = "whole_target"`) honors the *same* flag on the *same* terms — the two tiers resolve one declared `judge.targets` list, so one declaration governs both and they cannot disagree about it. R2's own gate applies the identical directory/filename split and refuses a test-*filename* target with or without the flag. |

The flag is legal only on an **R1 lane in `whole_target` mode** — declaring it
anywhere else is refused at load. R1 specifically, even for a lane whose real
interest is R2: R1 is the tier that writes `judgment.r1.allow_test_path_targets`,
so an R2-only lane would relax its own target gate with nothing in the verdict
admitting it, which is the auditability the flag exists to provide. Declare
`rigor = ["R0", "R1", "R2"]` and both tiers honor the one declaration.

## Run a non-qualifying native-R2 pilot (B118)

Use a pilot to measure a deterministic subset of a native R2 plan before
committing to a full campaign. This is measurement only; it does not qualify
B105. The selector requires the JSON from `assay plan --json`
for the current Git HEAD and tree, and refuses a dirty checkout. It reads the
source files named by that plan, checks every row's `source_sha256`, and records
the plan commit, tree, raw plan digest, and selected IDs in its report. A plan
from an older commit is refused even when its planned source files are
unchanged:

When a pilot stops before candidate execution, inspect the JSON summary emitted
by `assay run` (or the file where you redirected it) and read
`claim_diagnostics` for bounded R0/R1/R2 claim details. For a recognized
test failure, the R0 detail names the first failing test; `detail_dropped_bytes`
shows whether the text was truncated. Claim statuses and reason codes continue
to carry the outcome; diagnostic text adds context.

### Registered pilot and survivor-screen gates

Use the registered lanes for reviewable gate evidence:

```sh
run-gate b110-pilot
run-gate b110-screen
```

`b110-pilot` initializes a two-hour campaign after building the exact commit,
then plans and selects candidates inside that campaign. It runs the selected
subset with one serial pilot job, cold witnesses, resume state and a progress
stream. Native R2 candidate event windows share cgroup counters, so they cannot
overlap. Campaign initialization, planning, selection, Assay execution, report
checking, final source/deadline checks and completion markers share a hard
90-minute per-invocation cap. Planning and selection are bounded by the
remaining campaign deadline. Assay execution and evidence checks use the time
left after setup and selection; a timeout allows at most 30 seconds for process
termination. The persisted campaign deadline
is the absolute two-hour bound across retries. Exit 6 is a
complete pilot measurement, including when
candidates survive; it is not an R2 pass or B105 qualification. Before the
launcher starts Assay, it pins the admitted `.assay` directory so campaign,
candidate, state, deadline and progress paths stay bound to it through the
run. The gate then reports completion only after an independent checker
recomputes the selected IDs
from the exact source plan and validates the summary's in-memory current-sweep
`judge_sha256`; the candidates progress event and every candidate state record
must match that value. Its `/2` summary records the effective declared and
transformed R2 command, configuration digest, and coverage/R2 baselines. The
gate retains `.assay/r2-manifest-b110-pilot.txt` with the summary. The checker
recomputes its ordered collection digest, requires candidate collection facts
to match the appropriate baseline, and requires every kill witness to name a
  collected test. It also validates each v17 `process_tree_evidence` object from
resumable state before accepting the terminal outcome: killed, survived and
equivalent require a normally exited leader and no outliving descendants;
timeout and hung records must prove the corresponding timeout-killed leader.
It validates candidate elapsed and phase evidence and binds
CPU/RSS/phase/startup measurements between progress and state. It also
validates resource evidence, pending and resumed progress, campaign deadline,
the 90-minute attempt window and wheel digest. The 90-minute cap
includes report checking, final source/deadline checks and completion markers.
The checker writes
`.assay/b110-pilot-artifacts.sha256`; the host pins that manifest and its listed
files, copies their verified bytes into `.assay/b110-pilot-evidence/`, and
checks the snapshot index and exact file inventory. Snapshot files and
directories are read-only. A separate
`.assay/b110-pilot-evidence.receipt.json` binds the source, manifest and
snapshot-index digests; the index digest is reported as
`B110_PILOT_SNAPSHOT_SHA256`. After validating a successful run-gate
transcript, the host also writes
`.assay/b110-pilot-evidence.attestation.json`, binding that snapshot to the
transcript run ID and content digest. This durable binding remains available if
a later same-commit failed retry replaces run-gate's latest-history entry. A
retry checks and archives prior evidence before source-cleanliness and later
host-admission checks, while the successful run-gate record is still
available. Earlier host refusals exit 3, mapped to run-gate `ERROR`, so the
pass remains eligible for retry. An ineligible latest record with an unresolved HEAD does not hide
an earlier eligible pass. A
pending receipt is written before the snapshot
is published and removed only after the final receipt, snapshot and deadlines
verify. If the process stops before that cleanup, the next attempt preserves
the pending marker, snapshot and any staging directory under
`.assay/b110-pilot-evidence-incomplete/`; it does not treat those files as
completed evidence. After writing provisional completion markers, the host
reopens and rechecks the published snapshot and both deadlines. The gate exits
with failure if that final check finds a changed snapshot or expired deadline,
even if marker text was already written; command exit status determines
success. Before a retry archives a completed snapshot, the host checks its
digest against an eligible successful `b110-pilot` record and the owner-only
run-gate transcript outside the judged worktree. The transcript must contain
both the provisional snapshot digest and the host-generated digest marker
emitted after the final snapshot check. The host stages a verified snapshot,
receipt, durable version-2 attestation and a read-only copy of the verified
transcript under `.assay/b110-pilot-evidence-incomplete/`. The attestation
points to `b110-pilot-run-gate.log` and binds its content digest. The host
publishes the complete set as `.assay/b110-pilot-evidence-archive/<entry>/`
with one atomic no-replace directory rename, so the archive remains checkable
after the external run-gate log path changes. If a failed post-publication
check cannot use the incomplete area, the unverified bundle moves under the
private `.assay/b110-pilot-evidence-unverified/` fallback or a private
collision-resistant sibling. Prior-evidence quarantine uses the same fallback
when the incomplete path is unavailable or unsafe, and its quarantine marker
records the selected destination. Before the durable attestation exists,
unavailable or malformed history or transcript evidence leaves the live files
in place and returns exit 3. A later run-gate failure may replace the latest-
history entry; the persisted attestation still binds the successful transcript
to its snapshot. A valid transcript proving a different digest, an invalid
receipt or an interrupted publication is preserved before a fresh attempt;
when the incomplete path is unavailable or unsafe, the host uses the fallback
above. The snapshot
directory is the authoritative retained evidence; original attempt files stay
available for resume until a retry replaces them. Run-gate's `artifacts` list
discloses paths for inspection, but it does not guarantee that live files will
survive a retry. Retain the snapshot and its archive when you need the evidence
after another attempt.
The registered lane also discloses `.assay` so the active commit-derived
deadline (`campaign-deadline-b110-pilot-<commit12>.json`) is discoverable by
its exact name. A retry archives only a prior snapshot whose full digest
matches the successful run-gate transcript. If a publication was interrupted,
the host preserves it under `.assay/b110-pilot-evidence-incomplete/` and
proceeds with a fresh attempt. If run-gate history or its transcript is
unavailable, it leaves the live snapshot and receipt in place and returns exit
3, so the failure is recorded as infrastructure error and can be retried after
the evidence is available. A timeout,
resource-limit event, incomplete report, stale or missing artifact, or
unverified exit cannot complete the gate. The summary and Assay stderr remain
at `.assay/b110-pilot-summary.json` and `.assay/b110-pilot-run.log`; the
outer attempt log is retained at `.assay/b110-pilot-attempt.log` as wrapper
diagnostics and is not part of the pilot evidence manifest.

Retries for the same commit reuse the persisted campaign deadline and mutation
state; the progress stream appends resumable work. When piloting a new commit,
preserve the old `.assay/b110-pilot-state` and
`.assay/progress-b110-pilot.jsonl` with that commit's report (for example, move
them to names suffixed with the old commit ID) before starting. The registered
gate derives its campaign name from the source commit, but the state and
progress paths are stable and cannot be reused across commits. Keep the old
files; do not edit or delete their contents.

`b110-screen` removes any prior verdict before planning the full current
candidate inventory, then resumes a non-qualifying full-plan screen with cold
witnesses. Assay's declared lane budget caps work at 5h; the 7h10m inner
timeout, 7h15m container wait and 7h30m run-gate command timeout are
failure-only cleanup bounds within the 8h run-gate budget. Each retry keeps
the same `.assay/b110-screen-state`. Run stdout and stderr are retained in
`.assay/b110-screen-run.log`. A complete survivor result is accepted as a
measurement even when `assay run` exits 1, but only after `assay verify` and
the screen report checker confirm the verdict exit status matches the actual
run status, R0/R1 PASS, the exact ordered R2 candidate inventory for the
current commit/tree, no R2 `LANE_TIMEOUT`, and a completed R2 `PASS` or `FAIL`
outcome. R2 `ERROR`, `BUDGET_EXCEEDED` and `INCONCLUSIVE` outcomes are not a
completed screen. An R0 or R1 failure, partial inventory, timeout or stale
verdict cannot emit the screen completion marker.
The screen checker validates the report schema and its lane, exit status and
plan against that same parsed snapshot. Its six terminal outcome buckets must
account for every planned candidate exactly once; counts alone do not establish
complete classification.
The lane's report is never B105 evidence except through the B119 import path;
using it for pre-deadline records awaits the D7 decision.

The local command sequence below shows the same timing bounds for a manual
investigation. It uses a separate `manual-b110-pilot-<commit12>` campaign and
commit-specific state, progress, and output files under
`.assay/manual-b110-pilot-<commit12>/`. Assay stores that campaign's deadline
at `.assay/campaign-deadline-manual-b110-pilot-<commit12>.json`; these paths
cannot create or reuse the registered gate's campaign deadline, state,
progress, or artifacts. Its output is not registered gate evidence.

```sh
mkdir -p .assay
commit12="$(git rev-parse --short=12 HEAD)"
manual_dir=".assay/manual-b110-pilot-${commit12}"
mkdir -p "$manual_dir"
campaign="manual-b110-pilot-${commit12}"
deadline=".assay/campaign-deadline-${campaign}.json"
pilot_state="$manual_dir/state"
pilot_progress="$manual_dir/progress.jsonl"
pilot_plan="$manual_dir/plan.json"
pilot_candidates="$manual_dir/candidates.txt"
pilot_selection="$manual_dir/selection.json"
pilot_summary="$manual_dir/summary.json"
pilot_log="$manual_dir/run.log"
pilot_started_s=$SECONDS
if timeout --verbose --signal=TERM --kill-after=30s 5400s \
    assay campaign init --file assay.toml --campaign "$campaign" \
    --lane self-qualification --hours 2 --state-dir "$pilot_state"; then
  :
else
  pilot_status=$?
  printf 'campaign initialization failed: %s\n' "$pilot_status" >&2
  exit "$pilot_status"
fi
pilot_remaining_s() {
  local now_s="$1"
  local work_remaining_s=$((90 * 60 - (now_s - pilot_started_s)))
  local campaign_remaining_s
  campaign_remaining_s="$(python -c 'import json,sys,math,datetime as d; e=d.datetime.strptime(json.load(open(sys.argv[1]))["expires_at_utc"],"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=d.timezone.utc); print(max(0, math.floor((e-d.datetime.now(d.timezone.utc)).total_seconds())))' "$deadline")"
  if (( work_remaining_s < campaign_remaining_s )); then
    printf '%s\n' "$work_remaining_s"
  else
    printf '%s\n' "$campaign_remaining_s"
  fi
}
run_pilot_phase() {
  local budget_s
  budget_s="$(pilot_remaining_s "$SECONDS")"
  (( budget_s > 0 )) || return 124
  timeout --verbose --signal=TERM --kill-after=30s "${budget_s}s" "$@"
}
set +e
run_pilot_phase assay plan self-qualification --json --file assay.toml \
  > "$pilot_plan"
phase_status=$?
set -e
(( phase_status == 0 )) || exit "$phase_status"
set +e
run_pilot_phase python tools/b110_pilot_select.py \
    --plan "$pilot_plan" \
    --repo-root "$(git rev-parse --show-toplevel)" \
    --out "$pilot_candidates" \
    --report "$pilot_selection"
phase_status=$?
set -e
(( phase_status == 0 )) || exit "$phase_status"
pilot_run_s="$(pilot_remaining_s "$SECONDS")"
(( pilot_run_s > 0 )) || exit 124
if timeout --verbose --signal=TERM --kill-after=30s "${pilot_run_s}s" \
    assay run self-qualification --file assay.toml \
    --candidates-file "$pilot_candidates" \
    --pilot-jobs 1 \
    --state-dir "$pilot_state" \
    --progress "$pilot_progress" \
    --cold-witness --resume --campaign-deadline "$deadline" \
    > "$pilot_summary" 2> "$pilot_log"; then
  pilot_status=0
else
  pilot_status=$?
fi
pilot_after_run_s="$(pilot_remaining_s "$SECONDS")"
if (( pilot_after_run_s <= 0 )); then
  pilot_status=124
fi
printf 'pilot exit: %s\n' "$pilot_status"
if (( pilot_status >= 124 )); then
  printf 'pilot timeout is a failsafe; do not interpret the summary\n' >&2
  exit "$pilot_status"
fi
cat "$pilot_summary"
```

This is the campaign-bound B110 pilot shape: the deadline is initialized over
the full `self-qualification` plan before selection, and campaign initialization,
planning, selection and execution share the 90-minute per-invocation work cap.
The run uses cold
witnesses. The registered `b110-pilot` lane uses the B105 bare-host launcher
to create the controlled tester-unified child; use it when the result needs
registered evidence.

Exit **6** means R2 produced a mutation payload, did not end with
`LANE_TIMEOUT`, and every selected candidate has a disposition. It does not
mean R2 passed: a complete sample can include survivors, crashes, equivalents,
hangs, or per-candidate budget outcomes. A recorded per-candidate budget
outcome is a disposition and is not unresolved, even if the overall lane ends
with `LANE_TIMEOUT`; that overall timeout still makes `completed` false and
returns exit **4**. Read `buckets`, `r2`, and `unresolved` in the summary.
Other incomplete runs return the ordinary refusal or failure code and report
unresolved candidates when a summary can be produced.

The selector accepts a printable ASCII `--seed` of at most 128 characters.
It refuses a selected-ID file larger than Assay's 1 MiB input limit before
writing either output, so its candidate file can be passed directly to
`assay run`.
The selector takes nonblocking locks on the candidate and report parent
directories while it publishes the pair. If another selector is writing in
either directory, this invocation refuses; retry it after the other selector
finishes. The selector pins both directories and checks that the requested
paths still name them before and after publication. Directory locks also
coordinate symlink aliases and ignore different `TMPDIR` settings.
Use the candidate file only if the selector exits 0. A refusal or cleanup and
identity error can return 2 after leaving temporary files or a complete pair
in the pinned directories.

A pilot never writes a verdict and never runs R3. Do not use its summary as
qualification evidence. Give each selection its own `--state-dir`; the
`PILOT-STATE` sentinel binds the directory to that lane and selection. To
resume an interrupted pilot, repeat the same lane, candidate file, and state
directory with `--resume`. A different selection or a directory containing
ordinary mutation records is refused. Keep the entire pilot state directory
separate from qualifying campaign state. Assay takes a nonblocking exclusive
lock before preflight and holds it through the run. For state under the
checkout or external, it also takes a path lock under a private directory in
the system `/tmp`, independent of `TMPDIR`; that lock survives replacement of
the store's parent. A nonblocking `flock` on the admitted directory descriptor
coordinates path aliases that name the same store inode. A concurrent run
refuses promptly with a retry-after-completion message; it does not wait
outside the lane budget. Renaming a store keeps its original inode locked, and
the run refuses certification if the requested path no longer names that inode.
Candidate records are both read and written through the admitted descriptor.
Progress output cannot overwrite the sentinel or a mutation record. Every
resumed candidate record must include terminal command evidence that agrees
with its bucket; missing or contradictory legacy records are re-executed. See the
[design rationale](DESIGN-GUIDE.md#non-qualifying-candidate-pilots-b118).

## Resume and shard a long mutation lane

The normative mutation-store, resume, merge, carry-over and shard rules are
**SPEC STO-010**, **SPEC STO-020**, **SPEC STO-030**, **SPEC STO-040**,
**SPEC STO-050**, **SPEC STO-060**, **SPEC STO-070**, **SPEC STO-080**,
**SPEC STO-090**, **SPEC STO-100**, **SPEC STO-110** and **SPEC STO-120**.
The commands and examples below show how to apply those rules in a consumer
workflow.

Assay-managed candidate resume and rejudge apply to **native R2** (currently
Python and SQL). JavaScript/TypeScript's ingested R2 path has no Assay-owned
candidate state; see [R2 for JavaScript](#r2-for-javascript-by-ingesting-strykers-report-b046).

**A consumer gate passes `--resume --progress <path>` on EVERY lane it runs,
not only its mutation lanes.** Resume state is still touched only by the
mutation sweep, so `--resume` is a no-op elsewhere; `--progress` is **no
longer** R2-only (B064) — every rigor tier writes its own phase boundaries to
it, and an R0/R1 lane that used to look hung for nine minutes is now legible.
A uniform invocation costs nothing and means a
lane that later gains R2 needs no gate change to become resumable and
observable. Write the progress file outside the tree under judgement: an
untracked path inside it is a `NO_MEASUREMENT`/`DIRTY_TREE` of the gate's own
making. (assay's own registered gate does this to itself, in
`tools/tester-unified-gate.sh`.)

### Retry unresolved native-R2 candidates at sweep end (B179)

After every candidate has received its first attempt, Assay makes one serial
retry for each candidate executed in this invocation whose bucket is
`crashed`, per-candidate `budget_exceeded`, or `hung`, as long as the campaign
deadline allows. Reaching the campaign-deadline mask closes the retry phase;
masked candidates and candidates never started do not enter the retry set.
The retry uses the same classification rules and updates the candidate's saved
state. Progress emits
`candidate_retry` with the candidate ID and its first and final buckets.

**Which retries are admitted (B583/B595, decided 2026-11-29; no behaviour
change).** The retry phase spends only lane time that is still left, and the
lane remainder is the only gate in two cases: `budget_per_candidate_seconds` is
unset, or the liveness watch is ARMED (an armed attempt receives the whole lane
remainder as its command deadline, so the per-candidate budget is advisory
there). Only with a budget set and the watch NOT armed does the retry need
`remaining >= budget`. There is no reserve constant: the lane deadline already
bounds the attempt, and any reserve would be a guessed host-specific number.

**What a retry cut off by the lane remainder reports.** It is never a kill and
never a survivor. When the lane remainder stops the attempt, the sweep raises
the lane-deadline error (`BUDGET_EXCEEDED`/`LANE_TIMEOUT`) and writes no record
for that attempt, so the first attempt's record is what stays on disk. This
holds with and without an armed watch. An attempt with no per-candidate budget,
or with a budget at least as large as the remainder, is raised where its timeout
is first seen. An armed attempt with a smaller budget also receives the whole
remainder as its command deadline, so the lane is spent when that command times
out and the next deadline check raises the same outcome and reason. Where the
watch is not armed and the budget is smaller than the remainder, the command
deadline is the budget, so that timeout is the candidate's own
`budget_exceeded`, not a lane cut-off.

**On resume**, a saved record is reused as it stands unless `--rejudge-outcome`
selects its bucket or the resource settings changed (B529 re-executes
`crashed`, `hung` and `budget_exceeded` when `resource_sha256` differs).
A first attempt cut off by the lane has no record, so resume executes that
candidate again. A cut-off retry that wrote no record leaves the first attempt's
record in place, so resume reuses it and starts no new retry.
The lane-cut-off error says this (B637): the attempt saves no record, a
candidate with no saved record runs again, and a record saved by an earlier
attempt is kept and treated by these rules. Decided 2026-11-29 (B638): no
record is written for a cut-off attempt, not even a `budget_exceeded` one,
armed watch or not, because resume reuses a saved record and the candidate
never produced that result. The lane result still lists a cut-off first
attempt under `budget_exceeded`.

`--resume` reuses matching saved records, including records bucketed
`crashed`; those records do not receive an automatic tail retry. To explicitly
execute cached crashes again, pass `--resume --rejudge-outcome crashed`:

```sh
assay run <lane> --resume --rejudge-outcome crashed \
  --progress .assay/progress-<lane>.jsonl
```

Each rejudged candidate gets the normal current-invocation retry if its new
result is still `crashed`, per-candidate `budget_exceeded`, or `hung`.

### Where resume state lives: `--state-dir PATH`

By default, mutation resume records live in
`<project-root>/.assay/mutation-state/`. That works for a persistent worktree
and is inert for an **ephemeral** one — a fresh checkout per run (cmru's
release transaction, a Mode-B instance) carries its own empty store away with
it, so `--resume` had nothing to resume from exactly where budget-capped
retries happen most.

```sh
assay run <lane> --resume --state-dir /var/lib/assay-state/<repo>
```

The directory is created on demand. Sharing one across worktrees is **safe by
construction, not by policy**: a candidate id folds the source file's exact
bytes, its span, its replacement and its operator, so a record from another
worktree either matches its identity or is ignored, and a record that
contradicts the identity it is filed under still fails the lane
`UNREADABLE_ARTIFACT`. Edit a source file and that file's candidates get new
identities, so they are re-executed rather than resumed.

### What a record has to match before its verdict is trusted

A record is only replayed when **both** halves of its identity still hold:
the mutation it describes, and **the judging suite that produced its
verdict**. The second half is `judge_sha256`, and it is what makes
`--resume` safe to use in the loop it exists for — mutant survives,
strengthen the tests, run again. Without it, a test-only fix (new
assertions, zero bytes of the mutated source touched) left the candidate id
bit-identical, so `--resume` replayed the old `survived` verdict and the
mutant was never re-executed against the assertion that kills it.

`judge_sha256` is a digest of, precisely:

* **the content of the judged commit's tree** — every leaf of the commit
  being judged, each contributing its path, its file mode and its Git object
  id, plus the lane's declared `unsafe_symlink_omissions`. Content, never
  mtime: touching a file, or rewriting it with identical bytes, changes
  nothing. Whole tree, not the test paths named in the argv: a suite is also
  judged by its `conftest.py`, its fixtures, its helper modules and every
  non-mutated source file it imports, and a lane whose argv is
  `bash -c '...'` names no path at all. **Except (B529):** the loaded lane
  file and the `run-gate.toml` beside it contribute their content with the
  execution-resource settings removed (see
  [Resource settings are not judge identity](#resource-settings-are-not-judge-identity-b529));
* **`argv` as it will actually run**, including any appended argv — a
  narrowed selection (`-k`, a shorter test-file list) judges differently
  with the same tree;
* **the lane's declared `env`, by name and value** — committed
  configuration, so a different declared `PYTHONPATH` really is a different
  judge, and the value is the same on every invocation;
* **ambient environment identity**: every present `env_passthrough` name and
  a SHA-256 fingerprint of its value are folded in; B142 emits the same
  fingerprint in the verdict without exposing the value. A changed DSN,
  credential, worktree path or `TERM` therefore makes saved candidate results
  stale and they run again. For `PYTHONPATH`, Assay fingerprints the resolved
  value before adding its per-run liveness and cold-witness plugin paths only
  when the recorded insertions exactly reproduce the current effective value;
  otherwise it fingerprints the current value. The child still receives the
  injected paths, and a consumer's own `PYTHONPATH` value remains part of the
  judge identity. For resume diagnostics, the limit is: “Only `PATH` and
  `PYTHONPATH` receive per-name passthrough value digests.” All other present passthrough
  variables share one aggregate digest over their names and values, with the
  names retained for candidate diagnostics.
  Resolved infrastructure fact values are SHA-256 hashed into judge identity by default. A fact may opt out in `assay.toml` with `NAME = { source = "required-env:NAME", identity = false, reason = "..." }`; the non-empty single-line reason is required. A name also present in `env_passthrough` remains hashed by the passthrough rule.
* **`cwd` and the project prefix** — which decide what the relative paths in
  `argv` resolve to;
* **the declared `link_paths`** — declaring, dropping or re-pointing one
  changes what judges the mutant;
* **assay's own version** — the code that classifies a result is part of the
  judge, so an assay upgrade re-executes rather than replaying verdicts
  produced by different classification logic.

When resume rejects records for a judge mismatch, the store keeps the
component digests in `.diagnostics/judge-components/<judge>.json` inside the
state-store directory, outside candidate records and judge generations. The
sidecar stays with a collected or seeded store; a merged target store writes
the current judge's metadata after record and deadline work completes. The
`resume` progress event and stderr name the differing components. For
passthrough changes they report variable names only; they never print an
environment value or its fingerprint. When the aggregate digest changes, the
diagnostic names “one or more of” its shared candidate variables; variables
that appear or disappear are named exactly. Older stores without usable
component metadata still use the same resume rules and report that component
digests are unavailable. The sidecar also carries a checksum binding its
components to the judge it is named for. A sidecar that is damaged, copied
from another judge, written by an older assay (schema
`assay-judge-components/2`) or lacking the checksum is read as absent, so its
component digests are reported unavailable rather than trusted; the checksum
is against damage and mix-up, not protection against a writer that recomputes
it, and record acceptance never depends on it.

**Resume migration.** On the first resume using the pre-injection identity,
records whose old judge included run-local assay-injected `PYTHONPATH` entries
re-execute once. This covers a passthrough `PYTHONPATH`, whose old value
fingerprint included the plugin paths. It also covers the earlier identity's
injected ambient name, including when `PYTHONPATH` was absent before injection
and was not passed through. It does not change the identity of a present,
non-passthrough consumer `PYTHONPATH` by itself: that name remains present
before and after. Plans with no assay `PYTHONPATH` insertion are also
unchanged by this rule. A plan whose effective `PYTHONPATH` was rewritten
after resolution now fingerprints that current value unless the recorded
insertions exactly reproduce it, so records made under the earlier stale
snapshot are rejected and re-executed. Normal Assay-version invalidation is
independent of these cases.

A new Assay build re-executes resumed campaign state because the Assay version
is part of the judge identity. A matching cached `crashed` record is reused by
`--resume`; see [B179](#retry-unresolved-native-r2-candidates-at-sweep-end-b179)
for the explicit `--resume --rejudge-outcome crashed` command.

Every native R2 `candidate` progress event includes `resource_limit_changes`,
with an empty list when no configured limit values changed.

New native candidate records and `candidate` progress events also carry the
optional `locus` object (`schema`, `key`, `qualname`, `segment_sha256`,
`rel_start`, `rel_end`) and lookup-only `window_key` when the mutation site has
a unique enclosing function. Both fields are absent for the exact-id fallback.
They help find an earlier record after unrelated file edits; they do not prove
that its outcome is still valid. Locus metadata is advisory: on load, a stored
value with an unknown schema or one that does not reproduce for the current
candidate is dropped without an error. The record still resumes by exact
candidate id, and the `resume` progress event counts it in
`locus_unavailable_total`. Pre-B561 records without these fields remain valid
exact-id records.

Three consequences worth planning around:

* **Resume is per-tree and per-passthrough-value, not per-commit.** Two commits with identical trees
  (an amended message, a rebase that moved nothing) share one identity and
  resume each other. A commit that changed *any* file in the judged tree
  re-executes every candidate, including ones it cannot have affected. That
  is deliberate: an unnecessary re-execution costs time, a wrongly trusted
  verdict costs the whole point of running mutation testing. The uses
  `--state-dir` exists for still apply when those worktrees use the same
  passthrough values: cross-worktree retries, budget-capped retries, and
  `--shard` fan-out can reuse records only when tree, command and environment
  fingerprints all match.
* **An assay upgrade re-executes.** Records produced by an earlier version
  are not replayed by a later one.
* **Linked content is identity-bound for native R2.** A content change in a
  declared `link_paths` directory makes resume miss. Symlinks that leave that
  directory are not followed, and tests that write into the linked directory
  make the next resume miss as well. Content can change during the digest scan,
  yielding a digest of a state that never existed, including a prior state, so
  a stored kill or survivor can be reused. Run-Gate's R2 lane hashes
  `GIT_CEILING_DIRECTORIES` (the host scratch path) through `env_passthrough`;
  shard workers need the same effective value or cross-host merge refuses.

### Resource settings are not judge identity (B529)

Raising a lane's worker ceiling, its candidate cap, its wall budget or its
container memory does not discard finished candidates. Before hashing, the
loaded lane file and the `run-gate.toml` in the same directory are parsed and
these keys are removed; the digest of the canonical remainder stands in for
the file:

| File | Keys removed from the identity |
|---|---|
| lane file (`assay.toml`) | `lanes.*.budget`; `lanes.*.judge.mutation.{jobs, jobs_max, max_mutants, shard_index, shard_count, schedule_high_factor, schedule_low_factor, prediction_wall_seconds, prediction_rss_bytes}`; `lanes.*.isolation.{verify_clone, materialize, tmpfs_root, tmpfs_max_mib}`; `lanes.*.judge.canary.budget_per_attempt`; top-level `isolation.limits` |
| `run-gate.toml` | `lanes.*.{budget, stall_timeout, memory, resources, jobs, workers, workers_max, profile, description}`; top-level `profile`, `footprint`, `resources` |

Comments and formatting of the two files no longer matter either. Everything
else still invalidates exactly as before: tests, fixtures, sources, `argv`,
`env`, `env_passthrough` values, `budget_per_candidate` (the per-candidate
timeout judges), liveness settings, operators, isolation selection, the
Run-Gate environment/image and `resource_observer`.

The removed values are kept as `resource_sha256` (with the run's worker count
and memory budget) on every new record. A resumed record whose bucket can
depend on resources -- `crashed`, `hung`, `budget_exceeded` -- re-executes when
that digest changed (`resume.resource_rejudged_total`); `killed` and
`survived` are reused.

Known limit: a test that reads one of these keys (a documentation-contract
test asserting `jobs_max == 3`) is judged by a value outside the identity. The
baseline runs on every attempt, so such a test that fails on the new value
stops the lane before any candidate; do not pin resource values in tests.

### A changed judge never overwrites another judge's records (B527)

`<store>/<candidate-id>.json` holds the record of the judge that wrote it
last. Before a run of a DIFFERENT judge replaces it, the old file is
hard-linked to `<store>/judges/<old-judge>/<candidate-id>.json`, bytes
untouched. When the old judge comes back (a reverted test change), resume
reads its generation there and moves it back to the flat name
(`resume.promoted_total`). Nothing is deleted; remove a stale
`judges/<judge>/` directory by hand once its campaign is closed. Counting
`<store>/*.json` still counts the current generation only.

### Carry finished records across a judge change (B530)

An assay upgrade, a host-local commit or any other judge change makes every
finished record a cache miss. When the change cannot affect the outcome --
your call, stated as a reason -- reuse them:

```sh
assay run <lane> --resume --state-dir <store> \
  --carry-over <store> --carry-over-reason "assay 12.1.1 -> 12.2.0, judge code unchanged for python:compare-swap"
```

`--carry-over DIR` (repeatable; the store itself is fine) looks for each still
pending candidate's record in `DIR/<id>.json` and `DIR/judges/*/<id>.json`.
A record is imported only when it passes the full resume validation for the
CURRENT candidate identity (path, source bytes, span, replacement, operator)
and its bucket is `killed` or `survived`; `crashed`, `hung` and
`budget_exceeded` are re-executed, and so is anything named by
`--rejudge`/`--rejudge-outcome`. An imported record keeps `judge_sha256` =
the judge that executed it and gains top-level `provenance` plus this
schema-2 block:

```json
"carry_over": {"schema_version": 2, "into_judge_sha256": "...",
               "source": "<DIR>", "reason": "<text>", "imported_at": "...Z",
               "importer_version": "..."},
"provenance": {"kind": "imported", "from_candidate_id": "<own id>",
               "from_judge_sha256": "...", "match": "exact-id",
               "reason": "<text>"}
```

so the next `--resume` reuses it without the flag. Nothing is silently merged
into "judged by this judge": the progress stream emits a `carry_over` event
(`imported_total`, `copied_total`, `refused_total` with a sample of reasons,
`from_judge_counts`, `reason`), `candidates.imported_total`, and
`assay analyze campaign` reports `state.imported` and prints a
`carry-over: N counted result(s) were imported ...` line in its text closeout.
Known limit (B532): the verdict document itself does not yet mark imported
outcomes.

`provenance` is the one contract that verdict v21 will project per candidate;
its state-record shape is:

| field | required | rule |
|---|---|---|
| `kind` | yes | `imported`, `carried`, or `replayed`; absent `provenance` means `fresh`, and `resumed` is assigned only at v21 projection time |
| `from_candidate_id` | yes | the prior record's candidate id; for `match = "exact-id"` it equals this record's id |
| `from_judge_sha256` | yes | the judge that executed the prior evidence |
| `match` | yes | `exact-id`, `locus`, `window`, or `hint` |
| `reason` | no | operator or fixed machine text, at most 1024 UTF-8 bytes |
| `replay_node_id` | no | allowed only with `kind = "replayed"` |

The reader is `assay.mutation.record_provenance(payload)`. Validation is
shape-only and never raises: an invalid provenance object or schema-2 block
makes that record unusable, so `record_effective_judge` is `None` and the
candidate is re-judged and counted rather than failing the lane. Schema-2
`carry_over` is valid only beside `kind = "imported"` or `"carried"` whose
`from_judge_sha256` equals the record's executing `judge_sha256`.

Schema-1 `carry_over` blocks remain read-only compatibility for resume, merge
and campaign analysis. No writer emits them. Their canonical provenance is
derived as `{kind: "imported", from_candidate_id: <own id>,
from_judge_sha256: <schema-1 from>, match: "exact-id",
reason: <schema-1 reason>}`.

### Carry forward earlier-judge results (B561/WP3a)

`--carry-forward DIR` (repeatable, with `--resume`) searches earlier-judge
stores for still-pending candidates. `DIR` must exist inside the checkout.
The judge hashes the whole judged tree, so test, source, environment, argv or
Assay changes are the normal reason for a different judge; an exact
whole-tree-judge match is not required.

```sh
assay run <lane> --resume --state-dir <current-store> \
  --carry-forward <checkout>/.assay/prior-state
```

Lookup checks the exact candidate id first, then a unique function locus, then
a line-window key for prior KILLS only. Same-effective-judge exact-id records
remain the job of `--resume`/`--merge-state` and are not copied twice.

A prior survivor found by exact id or locus is carried pessimistically as a
current `survived` record; the R2 claim therefore stays FAIL. It keeps the
source record's executing `judge_sha256` and gains the standard schema-2 block
plus top-level provenance:

```json
"carry_over": {"schema_version": 2, "into_judge_sha256": "<current>",
               "source": "<DIR>", "reason": "carry-forward",
               "imported_at": "...Z", "importer_version": "..."},
"provenance": {"kind": "carried", "from_candidate_id": "<prior id>",
               "from_judge_sha256": "<prior judge>",
               "match": "exact-id|locus", "reason": "carry-forward"}
```

A prior KILL found by exact id, locus or window is not carried: its candidate
stays pending and runs in full under the current judge, producing a fresh
record with neither `provenance` nor `carry_over`. If a survivor and a KILL
both claim it, the KILL wins and schedules the full run. Ambiguous loci,
malformed records, known nonterminal buckets and records outside the current
path/operator family are ignored; known nonterminal work also runs in full.

The run emits one `carry_forward` event before candidate dispatch. It reports
`exact_id`, `locus` and `window` match counts, `survivors_carried`,
`kills_requeued`, `ambiguous_loci_ignored`, `unmatched`, `from_judges` (the
number of distinct prior source judges), `same_judge_resume`, `invalid_records`,
the source list and `reason: "carry-forward"`. The exact-id `carry_over` event
and behavior are unchanged.

Only two run combinations are refused because they choose different provenance
writers for the same record: `--carry-over` and `--carry-over-reason`.
`--carry-forward` composes with `--shard`, `--merge-state`,
`--merge-shard-store`, `--reuse-from`, candidate files and candidate
selections. Each shard applies carry-forward only to its own selected jobs; the
strict whole-lane merge keeps each carried record's provenance.

`assay plan <lane> --list-pending --state-dir <store> --judge <sha> \
  --carry-forward <checkout>/.assay/prior-state` appends
`carry_forward=exact-id|locus|window|none` to each pending candidate ID and
prints a match summary. The judge is required so planning applies the same
eligibility filter as a run. Without `--carry-forward`, `--list-pending` output
is unchanged and remains one candidate ID per line. Its first-token list
format still lets the annotated lines feed `--only-candidates`.

A carried survivor can be carried again from the old generation even after a
new test would kill it. When at least one survivor is carried, the run's text
output says once that carried survivors stay carried. It prints a rejudge
command using the actual lane name and, when supplied to this run, its
shell-quoted `--state-dir`. The resume path drops matching `survived` records
before it resumes candidates. Repeat this run's `--file`, `--shard` and
appended arguments when they change what it selects; those selection options
are not included in the printed command.

`--merge-state DIR` (repeatable) copies records of the SAME judge from another
store -- the way shard stores are merged (below). It needs no reason; records
of any other judge in `DIR` are ignored.

### Shard a lane across containers or hosts

A store is locked by one `assay run` at a time, so concurrent shards use one
store each and a final run merges them:

```sh
assay run <lane> --resume --shard 0/3 --state-dir s0 --merge-state main   # in parallel
assay run <lane> --resume --shard 1/3 --state-dir s1 --merge-state main
assay run <lane> --resume --shard 2/3 --state-dir s2 --merge-state main
assay run <lane> --resume --state-dir main \
  --merge-shard-store s0 --merge-shard-store s1 --merge-shard-store s2 \
  --verdict-json .assay/verdict-<lane>.json
```

Each shard reuses what `main` already finished (`--merge-state`, permissive)
and leaves `shard.manifest` in its own store: its index and count, the judge
and the digest of its planned candidate ids. The final run's
`--merge-shard-store` is STRICT. It needs exactly one store per shard
`0..N-1`; each must carry a manifest of the current judge and the current
plan, hold a record that resumes under this judge for every candidate of its
shard, and hold no record of another candidate. An absent, empty, mistyped,
duplicated, foreign-judge, changed-plan, incomplete or polluted store refuses
`BAD_LANE_CONFIG` by name before anything runs -- a lost shard is never
silently executed in the merge run. (A merged `crashed`/`hung`/
`budget_exceeded` record still re-executes when the merge run's resources
differ, as on any resume.) Finish an incomplete shard with its own
`--shard K/N` run first. Run-Gate does all of this for you: its `--shard K/N`
selects the shard, and its `--merge-shards N` expands to `N` assay
`--merge-shard-store` arguments. Copy a remote host's shard store next to the
others before the merge.

### Merge owner stores with a manifest (B544)

When an orchestrator already knows which worker owns each candidate,
`--merge-manifest FILE` proves that ownership as one whole-lane statement:

```json
{"schema": "assay-merge-manifest/1",
 "judge_sha256": "<64 hex>",
 "stores": [
   {"path": "relative/to/manifest or /absolute/store",
    "candidates": ["<candidate_id>", "..."]}
 ]}
```

The document is a closed object bounded to 16 MiB, and duplicate JSON keys
are refused. Every current candidate must be owned exactly once across all
listed stores. Store paths resolve relative to the manifest's directory or
may be absolute. For each owner, Assay reads only that store's flat
`<candidate_id>.json` record; `judges/*` generations are not consulted.
The record must resume under the manifest and run judge and the run's
campaign deadline, and is materialized into `--state-dir` before ordinary
own-store resume. Consequently the designated owner wins over a differing
same-judge record already in the target and increments `target_replaced`.
A flat record in a listed store for a candidate that store does not own, and
a record for an id outside the plan, is ignored and reported as
`non_owner_duplicates` and `unplanned_records`, respectively.

```sh
assay run <lane> --resume --state-dir main \
  --merge-manifest owner-manifest.json \
  --verdict-json .assay/verdict-<lane>.json
```

The run emits one `merge_manifest` progress event carrying `owners`,
`non_owner_duplicates`, `unplanned_records`, and `target_replaced`. The
materialized record bytes are deterministic because nothing in them is
time-stamped by the merge. It requires `--resume` and a native R2 lane, and
it is the whole-lane statement: `--shard`, `--only-candidates`,
`--exclude-candidates`, `--candidates-file`, and `--merge-shard-store` are
refused with it.

Parse-time refusals are `malformed-manifest`, `missing-store`,
`duplicate-store`, and `duplicate-owner`; plan/judge-time refusals are
`unknown-candidate`, `unowned-candidate`, `judge-mismatch`,
`missing-owner-record`, and `invalid-owner-record`. All nine are
`ERROR`/`BAD_LANE_CONFIG`, exit 2, rendered as
`merge manifest refused: <token>: <detail>`, sorted and capped at 20
problems. A flat owner record without a usable judge identity is
`invalid-owner-record`, not `judge-mismatch`.

### Run a targeted candidate set (B531)

```sh
assay plan <lane> --list-pending --state-dir <store> > pending.txt   # ids still to do
assay run <lane> --resume --state-dir <store> --only-candidates part-a.txt
assay run <lane> --resume --state-dir <store> --exclude-candidates slow.txt
```

The list format is the first token of each line (other columns, `#` comments
and blank lines are ignored). An unknown id refuses `BAD_LANE_CONFIG`. Only
EXECUTION is restricted: a left-out candidate that a resumed or carried-over
record covers is still counted. Every other left-out candidate is reported
never started (`budget_exceeded` with not-started evidence), so the R2 claim
is not a PASS and its detail starts `PARTIAL: <n> of <m> candidates ...`; a
later plain `--resume` run completes the lane. Known limit (B532): the
verdict's reason code for such a run is `BUDGET_EXCEEDED/LANE_TIMEOUT`, the
code a campaign-deadline remainder has; read the claim detail. Both flags work with `--shard`
(ids outside the shard are ignored). `--list-pending` counts a candidate as
done when the store holds a `killed`/`survived` record of any judge, or, with
`--judge SHA`, any record of that judge.

### Exclude report-only paths from native-R2 resume identity (B092)

If a tracked report or trove record changes without changing the files that
judge the mutation, a native-R2 lane can opt into a filtered tree-content
identity. Paste this complete schema-v2 lane shape into the consumer's lane
file and change the command, source root, and operator to match the project:

```toml
schema_version = 2

[lanes.package]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["pytest", "tests", "-q"]
env = {}
env_passthrough = ["PATH"]
budget = "30m"
allow_argv_append = false

[lanes.package.isolation]
snapshot_selection = "repository"

[lanes.package.judge]
language = "python"
source_roots = ["src"]
base = "main"

[lanes.package.judge.mutation]
jobs = 1
max_mutants = 500
operators = ["python:compare-swap"]
identity_exclude = ["nyxloom-trove/**"]
```

`identity_exclude` is native-R2-only and explicitly opt-in. Each entry is a
non-empty relative POSIX path glob; assay normalizes it and matches it
case-sensitively with `fnmatch` against normalized Git-tree paths. The example
therefore excludes tracked evidence beneath `nyxloom-trove/` from the
tree-content digest, but does not exclude mutation candidates or any command,
environment, cwd, project-prefix, link, or outside-tree identity input. The
filter is applied to the frozen Git manifest, not by asking the local
filesystem.

Omit the key to retain the legacy whole-tree digest exactly. An explicit
`identity_exclude = []` excludes no paths but is a new identity domain, so it
does not resume records made with the omitted key. A filtered declaration also
changes the digest domain; changing the declaration or removing a path from
the filter intentionally causes a cache miss and re-executes candidates.

### Candidate fail-fast (`candidate_fail_fast`, WP1)

```toml
schema_version = 2

[lanes.package]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["pytest", "tests", "-q", "--cov=src", "--cov-branch"]
env = {}
env_passthrough = ["PATH"]
budget = "30m"
allow_argv_append = false

[lanes.package.isolation]
snapshot_selection = "repository"

[lanes.package.judge]
language = "python"
source_roots = ["src"]
base = "main"

[lanes.package.judge.mutation]
jobs = 1
max_mutants = 500
operators = ["python:compare-swap"]
candidate_fail_fast = true
```

An ordinary native R2 candidate runs the lane's whole declared command, with
coverage, even though a killed mutant only needs one failing test. Measured
killed mutants cost as much as survivors (cmru: 572.6 s killed against 571.8 s
survived). With `candidate_fail_fast = true` every **candidate** command is the
declared argv minus its pytest-cov options (`--cov=...`, `--cov-report=...`,
`--cov-branch`) plus `-x -p no:pytest_cov`, so a mutant stops at its first
failing test and pays no coverage cost. The R0/R1 baseline is never changed: it
keeps its coverage and runs the whole suite.

- **Opt-in, native pytest lanes only.** The load refuses the key unless
  `judge.language = "python"` and the argv literally invokes pytest, and refuses
  a coverage option assay cannot remove without guessing (for example
  `--cov-fail-under=90`).
- **Full-pass preflight.** Every nonzero exit is a `killed` candidate, so
  anything that makes the candidate command fail on the UNMUTATED tree would turn
  the whole sweep into false kills: an option conflict (`addopts = --cov` breaks
  once pytest-cov is disabled) and also a test that fails only at setup or run
  time without the plugin (for example a test that uses the `cov` fixture).
  Before the first candidate, assay runs the exact candidate command (coverage
  options removed, injected witness plugin, `-x -p no:pytest_cov`) once on the
  unmutated snapshot and requires a full PASS (exit 0). Otherwise it refuses the
  lane (`BAD_LANE_CONFIG`) with a message naming the exit and the first failing
  test. The preflight costs one no-coverage suite run and has its own timeout,
  twice the baseline's measured wall time (at least 60 s, never more than the
  remaining lane budget).
- **Verdict semantics are unchanged.** Buckets still come from the command's
  exit status. A fail-fast kill is as sound as a full-run kill (one failing test
  is the whole definition of killed); a survivor still passed the complete suite,
  because `-x` only matters after a failure. Nothing in the candidate path reads
  coverage, so no per-candidate coverage output is lost. The failed-call witness
  stays on **only if the declared lane argv has no `-x`/`--maxfail`** (assay's own
  `-x` is added after the witness decision): the receipt plugin is injected
  before the fail-fast tokens and a failed call simply ends the started prefix. Tests that fail only because of
  test ORDER, or only when a later test runs, are the one place the buckets can
  differ; the suite's own baseline is green, so such a mutant is a kill either
  way.
- **Identity.** The transform is folded into `judge_sha256` (only when the key
  is on, so every existing identity is unchanged). Turning the key on or off
  invalidates resume records, and a running campaign restarts its candidates:
  schedule the change between campaigns.
- **`--cold-witness`** already stops each candidate at its first verified failure
  under a stricter proof, so the key is ignored there (with a diagnostic) and
  stays out of that run's identity.
- **Do not combine the key with `-x` in the lane argv.** A user `-x` (or
  `--maxfail=1`) in the declared argv makes `supports_sequential_pytest` refuse
  ("fail-fast option"), which disables the failed-call witness and
  `--cold-witness`/`--reuse-from` replay, and it also truncates the R0/R1
  baseline on a failure. Adopting the key therefore means REMOVING `-x` from the
  lane argv; assay adds its own `-x` to candidates only. A lane that keeps its
  `-x` and omits the key still gets the fail-fast effect, but pays for coverage in
  every candidate and has no witness.

### An explicit test-file list that omits tests of the mutated code (B525)

```toml
schema_version = 2

[lanes.package]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["pytest", "tests/test_a.py", "tests/test_b.py::test_x", "-q"]
env = {}
env_passthrough = ["PATH"]
budget = "30m"
allow_argv_append = false

[lanes.package.isolation]
snapshot_selection = "repository"

[lanes.package.judge]
language = "python"
source_roots = ["src"]
base = "main"

[lanes.package.judge.mutation]
jobs = 1
max_mutants = 500
operators = ["python:compare-swap"]
strict_test_selection = true   # optional; absent means only a warning
```

A native Python R2 lane may name test FILES in its argv
(`argv = ["pytest", "tests/test_a.py", "tests/test_b.py::test_x", "-q"]`).
That list is exactly what runs against every mutant, so a test added later
outside it never runs and the lane reports false survivors -- after hours of
work, with no warning. Assay now reads the judged commit and, BEFORE the first
mutant is discovered or executed, writes a warning to its diagnostics stream
(stderr) naming every omitted file and the target it reaches:

```
R2 test selection is narrower than the mutated code: 2 test file(s) in the
judged commit import a mutated target that no explicit file selector in the
lane argv names
  tests/test_c.py -> src/pkg/mod.py
  tests/test_d.py -> unreadable test file (Python syntax error)
add each file to the lane argv, or declare --ignore=<file> for a test you
deliberately leave out (a per-file --ignore, resolved from the lane command's
working directory; a directory --ignore, --ignore-glob and --deselect do not
count)
```

A test file that cannot be inspected is reported with one of three fixed
reasons: `unreadable test file (the blob could not be read)`, `unreadable test
file (Python syntax error)`, or `unreadable test file (Python could not parse
it)`. The bytes are parsed the way Python itself reads a file, so a UTF-8 BOM
and a `coding` cookie are honoured.

The run then proceeds unchanged: outcomes, reason codes and exit codes are
those of today. The same text (count first) is also appended to the final R2
claim's `detail` whenever that claim is not a `PASS` -- most useful beside
`FAIL`/`MUTANTS_SURVIVED`, which is what an omitted test produces. If the claim
already had a detail it stays first and the warning follows it, under the
existing 2048-byte bound and its `detail_dropped_bytes` accounting. **A passing
run warns on the diagnostics stream only**: a `PASS` claim cannot carry a
detail, and that does not change.

To refuse instead of merely warning, set
`judge.mutation.strict_test_selection = true`. That turns an omission into
`ERROR`/`BAD_LANE_CONFIG` with the same text in `detail`, before any mutant is
discovered or executed. The loader refuses the key where the check cannot run
(not `judge.language = "python"`, argv that does not literally invoke pytest,
an ingested R2 lane, or an option after `pytest` that assay does not know, such
as `--timeout=5`, or `--rootdir`, `--confcutdir`, `--pyargs`: without knowing
whether an option takes a value it cannot tell which tokens are test files). An
appended (`--` command line) argument that makes the options unreadable refuses
the strict lane the same way at run time. On a readable pytest argv with no
positional test file the key is accepted and has nothing to check. Without the
key, an unreadable argv is not checked and prints no warning.

A test you leave out on purpose is declared by naming exactly that file:
`--ignore=tests/test_c.py` or `--ignore tests/test_c.py` in the lane argv. The
value is resolved the way pytest resolves it from the command's own working
directory (the lane's `cwd`). A directory `--ignore`, `--ignore-glob` and
`--deselect` do NOT silence the warning. A test file that one of them keeps out
of a selected directory is reported like any other omitted file (a `--deselect`
counts only without `::`); a file the argv names itself stays selected. The
declaration is already visible on the verdict in `argv_declared`, so there is no
new key and no new field.

What the check CANNOT see, and does not claim to: indirect (transitive)
imports, relative imports (`from . import x`), shell- or script-wrapped argv
(the argv must invoke pytest directly), an argv with a pytest option assay does
not know, a test file named by an absolute path (it is reported as omitted),
JavaScript/TypeScript/SQL/Rust/Go, ingested R2 lanes, directory-only selections, `-k`/`-m` filters, a passing
verdict (the warning is on the stream only) and merged shard results (each
shard's own stream carries its own warning). It also cannot see file lists and
ignores in `addopts`, `PYTEST_ADDOPTS`, `testpaths` and `collect_ignore`;
`pytest.importorskip` and imports through an aliased or bare `import_module`; the
other tests of a file selected by `::node` (the whole file counts as selected); a
symlinked directory; and an absolute `--ignore`, `--ignore-glob` or `--deselect`
value. It does not match the real import name of a module in a namespace
package (a directory without `__init__.py`) under a nested or `"."` source root;
point the source root at the directory the import path starts in. It does not
see a `--deselect` of a file the argv names itself, or a `--deselect` value
written relative to a rootdir other than the lane's `cwd` or without the `.py`
suffix. Test files are `test_*.py` and
`*_test.py` anywhere under the lane's project directory in the judged commit;
dot-directories are skipped below the project directory, and no `tests/` layout
is assumed.

### Native mutation score vocabulary (B098)

For every mutation payload, the score is `killed / (killed + survived)`.
`crashed`, `budget_exceeded`, `equivalent`, and `hung` are real reported
mutation buckets, but all four are excluded from that denominator. `hung` is
still kept separate from `budget_exceeded` for triage. An ingested report's
`discarded` list is a separate accounting field for candidates the foreign
tool did not attempt; it is also outside the score, but is not one of the
canonical `MUTATION_BUCKETS` values.

**When nothing resumes, the run says so.** The `resume` progress event
carries `rejected_total` alongside `resumed_total` and is emitted whenever
records were found *or refused* — so a store that is being rejected on every
run is visible, rather than looking exactly like an empty one.

A record whose diagnostic `resources` value is malformed is a cache miss too: on
a resume it is counted in `rejected_total` and the candidate is re-executed. A
carry-over import does not take such a record, and a shard-store or
owner-manifest merge refuses it. A record that contradicts the identity it is
filed under still fails the lane, also when its `resources` value is malformed.

A judge mismatch is a **cache miss, not an error**: the candidate is
re-executed silently and the lane is not failed. The same applies to a
record written before `judge_sha256` existed — it recorded nothing about
what judged it, so nothing can vouch for it, and it is re-executed. Neither
case requires deleting a state directory by hand. This disposition is
deliberately *not* the one a contradicted identity field gets (below): those
still fail the lane, because they are evidence of a corrupted or hand-edited
file, and that check runs **first**, so a routine test edit can never mask
one.

A `--state-dir` **inside the judged tree that git can see is refused before
any work**, naming the reason: those records would be reported uncommitted and
the lane's next run would refuse `NO_MEASUREMENT`/`DIRTY_TREE` — the same trap
the progress file has. A gitignored path inside the tree is fine, and so is
any path outside it. Verify and refusal semantics are otherwise unchanged:
this relocates *where* resume state lives, never *what* it contains, and
`assay verify` does not read it either way.

**Give both flags a real path, not one that goes through a symlinked
directory inside the tree.** Git refuses to resolve a pathspec through a
symlink at all — `fatal: pathspec '<path>' is beyond a symbolic link` — so
`--state-dir <repo>/store-link/records` (where `store-link` is a symlink) is a
destination assay cannot ask the ignore question about in *either* direction,
even when the link's target is gitignored and everything else is configured
correctly. That is refused before any work with a message naming the link, its
target, and the real path to pass instead; it is deliberately not the raw git
error, which reads as a repository failure rather than a flag you can fix. A
symlink in the *final* position is a different matter and has its own older
refusal: `--state-dir` requires a directory and `--progress` an ordinary
regular file, and a symlink is neither.

Preview a subset without executing it:

```sh
assay plan <lane> --operators python:compare-swap --shard 0/3
```

Run each shard with resume:

```sh
assay run <lane> --resume --shard 0/3 --verdict-json .assay/shard-0.json
assay run <lane> --resume --shard 1/3 --verdict-json .assay/shard-1.json
assay run <lane> --resume --shard 2/3 --verdict-json .assay/shard-2.json
```

Completed candidates persist under `.assay/mutation-state/`, keyed by a
deterministic candidate id derived from the mutated file's path, its exact
source bytes, the mutated byte span, the replacement bytes, and the operator.
A real source change therefore produces a different id: `--resume` finds no
record under it and re-executes that candidate, rather than detecting or
reporting that the source moved on. A record that contradicts the identity
it is filed under — a mismatched path, source hash, byte span, replacement,
operator, or candidate id, every field folded into the id above — fails the
whole lane as `ERROR`/`UNREADABLE_ARTIFACT` rather than being silently
skipped; this is a signal of a corrupted or hand-edited state file, not an
expected outcome of normal use. `schema_version` and `judge_sha256` are the
two fields NOT folded into the candidate id, so they get the opposite
disposition: a mismatch is a routine event — a format bump, or a judging
suite that moved — and is treated as an absent record, silently rerun,
without failing the lane. `judge_sha256` is the second half of a record's
identity (above): a candidate id says *which mutation*, `judge_sha256` says
*what judged it*, and a verdict is only replayed when both still hold.

The decoded JSON root of a present resume record must be an object. A
`null`, scalar, array, malformed, or otherwise identity-inconsistent record is
reported as `ERROR`/`UNREADABLE_ARTIFACT` with a structured verdict; it is not
treated as a candidate result and does not produce an uncaught parser
traceback.
The same verdict covers decoder resource limits, including an over-limit
decimal integer or nesting depth; a file being within the byte limit does
not make it decodable. Preserve the corrupt file for diagnosis and repair
the owned record before retrying the existing `--resume --progress` recipe.

A record whose `outcome_bucket` is `crashed` additionally carries
`result_stdout_tail` and `result_stderr_tail`: the bounded final 64 KiB of
each stream from that candidate's own subprocess, exactly as
`execute_command` captured it. **`crashed` is the only bucket that gets
them.** A `killed` or `survived` candidate's meaning is already carried by
the pass/fail split, so a tail there would be bulk answering no question,
and those records keep the shape and size they have always had;
`budget_exceeded` is not wired either. For a `crashed` candidate the tail is
frequently the entire diagnostic trail — the difference between reading why
a mutated schema failed to apply and reproducing the exact byte-range
mutation by hand to find out. An empty string means the stream was empty;
the field is absent only when no tail was captured at all.

These files are **diagnostic state, not evidence**: they are not verified
artifacts, `assay verify` never reads them, and nothing in a verdict depends
on them. Treat their content as untrusted subprocess output — it is whatever
the lane's own command wrote.

To combine shard
manifests, every manifest must declare the same
schema version, lane, commit, and shard count, cover every zero-based index
exactly once, and contain disjoint candidate IDs whose deterministic
assignment is independently re-verified against the claimed shard index.

## Inject infrastructure facts into an isolated lane

```toml
schema_version = 2

[lanes.sql_example]
scope = "S1"
rigor = ["R0"]
enforcement = "gate"
argv = ["/bin/sh", "-c", "run-sql-lane"]
env = { }
env_passthrough = []
budget = "10m"
allow_argv_append = false

[lanes.sql_example.infrastructure]
network = "required-env:CIU_NETWORK"
cgroup_parent = "derived:deploy.cgroup_parent"
```

`required-env:` reads only the invoking process environment. `derived:` reads
only rendered CIU state at the project root (`ciu.global.toml`). Missing, empty,
or malformed facts refuse before any snapshot or command runs; resolved values
are injected as environment variables named exactly by the table key. The
snapshot itself never receives caller state.

A resolved value must be a non-empty **string** — a `derived:` dotted path
landing on a TOML integer, float, boolean, array, or table refuses rather than
being silently coerced to text (a source's own type choice, e.g. a port
declared as an integer, should not become an env-string fact with no record
that a coercion happened); a consumer wanting a numeric fact as an env var
renders it as a string at the source instead. A resolved value is also bounded
at 64 KiB — well above any real infrastructure fact (ports, hostnames, tokens,
small rendered JSON blobs) and well below where an oversized value would fail
late and opaquely at `E2BIG` on exec. An infrastructure name colliding with a
declared `env` or `env_passthrough` name refuses at load time; the same
collision is refused again at run time as defence-in-depth, so a `Lane`
constructed directly (bypassing the loader) cannot reach it unprotected.

Resolved values are SHA-256 hashed into native-R2 judge identity by default.
To opt a fact out, use the table declaration
`NAME = { source = "required-env:NAME", identity = false, reason = "..." }`;
`reason` must be a non-empty single line. The legacy string declaration keeps
the default hashed behavior. If the same name is also in `env_passthrough`,
the passthrough value remains hashed even when the infrastructure declaration
opts out.

**An R3 canary's side-run sees the same facts.** A lane may declare
`[lanes.<name>.infrastructure]` alongside `rigor = [..., "R3"]`; both halves
of the canary — the known-good control and the transformed variant — run with
the resolved facts in their environment, exactly as the lane's own command
does. Verified end to end with a `derived:` fact and a suite that reads it out
of `os.environ`: the control passes, so the facts really are there (B029).

**If the infrastructure declaration itself is what's unresolvable**, a refusal
that was ALREADY going to happen for some other reason (a bad `--shard`, an
unrelated adapter refusal) still writes a real, schema-valid verdict — but
`env_effective` in that one case is only `lane.env` (never infrastructure or
passthrough values, since neither could be safely completed), and the verdict
carries a sibling `env_effective_incomplete: true` so a consumer never
mistakes that partial value for the real one.

## A monorepo lane: omitting declared unsafe symlinks

A monorepo lane's snapshot walks the **whole** resolved commit, not just its own source roots —
so one tracked symlink anywhere in a sibling project, with a target that is absolute or escapes
the repository, refuses every R1+ lane in every unrelated project, permanently, until it is
either untracked or declared. `"repository-minus-unsafe-symlinks"` lets you keep the fixture and
unblock your own lane without touching it:

```toml
schema_version = 2

[lanes.cmru]
scope = "S1"
rigor = ["R0", "R1"]
enforcement = "gate"
argv = ["/opt/tester-venv/bin/python", "-m", "pytest", "tests", "-q", "--cov=src/cmru", "--cov-branch", "--cov-report=json:.assay/coverage.json"]
env = { PYTHONPATH = "src", PYTHONDONTWRITEBYTECODE = "1" }
env_passthrough = []
budget = "20m"
allow_argv_append = false

[lanes.cmru.isolation]
snapshot_selection = "repository-minus-unsafe-symlinks"
unsafe_symlink_omissions = [
  "topos/tests/fixtures/inspect_files/_danger/passwd_link",
  "topos/tests/fixtures/inspect_files/cgroup_escape/system.slice/ssh.service/dangerous_link/passwd_escape",
  "topos/tests/fixtures/inspect_files/cgroup_nonreg/system.slice/ssh.service/memory.current",
]

[lanes.cmru.judge]
language = "python"
source_roots = ["src"]
fail_under = 100.0
allow_excluded = false
base = "origin/main"

[lanes.cmru.judge.coverage]
format = "coverage-py-json"
artifact = ".assay/coverage.json"
```

Every entry is the exact, repo-top-relative Git-tree path of one symlink **leaf** (never a
directory, never a regular file — declaring one that is not itself a P22-unsafe symlink is
refused as `BAD_LANE_CONFIG` at load), listed in strict ascending order, 1 to 64 entries.
Everything else in the repository — including safe symlinks and every other project's ordinary
files — is still materialised; there is no project boundary and nothing to inventory beyond the
unsafe leaves themselves.

**What the refusal looks like when a link is undeclared.** If Topos's tree ever grows a fourth
unsafe symlink that this lane has not listed, the lane refuses exactly as `"repository"` mode
would, but the diagnostic additionally names the declarable spelling:

```text
ERROR/GIT_FAILED: symlink topos/tests/fixtures/inspect_files/_danger/new_link targets the
absolute path '/etc/passwd'; if this is a deliberate fixture, this omission lane may declare
exactly "topos/tests/fixtures/inspect_files/_danger/new_link" in unsafe_symlink_omissions
```

**The maintenance obligation this creates, stated rather than hidden:** a new unsafe symlink
added anywhere in the repository reds this lane until its owner reviews it and either declares it
here or has it untracked. assay never broadens the declared list automatically — an undeclared
link fails closed, on purpose, so nobody's evidence silently widens to cover a fixture nobody
looked at.

**B006(b) — the coverage artifact's parent directory needs no work-around.** assay reserves the
declared `judge.coverage.artifact` path and, inside its own ephemeral snapshot only, creates any
missing parent directories the command's argv needs (`.assay/` above, for example) — never in
your real worktree. A previous work-around of committing a tracked `.gitkeep` file so the
directory pre-existed is no longer necessary; delete it once you have confirmed your lane runs
clean under a v2-capable release.

## SQL/DDL lanes (R2 only)

A SQL lane judges mutation testing over tracked `.sql` files: `judge.language
= "sql"` resolves at **R2 only** — no SQL R1 (DDL has no coverage tool) and
no SQL R3 (A-192 forbids a canary without R1). See
[the design guide](DESIGN-GUIDE.md#sqlddl-mutation-a-stdlib-lexer-not-a-database-connection)
for why, and for the seven closed operator names.

Two `judge.mutation` config keys exist only on a SQL lane:

- **`equivalence_artifact` — REQUIRED.** A project-relative path your
  command writes after applying a mutant. Without it, a mutant that never
  actually mutated a fresh database (residue from a previous run, say) exits
  0 and is recorded `survived` — a false statement about your own tests, not
  a missing feature. assay refuses to load a SQL lane that omits this key.
- **`kill_signal_artifact` — optional.** A project-relative path your
  command writes on a killed mutant, naming the mechanism that refused it
  (a SQLSTATE, a raised exception, anything you choose). Declaring it turns
  on `kill_attribution = "declared"`, which then requires every killed
  mutant in the artifact to carry a `kill_signal` — a killed mutant with none
  is reclassified `crashed` rather than silently accepted.

Both share `judge.coverage.artifact`'s own path grammar (project-relative,
never absolute, never escaping the project root) and **must be gitignored**
— an artifact left untracked-but-present in the snapshot after a mutant runs
leaves the tree dirty and the run refuses `NO_MEASUREMENT`/`DIRTY_TREE`
instead of classifying the mutant at all.

**How a mutant's bucket is decided**, once `equivalence_artifact` is
declared:

| your command exited | the artifact | assay records | why |
|---|---|---|---|
| 0 | absent | `crashed` | you declared an artifact your command didn't write |
| 0 | present, differs from baseline | `survived` | the mutated schema was built and your suite didn't notice |
| 0 | present, equals baseline | `equivalent` | the mutant provably changed nothing |
| non-zero | present, differs from baseline | `killed` | the mutated schema was built, and something refused it |
| non-zero | present, equals baseline | `equivalent` | it never mutated (residue, or a guard that never fires) — the failure is about something else |
| non-zero | absent | `crashed` | the schema never got built — an invalid mutant, not a kill |

### The command order is one token wide: apply, dump, then test (A-279)

**Requirement.** Your project-declared command must write
`equivalence_artifact` only after the schema has been fully and successfully
applied, and **regardless of whether your own test step passes or fails**.
The shape that satisfies this:

```bash
apply-schema.sh && dump-schema.sh && run-schema-tests.sh
```

**never**

```bash
apply-schema.sh && run-schema-tests.sh && dump-schema.sh
```

**Consequence if you get this backwards.** A kill *is* your test step
exiting non-zero. Under `apply && test && dump`, shell `&&` short-circuits
the moment `test` fails, so `dump` never runs — assay has already unlinked
any pre-existing artifact file before your command started, so the
equivalence artifact is simply absent. Per the table above, `(non-zero exit,
absent artifact)` is `crashed`, never `killed`, and a crashed mutant ranks
above every other outcome — so **the very first mutant your suite genuinely
catches renders the whole lane `ERROR`/`EXEC_FAILED`.** This reads as "assay
is broken", not "my gate script is ordered wrong", which is exactly why it
is written here as a requirement rather than left for you to discover from a
red lane.

This is measured on the shipped CLI, not merely reasoned about:
`nyxloom-trove/carve-assets/W3/MANIFEST.md` freezes two repositories,
identical in DDL, lane and mutant, differing only in this one ordering:

| your command | `killed` | `crashed` | lane outcome |
|---|---|---|---|
| `apply && dump && test` | **1** | 0 | `PASS`, exit 0 |
| `apply && test && dump` | **0** | 1 | `ERROR`/`EXEC_FAILED`, exit 2 |

### The `pg_dump` reproducibility obligation

Your dump step must be **byte-reproducible across two invocations against an
unchanged database.** `pg_dump --schema-only` is not, by default: it emits
`\restrict <random>` / `\unrestrict <random>` lines that differ on every
invocation, so two dumps of the *same, unchanged* database have different
SHA-256s (measured on PostgreSQL 18.4). Pin a fixed `--restrict-key`:

```bash
pg_dump --schema-only --no-owner \
  --restrict-key=assayfixedkey0000000000000000000000000000000000000000000000000000 \
  -d "$DB" > "$EQUIVALENCE_ARTIFACT"
```

Two dumps taken this way are byte-identical (measured); without the pin they
differ every time. Get this wrong and the consequence is silent rather than
loud: **every mutant compares unequal to baseline, the `equivalent` bucket is
permanently empty, `ALL_MUTANTS_EQUIVALENT` is permanently unreachable, and
nothing ever goes red for it** — the exact residue false-survival the
`equivalence_artifact` requirement exists to close, reopened one tool over.
assay cannot check your dump step is reproducible; it sees one baseline run.
Your own gate can, and should: dump twice against the same unchanged
database and `cmp` the two files before running your schema tests at all,
turning this obligation into a red-on-violation property of your own gate
rather than a trust you extend silently.

### `BUDGET_EXCEEDED` on a large schema change is a correct refusal, not breakage

A real production DDL corpus (37 files) carries 466 code-context operator
matches, 267 of them `NOT NULL` alone. A change that touches several files
in one commit can exceed a modest default `max_mutants`, and the lane
renders `BUDGET_EXCEEDED`/`MUTANT_LIMIT_EXCEEDED`. That is assay declining to
sample a claim it cannot make completely — the same discipline as every
other bounded terminal in this project — not a sign your lane is broken.
Raise `max_mutants` deliberately if your schema changes are routinely this
broad, rather than reading the refusal as failure.

### A worked, pasteable SQL lane

```toml
schema_version = 2

[lanes.schema]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["scripts/schema-gate.sh"]
env = {}
env_passthrough = ["PATH"]
budget = "20m"
allow_argv_append = false

[lanes.schema.isolation]
snapshot_selection = "repository"

[lanes.schema.judge]
language = "sql"
source_roots = ["infra/db-init/init-scripts"]
base = "origin/main"

[lanes.schema.judge.mutation]
jobs = 1
max_mutants = 200
operators = [
  "sql:drop-check", "sql:drop-unique", "sql:drop-not-null",
  "sql:drop-foreign-key", "sql:weaken-delete-action",
  "sql:drop-trigger", "sql:widen-check-in",
]
equivalence_artifact = ".assay/schema-dump.sql"
kill_signal_artifact = ".assay/kill-signal.txt"
```

The lane above judges the `base..HEAD` diff, which is why it declares
`judge.base`. To mutate whole schema files regardless of what changed — the
shape a migration-reconciliation gate wants — declare `judge.mode =
"whole_target"` and `judge.targets` instead, and **delete `judge.base`**: under
whole-target scope R2 reads no comparison commit, so a declared base is inert
config and is refused at load (A-325). Every declared target must resolve
inside `judge.source_roots`, exist at the judged commit, and be
adapter-recognised, non-test source; one that is not is refused by name rather
than quietly skipped, so a `PASS` always covers the whole declared set.

`scripts/schema-gate.sh` is yours to write, in the shape the two named
sections above require: apply the (possibly mutated) DDL to a throwaway
database, dump it with a pinned `--restrict-key` to
`.assay/schema-dump.sql` **unconditionally**, then run your schema tests and
let their exit status decide `killed` vs `survived` — never reordered, never
`dump || true` racing ahead of a still-applying schema. Gitignore both
declared artifacts:

```text
.assay/
```

Commit that `.gitignore` in the same change that adds the lane, exactly as
for a coverage artifact above.

### What assay's own SQL qualification covers

Assay qualifies its SQL adapter against real PostgreSQL 18.6 using its own
schema, not your schema. The registered qualification combines a 24-row matrix
with the separate B132 hazard cases; see [§11 of the design
guide](DESIGN-GUIDE.md#how-the-sql-adapter-is-qualified-against-a-real-postgresql-a-480-b126).
The case file pins expected current and comparison-probe outcomes; the
registered gate measures them and its passing receipt is the evidence for the
exact package commit.
The gate records whether PostgreSQL failed during apply, dump, or test. If a
current generated site fails before its probe runs, qualification fails; that
is not a kill.

The adapter offers no site for either half of a linked `UNIQUE USING INDEX` or
`PRIMARY KEY USING INDEX` pair, or for an enum string check whose resolved type
cannot be established. It preserves `varchar(n)` modifiers and does not offer
the fixed-sentinel widening site for bounded columns. A `DROP TABLE`, table
rename, or schema move anywhere in the scanned corpus invalidates type facts
for the old and new names because the scanner does not resolve DDL order. For
array types it does not assume scalar literal or equality rules. An unqualified name that may
resolve to a temporary table, or an explicit `pg_temp` name, has no widening
site because its type cannot be established from the source corpus alone. For
`sql:drop-not-null`, identity, serial, and inline primary-key columns use an
equivalent removal of an unnamed explicit clause. Named and table-level
`NOT NULL` constraints and `NOT NULL NO INHERIT` forms produce no site because
a partial replacement would leave invalid SQL. String `NOT IN` rewrites are refused
because PostgreSQL type and collation rules can make distinct source strings
compare equal; for example, `CHAR(n)` ignores trailing spaces. Historical
comparison probes that fail at apply are useful only with an exact SQLSTATE
pin.

### What the SQL qualification does not cover

The built-in schema and hazard cases do not certify behavior on your own DDL,
extensions, PostgreSQL versions, or consumer test probes. Run your declared SQL
lane against the complete DDL corpus your command applies and review its own
registered gate evidence.

### SQL operator behavior (B133)

`sql:widen-check-in` appends a member to `IN ('open', 'pending')` only for
homogeneous string literals on declared `text`, unbounded `varchar`, or `name`
columns without an explicit `COLLATE` clause, or unsigned integers on declared
bounded integer columns. Fixed-length
  `CHAR` types have no string widening site because PostgreSQL ignores
  trailing-space differences in their comparisons. An integer `NOT IN` list
  on a declared bounded integer column can remove one uniquely listed excluded
  member, which widens the accepted set. It emits no site for string `NOT IN`
  lists, unknown or approximate column types, out-of-range integer members, a
  singleton, empty, duplicate-only, non-literal, or mixed lists. The
  `sql:drop-check` operator applies to both table constraints and
  row security policies: it replaces `CHECK (predicate)` or `WITH CHECK
  (predicate)` with the corresponding `true` clause.

  Candidate selection and safety context have different scopes. A SQL lane
  may use the default changed-lines mode or `whole_target` to choose which
  files can produce mutants. Before discovery, Assay reads every tracked,
  recognized, non-test SQL source under `judge.source_roots` from the prepared
  commit, including unchanged files, to resolve cross-file index attachments,
  column declarations, type changes and collations. Both `UNIQUE USING INDEX`
  and `PRIMARY KEY USING INDEX` link an index to its constraint; neither half
  is safe to mutate alone. An unnamed index has no source-derived identity; if
  the scan finds attachments, Assay skips it rather than guessing the name
  PostgreSQL generates. A declaration in another included file can establish
  the type for a schema-qualified `ALTER TABLE` check. An unqualified
  `ALTER TABLE` check gets no type-based widening site because its table
  depends on session `search_path`; inline checks use only their own
  `CREATE TABLE` declaration. Unknown or conflicting
  types are refused. `CREATE TABLE AS` query results are not type-inferred; Assay reads type facts only from an explicit parenthesized column list in that statement, so a later table cannot supply its column type. `CREATE TABLE IF NOT EXISTS` declarations do not establish types because PostgreSQL may skip them when the table already exists. Unqualified declarations are not used to infer types for schema-qualified references because their schema depends on session `search_path`. Declare roots that cover the complete DDL corpus the lane
  command applies; a dependency outside those roots cannot inform the scan.
  Unqualified `CREATE TYPE` and `CREATE DOMAIN` names retain possible
  temporary-schema provenance across later path changes. A catalog-first path
  is not enough unless it explicitly places `pg_temp` after `pg_catalog`.
  The connection's initial creation schema is unknown to a source scan, so
  unqualified tables remain possible temporary row types until source proves a
  non-temporary schema is first and usable. The full static path list is considered
  because PostgreSQL skips missing schemas; a later `pg_temp` can therefore be
  the creation schema unless an earlier schema is known to exist.
  Only a plain `CREATE SCHEMA name` proves the schema exists and is usable by
  the current role. `SET SCHEMA 'name'` does not prove that: PostgreSQL silently
  skips missing or inaccessible path entries. `CREATE SCHEMA IF NOT EXISTS`
  may leave existing access unchanged, so it also cannot prove usability.
  Revoking schema `USAGE`, changing its owner, or changing the effective role
  can invalidate that proof. Revoking `USAGE` from `PUBLIC` leaves the
  creator's direct privilege intact, and `REVOKE GRANT OPTION FOR USAGE` leaves
  ordinary `USAGE` intact. `SET LOCAL ROLE` expires at transaction end: commit
  restores the session role and rollback restores the prior role and schema
  facts. If source cannot establish whether a named grantee is the current
  schema owner, Assay treats the revocation as potentially removing access.
  The scan follows schema changes inside a transaction for later statements;
  commit keeps them and rollback restores the earlier source-known state.
  Bare built-in spellings such as `text` and `integer` are refused if a
  same-named source type exists. An earlier session-level `SET search_path`
  in the same source proves `pg_catalog` first only when it precedes the
  column's `CREATE TABLE` declaration. For an `ALTER TABLE` check, Assay uses
  the path at the original column declaration as type evidence and checks for
  unsafe path changes before the candidate. A later catalog-first setting
  cannot prove an earlier declaration; a later `RESET` or `set_config` does not
  retroactively invalidate an earlier candidate. A static `SET SCHEMA` to a
  non-temporary schema preserves PostgreSQL's implicit `pg_catalog`-first
  type lookup but does not prove the named schema exists or is usable for
  object creation; `SET SCHEMA 'pg_temp'` remains unsafe because temporary types
  can shadow built-ins. Unresolved schema values, updates to `pg_settings.search_path`,
  and unknown or computed `set_config` setting names are path changes. Dynamic
  `EXECUTE` in dollar-quoted executable text is an unknown path writer. An
  ordinary `UPDATE ... SET` is not path configuration,
  but a targeted `pg_settings` update is.
  A path setting inside an explicit transaction, including `SET LOCAL`, cannot
  prove resolution because rollback or transaction end can restore another
  path. Function, procedure, or routine `SET` clauses, `ALTER ROUTINE ... RESET`,
  and `ALTER ROLE`, `ALTER USER`, `ALTER DATABASE`, or `ALTER SYSTEM` settings
  do not change the current
  migration session. A `SET` or `RESET` in executable dollar-quoted routine
  text is treated as unsafe because calling that routine can change the session
  path. `RESET search_path`, `RESET ALL`, and `DISCARD ALL` also make path
  resolution unsafe because the connection-specific default is unknown. A
  `set_config` call that changes or may change `search_path` also makes
  unqualified lookup unsafe. PostgreSQL searches the temporary schema first
  for type names unless the path explicitly lists `pg_temp` after
  `pg_catalog`. A matching temporary table or view name is refused unless
  that ordering is set before the declaration; a transaction-local or later
  `SET` does not prove it. Renaming a temporary table, view or named type
  carries the same ambiguity, even across SQL files. A plain view that reads a
  temporary table is temporary too. Use `pg_catalog.text` or `pg_catalog.int4`
  when the catalog type is intended.

## Rust lanes (R1)

`judge.language = "rust"` is registered at R1 for changed-line LCOV judgment
(and at R2 for ingested cargo-mutants lanes only, B245 U8a).
The adapter maps `.rs` files and normalizes stable `cargo-llvm-cov`'s complete
zero `BRF`/`BRH` markers when the artifact has no `BRDA` records. That result
has branch capability `unavailable`; a lane that sets `require_branch = true`
is refused as `NO_MEASUREMENT/BRANCH_UNAVAILABLE`. R3 is not registered, and
there is no assay-native Rust mutator; Rust R2 exists only by ingesting
cargo-mutants' report, see [Rust R2 lanes (cargo-mutants)](#rust-r2-lanes-cargo-mutants).

A Rust R1 lane runs the real Cargo tools itself. A consumer's `assay.toml`
judge section can be declared as follows:

```toml
schema_version = 2

[lanes.assay-r1]
scope = "S1"
rigor = ["R0", "R1"]
enforcement = "gate"
argv = [
  "bash", "-c",
  "set -eu; cargo llvm-cov nextest --workspace --offline --locked --no-tests=fail --retries 0 --lcov --output-path coverage.info; cargo test --doc --workspace --offline --locked",
]
env = {}
env_passthrough = ["PATH"]
budget = "20m"
allow_argv_append = false

[lanes.assay-r1.judge]
language = "rust"
source_roots = ["crates", "bins"]
mode = "changed_lines"
fail_under = 100.0
allow_excluded = false
require_branch = false
base_source = "request"

[lanes.assay-r1.judge.coverage]
format = "lcov"
artifact = "coverage.info"

[lanes.assay-r1.isolation]
snapshot_selection = "repository"
```

Run-Gate should execute this command in `tester-unified-rust` (or a pinned
equivalent) with `network = "none"`. `--no-tests=fail` prevents an empty test
selection from passing, and retries stay at zero. Keep the coverage output at
the declared artifact path. Assay judges the 100% changed-line floor; a
project-specific step still enforces its own per-crate line and region floors
because those summaries are not part of the Assay R1 claim.

The vbpub Rust image carries stable Rust, cargo-nextest, cargo-llvm-cov,
cargo-mutants, cargo-deny, and its lock-keyed crate cache built with
`cargo fetch --locked`. Consumer lanes run Cargo with `--offline --locked`;
they do not vendor dependencies in Git.

**A Rust assay lane needs an image that also carries `pip` — OR must be a command lane.**
Run-Gate installs
an internal consumer's assay from the selected worktree with `python3 -m pip
--editable` before the judge starts, and `tester-unified-rust` ships `python3`
with no pip, no `ensurepip` and no venv module: a registered `kind = "assay"`
Rust lane stops at `run-gate: editable assay install failed` (`No module named
pip`) and reports `ERROR` with no verdict artifact. Two honest routes, and the
second is what hostobs proved:

1. Add `python3-pip python3-venv` to that image (measured: seven packages, no
   new base image, no lock change, no run-time network) — filed as B549 and, on
   the consumer side, as hostobs `HOB-44`.
2. Declare the lane as `kind = "command"` and run the judge from the mounted
   worktree's own source — `PYTHONPATH={worktree}/assay/src python3 -m
   assay.cli run <lane> --file assay.toml --verdict-json …` — which is exactly
   how assay is consumed inside this monorepo and installs nothing, so the
   locked offline Rust image needs no change. The cost is that the consumer owns
   the argv reaching the judge, so it must add its own post-checks: `assay
   verify`, `assay analyze verdict --expected-commit $(git rev-parse HEAD)`
   (the commit binding `verify` does not compare), a printout of the measured
   totals read from the artifact, and `exit_map` so the judge's status is the
   lane's verdict.

hostobs took route 2 and proved it through Run-Gate (PASS with the measured
totals in the lane log; `FAIL/UNCOVERED_LINES` when one kernel test file is
deleted and that deletion is committed in a temporary worktree). Its
`docs/CONSUMERS.md` is the worked example.

hostobs adopted the lane this section describes: `hostobs/assay.toml
[lanes.assay-r1]` declares `mode = "whole_target"` over the 33 `src` files of
its four functional crates at a 95.0 % line floor (measured 96.0377 %), and
`hostobs/run-gate.toml` reaches it through a `kind = "command"` lane while keeping
`selftest`. Its verdict records `branch_capability: "unavailable"`,
`branches_total: 0` and lists every uncovered executable line as a finding;
nothing about branches is asserted, because stable `cargo-llvm-cov` writes no
branch arcs (B523).

```sh
cd hostobs
run-gate lint
run-gate selftest
run-gate assay-r1      # command lane: no install, no pip needed (B549 / HOB-44)
```

Rust R2 is not adopted yet; this is a known issue, not a per-release waiver.
Assay's side of it (B245 U0-U5c: the `cargo-mutants-outcomes` ingestion, the
changed-lines diff and the zero-mutant verdict) is implemented and documented
in [Rust R2 lanes (cargo-mutants)](#rust-r2-lanes-cargo-mutants). Real Rust R2
qualification passed and hostobs has a hand-run consumer lane; what is still
open is adoption, since no release gate runs Rust R2. Its
target is a diff-scoped, 100%-killed cargo-mutants campaign at T3, run
asynchronously against the latest release with `--base <previous release
tag>`. It never gates a merge or release, and survivors become backlog items.
The target remains the full R1-R3 contract. The planned T1 sequence is
[`lint`, `assay-r1`]; T2 `gate` is [`lint`, `assay-r3`, `conformance`] without
`assay-r1`, and the release-time whole-project floor is enforced by Assay.
T2 declares one test-break/import-break canary; the uncovered-line probe stays
a separate T3 lane.

The detailed, binding record is
[Rust methodology](RUST-METHODOLOGY.md). Package order and deferred work are in
`nyxloom-trove/4-backlog.md` (B241-B250).

## Rust R2 lanes (cargo-mutants)

A Rust R2 lane runs `cargo mutants` itself, inside the snapshot, and assay
judges the `outcomes.json` the tool wrote (R2 by ingestion, B245). The format
is `cargo-mutants-outcomes`, registered twice on one lane: as the
`judge.mutation` format (the R2 evidence) and as the `result_report` format (the
R0 evidence, so the baseline's own test run decides R0 instead of cargo-mutants'
exit codes 2 and 3). Assay accepts only cargo-mutants `27.x` reports. The
lane is a `changed_lines` lane: assay produces the diff itself and hands it to
the tool through the argv placeholder `{assay.changed_diff}`.

`judge.language = "rust"` is registered at R1 and R2 in the CLI registry (B245
U8a), so `assay run` accepts this lane directly. Only the ingested path exists:
a native Rust R2 lane (no `judge.mutation.format`) is refused at lane load, as
for native `javascript`, because assay has no Rust mutator; Rust R3 is not
registered.

### The lane template

```toml
schema_version = 2

[lanes.assay-r2]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = [
  "cargo", "mutants",
  "--test-tool", "nextest",
  "--test-workspace=true",
  "--jobs", "1",
  "--timeout-multiplier", "10",
  "--minimum-test-timeout", "25",
  "--cargo-arg=--locked",
  "--cargo-arg=--offline",
  "--in-diff", "{assay.changed_diff}",
  "--output", "assay-mutants-out",
]
env = {}
env_passthrough = ["PATH"]
budget = "2h"
allow_argv_append = false

[lanes.assay-r2.isolation]
snapshot_selection = "repository"

[lanes.assay-r2.judge]
language = "rust"
mode = "changed_lines"
source_roots = ["crates/core/src", "crates/io/src"]
base_source = "request"

[lanes.assay-r2.judge.mutation]
format = "cargo-mutants-outcomes"
artifact = "assay-mutants-out"
fail_under = 100.0

[lanes.assay-r2.result_report]
format = "cargo-mutants-outcomes"
path = "assay-mutants-out"
```

Commit a `.gitignore` entry for the output directory (`/assay-mutants-out/`).
Assay creates the directory itself, empty, in the snapshot; a post-run
`git status` that lists it as untracked ends the run `NO_MEASUREMENT/DIRTY_TREE`,
and only a COMMITTED `.gitignore` counts. This template is loaded by the
shipped lane loader in the documentation test suite, so every rule below that is
checked at lane load is already satisfied by it. The paths (`crates/core/src`,
`assay-mutants-out`) are placeholders for your workspace.

Run it in `tester-unified-rust` with `network = "none"`, as for the R1 lane
above, with the comparison base from the gate request (`base_source =
"request"`) or a fixed `judge.base`.

**The flags.**

- `--test-tool nextest` is REQUIRED, and lane load does not check it. Assay reads
  a mutant's test phase `Failure(100)` (nextest's own "a test failed" exit) as
  KILLED. With the default `cargo test` a failing test exits 101, which assay
  reads as `Crashed`, so every kill becomes a crash and the lane ends
  `ERROR/EXEC_FAILED`: loud, never a false pass, but useless.
- `--test-workspace=true` (or `=false`) should be written explicitly; this is a
  recommendation, not a rule: the lane loads without it (the template's loading
  test does not depend on it). The unset default tests only the mutated package,
  so a crate whose tests live in another package has no tests of its own,
  nextest exits 4 and every mutant is `Crashed`. With `=true`, `--jobs N`
  multiplies the per-mutant cost by the whole workspace's test time; scale
  `--jobs` and `budget` only after measuring your workspace.
- `--cargo-arg=--locked --cargo-arg=--offline`: the gate has no network and the
  lock file is the contract.
- `--timeout-multiplier 10` is the decided timeout scaling (D8,
  `RUST-R3A-SPIKES.md`): the per-mutant limit is ten times the unmutated
  baseline's test time, so a slow suite keeps a proportionate limit with no
  fixed constant. `--minimum-test-timeout 25` is the floor under that scaling,
  lowered from 120 s for B560. Why the floor was lowered: the first real hostobs
  run had a 2 s baseline, and its 6 timed-out mutants at the 120 s floor cost
  6 x 120 s = 12 of the run's 17 minutes (`RUST-B245-U0-MEASUREMENTS.md`, "Cost");
  six mutants at 25 s cost about 150 s (arithmetic, not measured). A suite whose
  baseline takes 12 s or more gets the same limit as before; one below that now
  gets a shorter limit (10 x baseline, at least 25 s). Which flag sets were MEASURED: the D8
  set was accepted by cargo-mutants 27.1.0 in spike 5b (with `--jobs 2`), and it
  used a 120 s floor; a floor of 25 s was NOT measured. A fixed `--timeout 20
  --jobs 1` was the set of the U0 capture (`rust-b245-u0/scripts/run-u0.sh`). A
  fixed `--timeout 120` was measured nowhere. A fixed `--timeout <seconds>` under
  `--test-workspace=true` is risky: if it is shorter than the workspace's test
  time every mutant becomes a `Timeout`, and `Timeout` outranks survivors, so the
  lane ends `BUDGET_EXCEEDED` (see the terminals below). A mutant that exceeds
  the limit is a `Timeout`.
- The floor is a knob for your host, not a measurement of it. On a contended or
  slow host, raise the floor with `--minimum-test-timeout <seconds>` in the lane
  argv, or raise `--timeout-multiplier`, to make a load-induced `Timeout` less
  likely. The classification is these facts in the code: a cargo-mutants
  `Timeout` normalises to the `budget_exceeded` bucket and is never a kill
  (`src/assay/mutation_parsers/cargo_mutants_outcomes.py`, `_STATUS_BUCKETS`); a
  `CaughtMutant` whose test phase timed out is refused as unreadable rather than
  read as a kill (same file, near line 488); `judge_mutation`
  (`src/assay/mutation.py`) returns `BUDGET_EXCEEDED`/`LANE_TIMEOUT` for a
  non-empty `budget_exceeded` bucket AHEAD of the survivor branch and of any
  PASS, and a non-empty `crashed` ranks higher still and returns `ERROR`; and the
  kill percentage counts only killed and survived (`mutation_pct`, same file). So
  a timeout caused by host contention can make the lane `BUDGET_EXCEEDED`, never
  PASS and never a kill. One caveat, independent of this floor: a test with its
  own wall-clock deadline (or a nextest `slow-timeout` with `terminate-after`, if
  your consumer configures one) that fails under load is a test failure, and a
  test failure counts as killed.
- `--in-diff {assay.changed_diff}` is the changed-lines restriction.
- `--output <out>` is the directory assay reserves and reads; see below.

**`{assay.changed_diff}`.** `{assay.` is a reserved placeholder namespace with one
known token. The token must be a WHOLE argv element (`"--in-diff",
"{assay.changed_diff}"`; `"--in-diff={assay.changed_diff}"` is refused) and
appear exactly once. It is required on a `changed_lines` lane that ingests
`cargo-mutants-outcomes` (without it the tool would mutate the whole crate while
assay judges only the changed lines), and refused on `whole_target`, on any
lane that does not declare R2 with this format, on a lane that also declares R3
(declare R3 on a separate lane), in `env` and in `environment_command`. A token
appended at run time (`allow_argv_append`) is not substituted and is refused.
Before the baseline runs, assay writes `git diff` of the declared base against
the commit (`a/` `b/` prefixes, no renames, restricted to your `source_roots`,
relative to the cargo workspace root) to a private file outside the snapshot and
substitutes its path at the process boundary only: the verdict's `argv_declared`
and `argv_effective` keep the placeholder. An empty diff is normal (a docs-only
change) and ends `INCONCLUSIVE/NO_MUTANTS`, see below. The verdict records the
handoff in `judgment.r2.changed_diff` (`base_rev`, `head_rev`, `relative_to`,
`sha256`, `bytes`); `assay verify` checks its shape and revisions but, from the
document alone, cannot recompute the hash. If the command rewrites, truncates or
deletes the handoff file, R2 ends `ERROR/UNREADABLE_ARTIFACT`.

**`--output <out>`.** The output directory is spelled three times and the three
must name ONE directory: argv `--output`, `result_report.path` (both relative to
the lane's `cwd`, where the command runs) and `judge.mutation.artifact`
(relative to the project root; equal to `cwd` joined with the other two). Lane
load refuses a lane whose spellings disagree, and also:

- `-o` and `-o<dir>` (the tool's short spelling; assay does not recognise it),
  `--output` more than once or without a directory, `--output` after a `--`
  separator, and a `CARGO_MUTANTS_OUTPUT` entry in `env` or `env_passthrough`.
- `mutants.out` as the artifact name. cargo-mutants itself creates
  `<out>/mutants.out` and rotates an existing one to `mutants.out.old`; assay
  holds `<out>`, not the child, so name your own directory.
- an artifact equal to or inside any `judge.source_roots` entry. Use
  `crates/core/src`, not the crate directory `crates/core`, when the output
  directory sits beside the sources (and never put it under `src`).

At run time `<out>` must be untracked at the commit and EMPTY at the start. A
non-empty in-tree `<out>` is copied into the tree the tests run against
(measured, `.gitignore` or not), so assay refuses it as
`ERROR/UNREADABLE_ARTIFACT` ("not empty") and never writes into the directory.
A tracked `<out>` ends this way end to end: the materialised tracked file makes
the directory non-empty and that reservation refuses first. (`BAD_LANE_CONFIG` is
only the runner's own tracked-path branch, reached at unit level.)

**The workspace-root rule.** The lane's `cwd` must be inside a cargo workspace
or be a lone package. Assay anchors the tool's `file` paths, and the diff's
`--relative`, on the nearest `Cargo.toml` holding a `[workspace]` table, walking
up from the lane's cwd and reading each manifest from the COMMITTED blob, never
from the checkout the command could have edited; a lone package is its own
root. No workspace and no package manifest is `ERROR/BAD_LANE_CONFIG` before the
command runs. A wrong anchor silently selects nothing (exit 0), which is the
zero-mutant case below, never a PASS. A workspace member DIRECTORY named `b` is
unsupported: measured, it matched no mutant for an unexplained reason. Only `b`
was run; `a` was NOT run (refused as a precaution, so it is unmeasured). The
qualification lint (U7) will refuse such members. Rename the directory (the
package name does not matter).

### The terminals

| What the report and run show | Verdict |
|---|---|
| A surviving mutant (below `fail_under`) | `FAIL` / `MUTANTS_SURVIVED` |
| A mutant that timed out (`Timeout`; outranks survivors) | `BUDGET_EXCEEDED` / `LANE_TIMEOUT` |
| A crashed mutant: the test phase ended `Failure(4)` (nextest ran no test), `Signalled` or `Other`, or any non-100 failure | `ERROR` / `EXEC_FAILED` |
| An unreadable, tampered or stale report (outside the command's time window, `end_time` null, a mutant with no consistent diff, a rotated `mutants.out.old`, a symlink, a hard link, a missing member), or a non-empty `<out>` | `ERROR` / `UNREADABLE_ARTIFACT` |
| The baseline test run failed (`cargo-mutants` exit 4) | R0 `FAIL`, decided by the report |
| No report, exit 0, on a `changed_lines` lane that was handed the diff (nothing to mutate) | `INCONCLUSIVE` / `NO_MUTANTS`, with `judgment.r2.report_absent` true and producer version `unobserved` |
| Any other absent report (no diff handoff, a failed exit, a refused directory) | fails closed: `ERROR` / `UNREADABLE_ARTIFACT`, or R0 decided by the exit code |
| A directory that was never read (the run ended before the command's result was consumed) | `ERROR` / `EXEC_FAILED`, not `UNREADABLE_ARTIFACT` (under a timeout the run ends `BUDGET_EXCEEDED`) |

The precedence is crashed > timeout > survivors. The timeout bucket outranks
survivors, so a run with both a survivor and a timed-out mutant reports
`BUDGET_EXCEEDED`, not `FAIL`; the survivors are still listed. A run whose report is usable and fresh decides R0 whatever the tool's
exit code was (1, 70, -9, 4); only an absent, stale or unusable report leaves R0
to the exit code, and R2 then fails closed. A zero-mutant run is never a PASS:
`lines_without_candidates` lists the diff's added lines under your
`source_roots`, so "nothing to mutate" is reviewable. An `Unviable` mutant (it
does not compile) is a discarded mutant with a recorded reason, not a survivor.

### What is not measured

- Mutant name shapes other than `BinaryOperator`, `FnValue` and `MatchArmGuard`
  (`UnaryOperator` and the rest): such a mutant is bound by its span and its
  diff alone, not by a token its name carries.
- A `Timeout` in the Build phase, and an `Unviable` mutant with a `Signalled` or
  `Other` Build status: refused as `UNREADABLE_ARTIFACT` until a real run shows
  their shape.
- CRLF sources and `\r` in spans.
- Scale: no real hostobs-sized campaign has run (B245 U7/U8), nor a workspace
  root below the git top with several members, nor `--jobs` above 1.
- The cross-check of each mutant's diff against the `mutants.json` the tool
  also writes (design Q4) is deferred: the directory artifact carries only
  `outcomes.json` and `diff/*.diff`, so the parser cannot read that file yet.

## JavaScript/TypeScript lanes (R1, R2 by ingestion, and R3 canary)

`judge.language = "javascript"` is a changed-line lane over
`.js`/`.jsx`/`.ts`/`.tsx` — one language name for all four. It resolves at
**R1** (coverage), **R2 by evidence ingestion** — your own argv runs StrykerJS
inside the snapshot and assay judges the report
([below](#r2-for-javascript-by-ingesting-strykers-report-b046)) — and **R3**
by the existing canary runner. Assay still ships no JS/TS
mutation engine, so a *native* R2 lane is still refused. B087 registers R3
and local real-Vitest tests exercise both mechanisms. Both dstdns canaries
were qualified under Assay 9.0.0/schema v15; their retained verdicts and
verifier transcripts document that release. The integrated Assay release gate
is separate. See the
[qualification report](../nyxloom-trove/reports/B087-js-r3-qualification.md).

### Make your test runner emit `coverage-final.json`

`format = "coverage-istanbul-json"` is istanbul's own coverage-map document.
nyc/istanbul and Jest (`--coverageReporters=json`) emit it natively; for
Vitest, add a coverage provider and ask for the `json` reporter. Point the
report directory at the same gitignored place your verdict goes:

```bash
npm install --save-dev @vitest/coverage-istanbul
```

**Install the istanbul provider, not the v8 one.** See
[the provider warning](#the-v8-provider-is-not-safe-to-gate-on) below before
reaching for `@vitest/coverage-v8`; it is faster and needs no instrumentation
step, and it will also pass your gate on lines that never ran.

```ts
// vite.config.ts
import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    coverage: {
      provider: 'istanbul',        // NOT 'v8' -- see the warning above
      reporter: ['json'],          // 'json' IS coverage-final.json
      reportsDirectory: '.assay',
      include: ['src/**'],
      clean: false,                // RECOMMENDED inside an assay snapshot -- see below
    },
  },
})
```

`reporter: ['json']` writes `.assay/coverage-final.json`. Do not use
`json-summary` (totals only, no per-file detail) or `lcov` (a different
registry format — if you prefer it, declare `format = "lcov"` instead and
point at `lcov.info`).

### Add an R3 canary to a JavaScript lane

R3 checks that the lane's command rejects a deliberately transformed target. Use
`import-break` when the test suite imports the target file; it must make the
command fail with `COMMAND_FAILED` and execute the injected statement so it can
write its per-attempt receipt. If a lint or type-check step rejects the
transformed source before tests import it, the attempt is `INCONCLUSIVE`; use
`uncovered-line` when the lane also declares R1 coverage. Its appended
function body must make R1 fail with `UNCOVERED_LINES`. Choose a tracked source
file that the lane's tests import; do not point the canary at a test file. See
the
[receipt rationale](DESIGN-GUIDE.md#r3-import-break-receipt-attribution).

This complete schema-v2 lane uses the existing Vitest installation in the
clean invoking checkout through `link_paths`. Keep `coverage.clean = false`
in `vitest.config.ts` as shown above. Replace the target with a real
test-imported file and measure the command duration before setting the
budgets:

```toml
schema_version = 2

[lanes.ui]
scope = "S1"
rigor = ["R0", "R1", "R3"]
enforcement = "gate"
argv = ["npx", "--no-install", "vitest", "run", "--coverage"]
env = {}
env_passthrough = ["PATH", "HOME"]
budget = "45m"
allow_argv_append = false

[lanes.ui.isolation]
snapshot_selection = "repository"
link_paths = ["node_modules"]

[lanes.ui.judge]
language = "javascript"
source_roots = ["src"]
fail_under = 100.0
allow_excluded = false
base_source = "request"

[lanes.ui.judge.coverage]
format = "coverage-istanbul-json"
artifact = ".assay/coverage-final.json"
producer = "istanbul"

[lanes.ui.judge.canary]
mechanism = "uncovered-line"
target = "src/app.ts"
budget_per_attempt = "15m"
```

`budget_per_attempt` bounds one target's control and transformed runs;
the lane `budget` also includes the ordinary baseline run. For one target,
expect one baseline run plus two isolated command runs. Each additional
target adds two more full command runs. `import-break` and `uncovered-line`
are separate lane declarations because a lane names one mechanism.

Run a request-based lane with the gate's selected base and retain progress:

```bash
mkdir -p .assay
assay run ui --request-base "$BASE" --resume --progress .assay/progress-ui.jsonl --verdict-json .assay/verdict-ui.json
```

**`clean: false` is RECOMMENDED for any lane assay judges — and if you
forget it, assay now names the cause instead of reporting no coverage
(B049/A-408).** Vitest's own default (`coverage.clean = true`) deletes and
recreates `reportsDirectory` before writing to it. assay's own
`safeio.reserve_output` (`runner.py:1692`) opens and holds that directory's
own file handle *before* your lane's command runs, specifically so it can
read the artifact back afterward without a second, race-prone directory
walk (B006(b)); `reservation.consume()` (`runner.py:1771`) then reads through
that SAME held handle once the command exits. A tool that deletes and
recreates the directory — rather than writing into the one directory assay
already opened — orphans that handle: it now points at an empty, unlinked
directory, so `consume()` finds nothing, even though a fully populated
`coverage-final.json` genuinely exists on disk at that path by the time your
command exits.

Up to assay 4.1.0 that read as `NO_MEASUREMENT`/`EMPTY_COVERAGE` — "your
tests produced no coverage" — for a lane that in fact ran cleanly and
covered everything, and nothing about the failure pointed at
`coverage.clean`. **From 5.0.0 it is `ERROR`/`UNREADABLE_ARTIFACT`, and the
message names the directory, the cause and the fix**: *"the directory
'.assay' that assay reserved this output in was deleted and recreated while
the lane's command ran … Turn the tool's clean/rm-first option off (for
example Vitest's `coverage.clean = false`) or have it write into the
existing directory instead of replacing it."* The check is one `fstat` on
the descriptor assay already holds (`st_nlink == 0` on the orphaned
directory inode), so it costs nothing and adds no new race; it applies to
**every** artifact assay reserves, not only coverage — a SQL R2
`equivalence_artifact` and a mutation lane's kill-signal artifact are read
through the same reservation, and a directory-recreating step under either
of those used to report every mutant as `crashed`.

Declaring `clean: false` is still the right thing to do — it is one line, it
keeps the lane on the fast path, and a named refusal is still a refusal.
Measured directly: an otherwise fully-covered real lane run through the real
CLI returned `EMPTY_COVERAGE` with Vitest's default `clean: true` on 4.0.0,
and `PASS` with the correct 100% figure the moment `clean: false` was added
and nothing else changed. `cleanOnRerun` (Vitest's watch-mode-only sibling)
is irrelevant to `vitest run` and does not need setting.

### JavaScript lanes and the dependency closure

**The mechanism, confirmed in source, not assumed.** Every R1/R2/R3 snapshot
is `git read-tree <commit>` into a fresh `tempfile.mkdtemp` (`isolation.py`):
only TRACKED blobs exist there (A-161/A-184 — a lane judges committed
objects, never the working tree). A gitignored `node_modules/` is therefore
absent from the snapshot BY CONSTRUCTION, exactly as intended — this is
correct, and "fix" it by tracking `node_modules` is not a real option.
Python's dependency closure is a venv and Go's is `GOMODCACHE`, both
out-of-tree, so neither adapter ever met this; JavaScript's closure is
in-tree and gitignored, so it is the first language where the snapshot
genuinely needs something the checkout has that the snapshot does not.

**The consequence, and why it is not merely slow.** `npx vitest run
--coverage` inside a snapshot with no `node_modules` does not fail loudly.
`npx` FETCHES a missing package from the npm registry by default — unpinned,
over the network, from inside an isolated snapshot nothing else in this
project ever lets touch the network — unless `--no-install` is passed, in
which case it fails with a clear resolution error instead. Either way,
nothing here is what a consumer who has not read this section expects:
either an unpinned toolchain silently substitutes for the pinned one, or the
lane reads `NO_MEASUREMENT` for a reason that looks like "vitest is
missing" rather than "the dependency closure was never a design consumers
of Python/Go lanes had to think about."

**`environment_command` (B010) cannot vouch for this.** It runs in the
*invoking* environment, before any snapshot work (DESIGN-GUIDE §4) — so a
probe like `node -e "require.resolve('vitest')"` passes in the checkout
(where `node_modules` really is present) while the snapshot the lane's own
command actually runs in still has nothing. Declaring one to "check Node
is available" is fine; declaring one to vouch for the dependency closure is
a false sense of safety.

#### (a) The honest default: the image carries the cache, the snapshot rebuilds the closure OFFLINE

Same doctrine as the image-baked judge (B009): the gate image carries an npm
cache populated from the committed `package-lock.json` — either baked in at
image build time (`npm ci --cache /opt/npm-cache --prefix <app>`, then
discard the resulting tree) or mounted as a persistent `~/.npm/_cacache`
provided by the environment tool (a ciu v8 `[testing.environments.<e>]
extra_mount`, for example). The lane's own argv then starts with the
OFFLINE install and ends with the PINNED, no-fetch runner — both flags doing
real, distinct work: `--offline` fails loudly the instant the cache is
missing anything (never a silent network fetch), and `--no-install` turns a
missing `vitest` binary into a refusal instead of an `npx` fetch.

A worked MONOREPO lane — a real layout, not a root-level toy: the app lives
under `applications/webapp-ui-react/`, which is where its own `package.json`,
`node_modules` and `vitest.config.ts` all resolve, so the lane declares that
directory as its `cwd` (B043, schema v9 — this is what retired the old
`bash -c "cd … && …"` wrapper) while its `artifact` path stays spelled
relative to the PROJECT root, not the app root:

```toml
schema_version = 2

[lanes.ui_unit]
scope = "S1"
rigor = ["R0", "R1"]
enforcement = "gate"
cwd = "applications/webapp-ui-react"
argv = ["bash", "-c",
  "npm ci --offline --no-audit --no-fund && npx --no-install vitest run --coverage"]
env = { npm_config_cache = "/opt/npm-cache", CI = "1" }
env_passthrough = ["PATH", "HOME"]
budget = "15m"
allow_argv_append = false

[lanes.ui_unit.isolation]
snapshot_selection = "repository"

[lanes.ui_unit.judge]
language = "javascript"
source_roots = ["applications/webapp-ui-react/src"]
fail_under = 100.0
allow_excluded = false
base_source = "request"

[lanes.ui_unit.judge.coverage]
format = "coverage-istanbul-json"
artifact = "applications/webapp-ui-react/.assay/coverage-final.json"
producer = "istanbul"
```

`producer` is **required** on a `coverage-istanbul-json` lane, and a lane that
omits it is refused at load. That format is written by several toolchains
that disagree about what parts of the document mean, so there is no value
assay could imply that would be correct in every context — see
[Declaring the coverage producer](#declaring-the-coverage-producer-b045)
below for the full vocabulary and the refusals.

A root-level app — no monorepo `cd` needed, `package.json` sits beside
`assay.toml` — keeps the short form instead:
`argv = ["bash", "-c", "npm ci --offline --no-audit --no-fund && npx --no-install vitest run --coverage"]`,
with `artifact = ".assay/coverage-final.json"` (matching the `vite.config.ts`
snippet earlier in this section).

`budget` is a measurement you make, not a number this guide invents — time
the offline install plus the real run once, in the actual gate environment,
and set the budget from that.

**One R3 lane selects one canary mechanism and runs three commands:** its
baseline, the canary control, and the transformed target. The two canary
commands use their own fresh snapshots, so each repeats the offline install
from a cold `node_modules`. This triples the cost of that lane. The lane's
`mechanism` is exactly one of `import-break` or `uncovered-line`; declare
separate lanes if you want to exercise both, and budget each lane for its own
baseline and two canary commands. R3 is registered and has local real-Vitest
oracles. Both dstdns canaries were qualified under Assay 9.0.0/schema v15;
their retained verdicts and verifier transcripts document that release. The
[qualification report](../nyxloom-trove/reports/B087-js-r3-qualification.md)
records the evidence and scope. This is distinct from Assay's integrated
release gate.

Gitignore what the run writes — the coverage directory, and anything your
runner drops beside it — in the same change that adds the lane:

```text
applications/webapp-ui-react/.assay/
```

#### (b) Linking a dependency closure into the snapshot: `link_paths` (B041(b))

Rebuilding the closure inside every snapshot is correct but not free, and R3
triples the cost. `link_paths` is the declared alternative: named directories
from the **invoking checkout** are symlinked into every snapshot the lane
creates, immediately after `read-tree` and before any command runs.

<!-- assay-doc-example:skip reason="the isolation sub-table of the worked lane above, quoted on its own to show the key; the whole loadable lane is in pattern (a)" -->
```toml
[lanes.ui_unit.isolation]
snapshot_selection = "repository"
link_paths = ["applications/webapp-ui-react/node_modules"]
```

**The trade-off, stated plainly.** Pattern (a) is still the honest default.
A snapshot is normally built from committed objects alone, so what it holds
is bound to the recorded commit; a linked path is not — it is whatever the
checkout happened to hold when the lane ran. That is exactly why the verdict
records `snapshot_policy.link_paths` (sorted, and omitted entirely when the
lane declared none): a reviewer reading a verdict with a non-empty
`link_paths` knows the judgment's dependency closure is only as reproducible
as that checkout was.

**The rules, each with its own refusal.**

| rule | refusal when broken |
|---|---|
| repo-top-relative, forward-slash, no `..`, no leading `/`, no `.git` component; strictly ascending, unique, at most 64 entries; declared-but-empty is refused (omit the key instead) | `ERROR`/`BAD_LANE_CONFIG` at **load** |
| the directory must exist in the invoking checkout | `NO_MEASUREMENT`/`MISSING_EXTERNAL_TOOL` at run time, naming the path |
| the path must **not** be tracked at the resolved commit | `ERROR`/`BAD_LANE_CONFIG` — linking a tracked path would replace committed content with working-tree content |
| the path's parent must exist in the snapshot | `ERROR`/`BAD_LANE_CONFIG` — assay never `mkdir -p`s into a snapshot |
| the path must be ignored by a **committed** `.gitignore` | `ERROR`/`BAD_LANE_CONFIG` — see the trailing-slash trap below |
| the lane's own `cwd` must not be the path, or lie beneath it | `ERROR`/`BAD_LANE_CONFIG` at **load**, naming both keys — a linked path is untracked and a `cwd` must be tracked, so no commit satisfies both. A link *beneath* the `cwd` is the ordinary shape and is fine |

An absent directory is `MISSING_EXTERNAL_TOOL` rather than `BAD_LANE_CONFIG`
on purpose: the same lane file is correct on a machine whose image ran the
offline install and incorrect on one that did not, so the lane file is not
what is wrong — a declared prerequisite the environment did not provide is.

**The trailing-slash trap — read this one.** Your existing rule is almost
certainly `node_modules/`, with a trailing slash, because that is what every
JS project's `.gitignore` carries. **It will not work here.** Git treats a
trailing-slash pattern as directory-only, and what assay plants is a
*symlink*, which git does not count as a directory — so the link shows up as
untracked content and assay refuses the lane. Drop the slash:

```text
applications/webapp-ui-react/node_modules
```

That single rule ignores both the real directory in your checkout and the
link in the snapshot. Assay refuses at materialisation, with a message naming
the slash and this fix, rather than letting the lane's own command be blamed
for a `DIRTY_TREE` afterwards.

**Teardown never touches your files.** Snapshot teardown removes the *link*,
never what it points at — proven by a test that plants a real symlink to a
real directory, puts a canary file inside it, tears the snapshot down on both
the success and the failure path, and asserts the canary's bytes are intact.

`excluded_dir_names` already excludes `node_modules` from judging, the link is
not a tracked path so the diff never sees it, and istanbul keys under it are
inert — so linking a closure changes what is *available* to the command, never
what is measured.

### Four things that behave differently from a Python lane

**Absolute paths in the artifact are handled for you.** Istanbul keys every
record by absolute filesystem path (`/build/agent/7/src/App.tsx`), not a
project-relative one. Assay resolves those against the repository top itself,
so a key naming a file inside the repository is matched against the diff
normally and a key naming anything outside it (a dependency, a generated file
under `node_modules`) simply never matches a changed file. There is nothing to
configure, and no `--coverage.reportsDirectory` layout that breaks it.

**`allow_excluded` has nothing to exclude.** This format carries no per-line
exclusion field: an `/* istanbul ignore next */` or `/* v8 ignore next */`
hint leaves no trace a parser can read, so by the time assay sees the document
an ignored line is indistinguishable from a line that was never code.
`exclusion_capability` is reported `"unavailable"`, and the lane's
`allow_excluded` is never consulted. Suppressing a line therefore does not
launder it past the floor — it just makes the line non-code, the same as a
comment.

**Some real lines are not judged at all, and which ones depends on your
provider.** A line with neither a statement nor a supported default-argument
node falls out of both the numerator and the denominator. Under
`@vitest/coverage-istanbul` that includes **plain function signature lines,
function-level closing braces, and a `const x =` line whose recorded
statement starts on its initialiser**: measured on assay's own committed
fixture, 23 non-comment lines across six files. Under `@vitest/coverage-v8`
only 13, all of them type declarations TypeScript erases anyway. The practical
consequence: a diff that touches *only* a signature without a default can report
`executable = 0` and PASS. This is not a coverage claim about those lines, it
is the absence of one — assay reports what the artifact measured and never
invents a status for a line the instrumenter did not record. If that matters
for your gate, `judge.mode = "whole_target"` judges whole files instead of a
diff.

**Defaulted parameters with signature-line arcs are judged, including when the
default is unused
(B080).** Keep `producer = "istanbul"` in the lane above and set
`require_branch = true` to require branch evidence. For example:

```typescript
export function label({ text = 'untitled' }: { text?: string }) {
  return text;
}

label({ text: 'given' }); // function ran; its default branch is still uncovered
label({});               // exercises the default branch
```

When the signature has no statement entry and an arm of that same default
branch is attributed to its node's physical line, assay uses the enclosing
function's call count to classify that line. The first call covers the signature
line
while leaving its default branch at 0/1; adding the second covers that branch
at 1/1. With no call, both the line and branch are uncovered. Existing
statement classifications take priority. Required missing or ambiguous
function metadata produces `ERROR/UNREADABLE_ARTIFACT`; regenerate the complete
coverage JSON with the declared producer so its `fnMap` and `f` are retained.

**Known multiline gap:** if the default node starts on one line and all of its
arms are attributed to other lines, the node line stays unclassified. Its
arms keep their existing treatment. For example, a default on the next line
can already have a measured statement inside an immediately invoked function:

```typescript
export function label({ text =
  (() => { return 'untitled'; })()
}: { text?: string }) { return text; }
```

A diff touching only the first line can still PASS at 0/0. A broader rule
could classify that line from function calls and change its number to 1/1;
the operator chose to preserve the existing count in this release (A-459).

Files with the supported signature-line arcs previously triggered a named
refusal when judged, or a
contradictory-record diagnostic outside the diff. Both symptoms are fixed.
Previously-PASS changed-line numbers stay the same; previously-refused
whole-target lanes now include the newly classified signatures. The measured
four-file consumer example gains six executable lines (54→55, 105→108, 1→2,
37→38). B054's separate braceless-`if` contradiction handling is unchanged.
See the [classification rationale](DESIGN-GUIDE.md#default-argument-signature-lines-b080-a-456).

**`require_branch = true` is legal on this format when — and only when — you
declare `producer = "istanbul"`.** Istanbul's `branchMap` means one thing
under the istanbul instrumenter family (real per-arm arcs) and a different
thing under `@vitest/coverage-v8`/`c8` (v8's own executed/unexecuted ranges),
so the answer depends on a fact the format name does not carry. Declare the
producer and `branch_capability` is `"reported"` with real arcs; declare no
producer and it stays `"unavailable"`, which is a measured refusal rather
than a gap. See **Declaring the coverage producer** below.

**A type-only module is not a coverage failure.** A `.ts`/`.tsx` file whose
top-level statements are all `import type` / `export type` /
`export interface` / `type` / `interface` / `declare` is erased by the
TypeScript compiler, so no instrumenter records it and it is absent from the
artifact. assay classifies such a file as code-free rather than failing the
lane over it. The recogniser is a narrow lexer, not a TypeScript parser:
anything it does not recognise — a declaration split over several top-level
lines, a `.js` file, a runtime statement sharing a line with a type — answers
"has code", which shows up as a visible unmeasured-file failure you can act
on rather than a file silently dropped from the judgement.

### Declaring the coverage producer (B045)

A coverage **format** says what SHAPE a document has. It does not say what
WROTE it — and `coverage-istanbul-json` is written by several toolchains that
disagree about what parts of it mean. Since schema v9 the lane declares the
producer too, and assay records it in the verdict as
`judgment.r1.coverage_producer`.

<!-- assay-doc-example:skip reason="one table of the worked lane above, quoted on its own to show the key in isolation; the whole loadable lane is in the dependency-closure section" -->
```toml
[lanes.ui_unit.judge.coverage]
format = "coverage-istanbul-json"
artifact = "applications/webapp-ui-react/.assay/coverage-final.json"
producer = "istanbul"
```

The vocabulary is closed **per format**. A producer name that is real for a
different format is refused here, because the key answers "what wrote THIS
artifact", not "is this a producer somewhere".

| format | producer values | required? |
|---|---|---|
| `coverage-istanbul-json` | `istanbul` — the babel-plugin-istanbul family: `nyc`/`istanbul`, Jest with its default `babel` provider, `@vitest/coverage-istanbul`, `vite-plugin-istanbul`. They share one instrumenter, so they are one producer for every purpose assay has. | **yes** |
| | `vitest-v8`, `jest-v8`, `c8` — spellable, and **refused at load by name** (see below) | |
| `coverage-py-json` | `coverage.py` — the only producer | no |
| `go-cover` | `go-test` — `go test -coverprofile=<file>`, the unit-test path | no |
| | `covdata` — `go tool covdata textfmt -i=<GOCOVERDIR> -o=<file>`, over the counter data a `go build -cover` binary writes while running. The **integration** path: evidence about a real process, not a test binary. | |
| `lcov`, `cobertura` | *no vocabulary is open yet* — declaring `producer` on one of these is refused | n/a |

**Why it is REQUIRED for `coverage-istanbul-json` and optional elsewhere.** If
an implied `istanbul` were wrong — the lane really runs
`@vitest/coverage-v8` — nothing would fail loudly: the run would report PASS
over lines that never executed. A default is legitimate only when it is
correct in the absence of information, and here it is not. `coverage-py-json`
has exactly one producer, so an omission cannot silently pick the wrong one.

**`go-cover`'s two names shipped with the Go wave, and are OPTIONAL.** They
were deliberately withheld until a build could actually run a Go lane —
shipping a closed vocabulary nothing can produce, check or explain is exactly
the speculative naming this project refuses. The key is optional rather than
required because `go-test` and `covdata` **agree**: both emit `cmd/cover`'s
own text format, from the same instrumenter, so no reading of the artifact
depends on which one wrote it. Declare it anyway when you have the choice —
it records how the evidence was obtained, and `covdata` evidence can cover
code that no unit test executes, which is a materially different claim even
when the bytes are interchangeable.

#### The three producers assay refuses, and how to fix each

Each of these is refused *by name*, at load, with its reason and its fix —
never as "unknown producer", which would tell you that you had made a typo
when in fact your coverage is unsound.

| producer | why it is refused | the fix |
|---|---|---|
| `vitest-v8` | **Measured defect** (A-346, next section): reports never-executed lines as executed when a ternary appears earlier in the same block. Reproduces on both released Vitest majors. | `provider: 'istanbul'` in the Vitest coverage config, install `@vitest/coverage-istanbul`, declare `producer = "istanbul"` |
| `c8` | Remaps v8 ranges the same way and **reproduces the same false greens** (measured: `tests/fixtures/coverage/probe-js-provider-defect-c8/`) | instrument with `nyc`/`istanbul` or `@vitest/coverage-istanbul` |
| `jest-v8` | Jest's `coverageProvider: "v8"` remaps through the same layer and has **not** been measured against a committed witness — refused as *unproven*, which is a weaker ground than the two above and deliberately not blurred with them | Jest's default `coverageProvider: "babel"`, which shares istanbul's instrumenter |

#### What declaring `istanbul` buys you

`require_branch = true` becomes legal on a JavaScript lane. Only the istanbul
family emits `branchMap` entries that are real **arcs** — one location and one
count per branch ARM — which is what a branch percentage has to be computed
from. Every other producer of the same format keeps
`branch_capability = "unavailable"`, and that is a measured refusal rather
than an omission: `@vitest/coverage-v8` emits one location and one count per
branch RECORD, describing v8's own executed ranges, so a single translation
could not be honest for both.

Declaring `istanbul` also closes the **type-only module** gap. Under the
istanbul provider a `.ts` file holding nothing but `export type` /
`interface` declarations is absent from the artifact entirely, so a changed
one used to read as missing coverage. See the "Four things that behave
differently from a Python lane" section for what happens now.

#### Migrating a lane written before this key existed

Add one line. There are no other changes:

```diff
 [lanes.ui_unit.judge.coverage]
 format = "coverage-istanbul-json"
 artifact = "applications/webapp-ui-react/.assay/coverage-final.json"
+producer = "istanbul"
```

...unless your lane really was running the v8 provider, in which case the
refusal is the point and the fix is the provider switch, not the declaration.
Python lanes (`coverage-py-json`) need nothing.

### The v8 provider is not safe to gate on

**`@vitest/coverage-v8` reports lines that provably never executed as
executed.** An assay R1 lane reading its artifact therefore PASSes on those
lines. Use `@vitest/coverage-istanbul` for anything you gate.

The trigger is a conditional (ternary) expression: every line after one, in
the same block, is reported executed even when the block never ran. Minimal
reproduction — the only test calls `k(0)`, which returns at line 2, so lines
7 and 8 provably never run:

```ts
export function k(v: number): number {   // 1
  if (v === 0) return 0                  // 2  <- k(0) returns HERE
  const a =                              // 3
    v > 3                                // 4
      ? 10                               // 5
      : 20                               // 6
  const b = a + 2                        // 7  <- never runs
  return b                               // 8  <- never runs
}                                        // 9
```

```
@vitest/coverage-v8        line 7: executed   line 8: executed   <- WRONG
@vitest/coverage-istanbul  line 7: missing    line 8: missing    <- correct
```

Through assay, with lines 7-8 as the diff and `fail_under = 100.0`:
`PASS 100.0%` under v8, `FAIL 0.0%` under istanbul.

What was measured, so you can judge the risk for yourself:

- both **Vitest 3.2.4 and 4.1.11** — this is not a version to upgrade past;
- **one-line ternaries too** (`const a = v > 3 ? 10 : 20`), not just
  multi-line ones;
- `coverage.experimentalAstAwareRemapping` does **not** fix it;
- a multi-line binary expression, a multi-line call and a multi-line object
  literal do **not** trigger it — so you cannot avoid it by a formatting rule;
- `@vitest/coverage-istanbul` was correct on every case measured.

**assay cannot detect this for you, and does not pretend to.** Both providers
emit the same `coverage-final.json`, and nothing in the document distinguishes
a true execution count from a false one — there is no inconsistency to catch.
Guessing the producer from the artifact's shape is exactly the
declaration-versus-sniffing collapse assay refuses to make. So this is a
choice you make in `vite.config.ts`, and the only safe one today is
`provider: 'istanbul'`.

The witness artifacts are committed under
`tests/fixtures/coverage/probe-js-provider-defect/` (both providers, both
Vitest majors) and re-derived by
`tests/parsers/coverage/test_coverage_istanbul_provider_accuracy.py` on every run. The ruling
is A-346; B040 tracks it upstream. **`nyc`/`istanbul` and Jest with its
default `babel` coverage provider share `@vitest/coverage-istanbul`'s own
instrumenter and are unaffected.** Jest's `coverageProvider: "v8"` was not
independently measured this wave — treat it as unsafe until a committed
witness says otherwise — but it is not a clean unknown: `@jest/reporters`
depends on `v8-to-istanbul@^9.0.1`, the identical remapper package `c8`
uses (`^9.0.0`), and both ranges resolve to the same latest `9.3.0` absent a
pinning lockfile, so Jest's v8 provider is a strong candidate to share
`c8`'s own measured defect below, not merely an untested unrelated
implementation. `c8` (a separate `coverage-final.json` producer some non-Vitest
JS/TS test runners drive directly) **was measured** (B042 item 2) and is
**not** safe to gate on either: on the identical `probe-js-provider-defect`
ground truth, `c8@12.0.0`'s own `v8-to-istanbul` remapping reports lines
{9, 10, 11, 16, 17, 18} of `shapes.ts` as executed though only a `0`-only
call path was exercised — the same conditional-expression trigger as
`@vitest/coverage-v8`, and the same three shapes (a multi-line binary
expression, call, and object literal) it does NOT trigger on. The exact
false-positive set is not identical to either Vitest v8 reading (`c8`
additionally mis-attributes the ternary's own second arm), so this is a
sibling defect in a shared remapping idea, not evidence Jest's own v8
integration behaves the same way. Witness:
`tests/fixtures/coverage/probe-js-provider-defect-c8/` (the harness, with
PROVENANCE) and
`tests/fixtures/coverage/coverage-istanbul-json.provider-defect.c8.json`
(the artifact), re-derived by the same test module's `C8`/`C8_FALSE_GREENS`
cases.

### What counts as a test file, and what is skipped

A changed file is skipped when its name carries a `.test.`/`.spec.` segment
(Vitest's own default `include` glob), when any path segment is `__tests__`,
or when any path segment is `node_modules`, `dist` or `coverage`. A `.d.ts`
declaration file with no coverage entry is treated as having no executable
code — the expected silence, not a coverage gap. A **type-only `.ts` module**
(only `export type`/`interface`, no runtime value) is reported by
`@vitest/coverage-v8` with an empty statement map and judged as zero
executable lines; under `@vitest/coverage-istanbul` it is absent from the
artifact entirely and would be reported as missing coverage. That is the one
respect in which the v8 provider behaves better, and it is **not** a reason to
use it — see the provider warning below. Until B038 lands, either give such a
module one real runtime export, or keep it out of your declared source roots.

**A `.stories.tsx`, a `src/test/setup.ts`, a `vitest.setup.ts`, or a
`*.config.*` file is not a test path by the adapter's own rule above — none
of them carries a `.test.`/`.spec.` segment or sits under `__tests__/`.**
Keep them out of `source_roots`, and here is precisely why: with
`coverage.include` declared — which every worked lane in this guide does —
Vitest synthesises an ALL-ZERO coverage record for every file the glob
matches (except the small, fixed set below Vitest always removes
regardless of `coverage.include`), whether or not any test ever imports it
— measured directly, not just inferred: under a plain `coverage.include =
['src/**']`, `.stories.tsx` and `.config.ts` files that happen to sit under
`src/` DO appear in `coverage-final.json`, every statement at count `0`.
**This is not Vitest's own hardcoded `coverage.exclude`** — that list covers
only the one resolved config file actually in use, the `test.include`
test-name glob, and declared setup files, never an arbitrary
`*.config.*`/`*.stories.*` name. (Internals, version-scoped — re-locate
before citing on a different release: `resolveConfig`/`vitest@4.1.11`'s own
`chunks/coverage.*.js` computes the hardcoded list at a content-hashed
chunk path that will differ across patch releases. This wave's own
qualification harness and committed fixtures pin `vitest@3.2.4`; the
BEHAVIOUR above was measured on `4.1.11` and was not separately
re-measured on `3.2.4`.) The net effect a consumer actually has to avoid is
the same regardless of the mechanism: a
changed line inside one of these files is judged like ordinary source
(the adapter's `is_test_path` does not exempt it) against a record that can
never show anything but uncovered — fail-closed, and visible in the verdict,
never a silent pass.

### A never-executed file's own instrumentation quirk costs you that file, not the verdict (B054)

The other consequence of that same synthesis: `@vitest/coverage-istanbul`
statically instruments a file your `coverage.include` glob matches even when
no test imports it, and for some constructs — an ordinary braceless
single-statement `if` is the measured one — the record it writes names a
branch arc on a line that record's own `statementMap`/`s` does not classify
as code at all. The record contradicts itself.

Through 4.1.0 assay refused the WHOLE artifact for that, `ERROR`/
`UNREADABLE_ARTIFACT`, so one never-executed file with no relation to your
diff cost every other file's correct coverage data — the opposite of what
changed-line judging promises during an incremental rollout, and a real
reason consumers narrowed `coverage.include` to their tested surface.

That is fixed. The disposition is **per file**, and it depends on one thing
only — whether this lane judges that file:

- **Not judged** (no line of it in the diff, under `changed_lines`; not a
  declared target, under `whole_target`): the contradicting arcs are dropped,
  the file is **named on the diagnostics stream** — never skipped silently —
  and the verdict proceeds on the strength of everything else. A fully
  covered diff still PASSes.
- **Judged**: the lane refuses `ERROR`/`UNREADABLE_ARTIFACT`, naming the file
  AND the arc line. There is no honest number for a file whose own record
  disagrees with itself, and reporting one over a set of arcs assay knows is
  incomplete is exactly the laundering this tool exists to refuse. The remedy
  is in the message: narrow the glob to the tested surface, or keep the file
  out of `judge.source_roots`.

So a broad `coverage.include: ['src/**']` — the shape every worked lane here
uses — is the right shape again. What has NOT changed: an unrecognised branch
`type` in `branchMap` still refuses the artifact whole (it means the declared
`producer` does not describe the document you actually produced), and so does
every other malformed record.

### R2 for JavaScript, by ingesting Stryker's report (B046)

Assay ships no JavaScript mutation engine and does not pretend to. What it
does instead is the thing it has always done for coverage: **your lane's own
argv runs the mutation tool inside the private snapshot, and assay judges the
report it wrote.** Assay never invokes Stryker, and never accepts a report it
did not watch being produced — the report is bound to the resolved commit by
the snapshot itself, and the declared artifact is held through the same
single-owner reservation the coverage artifact uses, so a committed or stale
report cannot satisfy the path.

That producer boundary also defines the campaign features. Assay validates
and scores Stryker's completed report, but does not own Stryker's candidate
state: Assay's `--resume`, `--rejudge`, and per-candidate cgroup event checks
apply to native Python/SQL R2, not this ingested JavaScript path. Stryker (or
the chosen external producer) owns retries and any candidate-level progress
or measurements it supports. To retry an incomplete or selected survivor
campaign, use that producer's documented workflow against the same intended
source snapshot, then let Assay ingest the completed report again. Do not
interpret the Assay lane's run-level progress as Stryker's per-mutant
progress.

```toml
schema_version = 2

[lanes.ui_mutation]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
cwd = "applications/webapp-ui-react"
argv = ["bash", "-c",
  "npm ci --offline --no-audit --no-fund && npx --no-install stryker run --reporters json"]
env = { npm_config_cache = "/opt/npm-cache", CI = "1" }
env_passthrough = ["PATH", "HOME"]
budget = "45m"
allow_argv_append = false

[lanes.ui_mutation.isolation]
snapshot_selection = "repository"

[lanes.ui_mutation.judge]
language = "javascript"
source_roots = ["applications/webapp-ui-react/src"]
base_source = "request"

[lanes.ui_mutation.judge.mutation]
format = "mutation-report-json"
artifact = "applications/webapp-ui-react/reports/mutation/mutation.json"
fail_under = 100.0
```

**Set `thresholds.break: null` in your Stryker config.** This is a mandate,
not a preference. Stryker exits non-zero when the score is under ITS OWN
thresholds, and assay reads a non-zero exit as R0's `COMMAND_FAILED` — so a
break threshold makes Stryker's judgment pre-empt assay's, and the lane fails
at R0 before assay ever reads the report. With `break: null` the exit status
carries only crash information and assay judges the score.

**What assay declares, and what it deliberately does not.** `judge.mutation`
on an ingested lane takes exactly three keys: `format`, `artifact`,
`fail_under`. `jobs`, `max_mutants`, `operators` and `equivalence_artifact`
are **refused at load** with a message saying why: they are assay's own
execution policy, and assay decided none of it — Stryker's config chose the
mutators, the concurrency and the ceiling. Declaring them in two places is the
P1 hazard; recording them in the verdict under assay's name would be worse.
`budget_per_candidate`, `shard_index` and `shard_count` are refused for a
related reason: they bound or partition an execution assay performs, and here
assay executes no mutant at all.

**`fail_under` is the mutation-score floor, and it is recorded on the wire.**
Any value in `0.0..100.0` loads. The floor lands in the verdict as
`judgment.r2.fail_under`, which is REQUIRED under `producer = "ingested"` and
FORBIDDEN under `"native"` — a native R2 has no floor at all, so a native
document carrying one would record a policy that nothing applied. The score is
`killed / (killed + survived)` as a percentage; `crashed`,
`budget_exceeded`, `equivalent`, and `hung` are all outside that denominator.
An ingested report's separate `discarded` list is also outside the denominator
because those candidates were never in a canonical mutation bucket. A claim
with recorded survivors is
`FAIL`/`MUTANTS_SURVIVED` **iff** the score is below the declared floor, so an
ingested lane at `fail_under = 90.0` can PASS while listing the survivors it
tolerated — and `assay verify` re-derives that same PASS by reading the floor
FROM the document rather than assuming one. Up to schema v9 a lower floor was
refused at load, because v9 had no field that could record WHICH floor
applied; that refusal is gone with the field that replaced it, and only the
`0.0..100.0` range check remains. (**B050**, schema v10 — see the
[migration notes](#migration-notes-v9--v10).)

**The status map**, each direction chosen for the visible-failure side:

| Stryker status | assay | why |
|---|---|---|
| `Killed` | `killed` | — |
| `Survived` | `survived` | — |
| `NoCoverage` | `survived`, **and** listed in `judgment.r2.survived_uncovered` | a mutant no test exercised is not killed — and it is the worst kind of survivor, so it is listed by position rather than buried in a count |
| `Timeout` | `budget_exceeded` | Stryker's per-mutant timeout IS the per-candidate budget. Never `killed`: a mutant that hung is not one the suite caught |
| `CompileError`, `RuntimeError` | **listed** in `judgment.r2.discarded`, and counted in `mutation.candidate_count` but not `mutation.total` | an invalid mutant assay's native engine never emits. Excluded from the score's denominator, and recorded rather than dropped — a report that could not compile most of its mutants measured far less than its score implies. Listed by identity since v11 (B070), with `discard_reason` added in v12 (B079); an integer count before that |
| `Ignored` | **refuses the lane** | see below |
| `Pending` | **refuses the report** | pending means the run did not finish; incomplete evidence is not weaker evidence |

**An `Ignored` mutant in scope refuses the lane.** Stryker marks a mutant
`Ignored` when your own config suppressed it (`mutator.excludedMutations`, or
a `// Stryker disable` comment). The v9 verdict has no field that can state
that fact, and both alternatives lie: silently dropping it is how a gate gets
made green from inside the mutation tool's own config, and folding it into
`discarded` would report a deliberately suppressed mutant as one that failed
to *compile*. So assay refuses, naming the mutant. Remove the suppression, or
move the line out of the lane's declared scope.

**What the verdict records.** `judgment.r2.producer = "ingested"`;
`producer_tool` = `{name, version, report_schema_version}` copied verbatim
from the report and **declared by artifact, not verified** — it is not a
`helpers[]` entry, because `helpers[]` records tools assay itself invoked;
`survived_uncovered` (untested lines, by position, deduplicated — it lists
places, not mutants); `discarded` (invalid mutants, by identity — it lists
mutants, not places, because two invalid mutants on one line are two mutants
that did not compile); `lines_without_candidates` (in-scope non-blank lines
the tool produced no mutant for at all).

**`discarded` LISTS the invalid mutants, and `assay verify` re-derives it
against the payload** (**B070/B079**, schema v12 — see the
[migration notes](#migration-notes-v11--v12)). It is an array of mutant
records, one per mutant the report marked `CompileError`/`RuntimeError`,
carrying the same identity a bucketed mutant carries
(`path`, `lineno`, `start_byte`, `end_byte`, `replacement_sha256`,
`operator`, `description`), plus the required closed `discard_reason`,
ascending and unique by that identity, and required-possibly-empty exactly as
`survived_uncovered` is.

Four things are now checked, and none of them is an upper bound:

* every entry's identity is **disjoint** from all five mutation buckets — a
  discarded mutant was never run, so it cannot also have an outcome;
* no entry's line appears in `lines_without_candidates` — the tool *did*
  produce a candidate there, it merely produced an invalid one;
* the list is ordered and free of duplicates, by the mutant identity;
* **`mutation.candidate_count - mutation.total == len(discarded)`** — the
  fifth-disposition arithmetic. Every candidate the report listed was either
  attempted (and is in a bucket) or discarded (and is listed here).

That last one is what changed. Through v10 this field was an integer count
and was *declared, not verified*: `candidate_count` and `total` were both the
bucket sum, so a truthful report that discarded 900 mutants looked
byte-for-byte like a truthful one that discarded none, and the field set to
`9999` on a 109-mutant document passed `assay verify` clean. It is now
`candidate_count` that carries the observed candidates and `total` that
carries the attempted ones, so the difference between them is a real
quantity — an inflated list is refused **by name**, and a truthful
high-discard report (905 candidates, 5 attempted, 900 listed) passes, because
905 − 5 *is* 900.

Read "refused by name" precisely: the list is audited against **the document
it sits in**, not against the foreign tool's original report. A producer that
inflates `discarded` *and* moves `mutation.candidate_count` to match still
passes, exactly as a producer that fabricates a `killed` entry and increments
`total` always has. That is the same declared-by-artifact tier every
`Mutation` bucket sits in, and v11 does not claim to leave it — what it ends
is the case where `discarded` could contradict the payload beside it and no
check could tell.

**What is still declared, not verified: the un-listed half.** A tool that
drops candidates *before* reporting them at all emits a document
indistinguishable from one that never generated them. No artifact assay
receives witnesses that, so it stays where `producer_tool` sits — evidence on
the foreign tool's word. **And `discarded` still cannot move a status:** these
mutants never enter the mutation buckets, so the score's denominator is
unaffected by construction.
`kill_attribution` is `"unattributed"` and cannot be anything else: a killed
mutant here proves the foreign tool's test command failed, not that it failed
for the reason the mutant created. Every mutant carries its operator as
`stryker:<MutatorName>` — a namespace assay owns, so a foreign mutator name
can never collide with a native operator.

**Scope is assay's, not the tool's.** Stryker mutated whatever its config told
it to; which mutants COUNT is decided by your lane's `mode` — under
`changed_lines` a mutant counts iff its start line is an added line of the
resolved diff, under `whole_target` iff its file is a declared target. Assay
does not read Stryker's own score.

**Refusals worth knowing before you hit them.** The report's `projectRoot`
must equal the directory your command ran in (the snapshot's project root
joined with `cwd`) — a report produced anywhere else is an artifact from
elsewhere. Every `files` key must resolve under a declared `source_roots`
entry. `projectRoot` itself must be present: the upstream schema makes it
optional, assay requires it, because it is the only field saying where the
report's relative keys are anchored. A mutant with no `replacement`, an
unknown status, or a `schemaVersion` major assay has never seen each refuse
with their own message. **Assay reads `mutation-testing-report-schema` major
1** — the major the committed real artifact carries. A later major is refused
as unproven rather than as broken: assay has no report in that shape to have
been measured against, and reading one as if the shape had held is the
assumption the version field exists to prevent. And a command that writes no report at all is
`ERROR`/`UNREADABLE_ARTIFACT`, never a pass. A report file that is empty, is `{}` or otherwise
does not match the declared format's signature is `ERROR`/`FORMAT_MISMATCH`, never a pass, and
`assay verify` accepts that verdict.

**And, new in this release: the report's embedded `source` must be the text
the judged commit actually carries.** For every measured file, assay reads the
committed blob back out of the snapshot your command ran in and compares it
with the `source` the report embeds; a mismatch is
`ERROR`/`UNREADABLE_ARTIFACT`, naming the file. This is a real check rather
than a formality, because assay does not merely quote that text — **every
mutant's line and byte span, and every `lines_without_candidates` entry, is
derived from it.** A report about different text produces positions that are
spelled with your commit's paths and are wrong about your commit's files.

The comparison folds **line endings to `\n`** and **ignores one trailing
newline**; everything else is byte-exact. So a CRLF checkout is fine, and a
missing or extra final newline is fine, and **a reformatted or transpiled
source is not** — that last one is deliberate: if a formatter or a
transpilation step rewrote the file before the mutation tool read it, the
mutants were applied to the rewritten text and carry its line numbers, which
are not your commit's. There is no warning mode and no opt-out key; a switch
that turns this off from inside the lane file would be the lane disabling the
check that is judging it. Three things cause a mismatch in practice, and the
refusal names all three: the report is **stale** (the tool ran before your
last edit), the tool **rewrote** the source before mutating it, or the report
is **foreign** (it describes another checkout). The remedy is the same for
all three — run the mutation tool inside the lane, against the committed tree,
so the report assay reads is the one this commit produced. A measured file the
commit does not track at all is the same refusal, for the same reason: "the
commit has no such content" is the strongest content mismatch there is.
(**B052**, this release — see the [migration notes](#migration-notes-v9--v10).)

## Browser coverage of a UI as an R1 lane

Every JavaScript lane shape above judges UNIT-level Vitest coverage. A
Playwright/browser suite exercises the same UI a different way — through a
real DOM, real user events, a real running build — and can be judged too,
with no assay change: `judge.language = "javascript"` and
`format = "coverage-istanbul-json"` are the SAME declaration either way,
because `vite-plugin-istanbul` (built on `istanbul-lib-instrument`, the same
instrumenter core `@vitest/coverage-istanbul` uses — verified against this
wave's own committed lockfile,
`tests/fixtures/coverage/probe-js-vite-plugin-istanbul/package-lock.json`:
`vite-plugin-istanbul@9.0.1` depends on `@babel/generator`,
`@istanbuljs/load-nyc-config`, `espree` and `istanbul-lib-instrument@^6.0.3`
— there is no `babel-plugin-istanbul` anywhere in the tree) produces the
identical artifact shape a Playwright run's own `window.__coverage__` dump
already is.

### The recipe

All of this happens INSIDE one lane, in the snapshot — no different in kind
from B041(a)'s offline-install pattern, just a longer pipeline:

1. `npm ci --offline` (B041's own pattern — the snapshot's dependency closure
   is rebuilt from the image-baked cache, never assumed present).
2. `vite build --mode coverage` with `vite-plugin-istanbul` configured
   `forceBuildInstrument: true` — REQUIRED; the plugin does not instrument a
   production build by default (its own README: "Optional boolean to enforce
   the plugin to add instrumentation in build mode. Defaults to false"),
   so omitting it silently produces an uninstrumented `dist/` with no
   coverage capability at all, not a refusal.
3. Serve the build (`vite preview`, or the app's own nginx image) reachable
   from wherever the browser driver runs.
4. Drive the REAL suite against it — this project's own pattern is a
   Python-driven Playwright suite (`pytest -m browser
   tests/e2e/ui/<app>`) — with a fixture that reads `window.__coverage__`
   after every test and merges the maps (`istanbul-lib-coverage`) into one
   `coverage-final.json`.
5. Declare the lane exactly like any other JavaScript R1 lane:
   `format = "coverage-istanbul-json"`,
   `source_roots = ["applications/<app>/src"]`.

**Measure that the artifact's keys are the ORIGINAL `src/**/*.tsx` paths, not
`dist/`, before trusting this pattern in your own project.**
`vite-plugin-istanbul` instruments PRE-transform source, so a correctly
configured build keys its coverage map by the real source path — proved here
against a real, committed artifact
(`tests/fixtures/coverage/coverage-istanbul-json.vite-plugin-istanbul.json`,
`tests/fixtures/coverage/PROVENANCE.md`'s own section, and
`tests/parsers/coverage/test_coverage_parsers_vite_plugin_istanbul_artifact.py`) rather than
assumed from the plugin's own description. Nothing about the parser changes
for this producer: it is the SAME `coverage-istanbul-json` format every
Vitest artifact in this project already declares, read by the identical,
unmodified code.

`WHERE` is your environment tool's job, not assay's (DESIGN-GUIDE §4): the
tester serving the preview build must be reachable from wherever the browser
driver runs, and the UI needs its backend reachable too (a `requires.services`
declaration, or an `infrastructure` fact naming the backend route, B013).
Scope such a lane `S3`, declared — it depends on more than the snapshot
alone.

### The limit, stated once

The UI CODE this lane judges is the snapshot's — fully bound to the commit,
exactly like any other R1 lane. The API it talks to at runtime is the
DEPLOYED image's — an unverified, declared fact about which backend was
actually running, not something this lane's own coverage claim can attest to
(the same gap B004's adjudicated `judge.evidence` closes for provenance
generally — see ["Adjudicated image provenance"](#migration-notes-v9--v10)).
Unless this lane ALSO declares that evidence, an S3 R1 verdict from a lane
shaped like this binds the UI's own code, not the whole system it was
exercised against.

A DETACHED `assay judge <artifact>` verb — judging evidence a deployed image
produced outside any snapshot, rather than a command this lane's own
argv ran — is the larger ask this pattern deliberately avoids needing.
**Do not build it before B004**: it would be the first assay judgment with no
commit binding of its own, which is exactly the class of claim this project
exists to refuse making.

## CMRU / tester-unified integration

CMRU's project `cmru.toml` owns the exact gate command. `tester-unified` should **not** bake an
ambient Assay version: that would make a consumer's evidence depend on whichever image happened
to be rebuilt. A project inside vbpub uses run-gate's source mode (omit
`assay_command` and `pins`); run-gate installs the selected worktree's
`assay/` package with `--no-deps`, and the verdict records the runtime
version and judged commit. A project outside vbpub keeps the immutable
artifact boundary and can run a verified zipapp through its existing gate:

<!-- assay-doc-example:skip reason="run-gate.toml lane config, not an assay lane file -- has no schema_version/[lanes] table and is not parsed by assay's loader" -->
```toml
[lanes.assay]
kind = "assay"
assay_lane = "unit"
environment = "tester-unified"
assay_command = ["/opt/tester-venv/bin/python", "tools/assay/assay-<version>.pyz"]
budget = "20m"

[lanes.assay.pins.assay]
version = "<version>"
sha256 = "tools/assay/assay-<version>.pyz.sha256"
```

The product owns the `assay.toml` lane; an external consumer owns its pinned
artifact, while `run-gate` owns the isolated execution boundary. A
consumer invokes it as `run-gate assay`; see run-gate's own `CONSUMERS.md`
for orchestration mechanics.

### Preflighting a gate environment with `assay lanes --json` (B044)

A gate tool that owns WHERE a lane runs (`ciu`, `run-gate`) needs to know
WHAT a lane needs from its environment before it launches a container for
it — does this project even declare a `javascript` lane, and if so, does the
chosen environment actually have Node on `PATH`? Reading `assay.toml`
directly duplicates assay's own loader and its own registry (which rigor
levels THIS installed build actually reaches for a language), and re-running
`assay run` just to find out is the thing a preflight exists to avoid.
`assay lanes --json` answers both without executing anything:

```bash
assay lanes --json --file assay.toml
```

```json
{
  "inventory_schema": 1,
  "assay_version": "3.2.0",
  "lanes": [
    {
      "name": "ui_unit",
      "scope": "S1",
      "rigor": ["R0", "R1"],
      "enforcement": "gate",
      "language": "javascript",
      "rigor_reachable": ["R1"],
      "coverage": {
        "format": "coverage-istanbul-json",
        "artifact": "applications/webapp-ui-react/.assay/coverage-final.json",
        "producer": null
      },
      "mutation": null,
      "canary": null,
      "base_source": "request",
      "external_tools": [],
      "argv0": "bash",
      "env_required": [],
      "environment_command": false,
      "infrastructure_facts": [],
      "budget": "15m",
      "cwd": null,
      "link_paths": [],
      "resource_observation": {
        "applies_to": "none",
        "available": null,
        "reason": null
      },
      "snapshot_selection": "repository"
    }
  ]
}
```

A gate wrapper reads this the way `assay run` would, without running it:

- **`rigor` vs `rigor_reachable`.** A level in `rigor` but absent from
  `rigor_reachable` (e.g. a lane declaring `"R2"` for a `language` this
  installed build has not wired R2 for) is a refusal `assay run` will hit
  later; a gate that checks this first turns a mid-run `ERROR`/
  `BAD_LANE_CONFIG` into a preflight failure with the same cause, sooner.
  `rigor_reachable` is `[]` for a `language` this build's registry does not
  know at all — `assay lanes --json` never raises for that, it just reports
  an empty capability set, exactly like it never raises for a mismatched
  `rigor`.
- **`language` selects the toolchain the environment must provide.**
  `"javascript"` needs `node`/`npm` on `PATH` (B041); this is a fact about
  the LANE, read once, instead of a fact CIU's own environment table has to
  restate per project.
- **`base_source`** tells a gate whether it must pass `--request-base` —
  `"request"` — or must not — `"declared"` — before it ever calls
  `assay run`, instead of discovering the mismatch as a refusal (or as a
  second, consumer-side spelling of the same fact, e.g.
  `[testing.lanes.<l>] request_base = true` duplicating what the lane
  already declared). `null` means the lane has no comparison base at all
  (no `judge` table, `judge.mode = "whole_target"`, or neither `R1` nor
  `R2` declared) — passing `--request-base` to one of those is refused by
  `assay run` for the identical reason.
- **`external_tools`** and **`argv0`** are what a `MISSING_EXTERNAL_TOOL`-
  style preflight actually checks against the environment's `PATH`, without
  a gate having to parse `argv` itself. Since schema v9 a lane that declares
  [`cwd`](#run-the-lane-somewhere-other-than-the-project-root-cwd-b043) no
  longer needs a `bash -c "cd … && …"` wrapper, so `argv0` on such a lane
  now names the real command instead of `bash`. A lane that still carries
  the wrapper still hides its command behind `argv0 = "bash"`, exactly as it
  does from `assay run`'s own preflight. **Corrected (found stale during a
  wings-cgroups cross-check, 2026-09-09): this used to say `external_tools`
  is `()` for every shipped adapter, "none declares a nonempty tuple" — false
  since A-394/B047 item 2. Go is the one real exception**:
  `adapters/go.py`'s `external_tools: tuple[str, ...] = ("go",)`, because the
  statement-position oracle is a Go program (A-217) and a Go lane genuinely
  needs a real toolchain on the judge — `assay run`'s preflight refuses
  `NO_MEASUREMENT`/`MISSING_EXTERNAL_TOOL` before the lane's command runs
  when it's absent. Python (`adapters/python.py:807`), SQL
  (`adapters/sql.py:672`) and JavaScript (`adapters/javascript.py:494`) are
  still genuinely `()` — none needs an external binary beyond the interpreter
  running assay itself. So a gate consumer's `MISSING_EXTERNAL_TOOL`
  preflight *can* branch on this field today, and should, for a Go lane
  specifically — it just won't name `node`/`npm` for a `javascript` lane,
  since that language has no such dependency to preflight.
- **`environment_command`** is a boolean, not the probe's own argv: a gate
  only needs to know ONE declares a probe must pass in the invoking
  environment before snapshot work, never to re-implement or repeat it
  (DESIGN-GUIDE §4).

- **`cwd`** (B043, schema v9) is the lane's declared working directory or
  `null` when it declared none. `null` is the honest answer for that lane,
  not a placeholder — `"."` would be a value the file never wrote. A
  preflight that wants to check a directory exists in the environment reads
  this rather than parsing a `bash -c "cd …"` wrapper out of `argv`.
- **`link_paths`** (B041(b), schema v9) is the declared
  `[lanes.<n>.isolation] link_paths` list, `[]` when the lane declared none.
  A non-empty list tells a gate that this lane's snapshot will NOT be purely
  committed objects — see [Linking a dependency closure into the
  snapshot](#b-linking-a-dependency-closure-into-the-snapshot-link_paths-b041b).

`inventory_schema` stays `1`: it changes when an EXISTING key's meaning
changes, never merely because a new key was added — which is why `cwd`,
`link_paths` and `coverage.producer` becoming really declarable at v9 did not
bump it. A consumer written against the previous release, which saw them
always `null`/`[]`, reads real values now with no key-handling change.

A lane file that fails to load exits `2` with the loader's own message on
stderr and **no JSON on stdout** — never a partial document — exactly like
the text form of `assay lanes`.

## Size a native mutation lane before running it

The normative lane and per-candidate budget rules are **SPEC LIV-010**,
**SPEC LIV-020** and **SPEC LIV-030**. The sizing guidance below explains
how to choose a useful bound for a consumer's workload.

For a native R2 mutation lane, inspect the workload without executing its
command or creating mutant snapshots:

```bash
assay plan worker_lane --file assay.toml
```

The default output is a concise human summary. Add `--json` for the full plan:
deterministic candidate IDs, total/per-file/per-operator counts, declared
worker concurrency, and runtime estimates. The candidate IDs and counts are the SAME ones a real
`assay run` of that lane executes — plan resolves them against the same declared source roots, the
same adapter, and the same `max_mutants`/operator selection.

`estimated_serial_seconds`/`estimated_wall_seconds` are **declaration-derived, not a measurement**:
they are `candidate_count x budget_per_candidate` (falling back to a 60 s placeholder per candidate
whenever the declaration is not a numeric duration — an omitted key, `"auto"`, or `"none"`, see below),
divided by declared `jobs` for the wall figure. Assay never times a baseline to produce them (`assay
plan` never executes anything at all). They are **not an upper bound**: a candidate that runs the full
suite can take longer than the declared bound or the placeholder. Treat them as a sizing input for the
optional per-candidate bound, never as a forecast.

The plan JSON also carries `lane`, `commit` and `tree` (the full object ids of
the source it was made at), and `assay plan --json` prints a one-line hint on
stderr (stdout stays one JSON document) naming the measured projection. To project
the campaign from a measured baseline, save the plan and give it a progress
file from a completed baseline at that same lane and commit, such as a
preflight or an R0/R1 run:

```bash
assay plan worker_lane --json --file assay.toml > plan.json
assay analyze plan-estimate --plan-json plan.json --progress .assay/progress-worker_lane.jsonl --workers 3
```

It prints one JSON object (`schema_version`, `lane`, `commit`, `tree`, `candidates`, `baseline_s`,
`per_candidate_s`, `workers`, `projected_worker_hours`, `projected_wall_hours`) and exits `0`, or exits
`2` with one stderr line and empty stdout when the input is unusable (no
completed baseline, a lane or commit mismatch between plan and progress, an
unreadable file). It is advisory: it never classifies a candidate. Use the
plan's facts to choose an optional per-candidate bound:

<!-- assay-doc-example:skip reason="mutation sub-table fragment; the surrounding consumer lane supplies schema_version and the rest of the closed lane grammar" -->
```toml
[lanes.worker_lane.judge.mutation]
jobs = 1
max_mutants = 100
operators = ["python:compare-swap"]
budget_per_candidate = "300s"
```

### Size an ingested JavaScript R2 campaign (B137)

`assay plan` enumerates Assay's native candidate inventory. An ingested lane
such as the Stryker lane above has no such inventory: the foreign report does
not provide the execution facts Assay needs for candidate-count estimates.
`assay plan ui_mutation --json --file assay.toml` therefore returns JSON with
`status = "unsupported"`, the lane, `reason_code = "MUTATION_UNSUPPORTED"`,
and a named reason. Passing that result to `assay analyze plan-estimate`
forwards the reason and exits `2`; it does not return a fabricated zero or
projection.

For the first run, set the lane's `budget` to the maximum per-job duration
already allowed by your CI policy. Keep that ceiling within the job's actual
timeout and configure Stryker's own per-mutant timeout below it. Then run the
campaign under the normal gate so Assay records its verdict and progress:

```bash
if assay run ui_mutation --resume \
  --progress .assay/progress-ui_mutation.jsonl \
  --verdict-json .assay/verdict-ui_mutation.json; then
  assay_exit=0
else
  assay_exit=$?
fi
assay analyze campaign ui_mutation --file assay.toml \
  --expected-commit "$REVIEW_HEAD" \
  --progress .assay/progress-ui_mutation.jsonl \
  --verdict .assay/verdict-ui_mutation.json --command-exit "$assay_exit"
```

Review the recorded elapsed time after a complete run. Use it as an observation
when adjusting the next run's budget, still bounded by CI policy and the
consumer's own timeout. This first-run procedure produces no candidate count
or forecast; the CI ceiling is the source for the initial budget.

### `budget_per_candidate = "auto"` (the default, B091/D-23)

An omitted `budget_per_candidate` is no longer "no bound" — it means the same thing as declaring
`"auto"` explicitly. **This is a real behavior change** (B090: an r2 lane that named none of this ran
one hung mutant for 37 minutes with nothing enforcing anything): assay now derives a bound the moment
`assay run` actually measures the lane's own baseline —

```
budget_per_candidate = max(3 x measured baseline wall time, baseline wall time + 60s)
```

— D-17's own "derived ceiling" layer: a safety bound computed from an ACTUAL measurement on the host
the lane happens to be running on, never a fixed number that fails a healthy suite on slower hardware.
The `3x` multiplier gives a fast baseline (sub-second unit tests) headroom against ordinary variance;
the `+60s` floor keeps a near-instant baseline from deriving a near-instant bound that would flag the
very next candidate whose own mutation cost it one extra import. The resolved number is printed in the
mutation sweep's own `plan` progress event (below) and recorded in the verdict as
`judgment.r2.budget_per_candidate_derived_s` — never guessed ahead of the measurement, and never
present when the lane declared an explicit duration (that duration is already on the wire, as the lane
file itself) or the `"none"` opt-out below.

`budget_per_candidate = "none"` is the explicit, written-down opt-out: there is no per-candidate
wall timeout. A finite lane still passes its remaining lane time as the command timeout, so without
an armed progress watch one candidate may consume that remainder. Declaring it prints a WARN
(`assay: WARN: lane ... declares judge.mutation.budget_per_candidate = 'none' ...`) naming why no
per-candidate wall timeout exists. `budget = "unbounded"` (below) still refuses a lane that declares
`"none"`; it admits an omitted key or an explicit `"auto"` on the same terms as an explicit duration.

`python:uuid-equality-swap` and `python:enum-comparison-swap` are **withdrawn**
(A-326). They shipped in 2.3.0 and were measured to produce a byte-identical
subset of `python:compare-swap`'s own sites — same span, same replacement — so
declaring them alongside `compare-swap` emitted every shared site twice and
added no coverage. A lane still naming either is now refused at load; delete
them and keep `python:compare-swap`, which already covers `==`/`!=` swapping.
The two names remained *spellable* at schema v7 so that verdicts already
emitted by 2.3.0/2.4.x kept verifying. **Schema v8 removes the spellings**
(A-331), discharging A-326's own "the spellings go at the next bump" at the
bump it named: neither name appears in the packaged schema's per-language
`oneOf` any more, so a v8 verdict naming one fails validation. Nothing you
need to do differs — the lane-config refusal was already in force at 2.4.2 —
but note two consequences:

- Your v7 verdicts still verify, with a **v7** `assay`. Under v8 they are
  refused on `schema_version` alone (hard cut, A-170), which is why removing
  the spellings costs nothing v8 had not already cost.
- A lane file still carrying either name gets the *withdrawn* refusal naming
  `python:compare-swap` as the replacement, **not** a bare "unknown
  operator(s)" — the withdrawn check deliberately runs first now that the
  catalogue no longer spells them.

A candidate that exceeds this bound is recorded in `budget_exceeded`; the lane continues with other
candidates.

### Migration: the per-candidate budget is ADVISORY when a progress watch is armed (P4/S3)

P4 replaced "a wall budget ends every candidate" with "a progress watch ends it,
and the wall budget is advice", on exactly the lanes where a watch really
exists. **Nothing you declare changes**; what changes is what the declaration
does on one class of lane.

**Plan-time eligibility.** `assay run` prints `progress_bound` on the `plan`
progress event only; it is not included in the verdict. At plan time, `armed`
means liveness was injected and the baseline produced at least one plugin
record. Candidate CPU readability is only known after the candidate starts:
if its first CPU reads all fail, its wall budget becomes binding at runtime
and the evidence decision is `budget-expired-watch-unarmed`.

| `progress_bound.armed` | When | What `judge.mutation.budget_per_candidate` does |
| --- | --- | --- |
| `true` | liveness was injected for a native Python lane whose argv invokes pytest, and the BASELINE's own events file carries at least one plugin record | **advisory** once that candidate's process-tree CPU is readable and its event stream remains intact: the wall budget never ends it. If CPU remains unreadable or the candidate event stream breaks, the runtime demotes the candidate to a binding budget and writes the evidence decision above. One `assay: WARN: candidate overran judge.mutation.budget_per_candidate ...` line is printed the first time a candidate passes an advisory budget |
| `false` | every other run: a non-pytest argv, a non-Python language, an ingested R2 lane, or a plugin that wrote nothing | **binding**, exactly as before: a candidate that reaches it is `budget_exceeded` and the lane continues with the next one |

`progress_bound.reason` describes the plan-time state (`armed`,
`liveness-not-injected:<reason>`, or `baseline-produced-no-plugin-events`).
`candidate-cpu-unreadable` is not a `progress_bound.reason`; the runtime
fallback appears on that candidate's evidence as
`budget-expired-watch-unarmed`. The two CPU bounds and their bucket are in
[what each runtime actually watches](../README.md#mutation-runtime-matrix);
`hung` remains native-Python-only.

**No-progress wall stop.** An armed watch also stops a candidate if no
completed `test` or `phase` event arrives for four times the calibrated
bound. Its window starts at spawn and is re-dated by each completed event and
once at the first `session_finish`. Before the first comparable pressure
interval (`clear` or `stalled` from the resource comparator), it uses plain
wall time. Thereafter it uses `LivenessRunner`'s existing `liveness_clock`,
the idle rule's pressure-credited clock: only `clear` intervals advance it.
Positive deltas in host or cgroup CPU PSI (`some`), memory or I/O PSI
(`some`/`full`), or cgroup CPU throttle counters (`nr_throttled`,
`throttled_usec`) make an interval `stalled`; missing, incomplete, reset, or
mismatched snapshots are `unknown`. Both `stalled` and `unknown` intervals
are ineligible. If pressure data is never comparable, the wall-time fallback
keeps the stop active. Once one interval is comparable, later unreadable
intervals are `unknown` and pause the eligible clock without restoring the
wall fallback. Continuous pressure can delay or prevent the stop. Candidate
CPU readability is not required. **False-stop case:** if pressure data is
never comparable, a candidate starved by host load can still be stopped after
four times the bound when its CPU is readable but no completed event arrives.
The stop ends the sweep as an unclassified lane timeout and cannot distinguish
host starvation from a candidate stall. The CPU and per-test `hung` bounds and the
lane deadline still win if they fire first. This stop is an unclassified fatal
`BUDGET_EXCEEDED`/`LANE_TIMEOUT`: it writes no candidate result or mutation
bucket, and `assay run` ends so `--resume` retries the missing candidate. It
is never reported as `hung` or placed in the `budget_exceeded` bucket. If CPU
remains unreadable, the existing binding candidate budget can still expire
first.

**Broken event stream.** An event stream breaks after at least one record has
been read if the file is replaced (device/inode change), truncated, vanishes,
or cannot be read; its first appearance is not a break. From the poll that
detects the break, the CPU-without-progress `hung` bound, the per-test bound,
and the no-progress wall stop are disarmed for the rest of that candidate run,
even if the file returns. The candidate budget then binds through the same
path used when candidate CPU is unreadable. With
`budget_per_candidate = "none"`, only the lane deadline remains. The idle rule
keeps its origin/main current-file counting: a vanished file reads as zero,
and an empty return is not progress. Detection uses device/inode and length,
not content comparison; a same-inode rewrite that is not shorter than the
reader's offset between polls looks like an append, so candidate code can
forge progress (B585).

For `jobs > 1`, candidates already in flight are allowed to finish and persist
their results before the fatal error is raised; no additional candidates are
submitted. Unstarted candidates remain for the normal scheduler on resume.

The stop is remembered in `.wall-stops.v1` in the state directory. The next
resume, serial or parallel, dispatches every remembered candidate after the
other pending ones (fewer stops first), so one stalling candidate does not keep
later candidates from running. The run that reaches it still ends there, and
each further stall needs another resume. A remembered candidate that already has
a saved record, as after a stop during a retry, is not made pending by the file:
the usual resume rules decide whether it runs. The file only orders work: it is not a
result, changes no total, is ignored by a run without resume, and is ignored
with an advisory when it cannot be read. If it cannot be written, the next
resume uses the normal order.

**Known false-stop cases.** The CPU-without-progress threshold is derived
from baseline wall seconds (`max(3 x baseline wall, baseline wall + 60s)`) but
compared with process-tree CPU, so the time to a `hung` stop is about that
bound divided by the candidate's average process-tree CPU share. It is lenient
for a serial suite. A parallel
suite whose baseline tree CPU exceeds wall time can stop a healthy candidate
as `hung`, never `killed`. The per-test bound is
`max(10 x that test's baseline seconds, 60s)`, also compared with process-tree
CPU. Background processes, tests that fan out far beyond 10x, and session or
module fixture cost moving to another nodeid under randomized order can stop a
healthy candidate as `hung`. The first `session_finish` closes the per-test
window and re-dates the CPU-without-progress window once, giving teardown and
cleanup one full CPU bound from that event.

If a lane has these conditions and needs a finite candidate wall timeout to
remain the stop, `judge.mutation.liveness = false` is supported; it disables
all P4 watches and restores the binding per-candidate budget. A smaller
`budget_per_candidate` does not protect candidates while the watch is armed.

With `budget_per_candidate = "none"`, there is no per-candidate wall timeout.
When the progress watch is not armed, one candidate can use the lane's
remaining budget; the run prints one WARN with the reason the watch is
unavailable. The command still receives the lane's remaining time as its
timeout, and config refuses `budget = "unbounded"` together with `"none"`.

**What to do about it.** If a `budget_per_candidate` you declared was really a
ceiling on a slow-but-progressing suite, expect it to stop binding on a
Python/pytest lane and to keep binding everywhere else; the WARN is the signal
that your number was passed, not that the run stopped. If you *want* a wall
ceiling to end candidates there, `judge.mutation.liveness = false` restores the
old behaviour exactly (no watch, no advisory budget), at the cost of all hang
detection. `budget_per_candidate = "none"` and the `budget = "unbounded"`
admission rule are untouched.

### Liveness for a native R2 python/pytest lane: the `hung` bucket (B091/RW-33)

The normative activation, hang, timeout and progress behavior is defined by
**SPEC LIV-040**, **SPEC LIV-050**, **SPEC LIV-060**, **SPEC LIV-070**,
**SPEC LIV-090** and **SPEC LIV-100**. The details below give the consumer
command shape and operational rationale.

`budget_per_candidate` (above) only catches a candidate that eventually
returns — a mutant that leaks a non-daemon thread and idles at interpreter
shutdown forever would otherwise consume its ENTIRE budget doing nothing
(B090's own incident: 37 minutes lost to one candidate). For a lane whose
`judge.mutation` is declared **natively** (not `format = "..."` ingestion),
whose `judge.language` adapter is `python`, and whose own `argv` literally
invokes pytest — the token `pytest`, a path ending `/pytest`, or the
adjacent pair `-m pytest`; `assay.liveness.argv_invokes_pytest` is the exact
check — assay now:

1. materializes a small, stdlib-only pytest plugin into a temporary directory
   outside the consumer checkout and injects it via `argv_appended` + a
   prepended `PYTHONPATH` entry
   (**not** `allow_argv_append` — RW-36: that flag keeps its unrelated
   CLI-passthrough-consent meaning; liveness injection is judge mechanics,
   gated by the new key below). The injection rides on the lane's shared
   command plan, so on an `R0/R1/R2/R3` lane the R3 **canary probes** run
   with the `-p` pair on their argv too. It is inert there —
   `ASSAY_LIVENESS_EVENTS` and `ASSAY_LIVENESS_EXIT` are never set for a
   canary, so the plugin records nothing and never calls `os._exit` — but
   the argv is not byte-identical to a `liveness = false` run, which is
   worth knowing if you diff canary command lines (round-1 S10);
2. for every R2 **candidate** execution only (never R0, never R1), calls
   `os._exit(rc)` from the plugin's `pytest_unconfigure(trylast=True)` hook
   right after the terminal summary prints and pytest-cov's own data write
   completes — bypassing the interpreter's normal thread-join-at-shutdown
   entirely, so a leaked thread can no longer hang the candidate. This only
   happens when `pytest_sessionfinish` actually ran and assigned an exit
   status; if the session never started (a raising
   `conftest.pytest_configure`/`pytest_sessionstart`), `pytest_unconfigure`
   still fires but returns without exiting, so pytest's own exit status
   stands — a genuine early failure is never turned into a false survivor
   (P7 round-1 B1);
3. runs the candidate under an active `LivenessRunner` monitoring loop
   (`Popen(start_new_session=True)`, 1 s sampling) instead of a plain
   blocking wait, watching the plugin's own side-file events AND the
   process tree's `/proc` CPU time. The whole candidate process group is
   cleaned up after every candidate, including normal leader exit. Assay uses
   Linux child-subreaper mode to catch descendants that call `setsid()` or
   double-fork, then waits for and reaps them before reading the after-counters
   or starting the next candidate. If a candidate otherwise completes with
   descendants, Assay cleans them up, records the attempt as `crashed`, and
   continues; that attempt cannot count as killed or survived. Timeout and
   `hung` classifications remain intact when cleanup succeeds, even if it
   reaps descendants. A baseline command that leaves descendants refuses the
lane. Cleanup failure stops
the lane without a candidate result. Native R2 therefore requires Linux
child-subreaper support in addition to its cgroup-v2 observation contract.
The verifier also checks process-tree evidence consistency: the recorded
signalled-descendant count cannot exceed the count observed outliving the
leader.

Each attempted native candidate in the verdict includes
`process_tree_evidence`: protocol, leader status, whether the group was
signalled before reaping, counts of outliving and signalled descendants,
cleanup time, and the clean-tree proof. A native `killed`, `survived`, or
`equivalent` result requires a normally exited leader and zero outliving
descendants. A cleaned leak is recorded as `crashed`; an unproved cleanup
refuses the lane and produces no candidate result.

Each entry of `process_tree_evidence.descendants` is `{pid, ppid, comm}` and,
since B233, may also carry `cmdline`: a list of at most 16 argument strings (200
characters each, `...` marks a cut), read best-effort from `/proc/<pid>/cmdline`
and redacted for common secret carriers (secret-named `NAME=value`/`NAME: value`
arguments, `Bearer`/`Basic` tokens, URL userinfo, `-pSECRET`, the argument after
`-H`/`--header`/`-u`/`--user`/`-p`/`--env` or a secret-named flag, and all but a
24-character prefix of a string after `-c`/`-e`/`-E`). The redaction is a
heuristic: treat `cmdline` as possibly containing secrets, as the lane's own
`argv` already is. A zombie has no `cmdline`. The key is optional, so the field
set without it is unchanged, but a verdict that contains it fails the key-set
check of a verifier older than B233: ship the verifier with the assay that
writes the verdict. **Known issue (B554):** the packaged JSON Schema
(`src/assay/schemas/verdict.schema.json`) still declares only `pid`, `ppid` and
`comm` for a descendant, so a consumer that validates a verdict against that
schema refuses a real leaked-descendant argv even though `assay verify` accepts
it. Declaring the property is an in-version change to a released schema (operator
decision D2, `_VERDICT_SCHEMA_SHA256`), so it waits for verdict schema v21 with
B234's `state` letter (v20 shipped without it; see
[`VERDICT-V21-DELTA.md`](VERDICT-V21-DELTA.md)). For a baseline (R0) leak the same list is rendered into
the R0 claim detail as `leaked-process-tree: pid=N ppid=M comm=C argv=...`.

#### Native R2's process-tree boundary

Linux child-subreaper mode changes process-wide state. Assay refuses to enter a
native R2 command window if the Assay process already has children, but it
cannot prevent a different thread from spawning an unrelated child after that
check. Run native R2 through the normal isolated CLI process, or ensure an
embedding application cannot spawn children concurrently for the duration of
the campaign. The CLI resets an inherited ignored `SIGCHLD` before it starts
subprocesses. Native R2 checks the kernel `SigIgn` mask and refuses if
`SIGCHLD` is ignored. Linux `execve` resets caught signal handlers and their
flags, so the supported fresh CLI process cannot inherit `SA_NOCLDWAIT`;
in-process embedders must avoid it and must not reap children with
`waitpid(-1)` while a window is active. If cleanup cannot
prove the process tree empty, the process remains a subreaper and later native
R2 windows refuse. The `process_runner` injection point is a low-level seam: native
R2 requires it to provide valid process-tree evidence and to finish cleanup
before Assay reads after-counters. Do not treat fabricated evidence as a
substitute for those runtime guarantees.

**New lane key: `judge.mutation.liveness = "auto" | true | false`**
(default `"auto"`):

| value | behavior |
| --- | --- |
| `"auto"` (default, omitted key behaves identically) | liveness runs when the argv-invokes-pytest rule above holds; otherwise it is off, with one WARN naming the rule, and `budget_per_candidate` remains the only bound |
| `true` | liveness is required; a lane whose argv does not invoke pytest is **refused at load** |
| `false` | liveness is off unconditionally, no WARN — `budget_per_candidate` is the only bound, same as pre-B091 behavior |

The mutation sweep's `plan` progress event and the verdict's
`judgment.r2.liveness` both carry
`{"active": bool, "reason": str, "plugin": str | None}` (additive; **absent
under `producer = "ingested"`** — liveness is a native-execution mechanism,
so an ingested judgment has nothing honest to put here) recording whether
the mechanism ran for this lane and, when it did not, why.

**The `hung` outcome bucket** (additive to `MUTATION_BUCKETS` under schema
v12 — no v13 cut; a document produced before `hung` existed simply omits the
key) is `LivenessRunner`'s own classification for a candidate that stops
making progress, on EITHER of two branches:

- no progress event of any kind (`session_start`, a `setup`/`teardown`
  `phase`, a `call`-phase `test`, or `session_finish`) within the applicable
  bound — `pre_first_event_within_s` until the candidate's first event,
  `expect_next_event_within_s` after it — AND the process tree's CPU time
  grew less than 1.0 s over the trailing 30 s window, or
- a `session_finish` event was seen but the process is still alive 30 s
  later AND no new event or stdout/stderr growth has occurred for a full
  30 s grace AND process-tree CPU has stayed below the quiet threshold over
  the complete trailing 30 s CPU window (P7 round-2 B6, RW-57). Where the
  progress watch is not armed (see the P4 migration note), if CPU keeps
  growing, the candidate remains incomplete until its configured budget
  rather than being classified `hung`.

#### Resource-aware hung classification (B107)

Both branches also require a complete, time-aligned resource trace. For each
candidate the monitor records process-tree CPU, host and candidate-cgroup PSI
counters, and candidate-cgroup CPU-throttle counters. These are aggregate
observations, not a per-process measurement of lost runtime. Any positive
counter delta makes the whole polling interval ineligible; an unreadable
source or counter reset does too; unknown/reset observations restart the idle
evidence window. The liveness and CPU-growth clocks resume only after a fresh,
complete observation and unchanged counters. There is no fractional
subtraction or guessed per-candidate delay.
The post-`session_finish` grace also requires a complete trailing CPU window
below the quiet threshold; an event-free but CPU-growing process is not
`hung`.
A lower process-tree CPU reading can mean a busy child exited. It restarts the
CPU window, and cached `hung` evidence must show a complete quiet window after
that drop.
The retained trace must also show the claimed idle span without any event or
output-byte increase; an older or malformed cache record is rerun.

If the declared candidate wall budget expires before a complete clean idle
window exists, the result is `budget_exceeded` and the mutation lane remains
incomplete. It is not evidence that the mutant was killed, survived, or hung.
The candidate's `liveness_resource_evidence` is retained in the mutation
progress record and resumable state record. Its top-level `decision` is
`idle-hang`, `session-finish-hang`, `configured-budget-expired`, or
`budget-expired-watch-unarmed`; each sample
has wall/eligible time, candidate-tree CPU, resource-counter deltas, and the
observed snapshots. `trace_complete = false` or `trace_truncated = true`
cannot support a `hung` bucket. A cached `hung` record without valid complete
evidence is rejected and rerun.

This policy is conservative by design: host activity can delay an incomplete
candidate, but it cannot itself choose a functional mutation bucket. See the
[design rationale](DESIGN-GUIDE.md#liveness-pressure-and-resource-evidence-b107).

**xdist (`-n` / `--numprocesses`).** Workers and the controller share the
events file. Every materialized-plugin record carries its positive producer
`pid` and, when non-empty, the descriptive `PYTEST_XDIST_WORKER` value. The
worker label is never used as identity. When all relevant test records carry
usable pids, `tests_completed` reads the records owned by the process that
wrote the first `session_start` (the controller), so worker reports forwarded
to that controller do not duplicate the count; repeated records with an equal
`nodeid` remain separate events. The monitor recognizes only its candidate
process's stamped `session_finish`, so a worker finish cannot arm the
post-finish grace while the candidate is still progressing. After a stream
break, `tests_completed` covers only the current event file; the reader does
not carry the previous file's count across reset.

When all timestamped baseline records carry usable pids, gap calibration orders
each pid's records by event timestamp, computes that process's own gaps, and
uses the largest per-process worst gap. The leading gap is taken from the
process owning the first `session_start`. A legacy file with no pid, or a
relevant set containing a missing, boolean, non-integer, or non-positive pid,
keeps the old merged interpretation; no evidence is dropped and no pid is
invented from `xdist_worker`. The same compatibility rule applies to mixed
records. There is no xdist-specific WARN or schema change. The existing
`liveness = false` setting in `[lanes.<name>.judge.mutation]` still disables
liveness when that policy is unsuitable; the declared per-candidate budget
still applies. The [design rationale](DESIGN-GUIDE.md#liveness-session-finish-grace)
explains why the grace uses subsequent progress and why the owner identity is
separate from the worker label.

**The residual limitation, stated plainly (P7 round-1 B2, item 3).** The
events side file is in practice the ONLY live progress signal a pytest
candidate has. The documented fallback — growth of the candidate's stdout
and stderr files — was measured flat at **0 bytes for a whole run**, because
pytest under its default global capture writes nothing to the real file
descriptors until the run ends. On a lane where the plugin is active that
costs nothing. On a lane where it is **not** active (the plugin failed to
load, or the baseline produced too little to calibrate against) liveness is
COARSE: the candidate is governed only by the `max(60s, baseline_s / 4)`
bound, the 30 s flat-CPU window and `budget_per_candidate`. Read such a
lane's `hung` count as a coarse signal, not a measurement. Two consequences
worth knowing:

- a candidate can never be declared `hung` sooner than 30 s, whatever the
  bound says — the flat-CPU window has to fill first;
- a candidate that is genuinely burning CPU is never `hung`, by
  construction; that is `budget_exceeded`.

`hung` is scored **like** `budget_exceeded` — excluded from the
`killed / (killed + survived)` denominator — but reported as its **own**
bucket, never folded into `budget_exceeded` and never reported as `killed`:
a candidate that hits its elapsed-time ceiling while genuinely CPU-spinning
is **not** `hung` (that's an ordinary `budget_exceeded`); only an idle stall,
or a runner that finished but never exited, is. Named in the verdict's
survivor/triage list exactly like any other non-`killed` bucket. `hung` is
**native-only**: an ingested R2 report never produces one.

### `budget = "unbounded"`: the recommended shape for a long mutation lane (B067)

Guessing a lane-wide total for a mutation sweep is the failure mode this
setting removes. `budget` normally takes a duration; it also takes the single
literal `"unbounded"`, which says **"there is no lane-wide bound; every unit
of this lane's work carries its own, and liveness is judged by the caller."**

`"unbounded"` is admitted **only where every unit really is bounded**, and
refused at load, by name, everywhere else. The question is about the lane's
own **top-level command** — the `argv` every lane runs once, which `budget` is
the only thing that ever bounds — so it is decided **independently of which
other tiers the lane declares**:

| lane | `budget = "unbounded"` |
| --- | --- |
| R0/R1 | **refused** — one command, whose only bound *is* `budget` |
| ingested R2 (`judge.mutation.format`) | **refused** — likewise one command; assay runs no units of its own |
| either of the above **plus R3** | **still refused** — see below |
| native R2 | **admitted**; an omitted (or explicit `"auto"`) `judge.mutation.budget_per_candidate` satisfies this on its own (B091/D-23 — see below); only the explicit `"none"` opt-out still leaves a mutant command unbounded and is refused |
| native R2 **plus R3** | **admitted** on the same terms, plus `judge.canary.budget_per_attempt` |

**Declaring an R3 canary does not make a lane unbounded.**
`judge.canary.budget_per_attempt` bounds one canary *probe* and nothing else —
it never bounds the lane's own command, which is what produces the R0 status
and the R1 coverage artifact. So an R0/R1+R3 lane is refused on exactly the
same grounds an R0/R1 lane is, and the refusal says so. `budget_per_attempt`
is *necessary* for an unbounded R3 lane and is not *sufficient* on its own.

A native R2 sweep is the one admissible shape because the part whose length
genuinely cannot be guessed — the sweep — is bounded per unit. The single
command it still leaves unbounded is the pre-sweep baseline, described below.

The recommended shape, with the caller supplying the liveness half:

<!-- assay-doc-example:skip reason="lane fragment; the surrounding lane supplies schema_version and the rest of the closed lane grammar" -->
```toml
[lanes.worker_lane]
budget = "unbounded"

[lanes.worker_lane.judge.mutation]
jobs = 1
max_mutants = 100
operators = ["python:compare-swap"]
budget_per_candidate = "300s"
```

…invoked with a progress file, and watched by the caller (run-gate's
`stall_timeout`, RG-36):

```bash
assay run worker_lane --progress /tmp/worker.progress.jsonl --resume
```

**Assay does not detect its own stalls, and gains no stall threshold of its
own.** Its job stops at emitting a stream rich enough for an external watcher
to compute staleness; a hung *unit* is already caught by that unit's own
bound. `judge.canary.budget_per_attempt` bounds one canary probe end to end —
its control materialisation, its control run, and its transformed run — and
is re-derived fresh for each declared target. Both per-unit bounds also work
under a numeric `budget`, where they simply tighten it: the lane budget still
wins whenever it is the nearer of the two.

**One command is deliberately left unbounded** on an unbounded R2 lane: the
lane's own *baseline* run, executed once before any mutant to prove the suite
is green. `budget_per_candidate` is a per-*mutant* bound, and a baseline runs
first and may pay cold-cache, fixture-setup, and first-run compilation costs
that later mutant invocations do not. Reusing the per-mutant bound for that
startup work could refuse a healthy lane.
Assay launches that baseline with `timeout=None`; the caller alone owns its
stall detection (A-457). When invoked with `--progress`, the
`command_running` heartbeat gives the caller's watch a liveness signal while
the baseline command is running. Assay does not derive or apply a baseline
timeout, and `assay verify` does not treat progress as evidence. The
[design rationale](DESIGN-GUIDE.md#an-unbounded-r2-baseline-remains-caller-watched-a-457)
records why this option was chosen over a new `budget_per_baseline` key or an
overloaded `budget`.

### The progress stream

Progress is opt-in. `assay run worker_lane --progress /tmp/worker.progress.jsonl` appends one compact
JSON object per line, each flushed as it is written, so a monitor can tail it live. Without the flag
no progress file is written at all, and assay never chooses the location itself. Choose a path
OUTSIDE the repository (or a gitignored one): a progress file git can see inside the work tree
would make the lane refuse `NO_MEASUREMENT`/`DIRTY_TREE`. **A destination inside the judged tree
that git can see is refused before any work**, naming the cause and the fix — the same preflight
`--state-dir` gets, and for the same reason. A gitignored path inside the tree is fine, and so is
any path outside it; a path reached *through a symlinked directory* inside the tree is refused by
name, because git cannot answer the ignore question through a symlink at all (see `--state-dir`
above). The verdict does not name the destination -- the caller already chose it,
the same way it does for `--verdict-json`. **The stream is diagnostic, never
evidence:** `assay verify` does not read it, and no verdict field derives from
it.

**The vocabulary is closed** and identical at every tier — an R0/R1 lane
simply emits fewer of these names, because it has no per-unit to iterate. A
phase that did not happen is never emitted: the direct R0-only path takes no
snapshot, so it never says `snapshot_materialized`, and a lane with no R1
never says `coverage_parsed`.

Progress readers require the producer's event vocabulary. A reader older than
the producer may reject the entire stream when it sees an unknown event; update
the reader before consuming streams that contain newly added vocabulary.

| `event` | when | notable fields |
| --- | --- | --- |
| `run` | first record of the run, at stream open | `lane`, `commit`, `rigor`, `budget_s`, `budget_per_candidate_s`, `candidate_total`, `started` |
| `snapshot_materialized` | the committed-object snapshot exists (higher-rigor path only) | `commit` |
| `command_started` | just before the lane's own command | `argv`, `phase` |
| `command_running` | the heartbeat tick, while it runs | `command_elapsed_s`, `phase` |
| `command_finished` | the command returned | `outcome`, `reason_code`, `returncode`, `started`, `ended`; when processes outlived the command leader (`leaked-process-tree`), also `leaked_descendants` (at most the first 20 of `{pid, ppid, comm}` plus an optional `cmdline` list of strings; `ppid` and `comm` are `null` when the process vanished before it was read; a zombie has no `cmdline`) and `leaked_descendants_total` (the full count). Additive (B233) |
| `coverage_parsed` | the R1 artifact was read (R1 lanes only) | `parsed`, `reason_code` |
| `plan` | the mutation sweep's own first record, right after the baseline PASSes (B091/D-23) | `baseline_s`, `budget_per_candidate_s`, `derived`, `liveness` (`{active, reason, plugin}`, B091/RW-36), `slowest_test_s`, `worst_gap_s`, `expect_next_event_within_s`, `pre_first_event_within_s` (B091 A4 + round-1 B2 — all `None` whenever `liveness.active` is `false`), `cpu_window_s`, `idle_floor_s`, and (P4/S3) `progress_bound` (`{armed, reason, cpu_without_progress_s, per_test_baseline_tests, budget_per_candidate_role}` — plan-time watch eligibility and budget role; candidate CPU readability can still demote the watch at runtime. This field appears on the plan event only, not in the verdict.) |
| `test` | one BASELINE test's own outcome, forwarded verbatim, right after `plan` and before any `candidate` line (B091 A4) — **never emitted for a candidate**, and never emitted at all unless liveness is active for this lane | `phase: "baseline"`, `nodeid`, `outcome`, `duration_s`, `setup_s`, `teardown_s` (the test's own setup and teardown durations; `None` when the test reported none) |
| `candidates` | the mutation sweep's sizes are known | `candidate_total`, `selected_total`, `pending_total`, `judge_sha256` (the digest of the judge that runs the sweep; additive, B108) |
| `shard` / `resume` | a shard was selected / records were resumed **or refused** (`resume` also gains `rejudged_total`, B091 A5, and `locus_unavailable_total` from advisory locus metadata dropped on load) | `selected_total` / `resumed_total` + `rejected_total` (+ `rejudged_total`, `locus_unavailable_total`) |
| `carry_forward` | all earlier-judge carry-forward sources were checked, once before candidate dispatch | `exact_id`, `locus`, `window`, `survivors_carried`, `kills_requeued`, `ambiguous_loci_ignored`, `unmatched`, `from_judges`, `same_judge_resume`, `invalid_records`, `sources`, `reason` |
| `baseline` | the sweep's baseline record | `candidate_total` |
| `candidate` | one candidate completed | `candidate_id`, `candidate_index`, `path`, `operator`, `outcome_bucket` (including `hung`, B091/RW-33 — see below), `elapsed_seconds`, and `tests_completed` (B091 A4/B097 — owner-process `test` count; `None` when liveness never ran, `0` when it ran and saw no owner event). B561 adds optional `locus` and `window_key`, both absent for the exact-id fallback. `phase_seconds` (`materialize`/`command`/`integrity`/`teardown`) and `startup_seconds` (`to_session_start`/`to_first_test`) are Assay's own clock. Assay 12 (B206) removed the sampled `cpu_seconds`, `peak_rss_bytes`, `write_bytes`, `judge_rss_bytes` and the `resources` object: every resource number now comes from the cgprofile observer as `profile` (a `resource-profile/1` object: `status` `MEASURED`/`PARTIAL`/`NO_MEASUREMENT`, one `reason` when there is no measurement, `wall_seconds` from Assay's clock, `metrics`, `missing`, `observer`; see [the v17-to-v18 migration notes](#migration-notes-v17-to-v18)). `worker_count` is the workers of the invocation that ran the candidate (B203), and a `killed` candidate carries `first_failing_test` (B205; null when unknown). Profiles are diagnostic and never classify a candidate; they are also stored in the candidate state record and as one line in `profile-<lane>.jsonl` beside the progress file. A witness replay that did not kill counts only in `elapsed_seconds`. Liveness lanes also write a `<events>.resources.json` sidecar next to each candidate's events file (`format`, `spawned_at`) |
| `end` | the mutation sweep ended, on every path out | `candidate_total` (the measured inventory on `"over_candidate_cap"`, otherwise the sweep's own total), `buckets` (per-bucket counts, now including `hung`), `reason`, `candidate_total_exact` (additive, present only on `"over_candidate_cap"` — see below), `budget_exceeded_dispatched`, `budget_exceeded_unstarted` (B524 — see below; both additive, and both `0` on the three early-return `reason`s, where nothing was attempted) |
| `canary_attempt` | a control or transformed R3 half started or finished; emitted after the mutation `end` when R2 and R3 run together | `target`, `target_index`, `phase` (`control` or `transform`), `state` (`started` or `finished`), `watched: false`, `effective_deadline_s`, and on finished records `duration_s`; non-PASS control completion may include `control_termination`, `control_reason_code`, `control_first_failing_test`, and bounded, redacted output tails. Passing control records have no failure details. If a half raises after `started`, it has no `finished` record and the error remains the run's terminal result. This event never uses `candidate_index`. |
| `verdict_written` | terminal, for every tier | `outcome`, `reason_code`, `exit_code`, `destination` |

**Every record** additionally carries `emitted_at` (UTC ISO 8601) and
`elapsed_s` (monotonic seconds since the `run` header). Those two are what let
a reader with ONLY this file compute rate, ETA and last-event age. `elapsed_s`
is run-relative on every record without exception.

To collect per-candidate measurements from a progress stream:

```bash
jq -c 'select(.event == "candidate") | {candidate_id, profile}' .assay/progress-r2.jsonl
```

**Three field names sit close together and mean three different things**, so
read them carefully:

| field | on | means |
| --- | --- | --- |
| `elapsed_s` | every record | seconds since the `run` header — the *run*'s age |
| `command_elapsed_s` | `command_running` | seconds since *this command* started |
| `elapsed_seconds` | `candidate` | how long *that one mutant* took |

**`buckets.budget_exceeded` is not one fact** (B524). The bucket is the
closed verdict vocabulary's single name for two situations a reader has to tell
apart: a candidate that was DISPATCHED and then hit its own or the lane's
deadline, and a candidate the sweep never reached because submission had
already stopped (the campaign deadline, a fatal worker error, or a
`--only-candidates`/`--exclude-candidates` selection). CMRu's s4 attempt A read
`budget_exceeded = 23` off the terminal record when exactly one candidate had
started and 22 were still pending. The `end` record therefore splits the
bucket:

| field | means |
| --- | --- |
| `budget_exceeded_dispatched` | a worker was dispatched for this candidate and it hit the deadline |
| `budget_exceeded_unstarted` | the sweep stopped before dispatching it (or a selection left it out) |

The two always sum to `buckets.budget_exceeded`. The word is *dispatched*, not
*attempted*, on purpose: a candidate killed by the LANE deadline is
deliberately unclassified (it re-executes on resume) and its own verdict entry
still carries not-started process-tree evidence, so "attempted" would be a
claim the candidate's record denies. Nothing else changes — the verdict's
bucket, `judge_mutation`'s reason code and `assay verify` are untouched, and
the two keys are additive so a reader that does not know them can ignore them.

`end`'s `reason` is `null` for a sweep that actually ran, and otherwise names
why none did: `"unsupported"` (the adapter has no mutation implementation),
`"over_candidate_cap"` (more candidates than `max_mutants`), or
`"no_candidates"`. It is emitted on every path out of the sweep, so a reader
of a direct-library run — which has no `verdict_written` — can still tell a
finished run from a dead process.

On `"over_candidate_cap"` the two counts differ on purpose. The progress `end`
record's `candidate_total` is the **measured inventory**: the candidate sites
assay discovered in the selected targets. The verdict's `candidate_count` stays
the **refusal sentinel**, exactly `max_mutants + 1`, which says only that the
cap was exceeded. `candidate_total_exact` is `true` when the count is complete;
`false` means it is a lower bound, and any one of these is enough:

* one file reached the per-call ceiling of 10001 sites;
* discovery answered `UNSUPPORTED`, or failed;
* the count's own time slice or the lane deadline ran out;
* a direct library caller passed one-shot context sources, which the
  collection pass had already consumed.

Counting runs only when a progress stream is written, and it is bounded to a
tenth of the remaining lane time and at most 60 seconds, checked between files
(and by adapters that check the deadline inside one). A failure of the count
never changes the run's outcome; the time it spends still comes out of the
lane's budget.

Two `null`s are meaningful rather than missing. `budget_s` is `null` exactly
when the lane declares `budget = "unbounded"`, in which case
`budget_per_candidate_s` is the only bound there is. `candidate_total` is
`null` on the `run` header because the total cannot be known before a snapshot
exists and the sites have been collected — the header has to come first, since
it is what attributes every later record to a run in an append-only file. The
real total arrives on `candidates`, and rides on `baseline` and every
`candidate` record.

**`plan` is where `budget_per_candidate_s` is actually known** (B091/D-23).
The `run` header's own `budget_per_candidate_s` is `null` whenever the lane's
declaration is `"auto"` (or omitted) or `"none"`, because at stream-open time
no baseline has run yet to derive a number from — the SAME field on `plan`,
emitted the instant the baseline PASSes, carries the real one: a positive
number when a bound applies (derived or explicit), `null` for the `"none"`
opt-out. `derived` disambiguates the two `null`-`budget_per_candidate_s`
histories a `run` header alone cannot: `true` means assay computed the number
from `baseline_s`; `false` means the lane's own file already named the bound
(an explicit duration) or explicitly declined one (`"none"`). `baseline_s` is
the measured baseline's own wall time, present on every `plan` record
regardless of which of the three the lane declared.

**`plan` also carries the liveness half** (B091 A2–A4, see "Liveness for a
native R2 python/pytest lane" below): `liveness` is the same
`{active, reason, plugin}` record the verdict's `judgment.r2.liveness` field
carries, and `slowest_test_s`, `worst_gap_s`, `expect_next_event_within_s`
and `pre_first_event_within_s` are the figures `LivenessRunner`'s own
idle-stall thresholds were derived from, all from one computation
(`assay.liveness.compute_liveness_calibration`), never re-derived a second
way:

| field | meaning |
| --- | --- |
| `worst_gap_s` | the largest per-process interval between consecutive events in the BASELINE's own side file, after each pid timeline is ordered by event timestamp — the measurement the bound is derived from. `null` on the plugin-inactive fallback path |
| `expect_next_event_within_s` | `max(3 x worst_gap_s, 15s)` — how long a candidate may go silent once it has produced at least one event |
| `pre_first_event_within_s` | `max(3 x the baseline's LEADING gap, 15s)` — the bound in force before a candidate has produced any event at all |
| `slowest_test_s` | the slowest `call`-phase duration in the baseline. **Unchanged in meaning**, and since 6.2.0 no longer the input to either bound (see below) |

All four are `None` whenever `liveness.active` is `false` — a non-pytest
argv, a non-python lane, or an explicit `judge.mutation.liveness = false`.
When the plugin produced too little to measure (fewer than two stamped
records), both bounds fall back to `max(60s, baseline_s / 4)` and
`worst_gap_s` is `null`.

**Why gaps and not test durations (changed in 6.2.0, P7 round-1 B2).**
Until 6.2.0 the bound was `max(3 x slowest_test_s, 15s)` over `call`-phase
durations alone. A pytest suite is silent during collection, during
session/module fixture setup and during teardown, and none of those produce
a `call` report — so on a project whose module-scoped fixture took 40 s,
`slowest_test_s` measured 0.0004 and the bound collapsed to its 15 s floor,
killing every candidate as `hung` at ~31 s, including candidates the suite
was about to kill honestly. The plugin now stamps `session_start` (from
`pytest_configure`, before collection), every `setup`/`teardown` report and
`session_finish`, so the intervals between its records measure the silence
directly, leading and trailing stretches included.

### `--rejudge <id>[,...]` / `--rejudge-outcome BUCKET[,...]`: force specific candidates to re-execute (B091 A5)

#### Rejudge-outcome bucket spellings (B096)

The canonical bucket names are owned by `assay.verdict.MUTATION_BUCKETS` and
are surfaced by `assay run --help`: `killed`, `survived`, `crashed`,
`budget_exceeded`, `equivalent`, and `hung`. The help derives that list from
the owner tuple, so it follows a future canonical vocabulary addition. The
CLI-only convenience alias `error` is accepted for canonical `crashed`, but
it is not itself a `MUTATION_BUCKETS` value and never appears in a verdict or
resume-state record.

`--resume` (above) treats a matching state record as authoritative once both
halves of its identity hold. Sometimes that is exactly what you do **not**
want for one or a few candidates — a `hung` classification you suspect was a
fluke, a `survived` you want a fresh run against a strengthened test, or a
crash you want to retry after fixing the environment. `--rejudge` and
`--rejudge-outcome` (both require `--resume`; refused `BAD_LANE_CONFIG` at
the CLI layer otherwise, or `ValueError` from a direct `run_mutation` caller)
drop matching state records **before** the resume store is consulted, so
those candidates fall straight through to `pending_jobs` and genuinely
re-execute — not a replay of the old verdict under a new label:

```sh
# re-execute two specific candidates by id
assay run <lane> --resume --rejudge 3f9c1a...,7b2e04...

# re-execute every candidate currently bucketed `hung` or `budget_exceeded`
assay run <lane> --resume --rejudge-outcome hung,budget_exceeded
```

- **The two selections are a union, dropped once, never twice**: a candidate
  matching both `--rejudge` and a `--rejudge-outcome` bucket is not
  double-executed.
- **`--rejudge-outcome` bucket names are the real `MUTATION_BUCKETS`
  vocabulary** (`killed`, `survived`, `crashed`, `budget_exceeded`,
  `equivalent`, `hung`), with one CLI-only convenience alias: `"error"` is
  accepted and resolved to `"crashed"` before `run_mutation` ever sees it —
  `"error"` is never added to `MUTATION_BUCKETS` itself, so a verdict or a
  state record never spells it that way.
- **An unknown or stale-source `--rejudge` id refuses the WHOLE lane** as
  `ERROR`/`BAD_LANE_CONFIG`, before any resume record is replayed or candidate
  executes. The check cannot run at CLI-parse time because the current
  candidate set does not exist until mutation-site collection has run against
  the current tree. Since that discovery follows the baseline, the whole-lane
  refusal intentionally discards any earlier R0/R1 measurement so every
  declared tier carries the same pair accepted by `assay verify`. A valid id
  still re-executes only its selected candidate. A malformed, unreadable, or
  corrupt state record remains `ERROR`/`UNREADABLE_ARTIFACT`; it is not
  relabeled as bad input. See the [design rationale](DESIGN-GUIDE.md#mutation-resume-and-sharding-b012).
- **The ids `--rejudge` takes are `candidate_id` digests, not
  `MutantOutcome.identity`.** Since verdict schema v13, every native outcome
  carries its digest and `mutation.candidate_ids` lists the complete submitted
  scope. To rejudge the survivors in a v18 verdict, select the `candidate_id`
  values from its `survived` array. The older tuple-shaped
  `MutantOutcome.identity` (path, span, replacement hash, operator) remains a
  separate identity and cannot be passed as an ID. A v12 verdict has no
  candidate inventory; v12 and v13 verdicts both start cold for `--reuse-from`
  under the v18 verifier.
- **`resume`'s own progress event gains `rejudged_total`** (above): the count
  of records dropped by either selection on this run, `0` when neither flag
  is given.

### Reusing killed native mutants after the baseline (B106)

`--reuse-from` is for a new source or test tree when ordinary `--resume` would
correctly reject the old judge identity. A first full, native R2 run over a
direct sequential pytest command records the first call-phase failing node for
each killed candidate. Keep that v18 verdict. On a later commit, Assay always
runs the current R0 baseline and rediscovers the current candidates before it
uses the prior verdict. A prior kill only chooses a point to test: the current
suite is collected in full and must fail at that same node with pytest and the
child both returning 1. Assay records the new failure as current evidence.

Use `assay plan` to preview the classifications, then pass the same prior file
to `assay run`:

```sh
evidence_dir="$(mktemp -d)"

# First full run. A direct pytest command captures current killed-node witnesses.
assay run worker_lane \
  --progress "$evidence_dir/initial.jsonl" \
  --verdict-json "$evidence_dir/initial.json"

# After changing the source and/or tests, inspect the current candidate plan.
assay plan worker_lane --reuse-from "$evidence_dir/initial.json"

# Run a complete unsharded campaign on the changed tree. Any uncertain replay
# falls back to a separate full test-suite run for that candidate.
assay run worker_lane \
  --reuse-from "$evidence_dir/initial.json" \
  --progress "$evidence_dir/current.jsonl" \
  --verdict-json "$evidence_dir/current.json"
```

This option does not carry forward an old outcome. New candidates and prior
survivors, crashes, hangs, timeouts, equivalents, or kills without a usable
witness run the full current suite. `--rejudge <id>` also forces a full run for
that candidate. A v12 through v15 verdict is a cold start under v20:
`assay plan` marks its evidence unproven and `assay run` runs every candidate
fully after the baseline. A v16 through v19 verdict is refused by
`--reuse-from` as an unsupported schema version; regenerate it with a v20 run.
`assay verify` refuses all older versions. Wrapped commands, xdist,
nonempty `PYTEST_ADDOPTS`, custom test loops, or uncertain pytest hooks also use
full runs. `--reuse-from` cannot be combined with `--shard`, because the
feature returns a complete unsharded campaign.
The [B106 design](DESIGN-GUIDE.md#selective-reuse-replays-a-current-failure-witness-b106)
explains the receipt fields and fallback rule.

### `--progress-heartbeat SECONDS`

`--progress-heartbeat` emits a `command_running` tick on a fixed interval
while the lane's own command runs, and cancels it the moment the command
returns. **Default 60 s, floor 5 s** — a smaller value is refused by name
before any work, so a misconfigured interval cannot flood the file. It is a
no-op without `--progress`.

It is a **pure time-based tick**: it never reads the child's stdout or stderr,
counts its bytes, tracks activity, or knows which tool is running. A
per-language live-test-progress adapter is a separate, larger item (B073) and
is deliberately not part of this. The tick is armed only around the lane's own
command, never around each mutant; candidate progress is already recorded per
attempt, and native R2 may run bounded concurrent windows with coordinator-
ordered candidate records (B157). A heartbeat write failure stops the
heartbeat and nothing else; a diagnostic tick must never be able to kill a
measured lane.

When a command fails or times out, read the optional top-level
`result_stdout_tail` / `result_stderr_tail` fields for the final error output.
Each tail is at most 64 KiB; its paired `*_dropped_bytes` field says how much
head-side output was omitted. Absent tails mean no captured-output contract
applies (for example, the command never started).

## Declare more than one canary probe: `targets` and `aggregation` (B007)

An R3 lane may name up to **eight** canary targets instead of one. The bound
is measured, not chosen: one target costs about 2.76 s of snapshot
materialisation plus two full runs of the lane's own command, and eight of
them is 7.4 % of the smallest budget any worked example in this guide
declares.

<!-- assay-doc-example:skip reason="the judge.canary table only; the surrounding lane is whatever your R3 lane already declares" -->
```toml
[lanes.package.judge.canary]
mechanism = "import-break"
targets = ["src/pkg/router.py", "src/pkg/auth.py", "src/pkg/billing.py"]
aggregation = "all"
```

Declare **exactly one** of `target` and `targets`, never both. The singular
spelling is unchanged and keeps loading byte-for-byte as it always has; on
the wire it normalises to a one-element `targets` array.

`aggregation` is **required once you name more than one probe, and forbidden
when you name one**. With a single probe `any` and `all` denote the same
function, so writing one would record a policy your lane never stated — its
ABSENCE is the checkable statement "one declared target, no aggregation
policy".

**`any` is a strictly WEAKER claim than the single-target form, and it is
easy to read as a stronger one.** Under `any` the lane PASSes as soon as ONE
probe is caught — even if every other declared probe survived, unnoticed,
because the run short-circuits at the first catch and records the rest as
`not_attempted`/`short_circuited`. So `any` answers "does this gate catch
anything at all, somewhere in this list?", which is a smoke test. **If you
mean "every declared probe is caught", declare `all`** — it attempts every
target even after one survives, precisely so the verdict can name every
surviving probe, and it FAILs if any of them survived.

Two things end a run early in **both** modes, and both are recorded rather
than inferred:

* an **INCONCLUSIVE** probe (a broken control, a no-op transform) — nothing
  further can be concluded, so every later target is recorded
  `not_attempted`/`earlier_target_terminal`;
* **budget exhaustion** — the claim is `BUDGET_EXCEEDED`/`LANE_TIMEOUT`, never
  folded into the aggregation, and the probes that never ran stay visible in
  the payload as `not_attempted`/`budget_exhausted`. That is the one refusal
  that keeps its canary payload, because "we ran out of budget after two of
  five probes" is a fact a payload-free refusal cannot state.

Every attempt names its own target, in the order you declared them, and
`judgment.r3.targets` repeats that declaration — the two are checked pairwise
and in order, so a surviving probe can never be reported under a caught
probe's name.

Under `mode = "whole_target"`, **every** declared canary target must also be
one of `judge.targets`. Outside them an `uncovered-line` probe proves nothing
about the floor actually enforced and would manufacture a `CANARY_SURVIVED`
that looks like a real finding.

## Adopting a v2-capable release

The current verdict schema is v20, a hard cut from v19. Lane schema v2 is also
current, a hard cut from v1 (no dual-version verifier, no compatibility
shim, no upgrade-in-place — see
[the design guide](DESIGN-GUIDE.md#snapshot-selection-an-affirmative-materialisation-boundary-not-a-sandbox-b006a)
for why interpreting an old lane file as if it declared the new grammar would be exactly the
shadowing default this project forbids elsewhere). That cuts both directions at once: a v2-capable
assay refuses a v1 lane file's now-required `[isolation]` table with
`BAD_LANE_CONFIG`, and a v1-pinned assay cannot parse a v2 file's `[isolation]`
table at all — it is simply an unknown key. `assay verify` rejects v19 and
earlier verdicts on the schema version alone; see the [v19-to-v20 migration
notes](#migration-notes-v19-to-v20), the [v18-to-v19 migration
notes](#migration-notes-v18-to-v19), the [v17-to-v18 migration
notes](#migration-notes-v17-to-v18), the [v16-to-v17 migration
notes](#migration-notes-v16-to-v17), the [v15-to-v16 migration
notes](#migration-notes-v15-to-v16), and the earlier [v14-to-v15 migration
notes](#migration-notes-v14-to-v15).

So the two moves are **one atomic, consumer-owned commit, never two**:

1. repin your gate to a v2-capable Assay release (wheel or `.pyz`, verified per
   [Obtain and verify an immutable release](#obtain-and-verify-an-immutable-release) above);
2. in the **same commit**, bump `assay.toml`'s `schema_version` to `2` and add the now-required
   `[isolation]` table to every lane that declares R1, R2 or R3.

Splitting these across two commits leaves a real window where the gate is red for a reason that
has nothing to do with your product: land the pin one commit and the schema bump the next, and the
commit in between either runs a v1 assay against a v2 file (rejected as an unknown key) or a v2
assay against your still-v1 file (rejected as a missing `[isolation]` table) — a self-inflicted
outage with a one-line fix that is obvious only once you already know why the gate went red.

## Migration notes (v13 to v14)

Verdict schema v14 is a **hard cut**. `assay verify` refuses a v13 verdict on
the version field alone; there is no dual-version verifier or upgrade-in-place.
Repin Assay and regenerate archived verdicts that still need verification.
`--reuse-from` recognizes v13 and v12 artifacts only as cold starts, so no
mutation witnesses are reused from them.

Lane schema stays at v2. Existing v2 lane files continue to load unchanged, but
this release adds the explicit top-level `[defaults].env_passthrough` key. An
older Assay release treats `[defaults]` as unknown, so repin before adding it.
When adopting it, write the project allowlist and the Assay pin together;
project names precede lane names in the effective ordered, deduplicated list.

Each resolved verdict now carries `env_passthrough`, the effective list of
allowed names, even when a name was absent from the invoking environment.
`env_effective` still contains only environment inputs that were present.
Under B142, a present passthrough value is represented there by
`"<passthrough>"`; its
full SHA-256 appears in `env_effective_passthrough_sha256`. Fixed `env` values
and infrastructure facts remain verbatim. Update consumers that previously
read a passthrough value from `env_effective`.

### Keep passthrough secrets out of verdicts (B142)

Given two verdicts, compare a passthrough fingerprint without loading or
printing the underlying value:

```python
import json
from pathlib import Path

name = "SCHEMA_GATE_DSN"
before = json.loads(Path("before.json").read_text(encoding="utf-8"))
after = json.loads(Path("after.json").read_text(encoding="utf-8"))
old = before["env_effective_passthrough_sha256"].get(name)
new = after["env_effective_passthrough_sha256"].get(name)
if old is None or new is None:
    raise SystemExit(f"{name} was absent from one verdict")
if old != new:
    raise SystemExit(f"{name} changed between runs")
```

The verifier validates that passthrough names carry the marker and that digest
keys and values have the right shape. It cannot compare a saved verdict with
the environment that produced it; compare fingerprints from separate verdicts
when checking for a changed input. These are unkeyed SHA-256 fingerprints, so
guessable values can be tested against them. They are not an authentication
mechanism or a password hash. Fixed `env` values remain verbatim in verdicts;
keep secrets in `env_passthrough`, not in the committed lane declaration.
If stdout or stderr contains an exact passthrough value, Assay masks it before
truncating the retained tail. This protects secrets that cross the tail
boundary, where truncating first would hide the full value from the redactor.
The same pre-truncation masking applies to crashed-candidate resume records,
failed `environment_command` diagnostics, and the Go statement-position
helper's stderr refusal. Records written by older Assay versions are not
rewritten; inspect or remove old mutation-state files before sharing or
archiving them if their commands may have echoed a credential.

## Migration notes (v14 to v15)

Verdict schema v15 is a **hard cut**. `assay verify` rejects v14 and older
verdicts by schema version; there is no dual-version verifier or in-place
upgrade. Repin Assay and regenerate any archived verdict that must pass the
current verifier. Mutation state with a v12, v13 or v14 judge identity starts
cold; it cannot supply a reusable witness to v15. The mutation-state container
format remains version 1.

The v15 native R2 verdict records whether cold-witness kills were enabled, the
versioned no-coverage command transform, ordered collection and hook
fingerprints, per-candidate execution evidence, and any verified failing test
call. A cold kill means later tests were not run. Survivors and uncertain
attempts still run the declared suite. The independent verifier checks the
evidence relationships; B105's source-bound report checker also checks the
committed lane argv, pytest configuration, manifest sidecar and campaign
deadline against the judged commit. Lane schema remains v2, and cold-witness
mode is opt-in through `assay run --cold-witness` for its supported native
Python pytest command shape. See [Cold-witness R2 (B114)](#cold-witness-r2-b114)
for the command and its limits.

## Migration notes (v17 to v18)

Verdict schema v18 is a **hard cut**, carried by Assay 12.0.0 (B206, B207,
B208, B203 and B205). `assay verify` rejects v17 and older verdicts by schema
version; there is no dual-version verifier or in-place upgrade. Run-Gate 24.4.0
reads both v17 and v18 verdicts and both progress shapes below, so it is
released first. `assay analyze campaign` still READS an archived v17 verdict
(shape-checked, read-only evidence) and writes only the new analysis shape.

**Resource numbers come only from the cgprofile observer (B206).** Assay no
longer samples a candidate itself. Every native R2 candidate gets one
measurement window on its root process (`window-open` right after spawn,
`window-close` after the root exits and before it is reaped, so CPU is exact;
observer contract 3, cgprofile 1.2.0). The reply becomes a `resource-profile/1`
object:

- progress `candidate` event key `profile`;
- state record key `profile` (`MUTATION_STATE_SCHEMA_VERSION` stays 1);
- one line per candidate in `profile-<lane>.jsonl` beside the progress stream
  (`progress-<lane>.jsonl` becomes `profile-<lane>.jsonl`).

The mode is `cgroup` at `--jobs 1` (exact, attributable while nothing else
runs in the leaf) and `process-tree` above 1 (RSS and IO bytes are sampled
lower bounds; IOPS, PSI and the cgroup peaks are `REQUIRES_CGROUP_MODE`).
The candidate root is a child subreaper so orphaned grandchildren stay in its
tree. `wall_seconds` is Assay's own monotonic clock and is always present.

Without the observer there is no fallback and no duplicate sampler: the profile
is `NO_MEASUREMENT`, every metric is null with its `missing` entry filled, and
the lane runs and judges exactly as before. A missing measurement never changes
a bucket, a verdict outcome or an exit code. The reason codes:

| Code | Meaning |
|---|---|
| `OBSERVER_UNAVAILABLE` | `ASSAY_RESOURCE_OBSERVER_SOCKET` unset, the socket absent or not mounted |
| `OBSERVER_REFUSED` | `peer-refused` or `observer-refused` for that candidate |
| `OBSERVER_CONTRACT_UNSUPPORTED` | the daemon does not speak contract 3; asked once per run |
| `OBSERVER_ERROR` | daemon error, timeout or malformed reply; after three consecutive failures the run stops asking |
| `WINDOW_LOST` | the window was lost before close (daemon restart, expiry) |
| `NOT_STARTED` | the candidate never ran |

The daemon's per-metric reasons (`SHARED_CGROUP`, `REQUIRES_CGROUP_MODE`,
`CONTROLLER_DISABLED`, `PEAK_RESET_UNSUPPORTED`) go in the profile's `missing`.
A profile is `MEASURED` when every metric the mode can supply is present,
`PARTIAL` when a metric the mode should supply is missing, and
`NO_MEASUREMENT` when there is no metric at all. The profile also carries the
daemon's `attribution` object (`baseline_bytes` replaces the old
`judge_rss_bytes` in cgroup mode). The observer's version is not reported on
the observer socket, so `observer.version` is null.

Removed outright, with no alias: the progress, state and analysis keys
`peak_rss_bytes`, `cpu_seconds`, `write_bytes`, `judge_rss_bytes`, the progress
`resources` object, the liveness sidecar's numeric keys (it keeps `spawned_at`)
and the `LivenessRunner` `sampler` argument. `phase_seconds` and
`startup_seconds` stay: they are Assay's own clock. Liveness keeps only its CPU
progress read of `/proc/<pid>/stat` for hang detection; it is never recorded.
A source test pins that no other module reads `/proc/*/io`, `/proc/*/statm`,
`smaps`, `memory.peak` or `io.stat`.

**Verdict fields.** `judgment.r2` gains, for native R2:

- `worker_counts` (B203): candidates per worker count across resumed and newly
  executed records, e.g. `{"1": 40, "3": 16}`. `jobs` is now the campaign
  MAXIMUM, and `attribution` derives from it. Every state record stores its
  `worker_count`;
- `profile` (B206): `{status_counts: {MEASURED, PARTIAL, NO_MEASUREMENT},
  reason_counts: {<code>: n}, observer: {name, version, contracts, modes}}`.
  `reason_counts` sums to `NO_MEASUREMENT`. No per-candidate number enters the
  verdict: profiles are telemetry, not judgment;
- `schedule` (B207): `{policy: canonical|tem-lpt, thresholds: {high_bytes,
  low_bytes, high_factor, low_factor} | null, memory_budget_bytes, jobs,
  prediction_sources: {<source>: n}, error: {rss_ratio: {p50, p95},
  wall_ratio: {p50, p95}, class_confusion, admission_overshoots} | null}`.
  A serial run reports `canonical`, with null thresholds and error.

Every native `killed` mutant carries `first_failing_test` (B205, B578): the node
id of the first test the plugin reported as failed in its `setup`, `call` or
`teardown` phase, in the order the plugin reported them, or `null` when unknown
(no plugin events, a collection error, a crash before any report, a reused
witness). It is also in the progress event and the state record, so a false
kill can be attributed afterwards. When the candidate runs fail-fast
(`judge.mutation.candidate_fail_fast`, or a fail-fast option in the lane argv)
the name is also the failure that stopped the run; otherwise the suite may
report further failures after it. A name from a `setup` or `teardown`
phase says which test failed first, not that the mutant caused that failure --
unattributed kills are B578's open question. It is forbidden on every other
bucket and on ingested entries.

A fragment of a parallel campaign that resumed at a different worker count:

```json
{
  "jobs": 3,
  "attribution": "overlap-conservative",
  "worker_counts": {"1": 1, "3": 1},
  "profile": {
    "status_counts": {"MEASURED": 1, "PARTIAL": 0, "NO_MEASUREMENT": 1},
    "reason_counts": {"OBSERVER_ERROR": 1},
    "observer": {"name": "cgprofile", "version": null, "contracts": [3], "modes": ["cgroup", "process-tree"]}
  }
}
```

**Analysis and history.** `analysis-campaign` is schema 3: a candidate carries
`profile` (null for progress written by assay 11 or earlier) instead of
`peak_rss_bytes` and `cpu_seconds`. The scheduler's history file is
`assay-schedule-history/2` (each entry carries a profile digest: status, reason
and `rss_peak_bytes`); history/1 written by assay 11.x is still READ and never
written, and full `resource-profile/1` objects are read too.

**Resume.** The judge identity label advanced to `assay-judge-identity/15`:
candidate errors are durable in mutation state, and the known pre-fix
completed-leak record is a cache miss that re-executes its candidate. Records
written under `/14` are counted as rejected on resume; a malformed record
written under the current identity remains a state error.

`assay lanes --json` advertises the capabilities `r2-resource-profile` and
`verdict-v20` for callers that detect the change without parsing versions.

## Migration notes (v19 to v20)

Verdict schema v20 is a **hard cut** from v19 and a MAJOR assay release.
`assay verify` accepts only v20; keep v19 artifacts as historical evidence or
regenerate them. A v19 verdict is refused by `--reuse-from` as an unsupported
schema version (only v12 through v15 start cold). There is no
dual-version verifier, compatibility shim or in-place upgrade. `assay lanes
--json` advertises `verdict-v20` in place of `verdict-v19`.

Three changes, all on an INGESTED R2 judgment (`judgment.r2.producer =
"ingested"`); a native verdict differs from v19 only by its version number:

- **A second ingested operator namespace.** An ingested mutant's `operator` is
  `stryker:<Name>` or `cargo-mutants:<Name>`, where `<Name>` is the producing
  tool's own genre name (`FnValue`, `BinaryOperator`, `MatchArm`, ...), kept
  verbatim and matching `[A-Za-z0-9]+`. Any other prefix, and an empty
  `cargo-mutants:`, is refused by the schema, the model and `assay verify`. The
  schema's `mutation_operator` pattern gains the `cargo-mutants` branch, so a
  consumer that validates operator strings with its own copy of the pattern
  must add it.
- **`judgment.r2.report_absent`.** The boolean `true`, present only when the
  ingested tool wrote no report at all because it ran zero mutants (omitted,
  never `false`). It is legal only with `producer_tool.version` equal to the
  literal `"unobserved"` (assay read no report, so there is no version to
  copy) and the reverse: `"unobserved"` is legal only with `report_absent`.
  The R2 claim must be `INCONCLUSIVE` / `NO_MUTANTS` with an empty mutation
  payload (`total` and `candidate_count` 0), so a consumer never reads "the
  tool crashed silently" as "no mutants were needed". The producer must be
  `cargo-mutants` with `report_schema_version` `"outcomes.json"`. Forbidden
  under `native`.
- **`judgment.r2.changed_diff`.** An object `{base_rev, head_rev, relative_to,
  sha256, bytes}` naming the changed-lines diff assay handed to an ingested
  cargo-mutants run through the argv token `{assay.changed_diff}`. The verdict
  records the placeholder (never a per-run temporary path) in `argv_declared`
  and `argv_effective`; the diff is reproduced as `git diff <base_rev>
  <head_rev>` relative to `relative_to` (`"."` at the repository top, else a
  normalized forward-slash path). It is **required** exactly when the
  judgment exists, `argv_declared` holds the whole token `{assay.changed_diff}`
  `producer_tool.name` is `cargo-mutants` and `judgment.r2.mode` is
  `changed_lines`, and forbidden otherwise (so under `whole_target` and under
  `native`). `base_rev` equals `judgment.resolved.base` (when
  one is recorded), `head_rev` equals the verdict `commit`, both full lowercase
  hex object names (40 or 64 characters). `sha256` and `bytes` are declared
  by the artifact: `assay verify` checks their shape, not the digest, because
  recomputing it needs the repository. A lane that ends before an R2 claim
  exists has no `judgment.r2` and may carry the placeholder alone.

  The new schema patterns (`base_rev`, `head_rev`, `sha256`, and the ingested
  operator name) end with `(?![\s\S])` instead of `$`, so a schema validator
  built on Python's `re.search` refuses a trailing newline exactly as the model
  and `assay verify` do.

An ingested document may also carry a crashed mutant (`mutation.crashed`
non-empty, R2 `ERROR` / `EXEC_FAILED`); that was always legal and is now pinned
by a test.

## Migration notes (v18 to v19)

Verdict schema v19 is a **hard cut** from v18. `assay verify` accepts only v19;
keep v18 artifacts as historical evidence or regenerate them. A v18 verdict is
a cold start for `assay plan --reuse-from` and `assay run --reuse-from`, which
re-executes candidates after the current baseline. There is no dual-version
verifier or in-place upgrade.

Native `mutation.crashed[]` entries may now carry `candidate_error`, an object
with stable `reason_code = "EXEC_FAILED"` and the bounded exception text in
`message`. Such a candidate is included in `mutation.total` and the final
verdict, but gets no kill credit. Assay validates the final outcome before its
first candidate-state write, so the crashed bucket and error evidence are
stored together and remain unchanged after `assay run --resume`. The lane
records the candidate and continues with the next one. To inspect these
diagnostics from a saved verdict:

```sh
jq -c '.claims[] | .mutation? // empty | .crashed[] | select(.candidate_error != null) | {candidate_id, candidate_error}' verdict.json
```

For a normally exited command leader with descendants still alive,
`process_tree_evidence.leader_status` is `"exited"` and
`outliving_descendants` is positive. The candidate remains `crashed`, and
`underlying_outcome` retains the completed command outcome (`PASS`, `FAIL`, or
another completed result). A timeout or hang is incomplete execution: cleanup
keeps its `budget_exceeded` or `hung` bucket and has no `underlying_outcome`.
See [the design rationale](DESIGN-GUIDE.md#candidate-outcome-errors-and-process-tree-leaks-b251).

## Migration notes (v16 to v17)

Verdict schema v17 is a **hard cut**. `assay verify` rejects v16 and older
verdicts by schema version; there is no dual-version verifier or in-place
upgrade. Keep older artifacts as historical evidence or regenerate any that
must pass the current verifier. Assay 11.0.0 carries this wire contract.

Native R2 verdicts record this invocation's effective `judgment.r2.jobs`
count (at least 1) and `judgment.r2.attribution`: `serial` for one worker and
`overlap-conservative` for multiple workers. Campaign analysis reads these
v17 fields and checks the count against the lane's declared `jobs_max`. These
fields describe the invocation that wrote the verdict; resumed candidate
records do not retain their original worker count, so the fields do not
summarize a campaign that reused results from earlier invocations. That
campaign-wide attribution is tracked in
[B203](../nyxloom-trove/4-backlog.md#b203-verdict-worker-attribution-is-invocation-local-on-resume).
For example, an invocation that selected four workers records this
`judgment.r2` fragment:

```json
{
  "jobs": 4,
  "attribution": "overlap-conservative"
}
```

Process-tree evidence uses `assay-process-tree/2`. It removes the host-varying
`cleanup_seconds`, records a nullable leader `signal`, and records each
outliving descendant's `pid`, `ppid`, and `comm`. If procfs no longer has a
descendant, both `ppid` and `comm` are null while the observed pid remains.
`canary_attempt.cause` is `receipt`, `absent`, or null; the verifier uses it to
re-derive the R3 attempt. When cleanup finds descendants after the suite exits,
`underlying_outcome` retains the suite return code and any complete result-report
summary, while the candidate remains `crashed` and earns no mutation credit.

State records carrying v16-era judge identities are re-executed on v17 because
the judge digest changes with the schema contract. Resume continues the
campaign, but those old candidate results are not reused.

No lane configuration change is required. Run-Gate reads only top-level
verdict fields, and CMRU consumes Assay exit codes, so their integration
contracts do not change. dstdns remains pinned to schema v15 and is unaffected.

## Migration notes (v15 to v16)

Verdict schema v16 is a **hard cut**. `assay verify` rejects v15 and older
verdicts by schema version; there is no dual-version verifier or in-place
upgrade. Keep an old release available to verify historical v15 artifacts, or
regenerate evidence that must pass the current verifier.

This v15-to-v16 migration historically required
`judge.mutation.jobs = 1`. PR1b added conservative parallel attribution;
verdict schema v17 records this invocation's worker count. It does not
aggregate the counts of reused candidates from earlier invocations; see
[B203](../nyxloom-trove/4-backlog.md#b203-verdict-worker-attribution-is-invocation-local-on-resume).
Follow the current [parallel candidate guide](#native-r2-parallel-candidate-windows-pr1b)
for the v2 lane config and `assay run --jobs` workflow. Ingested R2 does not
declare Assay's native worker policy.

Under `--reuse-from`, a v15 artifact is recognized only as a cold start; no
candidate outcomes or witnesses are read from it. Mutation state from the
previous judge identity also starts cold. Lane schema remains v2, and this
release adds no lane schema version. Run R0 and R2 again to produce evidence
under v16 and the v16 judgment contract. See the
[parallel event-window rationale](DESIGN-GUIDE.md#native-r2-parallel-candidate-windows).

### Native R2 parallel candidate windows (PR1b)

For parallel execution, declare a concurrency ceiling in the native mutation
table. The old `jobs` config key remains an alias for `jobs_max`; new lane
files should use the canonical name. The ceiling may be omitted; it stays
absent in the loaded and round-tripped lane, while execution defaults to one
worker. To run above one,
declare the ceiling and pass `--jobs`. Assay never chooses a larger count from
host capacity. Values above one require a prepared workspace that
advertises `cheap_clone`; otherwise the run refuses with `BAD_LANE_CONFIG`.
Candidate-file pilots use `--pilot-jobs 1`; `--jobs` is refused with
`--candidates-file`.

This complete v2 lane example can be adapted to a Python R2 project:

```toml
schema_version = 2

[lanes.package]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["python", "-m", "pytest", "-q"]
env = {}
env_passthrough = ["PATH"]
budget = "30m"
allow_argv_append = false

[lanes.package.isolation]
snapshot_selection = "repository"

[lanes.package.judge]
language = "python"
source_roots = ["src"]
base = "main"

[lanes.package.judge.mutation]
jobs_max = 4
max_mutants = 500
operators = ["python:compare-swap"]
```

Choose the worker count explicitly and keep resume state and progress under
the repository's ignored `.assay/` directory:

```bash
assay run package --jobs 4 --resume --progress .assay/progress-package.jsonl
```

The coordinator records every start and end boundary. A positive event is
attributed to all candidate windows whose boundary sequence ranges overlap;
ancestor-local events follow the same rule. AP-1 precedence leaves PASS as
`survived`, while an overlapping event makes a failing candidate `crashed`.
No overlap leaves the existing termination classification unchanged. Candidate
state records and progress events are written by the coordinator in dispatch
order (see "Candidate scheduling" below; without predictions that is candidate
index order). Resume identity does not include `jobs`, so the same state can
resume at another count. The post-sweep WP7 retry remains serial.

### Candidate scheduling and the admission budget (B207)

With `--jobs N` greater than 1, assay chooses WHICH candidate starts next. Only
the dispatch order changes; each candidate is an independent experiment in its
own clone, so judgments never depend on the order.

- Each candidate has a prediction of its wall time and peak RSS. Sources, best
  first: the same candidate id's measurement from the last campaign, the live
  median of its file in this run (after 5 completions), the last campaign's
  file median, the last campaign's lane median, the lane's
  `judge.mutation.prediction_wall_seconds` and `prediction_rss_bytes`, and
  finally none (canonical order). The measurements are each candidate's own
  wall clock and the `rss_peak_bytes` of its cgprofile profile (B206; none when
  the profile is `NO_MEASUREMENT`, and then only the wall clock predicts), kept
  in `.schedule-history.v1` in the state directory. History written by assay 11
  (bare `rss_peak_bytes`) is still read; it is never written.
- Candidates are classed by predicted RSS against the lane's own distribution:
  high above `schedule_high_factor` (default 1.5) times the p95 of the mode,
  low below `schedule_low_factor` (default 0.5) times its median.
- At most one high runs at a time; while it runs, freed slots take lows, and a
  queued high starts as soon as none runs. Each class is dispatched
  longest-predicted-first.
- `--memory-budget-bytes B` (or `ASSAY_R2_MEMORY_BUDGET_BYTES`) is the
  admission budget: a candidate starts only while the predicted RSS of the
  running candidates plus its own is at most B. One candidate always runs, even
  alone over B. A queued high that does not fit stops further filling until it
  does, so highs cannot starve. A candidate with no RSS prediction counts as
  1 GiB. Without the flag there is no admission limit and only the order is
  scheduled.
- Progress candidate events carry `dispatch_position`, `prediction`
  (`rss_peak_bytes`, `wall_seconds`, `class`, `source`) and `prediction_error`
  (`rss_ratio`, `wall_ratio`, `class_actual`, and a `reason`, with the
  profile's `profile_reason` code, when a value was not measured).
  `candidate_index` keeps its canonical meaning. State and
  progress drain by `dispatch_position`, so a killed run loses no finished
  candidate whose dispatch prefix had completed. A serial run emits none of
  these keys.
- `schedule-summary.v1` in the state directory records the policy, thresholds, B, N,
  the digest of the prediction inputs, source counts, the predicted-versus-actual
  summary and the admission-overshoot count (the number of candidate starts at
  which the summed ACTUAL peaks exceeded B, an upper envelope).
- `assay lanes --json` lists `capabilities: ["r2-memory-budget",
  "r2-schedule-tem"]`, so a caller can detect support without version strings.

Supported worker range: `--jobs` has no hard upper bound in assay; the ceiling
is the lane's declared `judge.mutation.jobs_max`. The limits that bind first
are real: RAM (use the admission budget), CPU, the container's pids limit (a
test process tree per worker), file descriptors, and the free space for
`jobs + 1` copy-on-write clones. The coordinator writes state and progress on
one thread, so very high counts with very short candidates are eventually
bound by the state directory's fsync rate. Verified live: 1 and 3 (the B204
pilot). The scheduler is exercised by deterministic replay at 3 and 6 workers
and by fake-executor tests; counts above 3 have not been run live on a real
suite, so raise `jobs_max` stepwise and compare buckets against a serial replay.

The run event reports this invocation's `jobs` and `attribution` (`serial` or
`overlap-conservative`); each candidate event reports `worker_index` and
`worker_count`. Verdict schema v20 stores the campaign maximum as
`judgment.r2.jobs` with its `attribution`, and `judgment.r2.worker_counts`
gives the candidates per worker count: a resumed campaign can combine candidate
records produced at different worker counts, and each record states its own.
The one-worker default applies when a native lane has no runtime selection.

## Migration notes (v12 to v13)

Verdict schema v13 was a **hard cut**. `assay verify` refuses a v12 verdict by
schema version; it does not upgrade saved artifacts. Repin Assay before
verifying archived v13-era artifacts, and regenerate any archived v12 verdict
that still needs to pass `assay verify`.

For `--reuse-from`, a v12 verdict is a cold start: it supplies no reusable
mutation witness, so the current candidate runs in full. You may keep a v12
artifact as historical evidence, but it cannot save candidate work. The v13
cut did not change lane schema v2 or require a lane-file edit. When upgrading
directly to v16, also apply the [v13-to-v14 migration
notes](#migration-notes-v13-to-v14), the [v14-to-v15 migration
notes](#migration-notes-v14-to-v15), and the [v15-to-v16 migration
notes](#migration-notes-v15-to-v16).

Adopt in this order: repin Assay, regenerate any archived verdicts that must
verify under the new pin, then compare or reuse current-run evidence. No lane
configuration change is needed for the v12-to-v13 cut.

## Migration notes (v11 → v12)

Verdict schema v12 is a **hard cut**. `assay verify` refuses a v11 document
with one version-only diagnostic; there is no in-place upgrade. Re-pin assay
and regenerate archived verdicts before consuming them under v12. Lane files
remain schema v2, but consumers must repin before using the new project-level
`dirty_ignore` key or `--allow-dirty` behavior.

### Dirty provenance and liveness cleanup

Snapshot lanes may now carry an optional top-level `worktree_integrity` object:

```json
{
  "ignored_dirty_paths": ["nyxloom-trove/controller.md"],
  "overridden_dirty_paths": ["src/temporary_probe.py"]
}
```

The first list is covered by committed project policy; the second exists only
when the operator used `--allow-dirty`. The marker never changes the real
commit or snapshot contents. `assay verify` validates it and warns when the
override list is non-empty; release receipts refuse such a verdict by default.
R0 and in-place lanes do not gain this override.

B093's native R2 liveness plugin and per-candidate files are now placed in an
ephemeral directory outside the consumer checkout for the higher-rigor run.
The verdict keeps the liveness identity/evidence, but the temporary side files
are removed after `tests_completed` has been read, so the next run does not
inherit a dirty `.assay/liveness` tree.

### B079: discarded-mutant reasons

Every ingested `judgment.r2.discarded` entry now carries the closed
`discard_reason` value `compile_error` or `runtime_error`, derived from the
upstream `CompileError` or `RuntimeError` status. Native mutation buckets may
not carry this field. Update consumers that only counted discarded entries to
read `len(judgment.r2.discarded)` and, when the distinction matters, branch on
`discard_reason`.

## Historical migration notes (v10 → v11)

Verdict schema v11 is a **hard cut**, exactly as v10 was over v9: `assay
verify` refuses a v10 document with one version-only diagnostic and reads
nothing downstream of it. No dual-version verifier, no compatibility writer,
no upgrade-in-place. Every consumer pins its own release, so nothing
re-points until it re-pins.

**`assay.toml` does not move.** Lane `schema_version` stays **2**, `assay
lanes --json`'s `inventory_schema` stays **1**, and every lane file that loads
today loads byte-unchanged. This cut carries exactly ONE change, and it
touches exactly one field.

**If you do not ingest a foreign mutation report, re-pin and you are done.**
Nothing else in the document moves. A Python, Go or SQL lane running R0/R1/R2
natively, an R3 canary lane, an R4 lane — all of them produce byte-identical
documents apart from the `schema_version` number itself. `judgment.r2` under
`producer = "native"` is unchanged in every field: it never carried
`discarded` and still does not.

### If you ingest a mutation report: `judgment.r2.discarded` is now an array

**What changed.** `judgment.r2.discarded` was an integer count of the mutants
the report marked `CompileError`/`RuntimeError`. It is now an **array of
mutant records**, one per such mutant, in the same shape the five
`mutation.*` buckets use (`path`, `lineno`, `start_byte`, `end_byte`,
`replacement_sha256`, `operator`, `description`; never `kill_signal`, because
nothing refused a mutant that never ran). It is ascending and unique by the
mutant identity, and required-possibly-empty under `producer = "ingested"`,
exactly as `survived_uncovered` and `lines_without_candidates` are. It stays
**forbidden** under `"native"`.

**Why.** As a count it could not be verified at all, and this document said
so in three places: a discarded mutant was outside the document it would have
to be derived from, so the field set to `9999` on a real 109-mutant ingested
document verified clean, and every upper bound that would have caught that
would equally have refused the honest high-discard report the field exists to
surface. Listing the mutants supplies the missing quantity. `assay verify`
now re-derives the field against the payload — disjointness from all five
buckets, the line rule against `lines_without_candidates`, ordering and
uniqueness, and the arithmetic below.

**One more field moves with it, and it is the one to read carefully.**
`mutation.candidate_count` on an INGESTED payload is now `attempted +
discarded` rather than `attempted`. `mutation.total` is unchanged — it is
still exactly the sum of the five buckets. So on an ingested document
`candidate_count` and `total` may now legitimately differ, where the model
previously forbade it outside the native limit sentinel, and the difference
is precisely `len(judgment.r2.discarded)`. If you compute anything from
`candidate_count` on an ingested document, that is the line to look at. The
mutation score is untouched: it has always been `killed / (killed +
survived)` over the buckets, and discarded mutants have never been in them.

**And one bound moved with it, in the permissive direction.** Because
`candidate_count` now counts the discarded mutants too, the ceiling that
applies to it had to stop being `judge.mutation.max_mutants + 1` (10,001) —
that number is a defence against a malicious *declared* cap, and an ingested
lane declares none. An ingested payload's `candidate_count`, and
`judgment.r2.discarded`'s own length, are bounded instead by the **document
ceiling of 100,000**: the most mutants `assay` will read from one report,
which is where an ingested lane's size limit has always actually lived. So an
honest report of 48 attempted and 9,954 invalid mutants — refused if the
native ceiling had been left in place — ingests. Nothing about a **native**
lane's ceiling changes: `max_mutants` is still declared in `1..10,000` and a
native payload over `max_mutants + 1` is still refused, by name.

**Migration:** re-pin to a v11 assay and re-run the lane; there is no
in-place upgrade of a v10 document. In your own consumer code, replace
`judgment.r2.discarded` (an `int`) with `len(judgment.r2.discarded)` (an
array) wherever you read the quantity — and, if you want the mutants rather
than the number, they are now there to read. If you were treating the number
as unverified tool-word evidence on the strength of the v10 notes below, you
no longer need to: the listed half is now checked. The **un-listed** half —
candidates a tool drops before reporting them at all — is still not
recoverable from any artifact assay receives, and remains declared, not
verified.

### B091/6.2.0: a native-R2 verdict is refused by an assay older than 6.2.0

This one is NOT a schema cut. `schema_version` stays **11** — the two
changes below are additive to a v11 document, and assay's model is that
every consumer pins its own release, so a v12 cut is reserved for the next
real shape change (RW-33, re-affirmed as RW-49/D1). The paragraph above,
"this cut carries exactly ONE change, and it touches exactly one field", is
still exactly true of the v10 → v11 cut itself; what follows is a second,
later change landing under the same schema number, which that paragraph was
written before and does not describe.

What changes on the wire, for a **native** R2 lane (never an ingested one):

- `judgment.r2.mutation` gains a sixth outcome bucket, `hung`, emitted
  **unconditionally** — so every native-R2 document 6.2.0 produces carries
  it;
- `judgment.r2` gains `liveness: {active, reason, plugin}`.

The consequence, and it is one-way: `assay verify` compares a document's
keys against the shape the RUNNING build produces, so an assay older than
6.2.0 refuses any native-R2 verdict 6.2.0 wrote, printing exactly:

```
assay verify: schema: unknown mutation field(s): ['hung']
```

on a document whose `schema_version` reads `11`. (Measured with the 6.1.1
release.)

**The rule: verify a document with the release that produced it, or newer.**
If you archive verdicts and verify them later in CI, pin the verifier to at
least the producing release; if you hit the diagnostic above, that is what
it means — not a corrupt artifact. The reverse direction is handled: a
6.2.0 `verify` reads a pre-`hung` document (one that simply omits the key)
cleanly, and that direction is covered by tests.

## Migration notes (v9 → v10)

Verdict schema v10 is a **hard cut**, exactly as v9 was over v8: `assay verify`
refuses a v9 document with one version-only diagnostic and reads nothing
downstream of it. There is no dual-version verifier, no compatibility writer
and no upgrade-in-place. Every consumer pins its own release, so nothing
re-points until it re-pins — these notes are what you re-pin against.

**`assay.toml` does not move.** Lane `schema_version` stays **2**, every
addition below is additive and optional, and every lane file that loads today
loads byte-unchanged. `assay lanes --json`'s `inventory_schema` stays **1**.
So the migration is: re-pin, re-run, and read the four paragraphs below that
apply to the lanes you actually declare.

**A Python or Go lane that declares R0/R1 (and R2 natively) is unchanged.**
Nothing in this cut touches the fields such a lane produces. If you declare no
R3 canary, ingest no foreign mutation report, and read no refusal payload, the
only difference you will observe is the `schema_version` number itself.

### If you declare an R3 canary: a one-element `targets` list

The singular `judgment.r3.target` does **not** survive, and neither does the
flat `canary` body. A lane that declares one probe now renders:

```json
"judgment": {"r3": {"mechanism": "import-break", "targets": ["pkg/mod.py"]}},
"claims": [{"rigor": "R3", "canary": {"mechanism": "import-break",
  "attempts": [{"target": "pkg/mod.py", "description": "...",
                "disposition": "attempted", "control_outcome": "PASS",
                "transformed_outcome": "FAIL",
                "expected_reason_code": "COMMAND_FAILED",
                "observed_reason_code": "COMMAND_FAILED"}]}}]
```

**Your lane file does not change**, and neither does the judgement it gets: a
one-element `targets` array and a one-element `attempts` array is the whole
migration, and such a lane records **no** `aggregation` (with one probe `any`
and `all` denote the same function, so recording one would state a policy the
lane never declared). If you consume the canary payload, move from
`claim.canary.target` to `claim.canary.attempts[0].target` and expect the
per-attempt `disposition`. Declaring several probes is new and optional — see
[Declare more than one canary probe](#declare-more-than-one-canary-probe-targets-and-aggregation-b007).

### If you ingest a mutation report: `judgment.r2.fail_under`, and two new refusals

**`judgment.r2.fail_under` is now REQUIRED** on an ingested R2 document and
**FORBIDDEN** on a native one. It is spelled byte-identically to
`judgment.r1.fail_under`. Nothing is required of you: assay writes it, and
`assay verify` reads the floor FROM the document instead of assuming `100.0`.
What it unlocks is that `judge.mutation.fail_under` may now be any value in
`0.0..100.0` — up to v9 anything but `100.0` was refused at load, because v9
had no field that could record which floor applied. Every ingested lane that
could have produced a v9 document declared `100.0`, so that is the value a
migrated document carries.

**`judgment.r2.discarded` is declared, not verified.** Assay counts what the
foreign report itself lists and copies the number; `assay verify` checks that
it is a non-negative integer and nothing else. Read it as the tool's word. It
can never move a status — it is outside the score's denominator by
construction.

> **Superseded at v11 (B070).** This paragraph describes the v10 contract and
> is kept because it is what a consumer who pinned v10 actually read. At v11
> the field became an ARRAY of the discarded mutants and `assay verify`
> re-derives it against the payload; the un-listed half stays declared. See
> [Migration notes (v10 → v11)](#migration-notes-v10--v11) for what to change.

**Two refusals are new, and both can turn a lane that was green on v9 red on
v10 without your product changing:**

* **the ingested report must be about the judged commit's own CONTENT.** For
  every measured file, assay reads the committed blob back through the
  snapshot the lane's command ran in and compares it with the `source` the
  report embeds; a mismatch is `ERROR`/`UNREADABLE_ARTIFACT` naming the file.
  A CRLF checkout is fine (line endings are folded, one trailing newline
  ignored); a **reformatted or transpiled** source is not. The remedy is
  always the same: run the mutation tool inside the lane, against the
  committed tree.
* **a self-contradicting istanbul record now costs you that file, not the
  verdict** — and, when the file IS judged, it refuses
  `ERROR`/`UNREADABLE_ARTIFACT` naming the file and the arc line. Through
  4.1.0 the whole artifact was refused; the disposition is now per file, and a
  file this lane does not judge is dropped with a line on the diagnostics
  stream. If you narrowed `coverage.include` to work around the old behaviour,
  you can widen it back — but a judged file with a contradicting record still
  refuses.

### If you read refusals: `claim.detail` is now on the wire

A non-PASS claim may carry `detail` (a refusal sentence, a recognized R0 test
failure diagnostic, or both when a post-run refusal replaces a failing R0
claim) and
`detail_dropped_bytes` beside it. The pair is all-or-nothing, a PASS claim
carries neither, and the text is bounded at 2048 UTF-8 bytes with the head
kept. **Nothing is required of you** — the field is optional and additive.
It is **declared, not verified**: assay does not validate the diagnostic's
meaning. The closed `(outcome, reason_code)` pair remains the only
machine-readable statement in the document; a gate that pattern-matches
`detail` is reading diagnosis as policy.

### Adjudicated image provenance, live in this release (B004)

`PROVENANCE_UNVERIFIED` joins the `NO_MEASUREMENT` reason-code set at this
cut, exactly as earlier notes on this page said it would — and, as of THIS
release, it has a producer: `judge.evidence[].source = "adjudicated"` is
declarable, and `assay run` reads and adjudicates the document it names.
`RED_FIRST_UNPROVEN` (`FAIL` set, F015/M7) remains **RESERVED**, unrelated to
B004 and still rendered by no producer in this release — the
`MISSING_EXTERNAL_TOOL` pattern this project has used since A-013. If you kept
your own copy of the reason-code vocabulary against an earlier note on this
page, no further action is needed for `PROVENANCE_UNVERIFIED`: it was already
in that copy.

One narrowing landed with the reservation and is still worth checking against
any evidence you declare: `evidence[].source = "adjudicated"` implies
`verified_by_assay: false` in **both** the model and the JSON Schema. Before
this bump the adjudicated branch left that an unconstrained boolean, so a
Tier-2 result could ship `true` and be legal in both layers, reading as
computed — assay never upgrades ciu's own judgement to "assay verified this".

**Declare it like this** — the shape is exactly what earlier notes on this
page sketched, now real:

```
[lanes.<name>.judge]
adjudication_dir = "artifacts/adjudicated"
evidence = [{ source = "adjudicated", key = "image-provenance" }]
```

`adjudication_dir` follows the identical grammar `attestation_dir` already
uses (project-relative POSIX, no `.`/`..`, ≤4096 UTF-8 bytes). A lane may
declare `attestation_dir`/attested evidence, `adjudication_dir`/adjudicated
evidence, or both — each pair is independent (declare one only if you use
it).

The document is produced by your own harness, on the host, **before** the
container starts, and read exactly once from
`<adjudication_dir>/image-provenance.json`:

```sh
rm -f "$PROJECT/artifacts/adjudicated/image-provenance.json"
ciu provenance --json > "$PROJECT/artifacts/adjudicated/image-provenance.json.tmp" || true
[ -s "$PROJECT/artifacts/adjudicated/image-provenance.json.tmp" ] &&
  mv "$PROJECT/artifacts/adjudicated/image-provenance.json.tmp" \
     "$PROJECT/artifacts/adjudicated/image-provenance.json"
```

**Both the delete-first line and the `|| true` are load-bearing, for
different reasons.** `ciu provenance --json` exits **2** on
`overall: "mismatch"` while still writing a complete, valid document to
stdout — `|| true` is what lets that document reach assay at all; without it
your shell (under `set -e`, or a harness that checks the exit code) would
never write the file assay is meant to read. The delete-first-then-rename is
what keeps a producer FAILURE honest: with a single fixed output path and no
delete, a step that stops running entirely (a conditional that skips it, a
refactor that drops it, `ciu` missing from the image) silently leaves
**yesterday's** document in place, which assay would then read as if it were
fresh — exactly the "reads as checked when nothing was checked" state this
capability exists to prevent. With the delete-first pattern, a producer that
does not run at all leaves an ABSENT document, which assay reads as an
honest `NO_MEASUREMENT`/`PROVENANCE_UNVERIFIED` (the document was never
produced) rather than a stale PASS or a stale non-green reading.

**What assay checks, and what it deliberately does not.** The document must
be a JSON object with `schema_version` the integer `1` or `2` (assay accepts
either — ciu 6.0.3 emitted `1`, ciu 7.10.1 emits `2`, and the two are
structurally identical wherever both have been measured) and `overall` one of
ciu's six closed values. `overall == "verified-match"` additionally requires
`commit_under_test` to be a lowercase-hex prefix (8-40 characters) of the
commit assay resolved as HEAD for this run — a document from any other
commit, or with no legible commit at all, does not attest to THIS run.
**assay asserts nothing about `containers`, `status`, `labelled_revision`,
`image`, or `tree_state`** — those are ciu's own decision inputs, retained in
full in the document your harness already keeps, not re-validated or
re-interpreted by assay (ciu decides; assay adjudicates ciu's decision). All
five non-green `overall` values — `mismatch`, `not-verified-dirty`,
`not-verified-unknown`, `not-verified-no-evidence`, `refused-no-identity` —
render the SAME `NO_MEASUREMENT`/`PROVENANCE_UNVERIFIED`, which says assay
could not establish WHICH artifact the tests ran against. That is the
absence of a measurement, not a failed one: it must never read as "the code
is bad", and it does not by itself fail your gate — `NO_MEASUREMENT` outranks
`FAIL` in the rollup, so it still blocks an overall `PASS`, but the artifact's
own words say "unverified", never "wrong".

**There is no freshness bound beyond the commit check.** ciu's document
carries no timestamp or run id, so a `verified-match` document captured at
commit X remains satisfying for every later run at X. Capture it as close to
your container start as your harness allows, and expect the commit check
(rather than staleness) to be what fires in ordinary operation on a repo with
concurrent committers.

## Practices that prevent the failures we actually hit

Every item below cost someone real time — here, in a consumer's repo, or in
assay's own development. None is stylistic.

### When a lane refuses, read the one stderr line — and, since schema v10, the same sentence in the document

The verdict's MACHINE-READABLE surface is a closed `(outcome, reason_code)`
pair. That is deliberate and unchanged: the enumerations are a wire contract,
and a consumer's gate must be able to switch on them without parsing prose.
But the pair alone does not say WHICH file was unreadable, WHICH declaration
was unresolvable, or WHICH target failed to resolve — and until 4.2.0 that
sentence, which assay had all along, was discarded the moment the refusal
became a claim.

**Since schema v10 the same sentence is also in the document**, as
`claim.detail` on the refusing claim, with `claim.detail_dropped_bytes` beside
it. It is a byte copy of the line described below — same text, same site, one
composition — bounded at 2048 UTF-8 bytes (head kept, dropped bytes counted).
It is **declared, not verified**: assay copies it and never parses it, and
`assay verify` checks only that it is present where a refusal happened and
that it fits the bound. Everything this section says about not parsing the
LINE applies identically to the FIELD. See ["Migration notes (v9 →
v10)"](#migration-notes-v9--v10) for what a consumer does about it (nothing
required — the field is optional and additive).

Every refusal now prints exactly one line, in exactly this shape:

```
assay: {OUTCOME}/{REASON_CODE}: {the sentence naming the cause}
```

for example:

```
assay: ERROR/FORMAT_MISMATCH: declared coverage format 'coverage-py-json', but the artifact's content does not match that format's own signature. The lane's argv may have changed coverage format without updating judge.coverage.format, or the wrong file was named as judge.coverage.artifact.
```

(One physical line — wrapped here only by your terminal.)

Where it goes:

- **From the CLI**, to **stderr**. Machine output is unaffected: stdout still
  carries the run summary (three to five lines: headline, optional `R0: FAIL`, commit, argv and an optional appended-argv line; do not read fixed line
  positions, because the `R0: FAIL` line below is conditional), or the whole verdict document under
  `--verdict-json -`. A gate that captures stderr into its log needs no
  change to benefit. (B146) When the retained command output names a failing
  test (pytest, `go test` text or JSON, vitest, jest) and the headline is not
  `PASS`, the summary gains one `  R0: FAIL (first failing test: NAME)` line
  after the headline. The headline is still the verdict's own
  `outcome/reason` pair: a failing suite that dirtied the tree keeps
  `NO_MEASUREMENT/DIRTY_TREE` there, and the extra line says the command
  measurably failed. A run whose output names no failing test prints no such
  line, so a genuine no-measurement is never recast as a test failure. NAME is
  the first failure visible in the bounded output tail the verdict retains.
  The R0 claim's existing `detail` field carries the same first-failure
  diagnostic; its closed outcome/reason pair and schema remain unchanged. A
  coverage lane that invokes the `pytest` executable or Python's initial
  `-m pytest` form with a nonzero effective limit from `--maxfail`,
  `--exitfirst`, or `-x` also emits an advisory to stderr because fail-fast can
  leave the artifact incomplete. `--maxfail=0` clears an earlier fail-fast
  setting, and later settings take precedence. Tokens after `python -c` or a
  script path are not treated as pytest flags.
  If a post-run refusal replaces the R0 claim, `detail`
  keeps both the failure and refusal text. The warning does not alter lane
  validity or JSON stdout.
- **From a library caller**, to whatever stream you pass as `diagnostics=` to
  `assay.runner.run_lane`. Nothing is written to the process's stderr behind
  your back; omit the argument and assay stays silent, exactly as before.

Two properties worth relying on: the line appears **once** per refusal (one
emitter, called where the error becomes a claim or a verdict — never twice
under two spellings), and the text after the second colon is the raising
layer's own message, **byte for byte**. It is diagnostic text, not a wire
field: do not parse it, and do not gate on it. Gate on the exit code and the
document; read the line when you need to know why.

`claim.detail` carries that same text after the second colon — not the whole
line, and not the indented context lines some sites print beneath it. The one
place the two can differ is length: the stream is unbounded, the field is
capped at 2048 UTF-8 bytes, so a very long refusal (a dirty tree naming a
hundred paths, say) reaches your terminal whole and your archive truncated,
with `detail_dropped_bytes` saying by how much.

**There is no exception to "exactly one line".** A first cut of this feature
left five refusals silent — a dirty work tree (on both the snapshot and the
direct-R0 path), a moved `HEAD`, a missing external tool, an unset
`env_required` variable, and a malformed `--shard` — because those sites
refuse from a literal `(status, reason_code)` and had no message to copy.
They now compose one where the fact is known, so all five name it:

```
assay: NO_MEASUREMENT/DIRTY_TREE: 2 uncommitted file(s) in /repo -- a higher-rigor lane measures the RESOLVED COMMIT from a snapshot, so an uncommitted change is invisible to it. Commit or stash, then re-run. Affected: src/a.py, notes.md
assay: NO_MEASUREMENT/HEAD_CHANGED: HEAD moved between the resolution of the commit under judgment and the start of this lane: the verdict would be labelled 1a2b... but /repo is now at 9f8e... Re-run against the current HEAD.
assay: NO_MEASUREMENT/MISSING_EXTERNAL_TOOL: the 'go' adapter needs the external tool 'go', which is not on PATH in this environment -- install it, or run the lane where it is available. Declared tools: go
assay: ERROR/BAD_LANE_CONFIG: lane 'unit' declares env_required ['DATABASE_URL'] which is not set in the invoking environment -- assay refuses to run a lane whose declared inputs are absent rather than measure it with them missing. Set DATABASE_URL, or drop it from 'env_required'.
assay: ERROR/BAD_LANE_CONFIG: --shard 'one-of-two' is not a shard spec: it must be INDEX/COUNT with zero-based integers and 0 <= INDEX < COUNT (for example --shard 0/4).
```

<a id="b081-ownership-remedy"></a>
**Git's dubious-ownership message needs an ownership fix (B081).** Assay
retains Git's `fatal: detected dubious ownership` line but removes Git's
following `safe.directory` command. Assay replaces Git's environment and
sets `GIT_CONFIG_NOSYSTEM=1` and `GIT_CONFIG_GLOBAL=/dev/null`, so that
configuration cannot be read by Git during the run. Run assay as the
repository owner or fix the tree's ownership/uid mapping. Adding a local
repository setting does not grant Git's protected `safe.directory` exception.
See the [design reason](DESIGN-GUIDE.md#git-dubious-ownership-and-safe-directory-b081).

The complement of that rule also holds, and matters more: **a refusal whose
claim the verdict does not carry prints no line.** One R2 refusal — a
baseline that declared a `judge.mutation.equivalence_artifact` and did not
write it — is decided before the lane's own command outcome is known, and if
that command then fails, the document's R2 claim is `FAIL`/`COMMAND_FAILED`
and the equivalence refusal is discarded. Its line is discarded with it. Every
line you see on stderr corresponds to a refusal that is in the document beside
it.

**A lane that runs out of its budget writes its verdict too.** Until 4.2.0, a
lane whose command outlived `budget` exited 4 with your reserved
`--verdict-json` never written — so a gate that archives the document had
nothing to archive for exactly the runs most worth looking at. It is now
always written, on both dispatch paths, and `assay verify` accepts it: the
outcome is `BUDGET_EXCEEDED`, the reason code `LANE_TIMEOUT`, and the run's
own `argv`, timing and output tails are in it. If the timeout struck during
snapshot cleanup after the work had finished, the affected claim says
`BUDGET_EXCEEDED`/`LANE_TIMEOUT` and not `ERROR`/`GIT_FAILED` — a lane that
ran out of time is told so, never given a Git failure that did not happen.

### Your existing CI script probably cannot be the lane command

A lane command runs inside an **ephemeral snapshot of a commit**, not your
working tree, with no deployed services around it. Four requirements, and a
script written for CI usually fails at least one:

- **No mandatory arguments** beyond what `argv` declares. A wrapper whose first
  positional parameter is required exits non-zero before doing anything, and
  every mutant is then `crashed`.
- **Hermetic.** No dependency on a running deployment, a named container, a
  shared network, or anything discovered from the host. The snapshot has your
  committed files and nothing else.
- **Writes every artifact it declared**, at the right moment — see the SQL
  ordering rule above, which generalises: an artifact assay compares must be
  written before the step that can fail, or it will be missing exactly when it
  matters.
- **Leaves the tree clean.** Anything written into the snapshot and left
  untracked-but-present makes the run `NO_MEASUREMENT`/`DIRTY_TREE`.

A real example of all three failing at once: a consumer's schema gate took a
mandatory positional path, contained no dump step at all, and drove `docker`
against its *deployed* application network. None of that is visible from
reading the script — it only surfaces when a snapshot tries to run it.

### Dependency closures come from the image, never the working tree

The "hermetic" rule above has one consequence specific to JavaScript/
TypeScript: `node_modules` is gitignored, so it does not exist in ANY
snapshot (B041) — Python's venv and Go's `GOMODCACHE` are both out-of-tree
and never met this. The gate IMAGE carries a populated npm cache (built from
the committed lockfile, exactly as it carries the pinned Python/Go
toolchains), and the lane's own argv rebuilds the closure OFFLINE from that
cache before running the pinned, `--no-install` test runner — never an
ambient `node_modules` the image or the invoking checkout happens to have
lying around, which would make the same lane file mean a different, unpinned
thing depending on where it runs. See
[JavaScript lanes and the dependency closure](#javascript-lanes-and-the-dependency-closure)
for the worked pattern.

### Add rigor in order, not all at once

`R0` → `R1` → `R2`, each green before the next. R3 requires R1 by construction.
A lane that declares everything on day one fails for several unrelated reasons
simultaneously, and you cannot tell them apart.

### Keep assay's own output out of the repo under test

Writing `--verdict-json` to a path *inside* the project makes the tree dirty,
and the run refuses `NO_MEASUREMENT`/`DIRTY_TREE` before attempting anything.
We hit this while hand-driving a lane. Write verdicts outside the tree, and
gitignore every declared artifact.

### If equivalence depends on an artifact, that artifact must be byte-reproducible

The `pg_dump --restrict-key` obligation above is one instance of a general
rule. Any producer that embeds a timestamp, a random key, an absolute path, or
a hash-seed ordering will differ between two runs over identical state — and
the whole `equivalent` bucket then silently empties, so **nothing goes red**.
Test it directly: run your artifact step twice against unchanged state and
`cmp` the results. Where practical, do that check *inside* the command so it
fails loudly rather than degrading quietly.

### Read `outcome` and `reason_code` — non-green is not always failure

| terminal | what it means | what to do |
|---|---|---|
| `INCONCLUSIVE`/`NO_MUTANTS` | a supported analysis ran and found nothing eligible | usually fine; check your `source_roots` and changed range |
| `INCONCLUSIVE`/`ALL_MUTANTS_EQUIVALENT` | every mutant provably changed nothing, so the run says nothing about your tests | almost always a misconfigured artifact — start with reproducibility |
| `BUDGET_EXCEEDED`/`MUTANT_LIMIT_EXCEEDED` | discovery hit `max_mutants` and **stopped before submitting** | a refusal, not a truncated sample. Raise the cap or narrow the change |
| `NO_MEASUREMENT`/… | assay declined to claim anything | fix the environment; re-running unchanged will refuse again |
| `ERROR`/`EXEC_FAILED` | your command failed in a way that is not a kill | read the command's own output; a crashed mutant outranks every other bucket |

### Check `judgment.resolved.base_resolution` after a pre-gate merge

If your workflow merges the base branch into a feature branch before gating
(a routine pre-merge sync), an R1 or R2 lane's `HEAD` is a merge commit.
`judgment.resolved.base_resolution` says which of two ways `judge.base` was
resolved against that HEAD: `"merge-base"` (the usual case — `git merge-base
<declared-base> HEAD`) or `"first-parent"` (HEAD's own pre-merge tip, when
HEAD is itself a merge commit). The two can differ enormously: a lane judged
right after merging main in can see its changed-line/mutation scope narrow to
"whatever the merge itself touched" rather than the branch's own accumulated
work, with no other signal that anything unusual happened. `base_resolution`
is present only when `judgment.resolved.base` is (a lane with no comparison
base to resolve has nothing to classify); a consumer that gates on "did R1/R2
see the whole change" should check it rather than assume `base` alone tells
the story.

The first-parent rule applies to a base the LANE declares (`judge.base`). A lane
that DELEGATES its base (`judge.base_source = "request"`, next section) is
exempt (B552): the invoker named the exact comparison, so on a merge-commit
`HEAD` it still resolves `merge-base(<request-base>, HEAD)` and records
`"merge-base"`, never `"first-parent"` for a request that was discarded.
Before B552 such a run planned zero candidates (`NO_MUTANTS`) on a head whose
source really had changed; if you have a retained delegated verdict with
`base_resolution = "first-parent"`, its R2 scope was not the one you asked for.

### Delegating the comparison base to the invoking gate request (B019)

A lane that must stay portable across branches and worktrees can require
changed-line judging without hardcoding *which* commit it judges against:

<!-- assay-doc-example:skip reason="judge sub-table fragment; the surrounding consumer lane supplies schema_version and the rest of the closed lane grammar" -->
```toml
[lanes.unit.judge]
language = "python"
source_roots = ["src"]
# `judge.base` is ABSENT. This lane's invoker owns the base identity.
base_source = "request"
```

The invoker then supplies it per run:

```bash
assay run unit --request-base "$MERGE_TARGET" --verdict-json verdict.json
assay plan mutate --request-base "$MERGE_TARGET"
```

`--request-base` takes a ref *or* an already-resolved commit, and either goes
through the merge-base resolution (on a merge-commit `HEAD` too: a requested
base is never replaced by the first parent, B552); the result
is recorded once in `judgment.resolved.base`, with `base_resolution` beside it
as usual. Nothing downstream can tell — or needs to tell — which owner
supplied it.

The request-base changed-line diff is limited to the lane's declared
`source_roots` and exact source files, using both their lexical and resolved
spellings. Accepted narrowing: a tracked symlink leaf outside those roots
whose target resolves inside a root is not diffed under its own path. A git
symlink's diff text is its target string, not source lines, so that leaf
cannot produce a real mutation candidate of its own; the target file is
diffed under its real path. Apart from that narrowing, larger out-of-root
changes no longer count against the bounded Git-output guard. Every limited
diff uses `--no-renames`: a rename into a root is a whole-file addition at its
new path, while a rename out of a root is a deletion that produces no added
lines. If no usable path is available, assay keeps the historical
full-repository diff rather than passing an empty pathspec.

Three refusals bound this, and each names the one line to change:

| situation | what happens |
|---|---|
| `base_source = "request"`, no `--request-base` given | `ERROR`/`BAD_LANE_CONFIG`. Never a fallback to `HEAD` or a default branch: a changed-line judgment whose base was guessed is not a changed-line judgment. |
| `judge.base` declared **and** `--request-base` given | `ERROR`/`BAD_LANE_CONFIG`. Whichever side lost a precedence contest would be configuration nothing reads, and therefore configuration that cannot fail loudly if it is wrong. Delete one. |
| `--request-base` given to a lane that reads no base (R0/R3 only, or `mode = "whole_target"`) | `ERROR`/`BAD_LANE_CONFIG`, for the same reason `judge.base` is refused there. |

`base_source` is legal only on a lane declaring R1 and/or R2 under
`mode = "changed_lines"` — it is a policy *about* `judge.base`, so it is legal
exactly where `judge.base` is.

#### Migrating an existing lane, and the one case that costs something

A lane pinning a **frozen SHA** migrates for free: delete `base = "<sha>"`, add
`base_source = "request"`, and have the invoker pass that same SHA. Nothing
about what gets judged changes.

The case that genuinely costs something is a lane pinning a **symbolic,
self-updating ref** — `base = "origin/main"` is the common one, and it is what
this estate's own `ciu/assay.toml` lane declares. Such a lane works today from
any checkout with no orchestrator at all: `assay run ciu` just resolves
`origin/main`. Delegating it means that same command becomes a hard refusal
unless an invoker supplies `--request-base`, because refusal (1) above does not
except the lane that *could* have resolved something on its own.

That is the real trade and it is not free. It is the deliberate consequence of
refusing precedence rather than picking it, so decide per lane:

- **Keep `judge.base = "origin/main"`** when the lane must stay runnable by
  hand, standalone, from a developer checkout. It simply is not a delegating
  lane, and nothing forces it to become one.
- **Move to `base_source = "request"`** when an orchestrator owns branch
  awareness and every real invocation comes from it — which is the case
  B019 exists for. Expect the standalone `assay run <lane>` invocation to stop
  working, and give the humans a wrapper that passes `--request-base`.

There is no middle setting, on purpose: a lane that declared both a default and
a delegation would be back to a precedence rule, and one of the two would be
config nothing reads.

### `judge_provenance`: which build emitted this verdict (B018)

`assay_version` is a string; any process can print one. An assay running from
a real build artifact additionally records the artifact itself:

```json
"judge_provenance": {
  "name": "assay",
  "version": "2.5.0",
  "artifact": "wheel",
  "digest_algorithm": "sha256",
  "digest": "2bf81187b3158a010b4f0d8712a7414779f0ee97b72251db0a072314412e82d4"
}
```

`artifact` is `"wheel"` or `"zipapp"`; a release publishes both, with a
`.sha256` sidecar each, and their digests necessarily differ — so the kind is
recorded rather than left for you to guess which file to compare against. The
digest is the artifact's own sha256: for a zipapp, the `.pyz` is hashed
directly; for a wheel install, it is the digest the installer recorded in PEP
610 `direct_url.json`, which is the only statement about the wheel that
survives its own installation.

**The field is optional, and its absence is meaningful.** An invocation with
no identifiable build artifact — a source checkout, an editable install, or an
import that shadows an installed distribution — records **no** identity rather
than a partial or invented one, and prints the reason on stderr. If your gate
resolves and verifies a judge binary before running it, and needs the evidence
bound to that binary, do not merely read the field: **demand it**.

```bash
assay run unit --require-judge-provenance --verdict-json verdict.json
```

That refuses `ERROR`/`BAD_LANE_CONFIG` before any lane work if the running
assay cannot identify itself, so you never receive evidence you cannot
attribute. Compare `judge_provenance.digest` against the digest you verified
on download; `judge_provenance.version` equals the top-level `assay_version`
for any artifact assay itself produced.

#### Which install shapes can be identified — read this before you demand it

`--require-judge-provenance` is a hard refusal, so **how you installed assay
decides whether your gate can use it at all.** The rule is PEP 610's: an
artifact identity exists only where the installer recorded one, and it records
one only for a *direct* install.

| how assay got there | identified? | why |
|---|---|---|
| **pip**: `pip install ./assay-<v>-py3-none-any.whl` | **yes** (`wheel`) | direct file install; pip records the wheel's sha256 in `archive_info.hashes` |
| **pip**: `pip install https://…/assay-<v>-py3-none-any.whl#sha256=…` | **yes** (`wheel`) | direct URL install; pip records the digest, and stores the URL with the `#fragment` already stripped |
| running the `.pyz` (or `PYTHONPATH=<pyz>`) | **yes** (`zipapp`) | the archive is on disk and is hashed directly |
| **`uv pip install` of a wheel, even from a direct URL** | **no** | measured on uv 0.12.1: it writes `direct_url.json` with `"archive_info": {}` — the record exists but carries **no digest**, so there is nothing to report |
| **`pip install assay` / `pip install assay==2.5.0` from an index** | **no** | PEP 610 writes `direct_url.json` only for direct installs. An index install records **no** artifact identity anywhere on disk, and none can be recovered afterwards |
| `pip install -e .`, `pip install <directory>` | no | no build artifact exists to hash |
| a source checkout, or a `sys.path` entry shadowing an install | no | the running code is not the artifact's code (refused by name) |

Note the rule is *"the installer recorded a digest"*, not *"the install was
direct"* — the `uv` row is a direct install that still yields no identity,
because recording the digest is the installer's choice and uv currently
declines. If your gate demands provenance, **pin the installer as well as the
artifact**, and verify one real install of your actual image before relying on
it.

The index-install row is the one that surprises people, and it matters
specifically for **a CI runner image that pip-installs assay from a private
index at image-build time**. That image is perfectly well pinned, and assay
still cannot identify itself inside it — there is nothing on disk to identify.
If your gate demands provenance, install the judge into the image **with pip,
from the wheel file or its URL** (or ship the `.pyz`), not from a bare
requirement specifier. Mounting the verified artifact into the runner works
too. The `.pyz` is the most robust of these: it depends on no installer's
metadata choices at all, because assay hashes the archive it is running from.

Assay refuses rather than synthesising something here, and that is deliberate:
a digest derived from the installed *files* would not equal the digest you
verified on *download*, so it would look like an identity while being
uncomparable — the invented fact this whole field exists to prevent (A-332).

### A green run over an empty subject is not a pass

If a claim's `total` is `0`, nothing was tested — and a gate that goes green on
it is telling you about its own emptiness, not your code. This bit assay itself
more than once: a release embargo iterated an empty tag list, and an audit
looped over an empty tool tuple. **Assert your subject is non-empty**, in your
own gates as well as in ours.

### Writing tests that R2 will not embarrass

R2 mutates your source and asks whether your suite notices. Two patterns
account for most of the mutants that survive a suite its authors were proud of.
Neither is exotic; both have been measured in this estate's own tooling.

**Assert what distinguishes a failure, not merely that one occurred.** If two
different causes raise the same exception type, `pytest.raises(ThatType)` cannot
tell them apart — a mutant that skips one `raise` and falls through to another
passes your test. A real case: a mutant let an HTTP status slip past its
`raise`, the next line failed to parse the body, and the *same* exception class
came out of the second branch. Assert the message, or construct the input so the
mutated path **succeeds** where the correct path refuses.

**A surviving mutant is sometimes a defect in your code's shape.** Given

```python
if   pinned == highest:  ...
elif pinned <  highest:  ...
```

the `elif` runs only when the values differ, so `<` and `<=` behave identically
there and **no test you can write will kill that mutant.** Restructure instead —
lead with `<`, then `>`, and let equality fall to the `else` — and the ordinary
equality test kills it. A redundant guard that makes an operator
non-discriminating is the mirror of a branch that cannot fire: see
[the design guide](DESIGN-GUIDE.md#3a-why-the-rigor-levels-are-not-redundant--three-techniques-three-defect-classes).

If every mutant in a run is inert, assay says so loudly with
`INCONCLUSIVE`/`ALL_MUTANTS_EQUIVALENT` rather than passing you — that run
established nothing about your tests.

### Never edit an expected artifact toward green

If a witnessed/expected artifact stops matching, re-witness it from a real run
and read the diff first. An expectation edited until it passes proves only that
you edited it. The same applies to frozen evidence: capture a new artifact,
never amend an old one.

### Pin the version you consume, and verify it

Take the `.pyz` (or wheel) from a release, verify its published `sha256`, and
pin it. Every release publishes a `.sha256` sidecar and a `release-manifest.json`
next to the artifact. Floating on "latest" means a schema cut can arrive on a
day you were not planning a migration.

### Efficiency

R2 cost is roughly *mutants × (snapshot + full command run)*. Set
`judge.mutation.jobs_max` for the concurrency ceiling and pass an explicit
`--jobs N` when choosing parallel execution. Parallel candidates share cgroup
event counters, so overlapping positive events conservatively crash every
overlapping failing candidate; the cheap-clone workspace and bounded queue
control the execution cost. Narrow `source_roots` to the code you intend to
judge and choose `max_mutants` for the runtime you can afford. Read-only
`assay analyze plan-estimate --workers N` projects runtime without running
candidates. Start with serial R2 runs under a tight lane memory cap. When you
first enable parallel workers, watch the `crashed` candidate count closely:
overlapping limit events can mark multiple failing candidates crashed. See
[native R2 parallel windows](DESIGN-GUIDE.md#native-r2-parallel-candidate-windows).

## What is not shipped

Assay has no remote worker, offsite dispatcher, or asynchronous fuzzing service. Its Python
R2/R3 execution is local and isolates each unit in Git-based scratch snapshots. A remote runner
would need an explicit artifact bundle, pinned toolchain/image digest, queue/auth contract,
result attestation, cancellation/timeout semantics, and a way to prove the returned verdict was
for the submitted commit. None of that is implemented or implied by the wheel/zipapp today.

## Go lanes: what exists today, and what a Go lane will require

**`judge.language = "go"` now resolves, at R1 only** (decision A-394).
Registration was deliberately sequenced *after* the statement-attribution
chain below, so a Go lane could never be runnable while the parser would
still report block extents as statement truth. **R2 and R3 are still refused**
`ERROR`/`BAD_LANE_CONFIG`: `generate_mutation_sites` is unconditionally
`UNSUPPORTED`, so there is no mutation producer for a Go lane to reach.

Read point 1 before you plan around this. The single most common way a Go
lane fails is not a missing test — it is a judging environment with no Go
toolchain, and assay will tell you so in those words rather than guessing.

What is worth knowing before you plan a Go lane, because two of these will
surprise an adopter who assumes Go behaves like Python:

**1. A Go lane needs a real Go toolchain on the machine that runs `assay`,
not only on the machine that ran the tests.** Assay normally consumes an
artifact and never re-runs your tools. Go is the exception: `go test
-coverprofile` records a block's byte extent plus a statement *count*, never
the statements' own positions, so assay re-derives those positions from your
source with a Go program it ships (`assay/helpers/go/stmtpos/`, stdlib-only,
run with `GOPROXY=off` and no network). The adapter declares
`external_tools = ("go",)`, so the effective-PATH preflight refuses before
anything runs:

```text
status: NO_MEASUREMENT
reason_code: MISSING_EXTERNAL_TOOL
```

The standard vbpub `tester-unified` image includes Go. A custom slim gate
image must include its own Go toolchain; a host install does not satisfy a
container judge. Why assay cannot just parse the profile harder:
[DESIGN-GUIDE §11, "Go statement positions"](DESIGN-GUIDE.md#go-statement-positions-come-from-the-source-never-from-the-profile-a-217a-239a-397).

**2. The coverage artifact and the working tree must be the same revision.**
Assay re-runs the segmentation over your source and joins it to your profile
on the exact block extents. If they disagree — a profile carried over from an
earlier commit, a file edited between the test run and the judgment, a
different toolchain — the lane refuses rather than attributing lines. What you
see is the reason code:

```console
$ assay run unit --file assay.toml
unit: ERROR/UNREADABLE_ARTIFACT (exit 2)
```

and the verdict document's R1 claim carries the same `ERROR` /
`UNREADABLE_ARTIFACT` pair with no coverage payload.

The refusal assay *raises* underneath that names the file and the disagreeing
extents:

```text
go statement attribution: 'internal/x.go': the coverage profile and the
source-side oracle disagree about which blocks exist, so they were not
produced from the same revision of this file. 1 record(s) only in the
profile (28.22,29.2); 0 only from the source (none)
```

The extents in it are spelled the way your `.out` file spells them, so they
can be grepped against the artifact directly. **Since 4.2.0 you get that text
from `assay run` too** — on stderr, as the one refusal line described under
["When a lane refuses, read the one stderr
line"](#when-a-lane-refuses-read-the-one-stderr-line--and-since-schema-v10-the-same-sentence-in-the-document)
(B053) — **and, since schema v10, in the document as `claim.detail`** on the
refusing claim, byte-identical to that line's message. The reason code is
still the only thing to gate on; the sentence naming the disagreeing extents
is now available to a consumer that has only the archived artifact.

The fix on your side is to regenerate the profile from the tree you are
judging — never to relax the check, which exists because attributing anyway
would publish a verdict about lines that are not the lines that ran.

**3. A verdict from a Go lane carries `helpers[]`.** It records which
toolchain actually derived those positions, because "which Go compiled this"
is part of what the verdict means:

```json
"helpers": [
  {
    "role": "statement-positions",
    "tool": "go",
    "resolved_path": "/usr/local/go/bin/go",
    "identity": "go version go1.25.14"
  }
]
```

`identity` is what the toolchain reported about ITSELF, from inside the
program it compiled and ran — not a version string assay looked up. Lanes for
every other language OMIT the key entirely: no helper ran, so nothing is
claimed, and `helpers: []` is refused rather than written. A Go lane whose R1
claim carries no coverage payload (an error, a refusal) also omits it — an
entry exists because it produced a claim, so one standing beside no claim
would describe work that judged nothing.

**4. One known limit, stated so you do not discover it in a review: a Go R1
claim is statement-granular TO THE LINE, not to the statement.** An uncovered
statement sharing a physical LINE with a covered one is still reported as
executed — `f := func() int { return 7 }` is two counted statements that both
genuinely begin on that line, and the line did run. This is line
granularity's own limit, which coverage.py shares; it is not fixed by the
source-side oracle and is not claimed to be. The oracle removes the
*fabrications* (a `func` signature line, a closing brace, a `case` label
reported as executable code); it cannot remove this one, because a verdict's
wire schema speaks in line numbers and telling two statements on one line
apart needs a column-granular claim.

**This is a ruling, not an omission (B055/A-413).** Three alternatives were
weighed — leave it as a documented limit, add a per-line "this line contains
an uncovered statement" marker, or go to full column granularity — and the
first was taken: the exposure is toward false PASS on an uncommon shape
(a `func` literal inline in an assignment, a `switch` case body on the `case`
line, `x := 1; y := 2`), coverage.py lanes have carried the identical limit
since assay's first release, and the other two are schema cuts. If your Go
code puts two statements on one line in code you care about gating, split the
line — that is the only thing that changes the measurement.

**5. A second known limit: assay does not judge Go sources carrying `//line`
directives — generated code.** Keep them out of `judge.source_roots`.

A `//line file:line` directive tells the compiler to report positions as if
they came from somewhere else, which is how `goyacc`, `peg`, `ragel` and
similar generators point diagnostics at their own input rather than at the
generated `.go`. `go test -coverprofile` records those remapped positions, so
such a file's coverage records name the *directive's* line numbers, not the
file's — Go's own `TestLineDup` fixture is 24 lines long and its profile
reports lines 100 to 105. `git diff` names physical lines. The two cannot be
joined, by anyone: this is not a check assay could relax.

So the rule is per FILE, and it costs you nothing unless you actually judge
one:

* a `//line`-bearing file with **no changed line in the judged set** is
  IGNORED. Its records contribute nothing and the lane proceeds normally.
  One generated file does not take your lane down.
* a `//line`-bearing file **inside** the judged set refuses:

```console
$ assay run unit --file assay.toml
unit: ERROR/BAD_LANE_CONFIG (exit 2)
```

The verdict's R1 claim carries that same `ERROR` / `BAD_LANE_CONFIG` pair and
no coverage payload. The refusal assay *raises* underneath it names the cause,
the file and the remedy:

```text
'internal/parser/y.go' carries coverage records whose positions were remapped
by a `//line` directive ... so its recorded line numbers are the directive's
and not this file's. This lane judges it: 3 changed line(s) in it are inside
judge.source_roots, and assay will not judge a file whose measured lines
cannot be matched to the lines a diff names -- that would report a clean
percentage over nothing measured. Generated sources belong outside the lane's
judge.source_roots (or its judge.targets)
```

As in limit 2 above, that text is visible to a caller of the evaluation layer
(`assay.evaluate.evaluate_coverage` / `evaluate_targets`) and **not** to an
`assay run` consumer, who gets the reason code — B053. `BAD_LANE_CONFIG` is
shared by several distinct causes on the Go path, so when you see it on a Go
lane, a generated file inside `source_roots` is one of the first things to
check.

The remedy is the same thing you would do for any generated file: keep it out
of `source_roots` (or out of `judge.targets`). What assay will not do is the
quiet alternative — measure the file's virtual line numbers, match nothing,
and report `0 executable of 0 changed` as a clean result. `0/0` is never
`100%`.

The witness for all of this is Go's own: `cmd/cover/cover_test.go`'s
`lineDupContents`, run through the real toolchain and committed with its
recipe at `nyxloom-trove/carve-assets/P27-recarve/`.

**6. Installing assay into a Go gate image needs no Python packaging work.**
The judge needs an *interpreter*, not a toolchain — assay is stdlib-only by
design (A-005). Any image carrying `python3` at or above assay's own
`requires-python = ">=3.11"` floor is sufficient; `golang:1.25` on Debian
trixie is one measured example with `/usr/bin/python3` 3.13.5, not a minimum
Go version. Measured, not assumed:

```console
$ docker run --rm --network=none <your-go-gate-image> python3 --version
Python 3.13.5
```

There is no pip and no ensurepip in that image, so the **zipapp is the
install path**: copy `assay-<version>.pyz` in, check it against its shipped
`.sha256` sidecar, and run it with the interpreter that is already there.

```console
$ sha256sum -c assay-<version>.pyz.sha256
$ python3 assay-<version>.pyz run unit --file assay.toml --verdict-json verdict.json
```

The verdict records which archive judged it —
`judge_provenance.artifact = "zipapp"` plus the archive's own sha256 — so a
consumer can bind a verdict to the artifact that produced it without trusting
a version string. The Go oracle ships INSIDE that archive and is staged out
to a temporary directory when it runs (`go run .` needs a real directory and
a zip member is not one), so nothing has to be unpacked or installed
alongside it.

**7. One Go module per lane, and the lane's project root is that module's
root.** A Go cover profile keys records by import path
(`example.com/svc/internal/store/x.go`) while `git diff` names the same file
`internal/store/x.go`. Assay bridges the two by **reading your module path
out of your own `go.mod`** — the nearest one at or above the directory
holding your `assay.toml`, and no higher than the repository top. There is
no lane key and no CLI flag for it, deliberately: it is your project's fact,
not a literal for you to restate (this is `covergate`'s `-module srdm` flag,
which DESIGN-GUIDE §5 names as an anti-pattern by example). You declare
nothing; it just works:

```console
$ python3 assay-<version>.pyz run unit --file assay.toml --verdict-json verdict.json
```

Two consequences worth planning around:

* **Put `assay.toml` at your module root.** If your repository holds several
  modules, give each one its own lane file at its own module root rather
  than one lane file at the top. A project root sitting *above* several
  modules does not silently pick one — the profile's keys will not be under
  whichever `go.mod` was found first, and the lane refuses
  `ERROR`/`UNREADABLE_ARTIFACT` with a message naming the key, the module
  path assay derived and the `go.mod` it came from.
* **A project root that is in no Go module at all refuses**
  `ERROR`/`BAD_LANE_CONFIG`, naming the paths it looked at. That is a lane
  configuration fault, not a coverage one, and it is reported as such.

**The source checkout must not be shallow or grafted.** Assay refuses a
source `.git/shallow`, grafts, promisor configuration or alternates-backed
repository as `ERROR`/`GIT_FAILED`, for Go and every other language. A
`--depth N` checkout must be completed with `git fetch --unshallow` before
the judge runs. This source-side refusal is not contradicted by B101's
deliberately shallow private seed: use `snapshot_history = "full"` only for a
lane whose own command walks history.

**`go.work` is not supported this wave.** Nested modules never appear in
`go test ./...`'s own output, so a workspace's other modules are simply not
measured; a lane pointed at a workspace root surfaces as the first bullet
above rather than as a partial measurement. If you need a workspace, run one
lane per module.

The previously-documented library workaround — building `GoAdapter(module_path=…)`
yourself and calling `runner.run_lane` — is no longer needed for this, and a
`module_path` you construct by hand that disagrees with your `go.mod` is now
refused rather than given precedence.

**8. A worked Go lane, and it is one that really ran.** This is the lane
F008-A5's qualification used against `shared-ramdisk-depot-manager` (srdm) at a
real commit range, unedited except for the base ref. Note what it does NOT
contain: no `cwd`, no module path, and `source_roots` spelled relative to the
lane file's own directory.

```toml
schema_version = 2

[lanes.coverage]
scope = "S1"
rigor = ["R0", "R1"]
enforcement = "gate"
# Your project's own test command, verbatim. srdm's is `tools/gate.sh:105`;
# only the -coverprofile path is assay's, because assay reserves the artifact
# it is going to read.
argv = ["go", "test", "./...", "-count=1", "-coverpkg=./...", "-covermode=atomic", "-coverprofile=.assay/cover.out"]
# `default_process_runner` REPLACES the child environment, so a Go lane must
# declare what it needs rather than inheriting it. PATH is how the toolchain
# is found at all; GOCACHE/GOMODCACHE keep a warm build cache warm.
env = { GOPROXY = "off", GOFLAGS = "-mod=mod", GOTOOLCHAIN = "local", GOWORK = "off" }
env_passthrough = ["PATH", "HOME", "GOCACHE", "GOMODCACHE"]
budget = "30m"
allow_argv_append = false

[lanes.coverage.isolation]
snapshot_selection = "repository"

[lanes.coverage.judge]
language = "go"
source_roots = ["internal"]     # project-relative, i.e. <module root>/internal
fail_under = 75.0
allow_excluded = false
base = "<the ref your change is measured against>"

[lanes.coverage.judge.coverage]
format = "go-cover"
artifact = ".assay/cover.out"
producer = "go-test"
```

The file lives at `<module root>/assay.toml` — for srdm, inside
`shared-ramdisk-depot-manager/`, not at the repository top. That is point 6
restated as a placement rule, and it is the one thing an adopter with a
subdirectory module gets wrong first: a lane file at the repository top makes
the project root the repository top, `go.mod` is not there, and the lane
refuses `BAD_LANE_CONFIG` before it judges anything.

**Keep `-coverpkg=./...` if you have it.** It is what stops a package with no
test file of its own from vanishing from the profile entirely — the
"file-absence" failure mode, which reports a changed file as either excluded or
wholly uncovered depending on how the tool guesses. It also means one block
gets one record per test binary, which assay folds executed-wins (B061); a
profile without it is smaller and measures less.

**What that lane produced**, through `python3 assay-<version>.pyz run coverage`
inside the Go gate image: `PASS`, 12 files considered, 418 executable changed
lines, 394 covered, 94.3%, and a `helpers[]` entry naming `go version
go1.25.14` as the toolchain that derived the statement positions. srdm's own
`covergate` on the byte-identical profile said 684/639 — a 266-line larger
denominator, every line of which begins no statement. Both tools agree on all
24 statements that are genuinely uncovered; the 21 extra lines `covergate`
names are closing braces and signatures a developer cannot make executable.
That difference is the whole reason A-217 ruled for a source-side oracle, and
it is what a Go consumer gains by moving.


## Review evidence analysis

Use the same installed wheel or zipapp that provides `assay run`. Internal
vbpub lanes normally install Assay from the selected bind-mounted worktree at
lane time; Assay's own self-hosting gate builds and installs an exact-OID wheel
in temporary container environments. `analyze` is part of that CLI, not a
separately injected tool. Analysis verbs read explicit files and paths and
add no runtime dependencies. `campaign` and `export` also require the declared
lane file; neither runs the lane command.

The analysis code is a second top-level package, `assay_analysis`, shipped in
the same wheel and zipapp and loaded only when `assay analyze` runs. Its current
verbs are `campaign`, `check`, `collect`, `export`, `launcher`, `plan-estimate`,
`progress`, `receipt`, `record`, `report` and `verdict`; the sections below
document their consumer-facing flags and results. The undocumented
`import assay.analysis` no longer exists; use the CLI. A source checkout needs
`analysis/src` on the path as well as `src` for `analyze`.

### Take one gate snapshot with `assay analyze report` (B100)

When a long gate's terminal buffer is too small, give `report` the exact
verdict, progress stream, and retained log paths. It returns a single sorted
JSON snapshot (or `--format text`) and exits immediately:

<!-- assay-analysis-example -->
```bash
assay analyze report --expected-commit "$REVIEW_HEAD" \
  --verdict selftest "$WORKTREE/.assay/verdict-selftest.json" \
  --progress selftest "$WORKTREE/.assay/progress-selftest.jsonl" \
  --log selftest "$GATE_LOG" --format json
```

Set `WORKTREE` to the reviewed checkout, `REVIEW_HEAD` to the controller's
agreed candidate, and `GATE_LOG` to the retained gate output file; do not infer
the expected commit from the current checkout. A valid passing verdict exits 0; a valid adverse
verdict exits 1; missing, malformed, stale-only, or mismatched evidence exits
2; and fresh nonterminal progress with no verdict exits 3 when running is the
highest-priority status present. For several lanes,
repeat the named options; status and exit precedence are
`evidence_error > fail > running > pass`. Log text is diagnostic only. The
report hashes the complete supplied files but displays at most the selected
bounded error lines (`--max-errors` accepts 0–10 and defaults to 5), so a
controller can retrieve the full log by the reported path when necessary. See
the [B100 design and limits](DESIGN-GUIDE.md#bounded-live-gate-snapshot-b100).

Set `WORKTREE` to the reviewed project's directory containing `run-gate.toml`
(for P5, the checkout's `run-gate-project/`) and `REVIEW_HEAD` to the full expected
commit from the controller. Do not compute the expected value from the current
HEAD as a substitute for checking the agreed candidate. The examples below
assume `.assay/` is git-ignored and the worktree is initially clean. Execute
build/test jobs only in the approved container or VM; the cockpit can inspect
existing files. For a P4-style container run, retain the existing launcher's
five-file evidence directory and pass it with `--tester-run`.

To create P5-style command evidence in the approved environment, capture the
command directly. `record` forwards the job's status, so a failed job must not
be hidden by a pipe or a shell wrapper. Its stdout is JSON; job output is in
`job.log` and can be followed separately.

<!-- assay-analysis-example -->
```bash
assay analyze record --worktree "$WORKTREE" --expected-head "$REVIEW_HEAD" \
  --output "$WORKTREE/.assay/review-selftest" -- run-gate selftest
assay analyze receipt --worktree "$WORKTREE" --expected-head "$REVIEW_HEAD" \
  --recorded selftest "$WORKTREE/.assay/review-selftest/job" ASSAY_ANALYSIS_JOB_EXIT \
  --verdict r2 "$WORKTREE/.assay/verdict-r2.json" \
  --progress r2 "$WORKTREE/.assay/progress-r2.jsonl" \
  --output "$WORKTREE/.assay/review-receipt.json"
assay analyze collect --output "$WORKTREE/.assay/review-bundle" \
  --receipt "$WORKTREE/.assay/review-receipt.json"
assay analyze check "$WORKTREE/.assay/review-bundle"
assay analyze verdict "$WORKTREE/.assay/review-bundle/assay_verdicts/r2" \
  --expected-commit "$REVIEW_HEAD" --format json
assay analyze verdict "$WORKTREE/.assay/review-bundle/assay_verdicts/r2" \
  --expected-commit "$REVIEW_HEAD" --format text
assay analyze progress "$WORKTREE/.assay/review-bundle/progress/r2" \
  --expected-commit "$REVIEW_HEAD"
assay analyze launcher "$LAUNCH_EVIDENCE" --expected-commit "$LAUNCH_HEAD"
assay analyze collect --output "$WORKTREE/.assay/extra-bundle" \
  --artifact static-checks.json "$STATIC_CHECKS"
```

The original P5 prefix layout is supported without renaming: `--recorded NAME
PREFIX MARKER` reads `PREFIX.identity`, `.final-identity`, `.status`,
`.final-status` and `.log`. The first log line must be `COMMAND=<JSON argv>`;
the last line must be the single `MARKER=<actual job exit>` record. Dots in a
prefix are preserved. Do not supply a wrapper's status as the job marker.
`--tester-run NAME DIRECTORY` reads `launch.txt`, `container.inspect.json`,
`docker-wait.exit`, `container.log`, and `launch-memory-pressure.txt`; its wait
status and terminal `TESTER_UNIFIED_JOB_EXIT` must agree, as must the declared
container identity, user, workdir, cgroup and CPU value with Docker inspect.
These can be mixed with repeated named verdict/progress inputs in one receipt.
At least one input is required; a missing declared file is an error, never a
silently skipped file. Job names must be unique across both recording formats.

Receipt JSON contains `schema_version` (1), `analyzer_version`, `head`, `tree`,
`worktree`, `current_worktree_status`, `jobs`, `assay_verdicts` and `progress`.
Its jobs preserve `job_exit`; verdict entries preserve the complete validated
verdict and a compact summary; progress entries preserve separate matching
runs and their explicit milestone payloads. Each inspected file has its
absolute provenance path, SHA256 and byte count. The collection manifest uses
`schema_version` (1) and `artifacts`, keyed by your relative archive names,
with original `source`, `sha256` and `bytes`. Original source paths are
provenance labels: `check` validates the bundled bytes without reopening them.
`collect --receipt` includes `receipt.json`, all job files under `jobs/NAME/`,
verdicts under `assay_verdicts/NAME`, and progress under `progress/NAME`. It
compares the copied bytes with the receipt fingerprints and refuses if any
input changed since inspection; it does not silently refresh the receipt.
Additional `--artifact NAME FILE` inputs can be supplied alongside it.
For historical P4 launch records, set `LAUNCH_EVIDENCE` to the existing launch
directory and `LAUNCH_HEAD` to that run's full recorded product commit.
`launcher` validates those records without requiring today's checkout to be
at the historical commit; a current-tree receipt still requires an exact match.
Archive names must be normalized relative POSIX paths without traversal;
`manifest.json` is reserved at the archive root. Duplicate JSON keys, symlinks,
extra unmanifested files and fingerprint mismatches refuse.

Each command emits JSON on stdout on success, except `verdict --format text`.
For an adverse verdict, the text view includes captured stdout/stderr tails and
recorded dropped-byte counts when those fields exist. Read that diagnosis before
rerunning the judged command; absent capture fields are not invented.
Assay's self-hosting gate prints this view on failure and keeps the gate red
without repeating the failed suite.
`collect`, `check`, `launcher`, `receipt`, `verdict`, `progress`, `export` and
`plan-estimate` exit 0 when their stated operation succeeds; a valid FAIL or
ERROR verdict still makes `verdict` exit 0. `report` exits 0 for pass, 1 for
fail, 2 for an evidence error and 3 for running. `campaign` exits 0 for a
complete PASS, 1 for complete non-PASS, 2 for an evidence error and 3 for an
incomplete campaign. For other validation verbs, exit 1 with a diagnostic
means the input was refused; `plan-estimate` uses exit 2 for input errors.
Argparse syntax errors exit 2. `record` returns the actual job exit instead.
Read each preserved outcome and exit to decide whether the job passed.
Existing archives and receipt paths refuse overwrite: choose a new generation
rather than refresh frozen evidence. A partial progress stream containing
complete JSONL events is inspectable, but a truncated JSON event refuses.
Appended runs at other commits are excluded from the summary; multiple retries
at the expected commit remain separate, so resumed and fresh work cannot be
mistaken for one run. Analysis does not read private mutation-state records.

Keep the review findings and ACCEPT/REJECT decision in a separate report and
link its evidence bundle. Passing gates do not close an independent blocker.
See [the design limits](DESIGN-GUIDE.md#review-evidence-analysis) before treating
integrity checks as authentication or historical endpoint snapshots as proof
of continuous checkout cleanliness.

The wheel and zipapp package `assay/schemas/analysis-archive.schema.json`
and `assay/schemas/analysis-receipt.schema.json` (Draft 2020-12) for machine
consumers. The receipt schema checks the outer shape; embedded verdicts still
require the shipped `verdict.schema.json` and behavioral `assay verify` checks.
A schema-valid receipt alone does not prove its files exist or its hashes match.

Parser help, usage, missing-argument, unknown-argument, and configuration
diagnostics at every lane and analysis verb depth start with `ASSAY <version> —
declared-lane judge` as line 1; preserve it when storing operator diagnostics.
`assay --version` is exactly one identity line, and normal command output is
unchanged.

### Close out a mutation campaign with `assay analyze campaign` (B108)

After a long mutation lane, hand `campaign` the lane name, the committed lane
file, the expected commit and the progress stream. It reconstructs the lane's
plan with Assay's own planner, counts every candidate once as its latest bucket
and prints one sorted JSON document (or `--format text`). It is read-only and
its timing and `--project` numbers are diagnostic: they never change `status`
or the exit code. First screen a running or interrupted campaign without a
verdict, then close it out with the verdict and the observed gate exit:

<!-- assay-analysis-example -->
```bash
assay analyze campaign r2 --file assay.toml --expected-commit "$REVIEW_HEAD" \
  --progress .assay/progress-r2.jsonl --state-dir .assay/mutation-state \
  --project --project-jobs 1 --outcome survived --limit 20
assay analyze campaign r2 --file assay.toml --expected-commit "$REVIEW_HEAD" \
  --progress .assay/progress-r2.jsonl --verdict .assay/verdict-r2.json \
  --coverage .assay/coverage-r2.json --command-exit 0 \
  --outcome survived --outcome hung
```

Without `--verdict` the status is never `complete` (blocker `no_verdict`). The
survivors, hangs, crashes and budget exhaustions are listed by candidate id,
path and operator, at most `--limit` per page with `matching_total` and
`next_offset`; take the next page with `--offset`. `--project` adds a
stratified wall-clock projection from measured per-candidate seconds; it needs
at least 20 samples per basis and says why it has none. `--project-jobs` accepts
1 to 64 for other plans. For a native R2 lane it may be any count up to the
declared `mutation.jobs_max`; an omitted ceiling permits only the one-worker
default. This Assay configuration runs native R2 serially, so the example uses
1. The fixed-overhead estimate subtracts the first candidate's
measured runtime before adding candidate costs to the projection. Exit codes:
0 complete PASS, 1 complete and not PASS, 2 evidence error, 3 incomplete.
`complete_blockers` names why a campaign is incomplete, including
`shard_not_merged` when the evidence is from one shard of a multi-shard run.
Without `--verdict`, a plan whose lane delegates its base to the request needs `--request-base`.
For a lane that declares R1 coverage, include `--coverage` with its declared
artifact; without it the report stays incomplete. The artifact must be present
in the worktree (and ignored by Git) even when the judge produced it inside a
snapshot. `qualifying: true` identifies whole requested scope only; it does not
mean the verdict passed or that all evidence is complete. It remains true for a
lane without an R2 declaration and for plan-only ingested analysis before a
verdict exists. A `0/1` shard covers the full inventory and can qualify; a
single result from a multi-shard campaign cannot qualify the combined plan.

A matching `verdict_written` event and `--command-exit` do not establish that
native R2 ran. If a verified verdict stopped before `judgment.r2` (such as an
R0 baseline failure), campaign analysis remains `incomplete` with blocker
`inventory_not_exhausted`; `qualifying` is false and `plan.status` is
`not_supported` because native R2 was not judged. An absent R2 judgment is not
evidence of an ingested campaign. To close out without a native plan,
the verdict must explicitly record `producer = "ingested"` for a lane whose
`judge.mutation.format` declares the external report.

The reader is bounded: a supplied state directory may contain at most 50,000
directory entries, 10,000 mutation records and 64 MiB of record data. The
pretty-printed JSON report has a 16 MiB limit. If a large store or campaign
history exceeds a limit, Assay returns `evidence_error` with the exceeded
budget; it does not drop records and present a partial summary. Refusal JSON
is limited to 64 KiB and each input-derived error detail to 768 characters, so
a malformed input with a very long error detail cannot produce an unbounded
response. Candidate details remain paged with `--offset` and `--limit`.

- **Plan rows.** The JSON rows printed by `assay plan --json` carry `source_sha256` (the
  candidate's source file) and `mutated_file_sha256` (the file with the
  mutation applied) beside `path`, `lineno`, `operator`, `description`,
  `start_byte` and `end_byte`. `campaign` recomputes each `candidate_id` from
  the row's identity inputs, and a row whose id does not reproduce is refused.
- **`judge_sha256` in the progress table.** The `candidates` event now records
  `judge_sha256` (the digest of the judge that will run), so a resumed run
  under a new judge counts only its own events, and state records written
  under another judge are reported as `stale_judge`, not counted.
- **`--coverage` reads the artifact from the worktree.** `campaign` reads the
  R1 coverage artifact at the path the lane declares, inside the worktree, and
  re-evaluates it against the verdict. It never reads the isolated snapshot a
  judge ran in. A lane whose coverage command writes the artifact only inside
  that snapshot leaves nothing at the declared path: the consumer must place
  the artifact there (copy it out of the run to that path, and keep the path
  git-ignored: `campaign` refuses a worktree with uncommitted paths) before
  running `campaign`. A missing artifact file in an existing directory is
  reported as `artifact_status: missing`; a missing parent directory is an
  evidence error (create it); a supplied `--coverage` path that is not the
  declared one is an evidence error.

### Analyze a bounded pilot

For a B110 self-qualification sample, use the plan and selection report retained
under `.assay/`:

```bash
assay analyze campaign self-qualification --file assay.toml \
  --expected-commit "$REVIEW_HEAD" --progress .assay/progress-b110-pilot.jsonl \
  --state-dir .assay/b110-pilot-state \
  --plan-json .assay/b110-pilot-plan.json \
  --selection-file .assay/b110-pilot-selection.json \
  --project --project-jobs 1 --outcome survived --limit 20
```

For B131, use the analysis lane's retained artifacts instead:

```bash
assay analyze campaign analysis-r2 --file assay.toml \
  --expected-commit "$REVIEW_HEAD" --progress .assay/progress-analysis-r2-pilot.jsonl \
  --state-dir ".assay/analysis-r2-pilot-state-${REVIEW_HEAD:0:12}" \
  --plan-json .assay/analysis-r2-pilot-plan.json \
  --selection-file .assay/analysis-r2-pilot-selection.json \
  --project --project-jobs 1 --outcome survived --limit 20
```

The analyzer checks both artifacts against the current lane plan and verifies
the selection digest recorded in progress. It exits 3 and reports
`qualifying: false` because a selected sample cannot qualify the full plan.
Use the registered pilot gate's independent checker and attestation to decide
whether that measurement completed successfully; this summary only makes its
selected outcomes easier to inspect.

### Run the analysis-package R2 pilot (B131)

The bounded pilot measures the separate `analysis-r2` lane before anyone
chooses a full-run budget or qualification policy. It must run from a clean,
committed worktree with B131's lane and selector in that commit. For an in-repo
checkout, run the registered gate from the Assay project directory:

```bash
WORKTREE=/workspaces/vbpub/.worktrees/assay-analysis-r2
cd "$WORKTREE/assay"
run-gate --worktree "$WORKTREE" analysis-r2-pilot
```

The gate builds Assay from that exact worktree commit, then uses the detached,
cgroup-visible `tester-unified` child. It plans the whole `analysis-r2` lane,
then selects a deterministic bounded sample: one candidate for every
candidate-bearing source-file/operator pair, all `python:falsy-swap`
candidates, and ranked fill to up to 40 candidates by default. The gate verifies the
source, plan, selected ids, pilot state/progress, cold-witness evidence,
resource counters and actual exit before returning success. It writes
`.assay/r2-manifest-analysis-r2-pilot.txt`; the `/2` summary records the
effective R2 command, configuration digest and coverage/R2 baselines. The
checker compares the manifest with the R2 baseline, binds candidate collection
evidence and kill-witness nodes to that manifest, and compares progress resource
measurements with state. Before success, the checker compares every input and
state record with the bytes and filesystem identities it validated, refusing
hard links and replacement inodes. It writes
`.assay/analysis-r2-pilot-attestation.json` and prints its digest in the
container log. After the container exits, the host rechecks the attested file
contents, identities, hard-link counts, state inventory and verdict absence
before emitting the outer completion marker. It rechecks the judged commit/tree
and clean worktree after the evidence scan, then confirms the campaign deadline
is still active. The campaign deadline is named
`.assay/campaign-deadline-analysis-r2-pilot-<commit12>.json`; the registered
host runner prints the resolved absolute path as
`ASSAY_ANALYSIS_R2_PILOT_DEADLINE_ARTIFACT=...`. The `.assay` directory entry
in the artifact inventory names its containing directory, not that dynamic
child file.

Read `.assay/analysis-r2-pilot-selection.json` for the selected files,
operators, sample reasons and counts; `.assay/analysis-r2-pilot-summary.json`
for the completed sample and source-bound `r2_command`; and
`.assay/r2-manifest-analysis-r2-pilot.txt` for the ordered baseline collection.
If the pilot is incomplete, inspect the summary's
`claim_diagnostics` for the bounded R0/R1/R2 details that explain the
failure, including a recognized first failing test.
The checker verifies that each candidate's collection evidence matches its
baseline and each kill witness names a collected test. Read
`.assay/progress-analysis-r2-pilot.jsonl` plus
`.assay/analysis-r2-pilot-state-<commit12>/` for resumable execution evidence.
Each state record must include valid v17 process-tree evidence; the checker
uses it when reconciling the terminal result with the reported bucket.
The commit-bound directory keeps a new source revision's selection separate
from older pilot state while preserving those earlier records. A successful
gate means only that the sample completed and its evidence verified. It does
not create a verdict or qualify the full plan. A timeout, partial sample,
host-busy refusal or cgroup resource event is not a successful measurement.
Use the [B131 design and decision boundary](DESIGN-GUIDE.md#analysis-package-r2-pilot-b131)
before proposing a full analysis R2 run.
